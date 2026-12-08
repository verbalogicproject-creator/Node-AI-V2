#!/usr/bin/env python3
"""
CrossKGBridgeMiner — federation-value node discovery across N KGs.

Loads every graph-adaptable KG in a directory, normalizes node names
(lowercase + strip punctuation + collapse whitespace), and produces:

  - Global index: {normalized_name: [list of (kg_path, original_name, node_id)]}
  - Bridges: normalized names appearing in 2+ KGs
  - Bridge confidence: appearance_count / total_kgs
  - Per-KG bridge summary: how many of this KG's nodes are federation-bridges

Nothing else in the repo finds nodes that span multiple KGs. This is the
"federation-value" set — the concepts that unify Claude, Gemini, and other
domain KGs.

Output tables (in miner_results.db):
  cross_kg_bridges(run_id, normalized_name, kgs_appearing_in [json array],
                   appearance_count, bridge_confidence, original_names [json array])
  cross_kg_run_index(run_id, kg_path, node_count, bridge_node_count)
"""
from __future__ import annotations
import os
import sys
import re
import json
import time
import sqlite3
from typing import Dict, List, Tuple, Optional
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from base_miner import BaseMiner, DEFAULT_RESULTS_DB  # noqa: E402
from universal_graph_adapter import UniversalGraphAdapter  # noqa: E402


PUNCT_RX = re.compile(r"[^\w\s]", re.UNICODE)
WS_RX = re.compile(r"\s+")
STOP_TOKENS = {"the", "a", "an", "of", "for", "and", "or", "in", "on", "to", "with"}


def normalize_name(s: str) -> str:
    """Lowercase, strip punctuation, collapse whitespace, drop tiny stopwords."""
    if not s:
        return ""
    s = s.lower().strip()
    s = PUNCT_RX.sub(" ", s)
    s = WS_RX.sub(" ", s).strip()
    # Only drop stopwords if the name has multiple tokens
    tokens = s.split()
    if len(tokens) > 1:
        tokens = [t for t in tokens if t not in STOP_TOKENS]
    return " ".join(tokens) if tokens else s


