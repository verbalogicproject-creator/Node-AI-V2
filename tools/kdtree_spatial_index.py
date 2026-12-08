#!/usr/bin/env python3
"""
KDTree Spatial Index for Knowledge Graph Embeddings
Phase 2 Day 2 Feature - Efficient spatial queries on graph

Capabilities:
- Build KD-tree from node embeddings
- k-nearest neighbor search (kNN)
- Range queries (radius search)
- Spatial clustering detection
- Dimensionality reduction via random projection

Uses only stdlib for maximum portability.
Implementation based on basic KD-tree algorithm.
"""

import sqlite3
import json
import argparse
import math
from pathlib import Path
from typing import List, Dict, Tuple, Optional
from collections import defaultdict
from dataclasses import dataclass


@dataclass
class KDNode:
    """Node in KD-tree."""
    point: List[float]  # Embedding vector
    node_id: str        # Graph node ID
    left: Optional['KDNode'] = None
    right: Optional['KDNode'] = None
    axis: int = 0       # Split axis


class KDTreeIndex:
    """KD-tree spatial index for embeddings."""

    def __init__(self, db_path: str, dimensions: int = 128):
        """Initialize with database path."""
        self.db_path = db_path
        self.dimensions = dimensions
        self.root = None
        self.node_count = 0

        self.conn = sqlite3.connect(db_path)
        self.cursor = self.conn.cursor()

    def load_embeddings(self) -> List[Tuple[str, List[float]]]:
        """Load embeddings from database."""
        print("Loading embeddings from database...")

        # Check if embeddings table exists
        self.cursor.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='embeddings'"
        )
        if not self.cursor.fetchone():
            print("No embeddings table found. Run embedding generation first.")
            return []

        # Load embeddings
        self.cursor.execute("SELECT node_id, dimensions FROM embeddings")
        embeddings = []

        for row in self.cursor.fetchall():
            node_id, embedding_json = row
            embedding = json.loads(embedding_json)

            # Ensure correct dimensionality
            if len(embedding) != self.dimensions:
                continue

            embeddings.append((node_id, embedding))

        print(f"Loaded {len(embeddings)} embeddings ({self.dimensions}D)")
        return embeddings

    def build_tree(self, points: List[Tuple[str, List[float]]]) -> KDNode:
        """
        Build KD-tree from list of (node_id, embedding) tuples.

        Args:
            points: List of (node_id, embedding_vector)

        Returns:
            Root of KD-tree
        """
        if not points:
            return None

        def build_recursive(point_list: List[Tuple[str, List[float]]], depth: int = 0) -> KDNode:
            """Recursively build KD-tree."""
            if not point_list:
                return None

            # Select axis based on depth
            k = self.dimensions
            axis = depth % k

            # Sort point list and choose median as pivot
            point_list.sort(key=lambda x: x[1][axis])
            median_idx = len(point_list) // 2

            node_id, point = point_list[median_idx]

            # Create node and construct subtrees
            node = KDNode(
                point=point,
                node_id=node_id,
                axis=axis
            )

            node.left = build_recursive(point_list[:median_idx], depth + 1)
            node.right = build_recursive(point_list[median_idx + 1:], depth + 1)

            return node

        print(f"Building KD-tree from {len(points)} points...")
        self.root = build_recursive(points)
        self.node_count = len(points)
        print(f"✓ KD-tree built ({self.node_count} nodes)")

        return self.root

    def euclidean_distance(self, point1: List[float], point2: List[float]) -> float:
        """Calculate Euclidean distance between two points."""
        return math.sqrt(sum((a - b) ** 2 for a, b in zip(point1, point2)))

    def knn_search(self, query_point: List[float], k: int = 5) -> List[Tuple[str, float]]:
        """
        Find k nearest neighbors.

        Args:
            query_point: Query embedding vector
            k: Number of neighbors to return

        Returns:
            List of (node_id, distance) tuples, sorted by distance
        """
        if self.root is None:
            return []

        # Priority queue (max-heap) of (distance, node_id)
        best = []

        def search_recursive(node: KDNode, depth: int = 0):
            """Recursively search KD-tree."""
            if node is None:
                return

            # Calculate distance to current node
            distance = self.euclidean_distance(query_point, node.point)

            # Update best list
            if len(best) < k:
                best.append((distance, node.node_id))
                best.sort(reverse=True)  # Max-heap
            elif distance < best[0][0]:
                best[0] = (distance, node.node_id)
                best.sort(reverse=True)

            # Determine which side to search first
            axis = depth % self.dimensions
            diff = query_point[axis] - node.point[axis]

            if diff < 0:
                near, far = node.left, node.right
            else:
                near, far = node.right, node.left

            # Search near side
            search_recursive(near, depth + 1)

            # Check if we need to search far side
            if len(best) < k or abs(diff) < best[0][0]:
                search_recursive(far, depth + 1)

        search_recursive(self.root)

        # Convert to (node_id, distance) and sort by distance
        results = [(node_id, dist) for dist, node_id in reversed(best)]
        return results

    def radius_search(self, query_point: List[float], radius: float) -> List[Tuple[str, float]]:
        """
        Find all points within radius.

        Args:
            query_point: Query embedding vector
            radius: Search radius

        Returns:
            List of (node_id, distance) tuples within radius
        """
        if self.root is None:
            return []

        results = []

        def search_recursive(node: KDNode, depth: int = 0):
            """Recursively search KD-tree."""
            if node is None:
                return

            # Calculate distance to current node
            distance = self.euclidean_distance(query_point, node.point)

            # Add to results if within radius
            if distance <= radius:
                results.append((node.node_id, distance))

            # Determine which sides to search
            axis = depth % self.dimensions
            diff = query_point[axis] - node.point[axis]

            # Search both sides if necessary
            if diff < 0:
                search_recursive(node.left, depth + 1)
                if abs(diff) <= radius:
                    search_recursive(node.right, depth + 1)
            else:
                search_recursive(node.right, depth + 1)
                if abs(diff) <= radius:
                    search_recursive(node.left, depth + 1)

        search_recursive(self.root)

        # Sort by distance
        results.sort(key=lambda x: x[1])
        return results

    def get_node_embedding(self, node_id: str) -> Optional[List[float]]:
        """Get embedding for a specific node."""
        self.cursor.execute(
            "SELECT dimensions FROM embeddings WHERE node_id = ?",
            (node_id,)
        )
        row = self.cursor.fetchone()
        if row:
            return json.loads(row[0])
        return None

    def find_similar_nodes(self, node_id: str, k: int = 5) -> List[Tuple[str, float]]:
        """
        Find k most similar nodes to given node.

        Args:
            node_id: Reference node ID
            k: Number of similar nodes to return

        Returns:
            List of (node_id, distance) tuples
        """
        embedding = self.get_node_embedding(node_id)
        if embedding is None:
            print(f"No embedding found for node: {node_id}")
            return []

        # Find k+1 neighbors (includes the query node itself)
        neighbors = self.knn_search(embedding, k + 1)

        # Filter out the query node
        return [(nid, dist) for nid, dist in neighbors if nid != node_id][:k]

    def cluster_detection(self, min_neighbors: int = 3, radius: float = 0.5) -> Dict[str, int]:
        """
        Detect spatial clusters using density-based approach.

        Args:
            min_neighbors: Minimum neighbors for a core point
            radius: Search radius for neighbors

        Returns:
            Dict mapping node_id to cluster_id (-1 for noise)
        """
        if self.root is None:
            return {}

        print(f"Detecting clusters (min_neighbors={min_neighbors}, radius={radius})...")

        # Get all nodes
        embeddings = self.load_embeddings()
        node_to_embedding = {node_id: emb for node_id, emb in embeddings}

        # Cluster assignments
        clusters = {}
        cluster_id = 0

        for node_id, embedding in embeddings:
            if node_id in clusters:
                continue  # Already assigned

            # Find neighbors
            neighbors = self.radius_search(embedding, radius)
            neighbor_ids = [nid for nid, _ in neighbors if nid != node_id]

            # Check if core point
            if len(neighbor_ids) >= min_neighbors:
                # Start new cluster
                clusters[node_id] = cluster_id

                # Expand cluster
                queue = neighbor_ids[:]
                while queue:
                    neighbor_id = queue.pop(0)

                    if neighbor_id in clusters:
                        continue

                    clusters[neighbor_id] = cluster_id

                    # Check if neighbor is also core point
                    neighbor_emb = node_to_embedding.get(neighbor_id)
                    if neighbor_emb:
                        neighbor_neighbors = self.radius_search(neighbor_emb, radius)
                        neighbor_neighbor_ids = [nid for nid, _ in neighbor_neighbors if nid != neighbor_id]

                        if len(neighbor_neighbor_ids) >= min_neighbors:
                            queue.extend([nid for nid in neighbor_neighbor_ids if nid not in clusters])

                cluster_id += 1
            else:
                # Noise point
                clusters[node_id] = -1

        # Count clusters
        cluster_counts = defaultdict(int)
        for cid in clusters.values():
            cluster_counts[cid] += 1

        print(f"Found {cluster_id} clusters:")
        for cid in sorted(cluster_counts.keys()):
            if cid == -1:
                print(f"  Noise: {cluster_counts[cid]} nodes")
            else:
                print(f"  Cluster {cid}: {cluster_counts[cid]} nodes")

        return clusters

    def close(self):
        """Close database connection."""
        self.conn.close()


