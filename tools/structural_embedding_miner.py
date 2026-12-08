#!/usr/bin/env python3
"""
StructuralEmbeddingMiner — 50-D structural contextual embeddings per node.

Ported from ARIA's ctx-to-kg.py:240-340 (validated on 5 external projects,
12.8 avg results per query that grep misses). Adapted to feed from
UniversalGraphAdapter instead of .ctx files.

Algorithm (unchanged from ARIA):
  1. Build vocabulary from all node text + edge-type tokens
  2. Per node, construct sparse vocab-sized vector with 6 weighted signals:
     - Self tokens (name + description)                       weight 1.0
     - Type token (_type_X)                                   weight 2.0
     - Entry marker (_entry_point)                            weight 1.5 if marker
     - Group tokens                                           weight 0.5
     - Outgoing neighbors: edge-type + neighbor tokens        weight 0.7 + 0.3
     - Incoming neighbors: edge-type + source tokens          weight 0.5 + 0.2
  3. Random Gaussian projection to 50-D (seed=42, σ=1/√dim)
  4. L2 normalize → unit vector
  5. Persist to structural_embed_50d(run_id, node_id, node_name, vector_json)

Pure Python + stdlib random (no numpy dependency for projection —
matches ARIA reference exactly). Termux-native.
"""
from __future__ import annotations
import os
import sys
import json
import time
import math
import random
import re
from collections import defaultdict
from typing import List, Dict, Optional

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from base_miner import BaseMiner, DEFAULT_RESULTS_DB  # noqa: E402


# Tokenizer — matches ARIA's shape: lowercase, alphanumeric tokens ≥3 chars, drop stopwords
WORD_RX = re.compile(r"\b[a-zA-Z][a-zA-Z0-9_]{2,}\b")
STOP = {"the", "a", "an", "of", "for", "and", "or", "in", "on", "to", "with",
        "is", "are", "be", "was", "were", "have", "has", "had", "this", "that",
        "these", "those", "from", "by", "at", "as", "not", "but", "if", "then"}


def tokenize(s: str) -> List[str]:
    if not s: return []
    return [t.lower() for t in WORD_RX.findall(str(s)) if t.lower() not in STOP and len(t) >= 3]


