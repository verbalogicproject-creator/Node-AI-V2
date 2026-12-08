#!/usr/bin/env python3
"""
CommunityMiner — Louvain community detection over any graph-adapted KG.

Works on any KG loaded via UniversalGraphAdapter. Computes:

  1. Community assignments via networkx Louvain (weighted, seeded)
  2. Modularity score for the partition
  3. Inter-community bridge counts (edges crossing community boundaries)
  4. Per-community summary: size, dominant node type, representative nodes (top-3 by PageRank)

Output tables (in miner_results.db):
  community_partitions(run_id, community_id, size, node_ids_json, representative_names)
  community_bridges(run_id, community_a, community_b, edge_count)
  community_node_membership(run_id, node_id, community_id)
"""
from __future__ import annotations
import os
import sys
import json
import time
import sqlite3
from typing import Dict, List

import networkx as nx

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from base_miner import BaseMiner, DEFAULT_RESULTS_DB  # noqa: E402


class CommunityMiner(BaseMiner):
    MINER_NAME = "community"

    def detail_ddl(self) -> List[str]:
        return [
            """CREATE TABLE IF NOT EXISTS community_partitions (
                run_id TEXT NOT NULL,
                community_id INTEGER NOT NULL,
                size INTEGER,
                node_ids_json TEXT,
                representative_names TEXT,
                PRIMARY KEY (run_id, community_id)
            )""",
            """CREATE TABLE IF NOT EXISTS community_bridges (
                run_id TEXT NOT NULL,
                community_a INTEGER NOT NULL,
                community_b INTEGER NOT NULL,
                edge_count INTEGER,
                PRIMARY KEY (run_id, community_a, community_b)
            )""",
            """CREATE TABLE IF NOT EXISTS community_node_membership (
                run_id TEXT NOT NULL,
                node_id TEXT NOT NULL,
                community_id INTEGER,
                PRIMARY KEY (run_id, node_id)
            )""",
            """CREATE INDEX IF NOT EXISTS idx_communities_size
                ON community_partitions(run_id, size DESC)""",
        ]

    def _build_graph(self) -> nx.Graph:
        """Undirected for Louvain."""
        G = nx.Graph()
        nodes = self.adapter.load_nodes()
        edges = self.adapter.load_edges()
        for n in nodes:
            G.add_node(str(n["id"]), name=n.get("name") or str(n["id"]))
        for src, tgt, etype, w in edges:
            s, t = str(src), str(tgt)
            if s in G.nodes() and t in G.nodes():
                if G.has_edge(s, t):
                    G[s][t]["weight"] += (w or 1.0)
                else:
                    G.add_edge(s, t, weight=w or 1.0)
        return G

    def run(self) -> Dict:
        G = self._build_graph()
        n = G.number_of_nodes()
        e = G.number_of_edges()
        if n == 0:
            self.register_run(0, 0)
            summary = {"error": "empty graph"}
            self.finalize(summary)
            return summary

        self.register_run(n, e)

        # Louvain (networkx.algorithms.community)
        if e == 0:
            # No edges — every node is its own community
            communities = [[node] for node in G.nodes()]
            modularity = 0.0
        else:
            try:
                from networkx.algorithms import community as nxc
                communities = nxc.louvain_communities(G, weight="weight", seed=42)
                communities = [list(c) for c in communities]
                modularity = nxc.modularity(G, communities, weight="weight")
            except Exception as ex:
                # Fallback: connected components
                communities = [list(c) for c in nx.connected_components(G)]
                modularity = -1.0

        # PageRank for representative naming
        if e > 0:
            try:
                pr = nx.pagerank(G, alpha=0.85, max_iter=100, tol=1e-4, weight="weight")
            except Exception:
                pr = {v: 1.0 / n for v in G.nodes()}
        else:
            pr = {v: 1.0 / n for v in G.nodes()}

        # Persist per-community
        cur = self.results.cursor()
        node_to_community: Dict[str, int] = {}
        communities_sorted = sorted(communities, key=len, reverse=True)
        for cid, members in enumerate(communities_sorted):
            # Top-3 representatives by PageRank
            reps = sorted(members, key=lambda v: -pr.get(v, 0))[:3]
            rep_names = [G.nodes[v].get("name", v) for v in reps]
            cur.execute(
                "INSERT OR REPLACE INTO community_partitions VALUES (?,?,?,?,?)",
                (self.run_id, cid, len(members), json.dumps(members[:100]), json.dumps(rep_names))
            )
            for v in members:
                node_to_community[v] = cid
                cur.execute(
                    "INSERT OR REPLACE INTO community_node_membership VALUES (?,?,?)",
                    (self.run_id, v, cid)
                )

        # Inter-community bridges
        bridge_counts: Dict[tuple, int] = {}
        for u, v in G.edges():
            cu = node_to_community.get(u, -1)
            cv = node_to_community.get(v, -1)
            if cu != cv and cu >= 0 and cv >= 0:
                key = tuple(sorted([cu, cv]))
                bridge_counts[key] = bridge_counts.get(key, 0) + 1

        for (a, b), count in bridge_counts.items():
            cur.execute(
                "INSERT OR REPLACE INTO community_bridges VALUES (?,?,?,?)",
                (self.run_id, a, b, count)
            )

        self.results.commit()

        # Summary
        sizes = [len(c) for c in communities_sorted]
        top_communities = [
            {
                "community_id": i,
                "size": len(c),
                "top_names": [G.nodes[v].get("name", v) for v in sorted(c, key=lambda v: -pr.get(v, 0))[:3]]
            }
            for i, c in enumerate(communities_sorted[:5])
        ]

        summary = {
            "node_count": n,
            "edge_count": e,
            "community_count": len(communities_sorted),
            "modularity": round(float(modularity), 4),
            "largest_community_size": sizes[0] if sizes else 0,
            "singleton_count": sum(1 for s in sizes if s == 1),
            "top_5_communities": top_communities,
            "inter_community_bridge_count": len(bridge_counts),
            "duration_s": round(time.time() - self.started_at, 2),
        }
        self.finalize(summary)
        return summary


def mine_all(kgs_dir: str = "/root/reasoning-graph/systems/eco-system/extra/kgs",
             results_db: str = DEFAULT_RESULTS_DB,
             max_edges: int = 50000) -> List[Dict]:
    reports = []
    for f in sorted(os.listdir(kgs_dir)):
        if not f.endswith(".db"): continue
        if any(x in f for x in [".backup", ".bak", ".pre-copy"]): continue
        if f == "miner_results.db": continue
        path = os.path.join(kgs_dir, f)
        try:
            m = CommunityMiner(path, results_db)
            edges_probe = len(m.adapter.load_edges())
            if edges_probe > max_edges:
                m.register_run(0, edges_probe)
                m.finalize({"skipped": f"edges > {max_edges}"})
                m.close()
                reports.append({"db": f, "skipped": True, "e": edges_probe})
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
        m = CommunityMiner(args.kg, args.results_db)
        summary = m.run()
        print(json.dumps(summary, indent=2, default=str))
        m.close()
    elif args.all:
        reports = mine_all(results_db=args.results_db)
        for r in reports:
            print(json.dumps(r, indent=2, default=str))
