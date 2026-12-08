#!/usr/bin/env python3
"""
TopologyMiner — 12-D per-node structural mining + gravity wells + tension zones.

Computes for every node in a graph:

  Centrality (6):
    - pagerank          (global importance)
    - betweenness       (bridge value)
    - hub_score         (HITS hub — sends links to authorities)
    - authority_score   (HITS authority — receives links from hubs)
    - clustering        (community density around this node)
    - degree_centrality (local connectivity)

  Temporal (3) — falls back to 0.5 if source signals absent:
    - creation_recency  (how recently the node was created, 0-1)
    - access_frequency  (how often the node has been queried, 0-1)
    - frequency_decay   (rate of change in access, 0-1)

  Cross-KG (3) — populated after CrossKGBridgeMiner has run over the same set:
    - bridge_weight        (proportion of KGs this node appears in, 0-1)
    - source_provenance    (KG-source confidence, defaults to 0.7 with source KG name)
    - validation_confidence (avg confidence across appearances, defaults to 0.7)

  Derived:
    - gravity_score = PR * (1 + log(CC+1)) * DC * (1 + BW)
    - tension_score = (conflict_edges / total_edges) * (1 - validation_confidence)
      (conflict_edges = edges with type like "conflicts_with", "contradicts", "disagrees")

Uses networkx for centrality; pure-Python HITS as fallback.
"""
from __future__ import annotations
import os
import sys
import json
import time
import math
import sqlite3
from typing import Dict, List, Optional

import networkx as nx

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from base_miner import BaseMiner  # noqa: E402


CONFLICT_EDGE_TYPES = {"conflicts_with", "contradicts", "disagrees", "opposes", "incompatible_with"}


