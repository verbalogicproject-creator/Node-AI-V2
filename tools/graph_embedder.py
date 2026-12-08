#!/usr/bin/env python3
"""
Graph Embedder - Pure Python Graph ML
Extracts networkx graph metrics as node embeddings (no ML dependencies)

Uses graph structure to create feature vectors:
- PageRank: Global importance
- Degree centrality: Local connectivity
- Betweenness centrality: Bridge importance
- Clustering coefficient: Community membership
- Eigenvector centrality: Influence measure

Output: 5D feature vector per node (can expand to more metrics)
"""

import sqlite3
import networkx as nx
import numpy as np
import json
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Tuple, Optional

# Default paths
DEFAULT_DB = Path(__file__).parent.parent / "flags" / "unified-kg.db"


class GraphEmbedder:
    """
    Extract graph-based embeddings using networkx analytics
    Pure Python implementation - no ML dependencies needed
    """

    def __init__(self, db_path: Path = DEFAULT_DB):
        self.db_path = db_path
        self.conn = sqlite3.connect(db_path)
        self.conn.row_factory = sqlite3.Row
        self.graph = None
        self.embeddings = {}

    def load_graph(self) -> nx.DiGraph:
        """Load graph from database into networkx"""
        print(f"Loading graph from {self.db_path}")

        cursor = self.conn.cursor()

        # Load nodes
        cursor.execute("SELECT id, name, type, source_kg FROM nodes")
        nodes = cursor.fetchall()
        print(f"  Loaded {len(nodes)} nodes")

        # Load edges
        cursor.execute("SELECT from_node, to_node, type, weight FROM edges")
        edges = cursor.fetchall()
        print(f"  Loaded {len(edges)} edges")

        # Build networkx directed graph
        G = nx.DiGraph()

        # Add nodes with attributes
        for node in nodes:
            G.add_node(
                node['id'],
                name=node['name'],
                type=node['type'],
                source_kg=node['source_kg']
            )

        # Add edges with weights
        for edge in edges:
            G.add_edge(
                edge['from_node'],
                edge['to_node'],
                type=edge['type'],
                weight=edge['weight'] if edge['weight'] else 1.0
            )

        print(f"  Created graph: {len(G.nodes())} nodes, {len(G.edges())} edges")
        self.graph = G
        return G

    def _pagerank_manual(self, G: nx.DiGraph, alpha: float = 0.85, max_iter: int = 100, tol: float = 1e-6) -> Dict[str, float]:
        """
        Manual PageRank implementation using pure numpy (no scipy needed)
        Power iteration method
        """
        import numpy as np

        nodes = list(G.nodes())
        n = len(nodes)
        node_to_idx = {node: i for i, node in enumerate(nodes)}

        # Initialize PageRank scores uniformly
        pr = np.ones(n) / n

        # Build adjacency matrix (outgoing edges)
        adjacency = np.zeros((n, n))
        for u in nodes:
            out_edges = list(G.successors(u))
            if out_edges:
                for v in out_edges:
                    adjacency[node_to_idx[u]][node_to_idx[v]] = 1.0 / len(out_edges)

        # Power iteration
        for iteration in range(max_iter):
            pr_new = (1 - alpha) / n + alpha * adjacency.T @ pr

            # Check convergence
            if np.linalg.norm(pr_new - pr, 1) < tol:
                print(f"    Converged in {iteration + 1} iterations")
                break

            pr = pr_new

        # Convert back to dict
        return {node: float(pr[node_to_idx[node]]) for node in nodes}

    def compute_embeddings(self) -> Dict[str, np.ndarray]:
        """
        Compute graph metric embeddings for all nodes
        Returns dict: {node_id: embedding_vector}
        """
        if self.graph is None:
            raise ValueError("Must call load_graph() first")

        G = self.graph
        print("\nComputing graph metrics...")

        # 1. PageRank - Global importance (0-1)
        print("  Computing PageRank (pure numpy)...")
        pagerank = self._pagerank_manual(G, alpha=0.85)

        # 2. Degree Centrality - Local connectivity (0-1)
        print("  Computing degree centrality...")
        degree_cent = nx.degree_centrality(G)

        # 3. Betweenness Centrality - Bridge importance (0-1)
        print("  Computing betweenness centrality...")
        betweenness = nx.betweenness_centrality(G, normalized=True)

        # 4. Clustering Coefficient - Community membership (0-1)
        print("  Computing clustering coefficient...")
        # Convert to undirected for clustering
        G_undirected = G.to_undirected()
        clustering = nx.clustering(G_undirected)

        # 5. Eigenvector Centrality - Influence measure (0-1)
        print("  Computing eigenvector centrality...")
        try:
            eigenvector = nx.eigenvector_centrality(G, max_iter=100, tol=1e-3)
        except nx.PowerIterationFailedConvergence:
            print("  Warning: Eigenvector centrality did not converge, using degree as fallback")
            eigenvector = degree_cent

        # Build embedding vectors (5D)
        print("\nBuilding embedding vectors...")
        embeddings = {}

        for node_id in G.nodes():
            embedding = np.array([
                pagerank.get(node_id, 0.0),
                degree_cent.get(node_id, 0.0),
                betweenness.get(node_id, 0.0),
                clustering.get(node_id, 0.0),
                eigenvector.get(node_id, 0.0)
            ], dtype=np.float32)

            embeddings[node_id] = embedding

        print(f"  Created embeddings for {len(embeddings)} nodes")
        self.embeddings = embeddings
        return embeddings

    def save_embeddings(self):
        """Save embeddings to database (embeddings table)"""
        if not self.embeddings:
            raise ValueError("No embeddings computed yet")

        print("\nSaving embeddings to database...")
        cursor = self.conn.cursor()

        # Clear existing embeddings with method='graph_metrics'
        cursor.execute("DELETE FROM embeddings WHERE method = 'graph_metrics'")
        print(f"  Cleared old graph_metrics embeddings")

        # Insert new embeddings
        # Use existing schema: node_id, dimensions (JSON TEXT), num_dimensions, method, generated_date
        inserted = 0
        from datetime import datetime
        timestamp = datetime.now().isoformat()

        for node_id, embedding in self.embeddings.items():
            # Convert numpy array to JSON list
            embedding_json = json.dumps(embedding.tolist())

            try:
                cursor.execute("""
                    INSERT INTO embeddings (node_id, dimensions, num_dimensions, method, generated_date)
                    VALUES (?, ?, ?, ?, ?)
                """, (
                    node_id,
                    embedding_json,
                    len(embedding),  # 5D
                    'graph_metrics',
                    timestamp
                ))
                inserted += 1
            except sqlite3.IntegrityError as e:
                # Node already has embedding, skip
                print(f"  Warning: Duplicate node {node_id}, skipping")
                continue

        self.conn.commit()
        print(f"  Inserted {inserted} embeddings")

    def get_embedding_stats(self) -> Dict:
        """Get statistics about computed embeddings"""
        if not self.embeddings:
            return {}

        # Convert to matrix
        embedding_matrix = np.array(list(self.embeddings.values()))

        return {
            'count': len(self.embeddings),
            'dimension': embedding_matrix.shape[1],
            'mean': embedding_matrix.mean(axis=0).tolist(),
            'std': embedding_matrix.std(axis=0).tolist(),
            'min': embedding_matrix.min(axis=0).tolist(),
            'max': embedding_matrix.max(axis=0).tolist(),
            'feature_names': [
                'pagerank',
                'degree_centrality',
                'betweenness',
                'clustering',
                'eigenvector_centrality'
            ]
        }

    def find_similar_nodes(self, node_id: str, top_k: int = 10) -> List[Tuple[str, float]]:
        """
        Find nodes with similar embeddings (cosine similarity)
        Returns list of (node_id, similarity_score) tuples
        """
        if node_id not in self.embeddings:
            raise ValueError(f"Node {node_id} not found in embeddings")

        query_embedding = self.embeddings[node_id]

        # Compute cosine similarity with all nodes
        similarities = []
        for other_id, other_embedding in self.embeddings.items():
            if other_id == node_id:
                continue

            # Cosine similarity
            similarity = np.dot(query_embedding, other_embedding) / (
                np.linalg.norm(query_embedding) * np.linalg.norm(other_embedding) + 1e-10
            )

            similarities.append((other_id, float(similarity)))

        # Sort by similarity (descending)
        similarities.sort(key=lambda x: x[1], reverse=True)

        return similarities[:top_k]

    def close(self):
        """Close database connection"""
        if self.conn:
            self.conn.close()


