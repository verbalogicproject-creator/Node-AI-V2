#!/usr/bin/env python3
"""
CodeStructureMiner — domain-specific miner for code-oriented KGs.

Targets: code_kg.db (1,579 entities), python_apps_kg.db (12,154 entities),
claude-code-tools-kg.db (511 nodes), and any KG where node/entity records
carry an `entity_type` field with values like function/class/module/method.

Mines:

  1. Type histogram — count of each entity_type
  2. Type × type edges — which types connect to which (call graph shape)
  3. Symbol frequency — most-referenced identifiers (by name normalization)
  4. Hub symbols per type — highest-degree entity within each type
  5. Doc-to-entity coverage (if `document_entities` present) — which docs
     mention the most entities; which entities are most-documented

Output tables:
  code_type_histogram(run_id, entity_type, count)
  code_type_edges(run_id, src_type, tgt_type, count)
  code_hub_symbols(run_id, entity_type, entity_id, name, degree)
  code_doc_coverage(run_id, doc_id, entity_count)
"""
from __future__ import annotations
import os, sys, json, time, sqlite3
from collections import Counter
from typing import List, Dict, Optional

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from base_miner import BaseMiner, DEFAULT_RESULTS_DB  # noqa: E402


class CodeStructureMiner(BaseMiner):
    MINER_NAME = "code_structure"

    def detail_ddl(self) -> List[str]:
        return [
            """CREATE TABLE IF NOT EXISTS code_type_histogram (
                run_id TEXT NOT NULL,
                entity_type TEXT,
                count INTEGER,
                PRIMARY KEY (run_id, entity_type)
            )""",
            """CREATE TABLE IF NOT EXISTS code_type_edges (
                run_id TEXT NOT NULL,
                src_type TEXT,
                tgt_type TEXT,
                edge_type TEXT,
                count INTEGER,
                PRIMARY KEY (run_id, src_type, tgt_type, edge_type)
            )""",
            """CREATE TABLE IF NOT EXISTS code_hub_symbols (
                run_id TEXT NOT NULL,
                entity_type TEXT,
                entity_id TEXT,
                name TEXT,
                degree INTEGER,
                PRIMARY KEY (run_id, entity_type, entity_id)
            )""",
            """CREATE TABLE IF NOT EXISTS code_doc_coverage (
                run_id TEXT NOT NULL,
                doc_id TEXT,
                entity_count INTEGER,
                PRIMARY KEY (run_id, doc_id)
            )""",
        ]

    def _type_present(self, nodes: List[Dict]) -> bool:
        # Consider this a code KG if >30% of nodes have a `type` field with function/class/module-like values
        code_hints = {"function", "class", "module", "method", "package", "file",
                      "tool", "capability", "atomic_capability", "component", "api",
                      "cli_command", "endpoint"}
        typed = [str(n.get("type") or "").lower() for n in nodes]
        typed = [t for t in typed if t]
        if not typed: return False
        code_match = sum(1 for t in typed if any(h in t for h in code_hints))
        return code_match / max(len(typed), 1) > 0.20

    def _doc_coverage(self, cur):
        """If a document_entities table exists, compute doc-to-entity coverage."""
        conn = self.adapter.conn
        try:
            row = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='document_entities'").fetchone()
        except sqlite3.OperationalError:
            return 0
        if not row: return 0
        cols = [r[1] for r in conn.execute("PRAGMA table_info(document_entities)").fetchall()]
        doc_col = None
        for c in ("document_id", "doc_id", "source_doc"):
            if c in cols: doc_col = c; break
        if not doc_col: return 0
        try:
            rows = conn.execute(
                f"SELECT {doc_col}, COUNT(*) as c FROM document_entities "
                f"GROUP BY {doc_col} ORDER BY c DESC LIMIT 200"
            ).fetchall()
        except sqlite3.OperationalError:
            return 0
        for did, count in rows:
            cur.execute(
                "INSERT OR REPLACE INTO code_doc_coverage VALUES (?,?,?)",
                (self.run_id, str(did) if did is not None else "null", count)
            )
        return len(rows)

    def run(self) -> Dict:
        nodes = self.adapter.load_nodes()
        edges = self.adapter.load_edges()
        if not nodes:
            self.register_run(0, 0)
            summary = {"error": "empty KG"}
            self.finalize(summary)
            return summary

        # Is this a code KG?
        if not self._type_present(nodes):
            self.register_run(len(nodes), len(edges))
            summary = {"skipped": "not a code KG (type field absent or non-code)", "node_count": len(nodes)}
            self.finalize(summary)
            return summary

        self.register_run(len(nodes), len(edges))
        cur = self.results.cursor()

        # 1. Type histogram
        types = Counter()
        node_to_type: Dict[str, str] = {}
        node_name: Dict[str, str] = {}
        for n in nodes:
            t = str(n.get("type") or "unknown")
            nid = str(n["id"])
            types[t] += 1
            node_to_type[nid] = t
            node_name[nid] = str(n.get("name") or nid)

        for t, c in types.items():
            cur.execute("INSERT OR REPLACE INTO code_type_histogram VALUES (?,?,?)",
                        (self.run_id, t, c))

        # 2. Type × type edges
        type_edge_counts = Counter()
        node_ids_set = set(node_to_type.keys())
        for src, tgt, etype, _w in edges:
            s, t = str(src), str(tgt)
            if s not in node_ids_set or t not in node_ids_set: continue
            st, tt = node_to_type[s], node_to_type[t]
            type_edge_counts[(st, tt, str(etype or "edge"))] += 1

        for (st, tt, et), c in type_edge_counts.most_common():
            cur.execute("INSERT OR REPLACE INTO code_type_edges VALUES (?,?,?,?,?)",
                        (self.run_id, st, tt, et, c))

        # 3. Hub symbols per type — top by out-degree
        degree = Counter()
        for src, tgt, _, _ in edges:
            s = str(src)
            if s in node_ids_set:
                degree[s] += 1
        # Group by type, top 5 per type
        by_type: Dict[str, List[tuple]] = {}
        for nid, deg in degree.most_common():
            t = node_to_type.get(nid, "unknown")
            by_type.setdefault(t, [])
            if len(by_type[t]) < 5:
                by_type[t].append((nid, deg))

        for t, hubs in by_type.items():
            for nid, deg in hubs:
                cur.execute(
                    "INSERT OR REPLACE INTO code_hub_symbols VALUES (?,?,?,?,?)",
                    (self.run_id, t, nid, node_name.get(nid, nid), deg)
                )

        # 4. Doc coverage
        doc_rows = self._doc_coverage(cur)

        self.results.commit()

        summary = {
            "node_count": len(nodes),
            "edge_count": len(edges),
            "type_count": len(types),
            "top_types": types.most_common(10),
            "type_edge_pattern_count": len(type_edge_counts),
            "top_type_edges": [
                {"pattern": f"{st} -[{et}]-> {tt}", "count": c}
                for (st, tt, et), c in type_edge_counts.most_common(10)
            ],
            "hub_types_analyzed": len(by_type),
            "doc_coverage_rows": doc_rows,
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
            m = CodeStructureMiner(path, results_db)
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
        m = CodeStructureMiner(args.kg, args.results_db)
        print(json.dumps(m.run(), indent=2, default=str))
        m.close()
    elif args.all:
        for r in mine_all(results_db=args.results_db):
            print(json.dumps(r, indent=2, default=str))
