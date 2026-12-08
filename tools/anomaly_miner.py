#!/usr/bin/env python3
"""
AnomalyMiner — universal KG diagnostic.

For any KG loadable via UniversalGraphAdapter, finds:

  1. Orphans          — nodes with degree 0
  2. Self-loops       — edges where src == tgt
  3. Duplicate names  — distinct node_ids that share a normalized name (within same KG)
  4. Broken edges     — edges referencing node_ids that don't exist in the nodes table
  5. Null names       — nodes with empty/null name field
  6. Isolated singletons — connected components of size 1

Output tables (in miner_results.db):
  anomalies_summary(run_id, category, count, examples_json)
  anomaly_entries(run_id, category, entity_id, detail)
"""
from __future__ import annotations
import os, sys, json, time, re
from typing import List, Dict

import networkx as nx

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from base_miner import BaseMiner, DEFAULT_RESULTS_DB  # noqa: E402

PUNCT_RX = re.compile(r"[^\w\s]", re.UNICODE)
WS_RX = re.compile(r"\s+")


def _norm(s: str) -> str:
    if not s: return ""
    s = str(s).lower().strip()
    s = PUNCT_RX.sub(" ", s)
    s = WS_RX.sub(" ", s).strip()
    return s


class AnomalyMiner(BaseMiner):
    MINER_NAME = "anomaly"

    def detail_ddl(self) -> List[str]:
        return [
            """CREATE TABLE IF NOT EXISTS anomalies_summary (
                run_id TEXT NOT NULL,
                category TEXT NOT NULL,
                count INTEGER,
                examples_json TEXT,
                PRIMARY KEY (run_id, category)
            )""",
            """CREATE TABLE IF NOT EXISTS anomaly_entries (
                run_id TEXT NOT NULL,
                category TEXT NOT NULL,
                entity_id TEXT,
                detail TEXT,
                idx INTEGER
            )""",
            """CREATE INDEX IF NOT EXISTS idx_anomaly_entries
                ON anomaly_entries(run_id, category)""",
        ]

    def run(self) -> Dict:
        nodes = self.adapter.load_nodes()
        edges = self.adapter.load_edges()
        if not nodes:
            self.register_run(0, 0)
            summary = {"error": "empty KG"}
            self.finalize(summary)
            return summary

        node_ids = {str(n["id"]) for n in nodes}
        self.register_run(len(nodes), len(edges))

        # Build networkx graph for degree computation
        G = nx.DiGraph()
        for n in nodes:
            G.add_node(str(n["id"]))

        # 1. Broken edges (before we add them)
        broken = []
        for src, tgt, etype, w in edges:
            s, t = str(src), str(tgt)
            if s not in node_ids or t not in node_ids:
                broken.append((s, t, str(etype)))
            else:
                G.add_edge(s, t)

        # 2. Self-loops
        self_loops = [(u, v) for u, v in G.edges() if u == v]

        # 3. Orphans
        orphans = [n for n in G.nodes() if G.degree(n) == 0]

        # 4. Duplicate names (normalized)
        name_to_ids: Dict[str, List[str]] = {}
        null_names = []
        for n in nodes:
            nid = str(n["id"])
            name = n.get("name")
            if not name or not str(name).strip():
                null_names.append(nid)
                continue
            norm = _norm(str(name))
            if not norm: continue
            name_to_ids.setdefault(norm, []).append(nid)
        duplicates = {k: v for k, v in name_to_ids.items() if len(v) > 1}

        # 5. Isolated singletons — subset of orphans, but tag distinctly if degree=0 AND no incoming
        # (already covered by orphans in DiGraph.degree())

        # Persist summary
        cur = self.results.cursor()
        categories = [
            ("orphans", len(orphans), orphans[:20]),
            ("self_loops", len(self_loops), self_loops[:20]),
            ("broken_edges", len(broken), broken[:20]),
            ("duplicate_names", sum(len(v) for v in duplicates.values()),
             [{"name": k, "ids": v[:5]} for k, v in list(duplicates.items())[:20]]),
            ("null_names", len(null_names), null_names[:20]),
        ]
        for category, count, examples in categories:
            cur.execute(
                "INSERT OR REPLACE INTO anomalies_summary VALUES (?,?,?,?)",
                (self.run_id, category, count, json.dumps(examples, default=str))
            )

        # Persist entries (top 100 per category — for downstream analysis)
        entries = []
        for i, nid in enumerate(orphans[:100]):
            entries.append((self.run_id, "orphans", nid, "no edges", i))
        for i, (u, v) in enumerate(self_loops[:100]):
            entries.append((self.run_id, "self_loops", u, f"loop to {v}", i))
        for i, (s, t, et) in enumerate(broken[:100]):
            entries.append((self.run_id, "broken_edges", s, f"missing target: {t} (type={et})", i))
        for i, (name, ids) in enumerate(list(duplicates.items())[:100]):
            entries.append((self.run_id, "duplicate_names", ",".join(ids[:3]), f"normalized: {name}", i))
        for i, nid in enumerate(null_names[:100]):
            entries.append((self.run_id, "null_names", nid, "empty name field", i))
        cur.executemany(
            "INSERT INTO anomaly_entries VALUES (?,?,?,?,?)", entries
        )
        self.results.commit()

        # Health score: 0-1, higher = healthier
        n_total = len(nodes)
        anomaly_score = (
            len(orphans) + len(self_loops) + len(broken) +
            sum(len(v) for v in duplicates.values()) + len(null_names)
        )
        health = max(0.0, 1.0 - (anomaly_score / max(n_total, 1)))

        summary = {
            "node_count": len(nodes),
            "edge_count": len(edges),
            "orphans": len(orphans),
            "self_loops": len(self_loops),
            "broken_edges": len(broken),
            "duplicate_name_groups": len(duplicates),
            "duplicate_name_total_nodes": sum(len(v) for v in duplicates.values()),
            "null_names": len(null_names),
            "health_score": round(health, 3),
            "duration_s": round(time.time() - self.started_at, 2),
        }
        self.finalize(summary)
        return summary


def mine_all(kgs_dir: str = "/root/reasoning-graph/systems/eco-system/extra/kgs",
             results_db: str = DEFAULT_RESULTS_DB) -> List[Dict]:
    reports = []
    for f in sorted(os.listdir(kgs_dir)):
        if not f.endswith(".db"): continue
        if any(x in f for x in [".backup", ".bak", ".pre-copy"]): continue
        if f == "miner_results.db": continue
        path = os.path.join(kgs_dir, f)
        try:
            m = AnomalyMiner(path, results_db)
            summary = m.run()
            m.close()
            if not summary.get("error"):
                reports.append({"db": f, **summary})
        except Exception as ex:
            reports.append({"db": f, "error": type(ex).__name__ + ": " + str(ex)[:60]})
    return reports


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("--kg")
    p.add_argument("--all", action="store_true")
    p.add_argument("--results-db", default=DEFAULT_RESULTS_DB)
    args = p.parse_args()
    if args.kg:
        m = AnomalyMiner(args.kg, args.results_db)
        print(json.dumps(m.run(), indent=2, default=str))
        m.close()
    elif args.all:
        for r in mine_all(results_db=args.results_db):
            print(json.dumps(r, indent=2, default=str))
