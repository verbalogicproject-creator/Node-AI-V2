#!/usr/bin/env python3
"""
Node2VecEmbeddingMiner — 128-D neighborhood embeddings via random walks.

Complements StructuralEmbeddingMiner:
  - structural_embed_50d: feature similarity (tokens, types, edge markers)
  - node2vec_embed_128d:  neighborhood similarity (who you're connected to)

Algorithm (DeepWalk-style, p=q=1 uniform random walk; biased walks left as
a knob for later):
  1. Build adjacency from KG (out-edges union in-edges → undirected view)
  2. Generate NUM_WALKS walks of WALK_LENGTH from every node
  3. Skip-gram with negative sampling in numpy:
     - For each (center, context) pair inside a window
     - Sample NEG_SAMPLES negatives from unigram^0.75 distribution
     - SGD update on center + context + negative vectors
  4. L2 normalize → persist as node2vec_embed_128d.vector_json

Pure Python + numpy — arm64-safe, Python 3.14-safe, no Cython.

Runs standalone or from the sklearn venv:
    source /root/sklearn-env/bin/activate
    python node2vec_embedding_miner.py --kg <path.db>

Expected runtime on unified-kg.db (~39K nodes / ~50K edges):
    ~30-90s per epoch × 3 epochs on CPU (numpy 8-thread OMP)
"""
from __future__ import annotations
import os
import sys
import json
import time
import random
import argparse
from collections import defaultdict
from typing import Dict, List, Tuple

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from base_miner import BaseMiner, DEFAULT_RESULTS_DB  # noqa: E402


