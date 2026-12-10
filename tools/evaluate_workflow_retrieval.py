"""Compare three retrieval configurations on a fixed set of Node-AI workflows."""
import argparse
import csv
import math
import socket
import subprocess
import sys
import time
import urllib.request
from collections import defaultdict
from contextlib import closing, contextmanager
from pathlib import Path
from statistics import median

import numpy as np

from tools.tiny_specialists import digest, load, save

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "node_ai/assets/evaluations/node-ai-retrieval-workflows-v1.psv"
ARMS = ("bm25", "bm25_minilm", "hybrid_minilm")


@contextmanager
def embedding_server(executable, model, log_path):
    import json

    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]

    def request(route, payload=None):
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}{route}", data=body,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=30) as response:
            return json.load(response)

    def embed(texts):
        items = request("/v1/embeddings", {"input": texts, "model": "local"})["data"]
        vectors = np.asarray([row["embedding"] for row in sorted(items, key=lambda row: row["index"])],
                             dtype=np.float32)
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        if len(vectors) != len(texts) or not np.isfinite(vectors).all() or np.any(norms == 0):
            raise ValueError("Invalid embedding response")
        return vectors / norms

    command = [str(executable), "-m", str(model), "--host", "127.0.0.1",
               "--port", str(port), "-ngl", "0", "-t", "4", "-c", "4096",
               "-np", "1", "--embedding", "--pooling", "mean", "-ub", "2048"]
    with log_path.open("w", encoding="utf-8") as log:
        process = subprocess.Popen(command, stdout=log, stderr=log)
        try:
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline and process.poll() is None:
                try:
                    if request("/health").get("status") == "ok":
                        break
                except OSError:
                    time.sleep(0.2)
            else:
                raise RuntimeError(f"Embedding server did not become ready. See {log_path}")
            yield embed, command
        finally:
            if process.poll() is None:
                process.terminate()
            process.wait(timeout=10)


def reranker(lab, docs):
    import onnxruntime as ort
    from tokenizers import Tokenizer

    tokenizer = Tokenizer.from_file(str(lab / "mini/tokenizer.json"))
    tokenizer.enable_truncation(256)
    tokenizer.enable_padding()
    options = ort.SessionOptions()
    options.intra_op_num_threads = 4
    session = ort.InferenceSession(str(lab / "mini/model.onnx"), options,
                                   providers=["CPUExecutionProvider"])
    attributes = {"input_ids": "ids", "attention_mask": "attention_mask",
                  "token_type_ids": "type_ids"}
    input_names = [item.name for item in session.get_inputs()]

    def rank(query, ids):
        if not ids:
            return []
        encoded = tokenizer.encode_batch([(query, docs[node]) for node in ids])
        batch = {name: np.array([getattr(row, attributes[name]) for row in encoded], dtype=np.int64)
                 for name in input_names}
        scores = session.run(None, batch)[0].ravel()
        return [ids[i] for i in np.argsort(-scores, kind="stable")][:10]

    return rank


def summarize(rows):
    summary = {}
    for arm in rows[0]["arms"]:
        groups = defaultdict(list)
        for row in rows:
            groups["all"].append(row)
            groups[row["kind"]].append(row)
        summary[arm] = {}
        for group, entries in groups.items():
            positive = [row for row in entries if row["gold"]]
            negative = [row for row in entries if not row["gold"]]
            times = sorted(ms for row in entries for ms in row["arms"][arm]["ms"])
            summary[arm][group] = {
                "answerable": len(positive),
                "correct_first": sum(row["arms"][arm]["hits"][:1] == [row["gold"]]
                                     for row in positive),
                "strict_recall_at_10": sum(row["gold"] in row["arms"][arm]["hits"]
                                           for row in positive),
                "unsupported_queries": len(negative),
                "unsupported_with_hits": sum(bool(row["arms"][arm]["hits"]) for row in negative),
                "warm_p50_ms": round(median(times), 2),
                "warm_p95_ms": round(times[math.ceil(0.95 * len(times)) - 1], 2),
            }
    return summary


