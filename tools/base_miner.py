#!/usr/bin/env python3
"""
BaseMiner — shared substrate for the 10-miner suite.

Every miner:
  1. Opens the source KG through UniversalGraphAdapter
  2. Opens the central results DB (extra/kgs/miner_results.db by default)
  3. Registers a run_id in the miner_runs table
  4. Runs its algorithm
  5. Writes results to its own detail table
  6. Returns a summary dict

Miners must implement:
  - MINER_NAME (class attr): short identifier like "topology" or "cross_kg_bridge"
  - detail_ddl(): SQL to CREATE TABLE IF NOT EXISTS for their detail table
  - run() -> dict: the actual mining work; writes detail rows, returns summary

Results DB stays read-only for the source KGs. All writes go here.
"""
from __future__ import annotations
import os
import sys
import json
import time
import sqlite3
from typing import Dict, Optional, List

# Ensure adapter is importable from same dir
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from universal_graph_adapter import UniversalGraphAdapter  # noqa: E402


DEFAULT_RESULTS_DB = "/root/reasoning-graph/systems/eco-system/extra/kgs/miner_results.db"


class BaseMiner:
    """Base class for all miners in the 10-miner suite."""

    MINER_NAME = "base"  # override in subclass

    def __init__(self, kg_path: str, results_db_path: str = DEFAULT_RESULTS_DB):
        self.kg_path = kg_path
        self.results_db_path = results_db_path
        self.adapter = UniversalGraphAdapter(kg_path)
        self.results = sqlite3.connect(results_db_path)
        self.results.execute("PRAGMA journal_mode=WAL;")
        self._ensure_meta_ddl()
        self._ensure_detail_ddl()
        self.run_id = self._make_run_id()
        self.started_at = time.time()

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

    def _ensure_detail_ddl(self):
        """Subclass should override, calling super() first."""
        for ddl in self.detail_ddl():
            self.results.execute(ddl)
        self.results.commit()

    def detail_ddl(self) -> List[str]:
        """Return list of CREATE TABLE IF NOT EXISTS statements for this miner."""
        return []

    def _make_run_id(self) -> str:
        kg_name = os.path.basename(self.kg_path).replace(".db", "")
        return f"{self.MINER_NAME}_{time.time_ns()}_{kg_name}"

    def register_run(self, node_count: int, edge_count: int):
        """Register this run in miner_runs table (call from subclass.run())."""
        schema = self.adapter.schema.get("schema_name") if self.adapter else None
        self.results.execute(
            "INSERT INTO miner_runs (run_id, miner_name, source_kg, schema_name, started_at, node_count, edge_count) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (self.run_id, self.MINER_NAME, self.kg_path, schema, self.started_at, node_count, edge_count)
        )
        self.results.commit()

    def finalize(self, summary: Dict):
        """Mark run complete with summary blob."""
        self.results.execute(
            "UPDATE miner_runs SET completed_at=?, result_summary=? WHERE run_id=?",
            (time.time(), json.dumps(summary, default=str), self.run_id)
        )
        self.results.commit()

    def run(self) -> Dict:
        """Subclass must implement."""
        raise NotImplementedError("Subclass must implement run()")

    def close(self):
        try: self.adapter.close()
        except Exception: pass
        try: self.results.close()
        except Exception: pass


def summarize_all_runs(results_db_path: str = DEFAULT_RESULTS_DB) -> List[Dict]:
    """Diagnostic: return all miner runs recorded so far."""
    conn = sqlite3.connect(results_db_path)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT run_id, miner_name, source_kg, schema_name, node_count, edge_count, "
        "completed_at-started_at AS duration_s, result_summary "
        "FROM miner_runs ORDER BY started_at DESC"
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


if __name__ == "__main__":
    print("miner_runs summary:")
    for r in summarize_all_runs():
        print(json.dumps(r, indent=2, default=str))