def main():
    """Generate graph embeddings for all nodes"""
    import argparse

    parser = argparse.ArgumentParser(description='Generate graph-based embeddings')
    parser.add_argument('--db', type=Path, default=DEFAULT_DB,
                       help='Path to unified-kg.db')
    parser.add_argument('--similar', type=str, help='Find similar nodes to this node_id')
    parser.add_argument('--top-k', type=int, default=10, help='Number of similar nodes to return')
    parser.add_argument('--stats', action='store_true', help='Show embedding statistics')

    args = parser.parse_args()

    # Create embedder
    embedder = GraphEmbedder(args.db)

    try:
        # Load graph
        embedder.load_graph()

        # Compute embeddings
        embedder.compute_embeddings()

        # Save to database
        embedder.save_embeddings()

        # Show stats
        if args.stats:
            stats = embedder.get_embedding_stats()
            print("\n" + "="*60)
            print("EMBEDDING STATISTICS")
            print("="*60)
            print(f"Nodes: {stats['count']}")
            print(f"Dimension: {stats['dimension']}D")
            print("\nFeature Statistics:")
            for i, name in enumerate(stats['feature_names']):
                print(f"  {name:25s} mean={stats['mean'][i]:.4f} std={stats['std'][i]:.4f}")

        # Find similar nodes
        if args.similar:
            print(f"\nFinding nodes similar to '{args.similar}'...")
            similar = embedder.find_similar_nodes(args.similar, args.top_k)

            print(f"\nTop {len(similar)} similar nodes:")
            for rank, (node_id, similarity) in enumerate(similar, 1):
                # Get node name
                cursor = embedder.conn.cursor()
                cursor.execute("SELECT name FROM nodes WHERE id = ?", (node_id,))
                row = cursor.fetchone()
                name = row['name'] if row else node_id

                print(f"  {rank:2d}. {similarity:.3f} - {name} ({node_id})")

        print("\n✓ Graph embeddings generated successfully")

    finally:
        embedder.close()


if __name__ == "__main__":
    main()