def run(args):
    sys.path.insert(0, str(args.miners))
    from miner_retriever import MinerRetriever

    frozen = load(args.lab / "frozen.json")
    if digest(args.graph) != frozen["graph_sha256"]:
        raise ValueError("Graph revision differs from the frozen benchmark snapshot")
    with FIXTURE.open(encoding="utf-8-sig", newline="") as stream:
        cases = list(csv.DictReader(stream, delimiter="|"))
    nodes = frozen["nodes"]
    ids = sorted(nodes)
    for case in cases:
        for node in (case["gold"], case["support"]):
            if node and node not in nodes:
                raise ValueError(f"Unknown fixture node {node}")
    docs = {node: " ".join(str(part or "") for part in nodes[node])[:900] for node in ids}
    rank = reranker(args.lab, docs)
    out = args.lab / "workflow-retrieval"
    out.mkdir(parents=True, exist_ok=True)
    executable = args.lab / "runner/llama-server.exe"
    rows = []
    from node_ai.home_graph import home, inspect
    state = args.graph.resolve().parent.parent
    include_self = home(state).resolve() == args.graph.resolve()
    with closing(MinerRetriever(str(args.graph.resolve()))) as miner, embedding_server(
        executable, args.model, out / "embedding-server.log"
    ) as (embed, command):
        matrix = np.vstack([embed([docs[node] for node in ids[i:i+4]])
                            for i in range(0, len(ids), 4)])

        def retrieve(arm, query):
            lex = [hit.node_id for hit in miner.query(query, k=10, bm25_pool=10,
                   use_dense=False, use_graph=False, use_n2v=False, use_rerank=False)]
            if arm == "bm25":
                return lex
            candidates = lex
            if arm == "hybrid_minilm":
                scores = matrix @ embed([query])[0]
                dense = [ids[i] for i in np.argsort(-scores, kind="stable")[:10]]
                candidates = list(dict.fromkeys(lex + dense))
            return rank(query, candidates)

        def self_hits(query):
            return [hit["id"] for hit in inspect("query", query, state).get("matches", [])][:10]

        arms = (*ARMS, "current_self") if include_self else ARMS
        if include_self:
            self_hits("what commands can inspect a workspace?")
        for arm in ARMS:
            retrieve(arm, "what commands can inspect a workspace?")
        for case in cases:
            measurements = {arm: {"ms": []} for arm in arms}
            for repeat in range(3):
                for arm in arms[repeat:] + arms[:repeat]:
                    start = time.perf_counter()
                    hits = self_hits(case["query"]) if arm == "current_self" else retrieve(arm, case["query"])
                    measurements[arm]["ms"].append((time.perf_counter() - start) * 1000)
                    measurements[arm]["hits"] = hits
            rows.append(dict(case, arms=measurements))
    if digest(args.graph) != frozen["graph_sha256"]:
        raise ValueError("Source graph changed during evaluation")
    report = {
        "fixture_sha256": digest(FIXTURE), "graph_sha256": frozen["graph_sha256"],
        "model_hashes": {path.name: digest(path) for path in
                         (args.model, args.lab / "mini/model.onnx", args.lab / "mini/tokenizer.json")},
        "runner_sha256": digest(executable), "server_command": command,
        "cpu_threads": 4, "timings_per_query": 3, "cases": len(rows),
        "summary": summarize(rows), "rows": rows,
    }
    save(out / "results.json", report)
    for arm in report["summary"]:
        print(arm, report["summary"][arm]["all"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lab", type=Path, default=Path("D:/RAG-pipeline/tiny-model-lab"))
    parser.add_argument("--model", type=Path, default=Path("D:/RAG-pipeline/models/2/embeddinggemma-2-Q8_0.gguf"))
    parser.add_argument("--graph", type=Path, default=Path.home() / ".local/state/node-ai/built_kgs/Node-AI.db")
    parser.add_argument("--miners", type=Path, default=Path("D:/RAG-pipeline/graph/reasoning-graph/systems/eco-system/extra/node-ai/tools"))
    run(parser.parse_args())