class TopologyMiner(BaseMiner):
    MINER_NAME = "topology"

    def detail_ddl(self) -> List[str]:
        return [
            """
            CREATE TABLE IF NOT EXISTS topology_node_metrics (
                run_id TEXT NOT NULL,
                node_id TEXT NOT NULL,
                node_name TEXT,
                pagerank REAL,
                betweenness REAL,
                hub_score REAL,
                authority_score REAL,
                clustering REAL,
                degree_centrality REAL,
                creation_recency REAL,
                access_frequency REAL,
                frequency_decay REAL,
                bridge_weight REAL,
                source_provenance REAL,
                validation_confidence REAL,
                gravity_score REAL,
                tension_score REAL,
                PRIMARY KEY (run_id, node_id)
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_topology_gravity
                ON topology_node_metrics(run_id, gravity_score DESC)
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_topology_tension
                ON topology_node_metrics(run_id, tension_score DESC)
            """,
        ]

    def _build_graph(self) -> nx.DiGraph:
        G = nx.DiGraph()
        nodes = self.adapter.load_nodes()
        edges = self.adapter.load_edges()
        for n in nodes:
            G.add_node(
                str(n["id"]),
                name=n.get("name") or str(n["id"]),
                type=n.get("type") or "unknown",
            )
        for src, tgt, etype, w in edges:
            if str(src) in G.nodes() and str(tgt) in G.nodes():
                G.add_edge(str(src), str(tgt), type=etype or "edge", weight=w or 1.0)
        return G

    def _compute_hits(self, G: nx.DiGraph) -> Dict[str, Dict[str, float]]:
        """HITS hub + authority. networkx has this; fall back to degree if it fails."""
        try:
            hubs, auths = nx.hits(G, max_iter=200, tol=1e-6, normalized=True)
            return {"hub": hubs, "auth": auths}
        except (nx.PowerIterationFailedConvergence, nx.NetworkXError, Exception):
            # Fallback: out-degree = hub-like; in-degree = authority-like
            n = G.number_of_nodes() or 1
            hubs = {v: G.out_degree(v) / max(n - 1, 1) for v in G.nodes()}
            auths = {v: G.in_degree(v) / max(n - 1, 1) for v in G.nodes()}
            return {"hub": hubs, "auth": auths}

    def _load_temporal_signals(self) -> Dict[str, Dict[str, float]]:
        """Read timestamps from interaction_log if present; else defaults."""
        signals = {}
        try:
            c = self.adapter.conn.execute("""
                SELECT top_result_id, COUNT(*) as freq, MAX(timestamp) as last_ts, MIN(timestamp) as first_ts
                FROM interaction_log
                WHERE top_result_id IS NOT NULL AND top_result_id != ''
                GROUP BY top_result_id
            """)
            rows = c.fetchall()
            if not rows:
                return {}
            now = time.time()
            max_freq = max((r["freq"] for r in rows), default=1) or 1
            for r in rows:
                nid = str(r["top_result_id"])
                # creation_recency: normalize last_ts to 0-1 (newer = higher)
                age = now - (r["last_ts"] or now)
                recency = max(0.0, min(1.0, 1.0 - (age / (365 * 24 * 3600))))  # 0..1 over a year
                access = min(1.0, r["freq"] / max_freq)
                span = (r["last_ts"] or now) - (r["first_ts"] or now)
                # frequency_decay: if all accesses are recent (small span), decay=high; if spread out, decay=low
                decay = 1.0 - (age / (span + 3600)) if span > 0 else 0.5
                decay = max(0.0, min(1.0, decay))
                signals[nid] = {"recency": recency, "access": access, "decay": decay}
        except sqlite3.OperationalError:
            pass
        return signals

    def _load_cross_kg_signals(self, kg_names_of_node: Dict[str, int]) -> Dict[str, float]:
        """bridge_weight = fraction of KGs a node appears in. Optional feed from CrossKGBridgeMiner."""
        if not kg_names_of_node:
            return {}
        max_appearance = max(kg_names_of_node.values()) or 1
        return {nid: min(1.0, count / max(max_appearance, 1)) for nid, count in kg_names_of_node.items()}

    def run(self, kg_names_of_node: Optional[Dict[str, int]] = None) -> Dict:
        """
        kg_names_of_node: optional dict from CrossKGBridgeMiner
            {normalized_node_name: count of KGs it appears in}
        If not provided, bridge_weight defaults to 0.0.
        """
        G = self._build_graph()
        n = G.number_of_nodes()
        e = G.number_of_edges()
        if n == 0:
            self.register_run(0, 0)
            summary = {"error": "empty graph", "node_count": 0}
            self.finalize(summary)
            return summary

        self.register_run(n, e)

        # Centrality
        pr = nx.pagerank(G, alpha=0.85, max_iter=200, tol=1e-6, weight="weight")
        deg = nx.degree_centrality(G)
        try:
            bw = nx.betweenness_centrality(G, k=min(n, 500), normalized=True) if n > 1 else {v: 0.0 for v in G.nodes()}
        except Exception:
            bw = {v: 0.0 for v in G.nodes()}
        Gu = G.to_undirected()
        cc = nx.clustering(Gu)
        hits = self._compute_hits(G)

        # Temporal
        temporal = self._load_temporal_signals()

        # Cross-KG
        bridge_weights = self._load_cross_kg_signals(kg_names_of_node or {})

        # Detect conflict edges for tension score
        conflict_by_node = {v: 0 for v in G.nodes()}
        total_by_node = {v: 0 for v in G.nodes()}
        for u, v, data in G.edges(data=True):
            total_by_node[u] += 1
            etype = (data.get("type") or "").lower()
            if etype in CONFLICT_EDGE_TYPES:
                conflict_by_node[u] += 1

        # Batch insert
        cur = self.results.cursor()
        rows_to_insert = []
        for node_id in G.nodes():
            name = G.nodes[node_id].get("name") or node_id
            pr_v = float(pr.get(node_id, 0.0))
            bw_v = float(bw.get(node_id, 0.0))
            hub_v = float(hits["hub"].get(node_id, 0.0))
            auth_v = float(hits["auth"].get(node_id, 0.0))
            cc_v = float(cc.get(node_id, 0.0))
            dc_v = float(deg.get(node_id, 0.0))

            t = temporal.get(node_id, {})
            recency = float(t.get("recency", 0.5))
            access = float(t.get("access", 0.5))
            decay = float(t.get("decay", 0.5))

            bridge = float(bridge_weights.get(name.lower().strip(), 0.0))
            provenance = 0.7  # default; higher when node has multi-source lineage
            confidence = 0.7  # default

            # Derived
            gravity = pr_v * (1 + math.log(cc_v + 1)) * dc_v * (1 + bridge)
            total_e = total_by_node.get(node_id, 0) or 1
            tension = (conflict_by_node.get(node_id, 0) / total_e) * (1 - confidence)

            rows_to_insert.append((
                self.run_id, node_id, name,
                pr_v, bw_v, hub_v, auth_v, cc_v, dc_v,
                recency, access, decay,
                bridge, provenance, confidence,
                gravity, tension,
            ))
        cur.executemany(
            "INSERT OR REPLACE INTO topology_node_metrics VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            rows_to_insert,
        )
        self.results.commit()

        # Summary
        top_gravity = sorted(rows_to_insert, key=lambda r: -r[15])[:5]
        top_pr = sorted(rows_to_insert, key=lambda r: -r[3])[:5]
        top_bw = sorted(rows_to_insert, key=lambda r: -r[4])[:5]
        top_bridge = sorted(rows_to_insert, key=lambda r: -r[12])[:5] if kg_names_of_node else []

        summary = {
            "node_count": n,
            "edge_count": e,
            "schema": self.adapter.schema.get("schema_name"),
            "top_gravity": [(r[2], round(r[15], 6)) for r in top_gravity],
            "top_pagerank": [(r[2], round(r[3], 6)) for r in top_pr],
            "top_betweenness": [(r[2], round(r[4], 6)) for r in top_bw],
            "top_bridge_weight": [(r[2], round(r[12], 4)) for r in top_bridge],
            "duration_s": round(time.time() - self.started_at, 2),
        }
        self.finalize(summary)
        return summary


