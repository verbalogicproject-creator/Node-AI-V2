"""Replay frozen engineering KG retrieval cases with a bounded evidence payload."""
import argparse
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from time import perf_counter

from node_ai import bridges, local_endpoint
from node_ai.workflows.cross_kg_auditor import discover_cross_kg_bridges
from repl.graph_access import open_graph_connection
from repl.utils.kg_retriever import build_dense_embedding_index, build_fts5_index, retrieve_ranked_kg_hits

FIXTURE = Path(__file__).resolve().parents[1] / "node_ai/assets/evaluations/engineering-retrieval-v1.json"


def evaluate(root, endpoint=None):
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    lexical, hybrid = root/"lexical", root/"hybrid"
    available = bool(endpoint and local_endpoint.check_reachable(endpoint, timeout_seconds=1))
    for graph, nodes in data["graphs"].items():
        db = root/(graph+".db")
        with closing(sqlite3.connect(db)) as conn, conn:
            conn.executescript("CREATE TABLE nodes(id TEXT PRIMARY KEY,name TEXT,description TEXT,type TEXT);"
                               "CREATE TABLE edges(source TEXT,target TEXT,relationship TEXT);")
            conn.executemany("INSERT INTO nodes VALUES(?,?,?,'item')",nodes)
            conn.executemany("INSERT INTO edges VALUES(?,?,?)",data["edges"][graph])
        build_fts5_index(db,lexical)
        if available:
            build_fts5_index(db,hybrid)
            with closing(open_graph_connection(db)) as conn:
                build_dense_embedding_index(conn,db,hybrid,endpoint=endpoint)
    state = root/"reviews"
    discover_cross_kg_bridges(root/"rules.db",root/"checks.db",state_root=state,offline=True)
    for edge in bridges.review("list",None,root,state):
        if [edge["from_id"],edge["to_id"]] in data["bridges"]:
            bridges.review("accept",edge["id"],root,state)
    observations = []
    modes = [("lexical", lexical, False), ("lexical+graph", lexical, True)]
    if available:
        modes += [("hybrid", hybrid, False), ("hybrid+graph", hybrid, True)]
    for split, kind, graph, expected, term, destination in data["cases"]:
        db = root/(graph+".db")
        for mode, indexes, expand in modes:
            start = perf_counter()
            with closing(open_graph_connection(db)) as conn:
                hits = retrieve_ranked_kg_hits(conn,db,indexes,term,limit=3,embed_endpoint=endpoint)
                packet = []
                def add(item):
                    if len(json.dumps(packet+[item]).encode()) <= 1024:
                        packet.append(item)
                for hit in hits:
                    add({"node": hit["id"], "name": hit["name"], "excerpt":hit["description"]})
                if expand:
                    for hit in hits:
                        for target, relation in conn.execute("SELECT target,relationship FROM edges WHERE source=?", (hit["id"],)):
                            add({"source":hit["id"], "target":[graph,target],"relation":relation})
                    for edge in bridges.lookup([dict(h,source_kg=db.name) for h in hits],root,state):
                        add({"source":edge["from_id"],"target":[Path(edge["to_kg"]).stem,edge["to_id"]],"relation":edge["relation"]})
            observations.append({"split":split,"kind":kind,"mode":mode,"query":term,
                                 "node_found":any(p.get("node")==expected for p in packet) if expected else None,
                                 "edge_found":any(p.get("source")==expected and p.get("target")==destination for p in packet) if destination else None,
                                 "unsupported_result":bool(packet) if kind=="empty" else None,
                                 "bytes":len(json.dumps(packet).encode()),"ms":round((perf_counter()-start)*1000,3)})
    return {"fixture_sha256":sha256(FIXTURE.read_bytes()).hexdigest(),"graphs":bridges.revisions(root.glob("*.db")),
            "budget_bytes":1024,"embedding_model":"qwen3-embed" if available else None,
            "embedding_endpoint":endpoint,"observations":observations}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--embed-endpoint")
    args = parser.parse_args()
    with TemporaryDirectory() as temp:
        print(json.dumps(evaluate(Path(temp),args.embed_endpoint),indent=2))
