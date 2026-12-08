#!/usr/bin/env python3
"""
tool_signature_embed_24d — 24-d embedder for `tool` nodes and their fields.

Enables "find tools with similar signatures" queries — e.g. "find tools that
write to files" pulls apply_changes + add_dependency + verify (which write
via side effect), or "find tools that produce JSON" pulls record_critique.

24-d layout (locked P3 decision):
    dims  0-11:  field-type counts (12 buckets)
        [string, number, boolean, array, object, tuple, enum, literal,
         union, record, optional, nullable]
    dims 12-17:  cardinality bands (6 buckets)
        [0 fields, 1, 2, 3, 4-6, 7+]  — one-hot
    dims 18-23:  side-effect flags (6 buckets)
        [mutates_files, reads_files, spawns_process, network_io,
         produces_evidence, requires_review]

Runs on nodes of type='tool' in code-and-schema.db. Uses adjacent tool_field
nodes (edge type 'has_field') to enumerate fields.
"""
from __future__ import annotations
import argparse
import json
import math
import os
import sys
from typing import Dict, List

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from base_miner import BaseMiner, DEFAULT_RESULTS_DB  # noqa: E402


FIELD_TYPES = ["string", "number", "boolean", "array", "object", "tuple",
               "enum", "literal", "union", "record", "optional", "nullable"]
FIELD_TYPE_INDEX = {t: i for i, t in enumerate(FIELD_TYPES)}


SIDE_EFFECTS = {
    "list_files":          ["reads_files"],
    "read_files":          ["reads_files"],
    "search_source":       ["reads_files"],
    "apply_changes":       ["mutates_files"],
    "add_dependency":      ["mutates_files"],  # adds to package.json
    "verify":              ["spawns_process", "produces_evidence"],
    "inspect_screenshots": ["produces_evidence"],
    "record_critique":     ["requires_review", "produces_evidence"],
    "establish_direction": ["produces_evidence"],
    "request_image":       ["network_io", "mutates_files"],
}

SIDE_EFFECT_DIMS = [
    "mutates_files", "reads_files", "spawns_process",
    "network_io", "produces_evidence", "requires_review",
]
SIDE_EFFECT_INDEX = {t: i for i, t in enumerate(SIDE_EFFECT_DIMS)}


def cardinality_bucket(n: int) -> int:
    if n == 0: return 0
    if n == 1: return 1
    if n == 2: return 2
    if n == 3: return 3
    if n <= 6: return 4
    return 5


def score_tool(tool_name: str, fields: List[Dict]) -> List[float]:
    """Return 24-vector for a single tool + its fields."""
    vec = [0.0] * 24

    # dims 0-11: field-type counts (soft-onehot via presence flags in zod_type)
    for f in fields:
        zt = (f.get("zod_type") or "").lower()
        for base in FIELD_TYPES:
            if base in zt:
                vec[FIELD_TYPE_INDEX[base]] += 1.0
    # Normalize field-type counts by field count
    total = max(len(fields), 1)
    for i in range(12):
        vec[i] /= total

    # dims 12-17: cardinality bands (one-hot)
    b = cardinality_bucket(len(fields))
    vec[12 + b] = 1.0

    # dims 18-23: side-effect flags
    for eff in SIDE_EFFECTS.get(tool_name, []):
        idx = SIDE_EFFECT_INDEX.get(eff)
        if idx is not None:
            vec[18 + idx] = 1.0

    return vec


def l2_normalize(vec: List[float]) -> List[float]:
    n = math.sqrt(sum(x * x for x in vec))
    if n == 0.0:
        return vec
    return [x / n for x in vec]


class ToolSignatureEmbedder(BaseMiner):
    MINER_NAME = "tool_signature_embed_24d"

    def detail_ddl(self) -> List[str]:
        return [
            """CREATE TABLE IF NOT EXISTS tool_signature_embed_24d (
                run_id TEXT NOT NULL,
                node_id TEXT NOT NULL,
                node_name TEXT,
                field_count INTEGER,
                side_effects_json TEXT,
                vector_json TEXT,
                PRIMARY KEY (run_id, node_id)
            )"""
        ]

    def _load_descriptions(self) -> Dict[str, str]:
        """Read optional node descriptions through the adapter's read-only connection."""
        schema = self.adapter.schema
        table = schema.get("node_table")
        id_column = schema.get("node_id_col")
        if not table or not id_column:
            return {}
        columns = [
            row[1]
            for row in self.adapter.conn.execute(f"PRAGMA table_info({table})")
        ]
        description_column = next(
            (
                candidate
                for candidate in ("description", "summary", "content")
                if candidate in columns
            ),
            None,
        )
        if not description_column:
            return {}
        return {
            str(row[0]): str(row[1] or "")
            for row in self.adapter.conn.execute(
                f"SELECT {id_column}, {description_column} FROM {table}"
            )
        }

    @staticmethod
    def _load_tool_fields(
        tool_id: str,
        nodes_by_id: Dict[str, Dict],
        descriptions: Dict[str, str],
        edges: List[tuple],
    ) -> List[Dict]:
        """Load tool fields from the adapter's normalized edge representation."""
        import re

        fields = []
        for source, target, edge_type, _weight in edges:
            if str(source) != tool_id or str(edge_type) != "has_field":
                continue
            node = nodes_by_id.get(str(target), {})
            if node.get("type") != "tool_field":
                continue
            description = descriptions.get(str(target), "")
            match = re.search(r"zod_type=(\S+)", description)
            fields.append({
                "name": node.get("name", str(target)),
                "zod_type": match.group(1) if match else "",
            })
        return fields

    def run(self) -> Dict:
        import time
        t0 = time.time()

        nodes = self.adapter.load_nodes()
        nodes_by_id = {str(node["id"]): node for node in nodes}
        descriptions = self._load_descriptions()
        edges = self.adapter.load_edges()
        tools = [node for node in nodes if node.get("type") == "tool"]
        n = len(tools)
        self.register_run(node_count=n, edge_count=0)

        cur = self.results.cursor()
        for tool in tools:
            tid = tool["id"]
            tname = tool.get("name", "")
            fields = self._load_tool_fields(str(tid), nodes_by_id, descriptions, edges)
            vec = score_tool(tname, fields)
            side_eff = SIDE_EFFECTS.get(tname, [])
            vec = l2_normalize(vec)
            cur.execute(
                "INSERT OR REPLACE INTO tool_signature_embed_24d "
                "(run_id, node_id, node_name, field_count, side_effects_json, vector_json) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    self.run_id,
                    tid,
                    tname,
                    len(fields),
                    json.dumps(side_eff),
                    json.dumps([float(x) for x in vec]),
                ),
            )
        self.results.commit()
        summary = {
            "tools": n,
            "dims": 24,
            "duration_s": round(time.time() - t0, 3),
        }
        self.finalize(summary)
        return summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kg", required=True)
    ap.add_argument("--results-db", default=DEFAULT_RESULTS_DB)
    args = ap.parse_args()
    m = ToolSignatureEmbedder(args.kg, args.results_db)
    try:
        summary = m.run()
        print(json.dumps(summary, indent=2))
    finally:
        m.close()


if __name__ == "__main__":
    main()
