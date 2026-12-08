#!/usr/bin/env python3
"""
EmbeddingClusterMiner — cluster/outlier/near-duplicate discovery over embeddings.

Works on any KG with an `embeddings(node_id, dimensions, ...)` table, plus pure
embedding stores like `doc_embeddings.db`. Loads vectors, normalizes, and produces:

  1. Clusters via similarity-graph connected components at threshold T
  2. Near-duplicates: pairs with cosine sim > 0.99
  3. Outliers: nodes whose k-th nearest-neighbor distance is in the top 5%
  4. Cluster centroids + sizes

Pure numpy — no sklearn required. Runs on Termux mobile CPU.

Output tables (in miner_results.db):
  embedding_clusters(run_id, cluster_id, node_ids_json, size, centroid_json)
  embedding_near_duplicates(run_id, node_a, node_b, similarity)
  embedding_outliers(run_id, node_id, isolation_score, kth_distance)
"""
from __future__ import annotations
import os
import sys
import json
import time
import sqlite3
from typing import List, Dict, Optional

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from base_miner import BaseMiner, DEFAULT_RESULTS_DB  # noqa: E402


class EmbeddingClusterMiner(BaseMiner):
    MINER_NAME = "embedding_cluster"

    # Config
    NEAR_DUPE_THRESHOLD = 0.99      # cosine similarity threshold for near-duplicates
    CLUSTER_THRESHOLD = 0.85        # similarity threshold to link points into same cluster
    OUTLIER_TOP_PCT = 0.05          # top 5% by k-th NN distance are outliers
    KNN_K = 5                       # k for outlier detection
    MAX_PAIRS_TO_REPORT = 5000      # cap near-dupe pairs stored

    def detail_ddl(self) -> List[str]:
        return [
            """CREATE TABLE IF NOT EXISTS embedding_clusters (
                run_id TEXT NOT NULL,
                cluster_id INTEGER NOT NULL,
                node_ids_json TEXT,
                size INTEGER,
                centroid_json TEXT,
                PRIMARY KEY (run_id, cluster_id)
            )""",
            """CREATE TABLE IF NOT EXISTS embedding_near_duplicates (
                run_id TEXT NOT NULL,
                node_a TEXT NOT NULL,
                node_b TEXT NOT NULL,
                similarity REAL,
                PRIMARY KEY (run_id, node_a, node_b)
            )""",
            """CREATE TABLE IF NOT EXISTS embedding_outliers (
                run_id TEXT NOT NULL,
                node_id TEXT NOT NULL,
                isolation_score REAL,
                kth_distance REAL,
                PRIMARY KEY (run_id, node_id)
            )""",
            """CREATE INDEX IF NOT EXISTS idx_clusters_size
                ON embedding_clusters(run_id, size DESC)""",
        ]

    def _load_embeddings(self) -> Optional[tuple]:
        """Return (node_ids [list], vectors [np.ndarray]) or None if table missing."""
        conn = self.adapter.conn
        # Check for the standard `embeddings` table first
        try:
            row = conn.execute("SELECT node_id, dimensions FROM embeddings LIMIT 1").fetchone()
            if row is None:
                return None
            cur = conn.execute("SELECT node_id, dimensions FROM embeddings")
            table_used = "embeddings"
        except sqlite3.OperationalError:
            # Try doc_embeddings variant
            try:
                row = conn.execute("SELECT node_id, dimensions FROM doc_embeddings LIMIT 1").fetchone()
                if row is None:
                    return None
                cur = conn.execute("SELECT node_id, dimensions FROM doc_embeddings")
                table_used = "doc_embeddings"
            except sqlite3.OperationalError:
                return None

        node_ids = []
        vecs = []
        for row in cur.fetchall():
            nid, dims_json = row[0], row[1]
            try:
                v = json.loads(dims_json)
                if isinstance(v, list) and v:
                    node_ids.append(str(nid))
                    vecs.append(v)
            except (json.JSONDecodeError, TypeError):
                continue
        if not vecs:
            return None
        # Normalize dimensions — pad or truncate to modal length
        lengths = [len(v) for v in vecs]
        target_len = max(set(lengths), key=lengths.count)
        vecs_arr = np.zeros((len(vecs), target_len), dtype=np.float32)
        for i, v in enumerate(vecs):
            n = min(len(v), target_len)
            vecs_arr[i, :n] = v[:n]
        print(f"  loaded {len(node_ids)} embeddings from `{table_used}` (dim={target_len})")
        return node_ids, vecs_arr

    def run(self) -> Dict:
        loaded = self._load_embeddings()
        if loaded is None:
            self.register_run(0, 0)
            summary = {"error": "no embeddings table found"}
            self.finalize(summary)
            return summary

        node_ids, X = loaded
        n = len(node_ids)
        self.register_run(n, 0)  # edges N/A for embeddings

        # Normalize for cosine
        norms = np.linalg.norm(X, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        Xn = X / norms

        # Similarity matrix (safe up to ~10K nodes: 10K² × 4B = 400MB float32)
        if n > 8000:
            # Bail — sample or paginate
            self.finalize({"skipped": "n>8000, use paginated variant", "n": n})
            return {"skipped": True, "n": n}

        sim = Xn @ Xn.T
        np.fill_diagonal(sim, -1.0)  # ignore self

        # 1. Near-duplicates (upper triangle, sim > threshold)
        dupe_pairs = []
        rows, cols = np.where(np.triu(sim, k=1) > self.NEAR_DUPE_THRESHOLD)
        for r, c in zip(rows, cols):
            dupe_pairs.append((node_ids[r], node_ids[c], float(sim[r, c])))
            if len(dupe_pairs) >= self.MAX_PAIRS_TO_REPORT:
                break

        # 2. Cluster via similarity-graph connected components at CLUSTER_THRESHOLD
        # Union-find
        parent = list(range(n))
        def find(x):
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x
        def union(a, b):
            ra, rb = find(a), find(b)
            if ra != rb: parent[ra] = rb

        rows, cols = np.where(np.triu(sim, k=1) > self.CLUSTER_THRESHOLD)
        for r, c in zip(rows, cols):
            union(int(r), int(c))

        clusters: Dict[int, List[int]] = {}
        for i in range(n):
            root = find(i)
            clusters.setdefault(root, []).append(i)

        # 3. Outlier detection via k-th NN distance
        # k-th largest similarity per row (excluding self) — invert to get distance
        # Using top-k approach
        k = min(self.KNN_K, n - 1)
        # For each row, get k-th highest similarity value
        # Larger k-th sim = closer neighbors; smaller = more isolated
        top_k_sims = np.partition(sim, -k, axis=1)[:, -k:]
        kth_sim = top_k_sims[:, 0]  # k-th highest (smallest of top-k)
        kth_dist = 1.0 - kth_sim    # convert similarity → distance
        # Outliers: top OUTLIER_TOP_PCT by distance
        threshold_idx = int(n * (1.0 - self.OUTLIER_TOP_PCT))
        threshold_dist = np.partition(kth_dist, threshold_idx)[threshold_idx] if threshold_idx < n else 0
        outlier_mask = kth_dist >= threshold_dist
        outlier_indices = np.where(outlier_mask)[0]

        # Persist
        cur = self.results.cursor()

        # Clusters (only those with ≥2 members, sorted by size)
        cluster_list = sorted(
            [(root, members) for root, members in clusters.items() if len(members) >= 2],
            key=lambda x: -len(x[1])
        )
        for cluster_id, (_, members) in enumerate(cluster_list):
            centroid = X[members].mean(axis=0).tolist()
            cur.execute(
                "INSERT OR REPLACE INTO embedding_clusters VALUES (?,?,?,?,?)",
                (self.run_id, cluster_id, json.dumps([node_ids[m] for m in members[:50]]),
                 len(members), json.dumps([round(x, 4) for x in centroid]))
            )

        # Near-duplicates
        for a, b, s in dupe_pairs:
            cur.execute(
                "INSERT OR REPLACE INTO embedding_near_duplicates VALUES (?,?,?,?)",
                (self.run_id, a, b, s)
            )

        # Outliers
        for i in outlier_indices:
            cur.execute(
                "INSERT OR REPLACE INTO embedding_outliers VALUES (?,?,?,?)",
                (self.run_id, node_ids[int(i)], float(kth_dist[i]), float(kth_dist[i]))
            )

        self.results.commit()

        summary = {
            "node_count": n,
            "dim": int(X.shape[1]),
            "clusters_found": len(cluster_list),
            "largest_cluster_size": cluster_list[0][1].__len__() if cluster_list else 0,
            "singleton_count": sum(1 for _, m in clusters.items() if len(m) == 1),
            "near_duplicate_pairs": len(dupe_pairs),
            "outliers_found": int(outlier_mask.sum()),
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
            m = EmbeddingClusterMiner(path, results_db)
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
        m = EmbeddingClusterMiner(args.kg, args.results_db)
        summary = m.run()
        print(json.dumps(summary, indent=2, default=str))
        m.close()
    elif args.all:
        reports = mine_all(results_db=args.results_db)
        for r in reports:
            print(json.dumps(r, indent=2, default=str))
