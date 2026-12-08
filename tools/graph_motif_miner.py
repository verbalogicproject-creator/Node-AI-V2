#!/usr/bin/env python3
"""
GraphMotifMiner — small-subgraph pattern discovery.

For any KG loadable via UniversalGraphAdapter, finds:

  1. Triangles           — closed 3-cycles (undirected)
  2. Wedges              — open paths of length 2 (u-v-w where u≠w)
  3. Hub-and-spoke stars — nodes with degree ≥ K (default: top 1%)
  4. 4-cycles            — closed 4-cycles (undirected)
  5. Cliques ≥ 3         — via networkx.find_cliques (bounded)

Reports the count + top participants per motif type. This is the empirical
handle on "what shapes does this KG actually take?"

Output tables:
  motif_summary(run_id, motif_type, count, extra_json)
  motif_participants(run_id, motif_type, node_id, name, participation_count)
"""
from __future__ import annotations
import os, sys, json, time
from collections import Counter
from typing import List, Dict

import networkx as nx

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from base_miner import BaseMiner, DEFAULT_RESULTS_DB  # noqa: E402


class GraphMotifMiner(BaseMiner):
    MINER_NAME = "graph_motif"
    STAR_HUB_PCT = 0.01           # top 1% by degree = "star hubs"
    MAX_CLIQUE_SIZE = 6           # cap clique size to keep run bounded
    MAX_CLIQUES_TO_ENUMERATE = 500

    def detail_ddl(self) -> List[str]:
        return [
            """CREATE TABLE IF NOT EXISTS motif_summary (
                run_id TEXT NOT NULL,
                motif_type TEXT NOT NULL,
                count INTEGER,
                extra_json TEXT,
                PRIMARY KEY (run_id, motif_type)
            )""",
            """CREATE TABLE IF NOT EXISTS motif_participants (
                run_id TEXT NOT NULL,
                motif_type TEXT NOT NULL,
                node_id TEXT,
                name TEXT,
                participation_count INTEGER,
                rank INTEGER
            )""",
            """CREATE INDEX IF NOT EXISTS idx_motif_participants
                ON motif_participants(run_id, motif_type, participation_count DESC)""",
        ]

    def _build(self) -> nx.Graph:
        G = nx.Graph()  # undirected for motif counting
        nodes = self.adapter.load_nodes()
        edges = self.adapter.load_edges()
        for n in nodes:
            G.add_node(str(n["id"]), name=n.get("name") or str(n["id"]))
        for src, tgt, _et, w in edges:
            s, t = str(src), str(tgt)
            if s == t: continue  # skip self-loops
            if s in G.nodes() and t in G.nodes():
                if G.has_edge(s, t):
                    G[s][t]["weight"] += (w or 1.0)
                else:
                    G.add_edge(s, t, weight=w or 1.0)
        return G

    def _count_wedges(self, G: nx.Graph) -> Dict[str, int]:
        """Wedge = path of length 2. Count per node = C(deg, 2)."""
        counts = {}
        for v in G.nodes():
            d = G.degree(v)
            counts[v] = d * (d - 1) // 2
        return counts

    def _count_4cycles(self, G: nx.Graph, max_seed_nodes: int = 500) -> int:
        """Approximate 4-cycle count: for each edge (u,v), count pairs of
        common neighbors — each pair contributes one 4-cycle. Bounded seed."""
        seen = 0
        nodes = list(G.nodes())
        if len(nodes) > max_seed_nodes:
            # Sample high-degree nodes preferentially
            nodes = sorted(nodes, key=lambda n: -G.degree(n))[:max_seed_nodes]
        node_set = set(nodes)
        for u in nodes:
            nu = set(G.neighbors(u))
            for v in nu:
                if v <= u: continue
                nv = set(G.neighbors(v))
                common = (nu & nv) - {u, v}
                # Each pair in `common` closes a 4-cycle u-v-w-u? No:
                # 4-cycle u-a-v-b-u requires two disjoint paths from u to v.
                # Count = C(|common|, 2)
                seen += len(common) * (len(common) - 1) // 2
        return seen // 4  # each 4-cycle counted 4 times

    def run(self) -> Dict:
        G = self._build()
        n = G.number_of_nodes()
        e = G.number_of_edges()
        if n == 0:
            self.register_run(0, 0)
            summary = {"error": "empty graph"}
            self.finalize(summary)
            return summary
        if e == 0:
            self.register_run(n, 0)
            summary = {"skipped": "zero edges — no motifs", "node_count": n}
            self.finalize(summary)
            return summary

        self.register_run(n, e)
        cur = self.results.cursor()

        # 1. Triangles
        triangles_per_node = nx.triangles(G)
        total_triangles = sum(triangles_per_node.values()) // 3

        # 2. Wedges
        wedges_per_node = self._count_wedges(G)
        total_wedges = sum(wedges_per_node.values())

        # 3. Hub-and-spoke stars
        deg_sorted = sorted(G.nodes(), key=lambda v: -G.degree(v))
        hub_cutoff = max(1, int(n * self.STAR_HUB_PCT))
        star_hubs = deg_sorted[:hub_cutoff]

        # 4. 4-cycles (approximate/sampled)
        four_cycles = self._count_4cycles(G)

        # 5. Cliques ≥ 3
        cliques = []
        try:
            for i, c in enumerate(nx.find_cliques(G)):
                if len(c) >= 3 and len(c) <= self.MAX_CLIQUE_SIZE:
                    cliques.append(list(c))
                if i >= self.MAX_CLIQUES_TO_ENUMERATE: break
        except Exception:
            pass
        clique_size_hist = Counter(len(c) for c in cliques)

        # Participation counts across cliques
        clique_participation = Counter()
        for c in cliques:
            for node in c:
                clique_participation[node] += 1

        # Persist summary
        summary_rows = [
            ("triangles", total_triangles, {"clustering_coeff": round(nx.transitivity(G), 4)}),
            ("wedges", total_wedges, {}),
            ("star_hubs", len(star_hubs), {"cutoff_degree": G.degree(star_hubs[-1]) if star_hubs else 0}),
            ("four_cycles_approx", four_cycles, {}),
            ("cliques_3plus", len(cliques), {"size_histogram": dict(clique_size_hist)}),
        ]
        for motif_type, count, extra in summary_rows:
            cur.execute(
                "INSERT OR REPLACE INTO motif_summary VALUES (?,?,?,?)",
                (self.run_id, motif_type, count, json.dumps(extra))
            )

        # Persist top participants
        def _write_participants(motif_type: str, counts: Dict[str, int], top_n: int = 20):
            top = sorted(counts.items(), key=lambda x: -x[1])[:top_n]
            for rank, (nid, c) in enumerate(top):
                if c == 0: break
                cur.execute(
                    "INSERT INTO motif_participants VALUES (?,?,?,?,?,?)",
                    (self.run_id, motif_type, nid, G.nodes[nid].get("name", nid), c, rank)
                )
        _write_participants("triangles", triangles_per_node)
        _write_participants("wedges", wedges_per_node)
        _write_participants("cliques_3plus", clique_participation)

        # Star hubs — degree as participation
        star_deg_map = {v: G.degree(v) for v in star_hubs}
        _write_participants("star_hubs", star_deg_map)

        self.results.commit()

        summary = {
            "node_count": n,
            "edge_count": e,
            "triangles": total_triangles,
            "wedges": total_wedges,
            "star_hubs": len(star_hubs),
            "hub_cutoff_degree": G.degree(star_hubs[-1]) if star_hubs else 0,
            "four_cycles_approx": four_cycles,
            "cliques_3plus": len(cliques),
            "clique_size_histogram": dict(clique_size_hist),
            "transitivity": round(nx.transitivity(G), 4),
            "top_5_triangle_nodes": [
                (G.nodes[n].get("name", n), c)
                for n, c in sorted(triangles_per_node.items(), key=lambda x: -x[1])[:5] if c > 0
            ],
            "top_5_star_hubs": [
                (G.nodes[v].get("name", v), G.degree(v)) for v in star_hubs[:5]
            ],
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
            m = GraphMotifMiner(path, results_db)
            e_probe = len(m.adapter.load_edges())
            if e_probe > max_edges:
                m.register_run(0, e_probe)
                m.finalize({"skipped": f"edges > {max_edges}"})
                m.close()
                reports.append({"db": f, "skipped": True, "e": e_probe})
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
        m = GraphMotifMiner(args.kg, args.results_db)
        print(json.dumps(m.run(), indent=2, default=str))
        m.close()
    elif args.all:
        for r in mine_all(results_db=args.results_db):
            print(json.dumps(r, indent=2, default=str))
