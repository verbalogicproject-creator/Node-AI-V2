#!/usr/bin/env python3
"""
design_token_embed_16d — v1 embedder for design_token nodes.

16-d layout (locked P3 decision — OKLCH perceptual distance deferred to v2):
    dims 0-7:  token-name character-shingle tf-idf (8 buckets)
    dims 8-13: role one-hot (canvas / surface / primary / text / muted / border)
    dim  14:   theme flag (light=0, dark=1)
    dim  15:   token_type flag (color=1, non-color=0)

Runs only on nodes of type='design_token' in design-and-verification.db.

Persistence: table `design_token_embed_16d(run_id, node_id, ...)` in
miner_results.db.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import math
import os
import re
import sys
from typing import Dict, List

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from base_miner import BaseMiner, DEFAULT_RESULTS_DB  # noqa: E402


ROLE_ONE_HOT = ["canvas", "surface", "primary", "text", "muted", "border"]

# Simple hash-based token-name → 8-bucket tf-idf approximation.
# Uses 3-character shingles of the token name (stripped of prefix "--ls-"
# and theme marker "-dark-"). No sklearn — pure math.
def _shingle_tf(name: str, buckets: int = 8) -> List[float]:
    stem = name.lstrip("-").replace("ls-", "").replace("dark-", "")
    shingles = [stem[i : i + 3] for i in range(max(1, len(stem) - 2))]
    counts = [0] * buckets
    for sh in shingles:
        digest = hashlib.sha256(sh.encode("utf-8")).digest()
        h = int.from_bytes(digest[:8], "big") % buckets
        counts[h] += 1
    total = sum(counts) or 1
    return [c / total for c in counts]


def score_token(node: Dict) -> List[float]:
    """Return 16-vector for a single design_token node."""
    vec = [0.0] * 16
    name = node.get("name", "") or ""
    desc = node.get("description", "") or ""

    # dims 0-7: shingle tf
    for i, v in enumerate(_shingle_tf(name, 8)):
        vec[i] = v

    # dims 8-13: role one-hot (from description "role=<name>")
    m = re.search(r"role=(\w+)", desc)
    role = m.group(1) if m else None
    for i, rname in enumerate(ROLE_ONE_HOT):
        if role == rname:
            vec[8 + i] = 1.0
            break

    # dim 14: theme flag
    if "theme=dark" in desc:
        vec[14] = 1.0

    # dim 15: color flag
    if "type=color" in desc:
        vec[15] = 1.0

    return vec


def l2_normalize(vec: List[float]) -> List[float]:
    n = math.sqrt(sum(x * x for x in vec))
    if n == 0.0:
        return vec
    return [x / n for x in vec]


class DesignTokenEmbedder(BaseMiner):
    MINER_NAME = "design_token_embed_16d"

    def detail_ddl(self) -> List[str]:
        return [
            """CREATE TABLE IF NOT EXISTS design_token_embed_16d (
                run_id TEXT NOT NULL,
                node_id TEXT NOT NULL,
                node_name TEXT,
                role TEXT,
                theme TEXT,
                vector_json TEXT,
                PRIMARY KEY (run_id, node_id)
            )"""
        ]

    def run(self) -> Dict:
        import time
        t0 = time.time()
        nodes = [n for n in self.adapter.load_nodes() if n.get("type") == "design_token"]
        n = len(nodes)
        self.register_run(node_count=n, edge_count=0)

        cur = self.results.cursor()
        for node in nodes:
            vec = score_token(node)
            vec = l2_normalize(vec)
            desc = node.get("description", "") or ""
            role_m = re.search(r"role=(\w+)", desc)
            theme_m = re.search(r"theme=(\w+)", desc)
            cur.execute(
                "INSERT OR REPLACE INTO design_token_embed_16d "
                "(run_id, node_id, node_name, role, theme, vector_json) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    self.run_id,
                    node["id"],
                    str(node.get("name", "")),
                    role_m.group(1) if role_m else None,
                    theme_m.group(1) if theme_m else None,
                    json.dumps([float(x) for x in vec]),
                ),
            )
        self.results.commit()

        summary = {
            "nodes": n,
            "dims": 16,
            "duration_s": round(time.time() - t0, 3),
        }
        self.finalize(summary)
        return summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kg", required=True)
    ap.add_argument("--results-db", default=DEFAULT_RESULTS_DB)
    args = ap.parse_args()
    m = DesignTokenEmbedder(args.kg, args.results_db)
    try:
        summary = m.run()
        print(json.dumps(summary, indent=2))
    finally:
        m.close()


if __name__ == "__main__":
    main()