class CrossKGBridgeMiner(BaseMiner):
    """Federation-scale miner: does NOT open a single source KG.

    Overrides the base flow — this miner scans a directory of KGs, not one KG.
    """
    MINER_NAME = "cross_kg_bridge"

    def __init__(self, kgs_dir: str, results_db_path: str = DEFAULT_RESULTS_DB, min_name_len: int = 3):
        # Skip parent constructor's single-KG opening; do federation-level init.
        self.kgs_dir = kgs_dir
        self.kg_path = kgs_dir  # semantic — the "source" is the whole directory
        self.results_db_path = results_db_path
        self.min_name_len = min_name_len
        self.results = sqlite3.connect(results_db_path)
        self.results.execute("PRAGMA journal_mode=WAL;")
        self._ensure_meta_ddl()
        self._ensure_detail_ddl()
        self.adapter = None  # deliberate — federation-level
        self.run_id = self._make_run_id()
        self.started_at = time.time()

    def _make_run_id(self) -> str:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        return f"{self.MINER_NAME}_{ts}_federation"

    def _ensure_meta_ddl(self):
        self.results.execute("""
            CREATE TABLE IF NOT EXISTS miner_runs (
                run_id TEXT PRIMARY KEY,
                miner_name TEXT NOT NULL,
                source_kg TEXT NOT NULL,
                schema_name TEXT,
                started_at REAL NOT NULL,
                completed_at REAL,
                node_count INTEGER,
                edge_count INTEGER,
                result_summary TEXT
            )
        """)
        self.results.commit()

    def detail_ddl(self) -> List[str]:
        return [
            """
            CREATE TABLE IF NOT EXISTS cross_kg_bridges (
                run_id TEXT NOT NULL,
                normalized_name TEXT NOT NULL,
                kgs_appearing_in TEXT,        -- JSON array of KG basenames
                appearance_count INTEGER,
                bridge_confidence REAL,
                original_names TEXT,           -- JSON array of original names
                node_ids TEXT,                 -- JSON array of (kg, node_id) tuples
                PRIMARY KEY (run_id, normalized_name)
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_bridges_confidence
                ON cross_kg_bridges(run_id, bridge_confidence DESC)
            """,
            """
            CREATE TABLE IF NOT EXISTS cross_kg_run_index (
                run_id TEXT NOT NULL,
                kg_basename TEXT NOT NULL,
                node_count INTEGER,
                bridge_node_count INTEGER,
                bridge_ratio REAL,
                PRIMARY KEY (run_id, kg_basename)
            )
            """,
        ]

    def register_run(self, node_count: int, edge_count: int):
        self.results.execute(
            "INSERT INTO miner_runs (run_id, miner_name, source_kg, schema_name, started_at, node_count, edge_count) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (self.run_id, self.MINER_NAME, self.kgs_dir, "federation", self.started_at, node_count, edge_count)
        )
        self.results.commit()

    def finalize(self, summary: Dict):
        self.results.execute(
            "UPDATE miner_runs SET completed_at=?, result_summary=? WHERE run_id=?",
            (time.time(), json.dumps(summary, default=str), self.run_id)
        )
        self.results.commit()

    def close(self):
        try: self.results.close()
        except Exception: pass

    def run(self) -> Dict:
        # Phase 1: harvest all nodes from all KGs
        # index: normalized_name -> list of (kg_basename, original_name, node_id)
        index: Dict[str, List[Tuple[str, str, str]]] = {}
        # per-KG bookkeeping
        kg_node_counts: Dict[str, int] = {}

        for f in sorted(os.listdir(self.kgs_dir)):
            if not f.endswith(".db"): continue
            if any(x in f for x in [".backup", ".bak", ".pre-copy"]): continue
            if f == "miner_results.db": continue
            path = os.path.join(self.kgs_dir, f)
            try:
                ad = UniversalGraphAdapter(path)
                nodes = ad.load_nodes()
                ad.close()
                if not nodes:
                    continue
                kg_node_counts[f] = len(nodes)
                for n in nodes:
                    orig = n.get("name") or str(n["id"])
                    norm = normalize_name(str(orig))
                    if not norm or len(norm) < self.min_name_len:
                        continue
                    index.setdefault(norm, []).append((f, str(orig), str(n["id"])))
            except Exception as ex:
                print(f"  skip {f}: {type(ex).__name__}: {str(ex)[:60]}")

        total_kgs_with_nodes = len(kg_node_counts)
        total_nodes = sum(kg_node_counts.values())

        # Phase 2: extract bridges (nodes in 2+ KGs)
        bridges = []
        for norm, appearances in index.items():
            distinct_kgs = list({a[0] for a in appearances})
            if len(distinct_kgs) >= 2:
                confidence = len(distinct_kgs) / max(total_kgs_with_nodes, 1)
                bridges.append({
                    "normalized_name": norm,
                    "kgs_appearing_in": distinct_kgs,
                    "appearance_count": len(distinct_kgs),
                    "bridge_confidence": confidence,
                    "original_names": list({a[1] for a in appearances})[:10],
                    "node_ids": [(a[0], a[2]) for a in appearances[:20]],
                })

        bridges.sort(key=lambda b: -b["appearance_count"])

        # Register + persist
        self.register_run(total_nodes, len(bridges))

        cur = self.results.cursor()
        for b in bridges:
            cur.execute(
                "INSERT OR REPLACE INTO cross_kg_bridges VALUES (?,?,?,?,?,?,?)",
                (
                    self.run_id,
                    b["normalized_name"],
                    json.dumps(b["kgs_appearing_in"]),
                    b["appearance_count"],
                    b["bridge_confidence"],
                    json.dumps(b["original_names"]),
                    json.dumps(b["node_ids"]),
                )
            )

        # Per-KG bridge count
        kg_bridge_counts: Dict[str, int] = {k: 0 for k in kg_node_counts}
        for b in bridges:
            for kg in b["kgs_appearing_in"]:
                kg_bridge_counts[kg] = kg_bridge_counts.get(kg, 0) + 1

        for kg, ncount in kg_node_counts.items():
            bcount = kg_bridge_counts.get(kg, 0)
            ratio = bcount / ncount if ncount else 0.0
            cur.execute(
                "INSERT OR REPLACE INTO cross_kg_run_index VALUES (?,?,?,?,?)",
                (self.run_id, kg, ncount, bcount, ratio)
            )

        self.results.commit()

        top_bridges = bridges[:20]
        summary = {
            "total_kgs_scanned": total_kgs_with_nodes,
            "total_nodes": total_nodes,
            "total_unique_normalized_names": len(index),
            "total_bridges_found": len(bridges),
            "top_20_bridges": [
                {"name": b["normalized_name"], "count": b["appearance_count"], "confidence": round(b["bridge_confidence"], 3)}
                for b in top_bridges
            ],
            "duration_s": round(time.time() - self.started_at, 2),
        }
        self.finalize(summary)
        return summary

    def bridge_index_for_topology(self) -> Dict[str, int]:
        """Return {normalized_name: appearance_count} — fed into TopologyMiner.bridge_weights."""
        c = self.results.execute(
            "SELECT normalized_name, appearance_count FROM cross_kg_bridges WHERE run_id=?",
            (self.run_id,)
        )
        return {row[0]: row[1] for row in c.fetchall()}


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("--kgs-dir", default="/root/reasoning-graph/systems/eco-system/extra/kgs")
    p.add_argument("--results-db", default="/root/reasoning-graph/systems/eco-system/extra/kgs/miner_results.db")
    args = p.parse_args()

    m = CrossKGBridgeMiner(args.kgs_dir, args.results_db)
    summary = m.run()
    print(json.dumps(summary, indent=2, default=str))
    m.close()