class Node2VecEmbeddingMiner(BaseMiner):
    MINER_NAME = "node2vec_embed"
    DIM = 128
    NUM_WALKS = 10
    WALK_LENGTH = 40
    WINDOW = 5
    NEG_SAMPLES = 5
    LR_START = 0.025
    LR_MIN = 0.0001
    EPOCHS = 3
    SEED = 42
    BATCH_SIZE = 4096

    def detail_ddl(self) -> List[str]:
        return [
            """CREATE TABLE IF NOT EXISTS node2vec_embed_128d (
                run_id TEXT NOT NULL,
                node_id TEXT NOT NULL,
                node_name TEXT,
                node_type TEXT,
                walk_reach INTEGER,
                vector_json TEXT,
                PRIMARY KEY (run_id, node_id)
            )"""
        ]

    def _build_adjacency(self) -> Tuple[List[str], Dict[str, Dict], List[List[int]]]:
        """Return (node_ids, node_meta_by_id, adj_by_int_id)."""
        nodes = self.adapter.load_nodes()
        edges = self.adapter.load_edges()
        node_ids = [n["id"] for n in nodes]
        meta = {n["id"]: n for n in nodes}
        idx_of = {nid: i for i, nid in enumerate(node_ids)}

        adj: List[set] = [set() for _ in node_ids]
        for e in edges:
            # Adapter returns tuples: (source, target, edge_type, weight)
            s = e[0] if isinstance(e, tuple) else e.get("source")
            t = e[1] if isinstance(e, tuple) else e.get("target")
            if s in idx_of and t in idx_of and s != t:
                adj[idx_of[s]].add(idx_of[t])
                adj[idx_of[t]].add(idx_of[s])
        adj_list = [sorted(s) for s in adj]
        return node_ids, meta, adj_list

    def _generate_walks(self, adj: List[List[int]], rng: random.Random) -> List[List[int]]:
        """Uniform random walks from every node × NUM_WALKS."""
        walks: List[List[int]] = []
        N = len(adj)
        for _ in range(self.NUM_WALKS):
            order = list(range(N))
            rng.shuffle(order)
            for start in order:
                if not adj[start]:
                    walks.append([start])
                    continue
                walk = [start]
                for _ in range(self.WALK_LENGTH - 1):
                    nbrs = adj[walk[-1]]
                    if not nbrs:
                        break
                    walk.append(rng.choice(nbrs))
                walks.append(walk)
        return walks

    def _make_pairs(self, walks: List[List[int]]) -> np.ndarray:
        """Extract (center, context) pairs within window from all walks. Returns int32 [M, 2]."""
        pairs: List[Tuple[int, int]] = []
        W = self.WINDOW
        for walk in walks:
            L = len(walk)
            for i in range(L):
                c = walk[i]
                lo = max(0, i - W)
                hi = min(L, i + W + 1)
                for j in range(lo, hi):
                    if j != i:
                        pairs.append((c, walk[j]))
        return np.asarray(pairs, dtype=np.int32)

    def _neg_table(self, walks: List[List[int]], N: int) -> np.ndarray:
        """Unigram^0.75 alias-table approximation — pre-flattened index array."""
        counts = np.zeros(N, dtype=np.float64)
        for walk in walks:
            for v in walk:
                counts[v] += 1.0
        # Nodes never sampled get baseline 1
        counts = np.maximum(counts, 1.0)
        weights = counts ** 0.75
        weights /= weights.sum()
        # Flatten to a 1M-entry table for O(1) sampling
        table_size = 1_000_000
        counts_int = (weights * table_size).astype(np.int64)
        # Fix rounding drift
        drift = table_size - counts_int.sum()
        if drift != 0:
            counts_int[np.argmax(counts_int)] += drift
        table = np.repeat(np.arange(N, dtype=np.int32), counts_int)
        return table

    @staticmethod
    def _sigmoid(x: np.ndarray) -> np.ndarray:
        return 1.0 / (1.0 + np.exp(-np.clip(x, -30.0, 30.0)))

    def _train_skipgram(self, pairs: np.ndarray, neg_table: np.ndarray, N: int) -> np.ndarray:
        """Skip-gram with negative sampling, mini-batched numpy SGD."""
        rng = np.random.default_rng(self.SEED)
        # Xavier-style init
        W_in = (rng.random((N, self.DIM), dtype=np.float32) - 0.5) / self.DIM
        W_out = np.zeros((N, self.DIM), dtype=np.float32)

        M = pairs.shape[0]
        total_updates = self.EPOCHS * M
        updates_done = 0

        print(f"  train: {M:,} pairs × {self.EPOCHS} epochs = {total_updates:,} updates", flush=True)
        t0 = time.time()

        for ep in range(self.EPOCHS):
            perm = rng.permutation(M)
            for b_start in range(0, M, self.BATCH_SIZE):
                b_end = min(b_start + self.BATCH_SIZE, M)
                idx = perm[b_start:b_end]
                B = b_end - b_start
                lr = max(self.LR_MIN,
                         self.LR_START * (1.0 - updates_done / total_updates))

                c = pairs[idx, 0]  # [B] center
                o = pairs[idx, 1]  # [B] positive context
                neg = neg_table[rng.integers(0, neg_table.shape[0], size=(B, self.NEG_SAMPLES))]

                v_c = W_in[c]                       # [B, D]
                v_o = W_out[o]                      # [B, D]
                v_n = W_out[neg]                    # [B, K, D]

                # Positive gradient
                pos_score = np.einsum('bd,bd->b', v_c, v_o)   # [B]
                pos_g = self._sigmoid(pos_score) - 1.0        # [B]

                # Negative gradient
                neg_score = np.einsum('bd,bkd->bk', v_c, v_n) # [B, K]
                neg_g = self._sigmoid(neg_score)              # [B, K]

                # Grads for W_in center
                grad_c = pos_g[:, None] * v_o + np.einsum('bk,bkd->bd', neg_g, v_n)
                # Grads for W_out
                grad_o = pos_g[:, None] * v_c
                grad_n = neg_g[:, :, None] * v_c[:, None, :]

                # Apply — scatter-add for duplicates within a batch handled by np.add.at
                np.add.at(W_in, c, -lr * grad_c)
                np.add.at(W_out, o, -lr * grad_o)
                np.add.at(W_out, neg.reshape(-1), -lr * grad_n.reshape(-1, self.DIM))

                updates_done += B
            print(f"    epoch {ep+1}/{self.EPOCHS} done  lr={lr:.4f}  "
                  f"elapsed={time.time()-t0:.1f}s", flush=True)

        return W_in

    def run(self) -> Dict:
        t0 = time.time()
        print(f"[node2vec] loading KG: {self.kg_path}", flush=True)
        node_ids, meta, adj = self._build_adjacency()
        N = len(node_ids)
        E = sum(len(a) for a in adj) // 2
        print(f"  nodes={N:,}  undirected_edges={E:,}", flush=True)
        self.register_run(node_count=N, edge_count=E)

        print(f"[node2vec] generating {self.NUM_WALKS} × {N} walks of length {self.WALK_LENGTH}",
              flush=True)
        rng = random.Random(self.SEED)
        walks = self._generate_walks(adj, rng)
        walk_reach = defaultdict(int)
        for w in walks:
            walk_reach[w[0]] = max(walk_reach[w[0]], len(w))
        print(f"  walks={len(walks):,}  avg_len={sum(len(w) for w in walks)/len(walks):.1f}",
              flush=True)

        print(f"[node2vec] extracting pairs (window={self.WINDOW})", flush=True)
        pairs = self._make_pairs(walks)
        print(f"  pairs={pairs.shape[0]:,}", flush=True)

        print(f"[node2vec] building negative-sampling table", flush=True)
        neg_table = self._neg_table(walks, N)

        print(f"[node2vec] training skip-gram (dim={self.DIM}, neg={self.NEG_SAMPLES})",
              flush=True)
        W = self._train_skipgram(pairs, neg_table, N)

        # L2 normalize
        norms = np.linalg.norm(W, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        W = W / norms

        print(f"[node2vec] persisting {N:,} vectors", flush=True)
        cur = self.results.cursor()
        for i, nid in enumerate(node_ids):
            n = meta.get(nid, {})
            cur.execute(
                "INSERT INTO node2vec_embed_128d "
                "(run_id, node_id, node_name, node_type, walk_reach, vector_json) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (self.run_id, nid, str(n.get("name", nid)), str(n.get("type", "")),
                 walk_reach.get(i, 0),
                 json.dumps([float(x) for x in W[i]]))
            )
        self.results.commit()

        summary = {
            "nodes": N,
            "edges": E,
            "walks": len(walks),
            "pairs": int(pairs.shape[0]),
            "dim": self.DIM,
            "epochs": self.EPOCHS,
            "duration_s": round(time.time() - t0, 2),
        }
        self.finalize(summary)
        print(f"[node2vec] done in {summary['duration_s']}s  run_id={self.run_id}", flush=True)
        return summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kg", required=True)
    ap.add_argument("--results-db", default=DEFAULT_RESULTS_DB)
    args = ap.parse_args()
    m = Node2VecEmbeddingMiner(args.kg, args.results_db)
    try:
        summary = m.run()
        print(json.dumps(summary, indent=2))
    finally:
        m.close()


if __name__ == "__main__":
    main()