class StructuralEmbeddingMiner(BaseMiner):
    MINER_NAME = "structural_embed"
    DIM = 50
    SEED = 42

    # Signal weights — exactly from ARIA's spec
    W_SELF = 1.0
    W_TYPE = 2.0
    W_ENTRY = 1.5
    W_GROUP = 0.5
    W_OUT_EDGE = 0.7
    W_OUT_NEIGH = 0.3
    W_IN_EDGE = 0.5
    W_IN_NEIGH = 0.2

    def detail_ddl(self) -> List[str]:
        return [
            """CREATE TABLE IF NOT EXISTS structural_embed_50d (
                run_id TEXT NOT NULL,
                node_id TEXT NOT NULL,
                node_name TEXT,
                node_type TEXT,
                vocab_size INTEGER,
                nonzero_signals INTEGER,
                vector_json TEXT,
                PRIMARY KEY (run_id, node_id)
            )""",
            """CREATE INDEX IF NOT EXISTS idx_sembed_name
                ON structural_embed_50d(node_name)""",
        ]

    def _load_descriptions(self) -> Dict[str, str]:
        """Pull description column from source KG if it exists — adapter doesn't currently load it."""
        s = self.adapter.schema
        node_table = s.get("node_table")
        id_col = s.get("node_id_col")
        if not node_table or not id_col: return {}
        try:
            cols = [r[1] for r in self.adapter.conn.execute(
                f"PRAGMA table_info({node_table})"
            ).fetchall()]
        except Exception:
            return {}
        desc_col = None
        for cand in ("description", "summary", "content", "title"):
            if cand in cols and cand != s.get("node_name_col"):
                desc_col = cand; break
        if not desc_col: return {}
        try:
            rows = self.adapter.conn.execute(
                f"SELECT {id_col}, {desc_col} FROM {node_table}"
            ).fetchall()
            return {str(r[0]): str(r[1] or "") for r in rows}
        except Exception:
            return {}

    def _build_vocab(self, nodes: List[Dict], edges: List[tuple],
                     descs: Dict[str, str]) -> Dict[str, int]:
        """Vocabulary = all tokens from node text + description + type + all edge types."""
        vocab = set()
        for n in nodes:
            nid = str(n["id"])
            name = str(n.get("name") or nid)
            ntype = str(n.get("type") or "")
            desc = descs.get(nid, "")
            vocab.update(tokenize(name))
            vocab.update(tokenize(desc))
            vocab.update(tokenize(ntype))
        # Structural marker tokens
        edge_types = set()
        for _s, _t, et, _w in edges:
            edge_types.add(str(et or "edge"))
        for et in edge_types:
            vocab.add(f"_{et}_neighbor")
            vocab.add(f"_is_{et}_by")
        # Type markers
        for n in nodes:
            ntype = str(n.get("type") or "component").lower()
            vocab.add(f"_type_{ntype}")
        vocab.add("_entry_point")
        # Return dict indexed
        return {t: i for i, t in enumerate(sorted(vocab))}

    def _build_adjacency(self, edges: List[tuple]) -> tuple:
        """Return (outgoing, incoming) — dict[node_id] -> [(other, edge_type)]"""
        out = defaultdict(list)
        inc = defaultdict(list)
        for s, t, et, _w in edges:
            s, t = str(s), str(t)
            out[s].append((t, str(et or "edge")))
            inc[t].append((s, str(et or "edge")))
        return dict(out), dict(inc)

    def _compute_sparse_vector(
        self, node: Dict, description: str,
        outgoing: List, incoming: List,
        nodes_by_id: Dict, descs: Dict, vocab_idx: Dict[str, int],
    ) -> List[float]:
        """Build the sparse vocab-sized vector for one node (6 signals)."""
        vec = [0.0] * len(vocab_idx)
        name = str(node.get("name") or node["id"])
        ntype = str(node.get("type") or "component").lower()

        # 1. Self tokens (weight 1.0)
        for t in tokenize(name) + tokenize(description):
            i = vocab_idx.get(t)
            if i is not None: vec[i] += self.W_SELF

        # 2. Type token (weight 2.0)
        tt = f"_type_{ntype}"
        i = vocab_idx.get(tt)
        if i is not None: vec[i] += self.W_TYPE

        # 3. Entry marker (weight 1.5) — skipped when marker absent (our adapter doesn't load markers)
        # (would be: if "entry" in node.get("marker", ""): vec[vocab_idx["_entry_point"]] += self.W_ENTRY)

        # 4. Group tokens (weight 0.5) — skipped when group absent (our adapter doesn't load groups)

        # 5. Outgoing neighbors
        for target_id, edge_type in outgoing:
            edge_tok = f"_{edge_type}_neighbor"
            i = vocab_idx.get(edge_tok)
            if i is not None: vec[i] += self.W_OUT_EDGE
            tgt_node = nodes_by_id.get(target_id)
            if tgt_node:
                tgt_name = str(tgt_node.get("name") or target_id)
                tgt_desc = descs.get(target_id, "")
                for t in tokenize(tgt_name) + tokenize(tgt_desc):
                    i = vocab_idx.get(t)
                    if i is not None: vec[i] += self.W_OUT_NEIGH

        # 6. Incoming neighbors
        for source_id, edge_type in incoming:
            edge_tok = f"_is_{edge_type}_by"
            i = vocab_idx.get(edge_tok)
            if i is not None: vec[i] += self.W_IN_EDGE
            src_node = nodes_by_id.get(source_id)
            if src_node:
                src_name = str(src_node.get("name") or source_id)
                for t in tokenize(src_name):
                    i = vocab_idx.get(t)
                    if i is not None: vec[i] += self.W_IN_NEIGH

        return vec

    def _random_projection(self, vocab_size: int) -> List[List[float]]:
        """DIM × vocab_size Gaussian matrix, seeded for determinism."""
        rng = random.Random(self.SEED)
        sigma = 1.0 / math.sqrt(self.DIM)
        # Return as [DIM][vocab_size]
        return [[rng.gauss(0, sigma) for _ in range(vocab_size)] for _ in range(self.DIM)]

    def _project_and_normalize(self, sparse: List[float], projection: List[List[float]]) -> List[float]:
        """Multiply projection @ sparse (DIM × vocab) → DIM. L2 normalize."""
        projected = [0.0] * self.DIM
        for d in range(self.DIM):
            row = projection[d]
            s = 0.0
            for i, v in enumerate(sparse):
                if v != 0.0:
                    s += row[i] * v
            projected[d] = s
        # L2 normalize
        norm = math.sqrt(sum(x * x for x in projected))
        if norm > 0:
            projected = [x / norm for x in projected]
        return projected

    def run(self) -> Dict:
        nodes = self.adapter.load_nodes()
        edges = self.adapter.load_edges()
        if not nodes:
            self.register_run(0, 0)
            self.finalize({"error": "empty KG"})
            return {"error": "empty KG"}

        self.register_run(len(nodes), len(edges))

        descs = self._load_descriptions()
        vocab_idx = self._build_vocab(nodes, edges, descs)
        outgoing, incoming = self._build_adjacency(edges)
        nodes_by_id = {str(n["id"]): n for n in nodes}

        t_vocab_done = time.time()

        # Build projection once, share across all nodes
        projection = self._random_projection(len(vocab_idx))
        t_proj_done = time.time()

        cur = self.results.cursor()
        rows_written = 0
        nonzero_dist = []

        for n in nodes:
            nid = str(n["id"])
            sparse = self._compute_sparse_vector(
                n, descs.get(nid, ""),
                outgoing.get(nid, []), incoming.get(nid, []),
                nodes_by_id, descs, vocab_idx,
            )
            nonzero = sum(1 for v in sparse if v != 0.0)
            nonzero_dist.append(nonzero)
            vec = self._project_and_normalize(sparse, projection)
            cur.execute(
                "INSERT OR REPLACE INTO structural_embed_50d VALUES (?,?,?,?,?,?,?)",
                (
                    self.run_id, nid,
                    str(n.get("name") or nid),
                    str(n.get("type") or "unknown"),
                    len(vocab_idx),
                    nonzero,
                    json.dumps([round(v, 6) for v in vec]),
                )
            )
            rows_written += 1
        self.results.commit()

        # Distribution stats
        nz_min = min(nonzero_dist) if nonzero_dist else 0
        nz_max = max(nonzero_dist) if nonzero_dist else 0
        nz_avg = sum(nonzero_dist) / len(nonzero_dist) if nonzero_dist else 0
        # 98%-default check: count how many had ONLY the type signal
        # (a node with just self-tokens + type tag but 0 neighbors gives nonzero close to len(tokenize(name)))
        very_sparse = sum(1 for x in nonzero_dist if x <= 3)  # essentially "signal-starved"

        summary = {
            "node_count": len(nodes),
            "edge_count": len(edges),
            "vocab_size": len(vocab_idx),
            "dim": self.DIM,
            "vectors_written": rows_written,
            "nonzero_signals_min": nz_min,
            "nonzero_signals_avg": round(nz_avg, 2),
            "nonzero_signals_max": nz_max,
            "signal_starved_count": very_sparse,
            "signal_starved_pct": round(100.0 * very_sparse / len(nodes), 2) if nodes else 0,
            "duration_vocab_s": round(t_vocab_done - self.started_at, 2),
            "duration_projection_s": round(t_proj_done - t_vocab_done, 2),
            "duration_vectors_s": round(time.time() - t_proj_done, 2),
            "duration_total_s": round(time.time() - self.started_at, 2),
        }
        self.finalize(summary)
        return summary


def mine_all(kgs_dir: str = "/root/reasoning-graph/systems/eco-system/extra/kgs",
             results_db: str = DEFAULT_RESULTS_DB,
             max_nodes: int = 5000) -> List[Dict]:
    reports = []
    for f in sorted(os.listdir(kgs_dir)):
        if not f.endswith(".db"): continue
        if any(x in f for x in [".backup", ".bak", ".pre-copy"]): continue
        if f == "miner_results.db": continue
        path = os.path.join(kgs_dir, f)
        try:
            m = StructuralEmbeddingMiner(path, results_db)
            n_probe = len(m.adapter.load_nodes())
            if n_probe == 0:
                m.close(); continue
            if n_probe > max_nodes:
                m.register_run(n_probe, 0)
                m.finalize({"skipped": f"nodes > {max_nodes} (would take too long)"})
                m.close()
                reports.append({"db": f, "skipped": True, "n": n_probe})
                continue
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
        m = StructuralEmbeddingMiner(args.kg, args.results_db)
        print(json.dumps(m.run(), indent=2, default=str))
        m.close()
    elif args.all:
        for r in mine_all(results_db=args.results_db):
            print(json.dumps(r, indent=2, default=str))