def main():
    """CLI for KDTree spatial index."""
    parser = argparse.ArgumentParser(description="KDTree Spatial Index")
    parser.add_argument('--db', default="/storage/emulated/0/Download/synthesis-rules/flags/unified-kg.db",
                       help="Path to database")
    parser.add_argument('--dimensions', type=int, default=128,
                       help="Embedding dimensions")

    subparsers = parser.add_subparsers(dest='command', help='Command')

    # Build index
    build_parser = subparsers.add_parser('build', help='Build KD-tree index')

    # kNN search
    knn_parser = subparsers.add_parser('knn', help='k-nearest neighbors search')
    knn_parser.add_argument('node_id', help='Query node ID')
    knn_parser.add_argument('--k', type=int, default=5, help='Number of neighbors')

    # Radius search
    radius_parser = subparsers.add_parser('radius', help='Radius search')
    radius_parser.add_argument('node_id', help='Query node ID')
    radius_parser.add_argument('--radius', type=float, default=0.5, help='Search radius')

    # Cluster detection
    cluster_parser = subparsers.add_parser('cluster', help='Cluster detection')
    cluster_parser.add_argument('--min-neighbors', type=int, default=3, help='Min neighbors for core')
    cluster_parser.add_argument('--radius', type=float, default=0.5, help='Search radius')

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        return

    # Create index
    index = KDTreeIndex(args.db, args.dimensions)

    try:
        if args.command == 'build':
            embeddings = index.load_embeddings()
            index.build_tree(embeddings)
            print(f"\n✓ KD-tree index built successfully")
            print(f"  Nodes: {index.node_count}")
            print(f"  Dimensions: {index.dimensions}")

        elif args.command == 'knn':
            # Load and build tree
            embeddings = index.load_embeddings()
            index.build_tree(embeddings)

            # Find similar nodes
            print(f"\nFinding {args.k} nearest neighbors of '{args.node_id}'...")
            results = index.find_similar_nodes(args.node_id, args.k)

            if results:
                print(f"\nTop {len(results)} similar nodes:")
                for i, (node_id, distance) in enumerate(results, 1):
                    print(f"  {i}. {node_id} (distance: {distance:.4f})")
            else:
                print("No results found")

        elif args.command == 'radius':
            # Load and build tree
            embeddings = index.load_embeddings()
            index.build_tree(embeddings)

            # Get query embedding
            query_emb = index.get_node_embedding(args.node_id)
            if not query_emb:
                print(f"Node not found: {args.node_id}")
                return

            # Radius search
            print(f"\nSearching within radius {args.radius} of '{args.node_id}'...")
            results = index.radius_search(query_emb, args.radius)

            if results:
                print(f"\nFound {len(results)} nodes within radius:")
                for i, (node_id, distance) in enumerate(results[:20], 1):  # Limit to 20
                    if node_id != args.node_id:
                        print(f"  {i}. {node_id} (distance: {distance:.4f})")
            else:
                print("No results found")

        elif args.command == 'cluster':
            # Load and build tree
            embeddings = index.load_embeddings()
            index.build_tree(embeddings)

            # Detect clusters
            clusters = index.cluster_detection(args.min_neighbors, args.radius)

    finally:
        index.close()


if __name__ == '__main__':
    main()