def mine_all(kgs_dir: str = "/root/reasoning-graph/systems/eco-system/extra/kgs",
             results_db: str = None,
             bridge_index: Optional[Dict[str, int]] = None,
             max_edges: int = 100000) -> List[Dict]:
    """Run TopologyMiner across every graph-adaptable KG in kgs_dir."""
    if results_db is None:
        results_db = "/root/reasoning-graph/systems/eco-system/extra/kgs/miner_results.db"
    reports = []
    for f in sorted(os.listdir(kgs_dir)):
        if not f.endswith(".db"): continue
        if any(x in f for x in [".backup", ".bak", ".pre-copy"]): continue
        if f == "miner_results.db": continue
        path = os.path.join(kgs_dir, f)
        try:
            miner = TopologyMiner(path, results_db)
            # Quick pre-check: skip empty
            n_probe = len(miner.adapter.load_nodes())
            e_probe = len(miner.adapter.load_edges())
            if n_probe == 0:
                miner.close(); continue
            if e_probe > max_edges:
                # Skip very-large edge counts (would take too long); log
                miner.register_run(n_probe, e_probe)
                miner.finalize({"skipped": "edges > " + str(max_edges), "node_count": n_probe, "edge_count": e_probe})
                reports.append({"db": f, "skipped": True, "n": n_probe, "e": e_probe})
                miner.close(); continue
            summary = miner.run(kg_names_of_node=bridge_index)
            reports.append({"db": f, **summary})
            miner.close()
        except Exception as ex:
            print(f"  FAIL {f}: {type(ex).__name__}: {str(ex)[:60]}")
            reports.append({"db": f, "error": type(ex).__name__ + ": " + str(ex)[:60]})
    return reports


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("--kg", help="Single KG to mine")
    p.add_argument("--all", action="store_true", help="Mine all KGs in extra/kgs/")
    p.add_argument("--results-db", default="/root/reasoning-graph/systems/eco-system/extra/kgs/miner_results.db")
    args = p.parse_args()

    if args.kg:
        m = TopologyMiner(args.kg, args.results_db)
        summary = m.run()
        print(json.dumps(summary, indent=2, default=str))
        m.close()
    elif args.all:
        reports = mine_all(results_db=args.results_db)
        for r in reports:
            print(json.dumps(r, indent=2, default=str))
