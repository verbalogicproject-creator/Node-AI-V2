#!/usr/bin/env python3
"""Versioned JSON boundary for querying project-owned knowledge graphs.

The request is read from stdin and the response is written to stdout. This is
the supported integration surface for external projects; callers should not
import the retriever implementation directly.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import time
from typing import Any

from miner_retriever import MinerRetriever


REQUEST_VERSION = "node-ai-project-graph-query-v1"
RESPONSE_VERSION = "node-ai-project-graph-results-v1"
MAX_INPUT_BYTES = 64_000
MAX_QUERIES = 16
MAX_QUERY_CHARS = 2_000
MAX_K = 20


def _read_request() -> dict[str, Any]:
    body = sys.stdin.buffer.read(MAX_INPUT_BYTES + 1)
    if len(body) > MAX_INPUT_BYTES:
        raise ValueError("request exceeds 64 KB")
    request = json.loads(body.decode("utf-8"))
    if not isinstance(request, dict) or request.get("version") != REQUEST_VERSION:
        raise ValueError(f"request version must be {REQUEST_VERSION}")
    queries = request.get("queries")
    if not isinstance(queries, list) or not 1 <= len(queries) <= MAX_QUERIES:
        raise ValueError("queries must contain between 1 and 16 items")
    results_db = request.get("resultsDb")
    if not isinstance(results_db, str) or not os.path.isfile(results_db):
        raise ValueError("resultsDb must name an existing file")
    return request


def _digest(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _embedding_snapshot(
    results_db: str, kg_path: str, current_digest: str
) -> dict[str, Any] | None:
    from contextlib import closing
    from pathlib import Path
    import sqlite3

    try:
        uri = Path(results_db).expanduser().resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as connection:
            columns = {
                row[1]
                for row in connection.execute(
                    "PRAGMA table_info(project_embedding_snapshots)"
                )
            }
            if not columns:
                return None
            has_lineage = "lineage_status" in columns
            selected = "graph_digest, migrated_at"
            if has_lineage:
                selected += ", lineage_status"
            row = connection.execute(
                f"SELECT {selected} FROM project_embedding_snapshots WHERE source_kg=?",
                (kg_path,),
            ).fetchone()
    except sqlite3.OperationalError:
        return None
    if not row:
        return None
    lineage_status = row[2] if has_lineage else "legacy-unverified"
    digest_matches = row[0] == current_digest
    return {
        "graphDigest": row[0],
        "contentDigestMatches": digest_matches,
        "lineageStatus": lineage_status,
        "compatible": digest_matches and lineage_status == "verified",
        "recordedAt": row[1],
    }


def _options(value: Any) -> dict[str, Any]:
    raw = value if isinstance(value, dict) else {}
    allowed = {
        "useDense": "use_dense",
        "useGraph": "use_graph",
        "useNode2vec": "use_n2v",
        "useRerank": "use_rerank",
        "graphExpand": "graph_expand",
    }
    options: dict[str, Any] = {}
    for external, internal in allowed.items():
        if external in raw:
            if not isinstance(raw[external], bool):
                raise ValueError(f"options.{external} must be boolean")
            options[internal] = raw[external]
    return options


def _query(item: Any, results_db: str, rerank_timeout: float) -> dict[str, Any]:
    if not isinstance(item, dict):
        raise ValueError("each query must be an object")
    query_id = str(item.get("id") or "")[:120]
    kg_path = item.get("kg")
    text = item.get("query")
    k = item.get("k", 5)
    if not query_id:
        raise ValueError("each query requires an id")
    if not isinstance(kg_path, str) or not os.path.isfile(kg_path):
        raise ValueError(f"query {query_id}: kg must name an existing file")
    kg_path = os.path.abspath(kg_path)
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_QUERY_CHARS:
        raise ValueError(f"query {query_id}: query must contain 1-2000 characters")
    if not isinstance(k, int) or isinstance(k, bool) or not 1 <= k <= MAX_K:
        raise ValueError(f"query {query_id}: k must be between 1 and {MAX_K}")

    started = time.perf_counter()
    graph_digest = f"sha256:{_digest(kg_path)}"
    embedding_snapshot = _embedding_snapshot(results_db, kg_path, graph_digest)
    options = _options(item.get("options"))
    derived_state_compatible = bool(
        embedding_snapshot and embedding_snapshot["compatible"]
    )
    if not derived_state_compatible:
        options.update(use_dense=False, use_graph=False, use_n2v=False)
    retriever = MinerRetriever(
        kg_path,
        results_db_path=results_db,
        rerank_timeout=rerank_timeout,
    )
    try:
        hits = retriever.query(text, k=k, **options)
        stage_diagnostics = dict(retriever.stage_diagnostics)
    finally:
        retriever.close()
    return {
        "id": query_id,
        "kg": kg_path,
        "graphDigest": graph_digest,
        "embeddingSnapshot": embedding_snapshot,
        "derivedStateUsed": derived_state_compatible,
        "stageDiagnostics": stage_diagnostics,
        "durationMs": round((time.perf_counter() - started) * 1000, 3),
        "hits": [hit.to_dict() for hit in hits],
    }


def main() -> None:
    request = _read_request()
    timeout = request.get("rerankTimeoutSeconds", 1.5)
    if not isinstance(timeout, (int, float)) or isinstance(timeout, bool):
        raise ValueError("rerankTimeoutSeconds must be numeric")
    timeout = max(0.1, min(float(timeout), 10.0))
    started = time.perf_counter()
    results_db = os.path.abspath(request["resultsDb"])
    response = {
        "version": RESPONSE_VERSION,
        "engine": "node-ai/miner-retriever",
        "resultsDigest": f"sha256:{_digest(results_db)}",
        "queries": [
            _query(item, results_db, timeout) for item in request["queries"]
        ],
        "durationMs": 0,
    }
    response["durationMs"] = round((time.perf_counter() - started) * 1000, 3)
    json.dump(response, sys.stdout, separators=(",", ":"))
    sys.stdout.write("\n")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"project_graph_query: {error}", file=sys.stderr)
        raise SystemExit(2)
