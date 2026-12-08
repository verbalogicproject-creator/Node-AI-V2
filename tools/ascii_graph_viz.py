#!/usr/bin/env python3
"""
ASCII Graph Visualization Tool
Phase 2 Day 2 Feature - Real-time graph visualization in terminal

Capabilities:
- Tree layout for hierarchical graphs
- Force-directed layout for general graphs
- Compact rendering for terminal display
- Node labels and edge types
- Depth limiting for large graphs

Uses only stdlib for maximum portability.
"""

import sqlite3
import argparse
from pathlib import Path
from typing import List, Dict, Set, Tuple, Optional
from collections import defaultdict, deque


class ASCIIGraphVisualizer:
    """Render graphs as ASCII art in terminal (strictly read-only)."""

    def __init__(self, db_path: str):
        """Initialize with database path (read-only normalized connection)."""
        self.db_path = db_path
        try:
            from repl.graph_access import open_graph_connection
            self.conn = open_graph_connection(db_path)
        except Exception:
            uri = Path(db_path).expanduser().resolve().as_uri() + "?mode=ro"
            self.conn = sqlite3.connect(uri, uri=True)
            self.conn.execute("PRAGMA query_only=ON")
        self.cursor = self.conn.cursor()

    def get_node_label(self, node_id: str, max_length: int = 20) -> str:
        """Get shortened node label."""
        self.cursor.execute(
            "SELECT name FROM nodes WHERE id = ? OR name = ?",
            (node_id, node_id)
        )
        row = self.cursor.fetchone()
        if row:
            label = row[0]
            if len(label) > max_length:
                return label[:max_length - 3] + "..."
            return label
        return node_id[:max_length]

    def get_neighbors(self, node_id: str, direction: str = 'outgoing') -> List[Tuple[str, str, str]]:
        """
        Get neighbors with edge types.

        Returns:
            List of (neighbor_id, edge_type, neighbor_label)
        """
        if direction == 'outgoing':
            query = """
                SELECT to_node, type
                FROM edges
                WHERE from_node = ?
            """
        elif direction == 'incoming':
            query = """
                SELECT from_node, type
                FROM edges
                WHERE to_node = ?
            """
        else:  # both
            query = """
                SELECT to_node, type FROM edges WHERE from_node = ?
                UNION
                SELECT from_node, type FROM edges WHERE to_node = ?
            """
            self.cursor.execute(query, (node_id, node_id))
            neighbors = []
            for row in self.cursor.fetchall():
                neighbor_id, edge_type = row
                neighbor_label = self.get_node_label(neighbor_id)
                neighbors.append((neighbor_id, edge_type, neighbor_label))
            return neighbors

        self.cursor.execute(query, (node_id,))
        neighbors = []
        for row in self.cursor.fetchall():
            neighbor_id, edge_type = row
            neighbor_label = self.get_node_label(neighbor_id)
            neighbors.append((neighbor_id, edge_type, neighbor_label))

        return neighbors

    def visualize_tree(self, root_node: str, max_depth: int = 3, direction: str = 'outgoing') -> str:
        """
        Visualize graph as tree using ASCII art.

        Args:
            root_node: Starting node
            max_depth: Maximum depth to traverse
            direction: 'outgoing', 'incoming', or 'both'

        Returns:
            ASCII art string
        """
        lines = []
        visited = set()

        def render_node(node_id: str, depth: int, prefix: str = "", is_last: bool = True):
            """Recursively render node and children."""
            if depth > max_depth or node_id in visited:
                return

            visited.add(node_id)

            # Get node label
            label = self.get_node_label(node_id)

            # Draw connector
            connector = "└── " if is_last else "├── "
            lines.append(prefix + connector + label)

            # Get children
            neighbors = self.get_neighbors(node_id, direction)

            if depth < max_depth and neighbors:
                # Update prefix for children
                child_prefix = prefix + ("    " if is_last else "│   ")

                for i, (neighbor_id, edge_type, neighbor_label) in enumerate(neighbors):
                    is_last_child = (i == len(neighbors) - 1)

                    # Draw edge type
                    edge_connector = "└─[" if is_last_child else "├─["
                    lines.append(child_prefix + edge_connector + edge_type + "]")

                    # Recurse
                    render_node(neighbor_id, depth + 1, child_prefix, is_last_child)

        # Start with root
        root_label = self.get_node_label(root_node)
        lines.append(f"🌳 {root_label}")
        lines.append("")

        neighbors = self.get_neighbors(root_node, direction)
        for i, (neighbor_id, edge_type, neighbor_label) in enumerate(neighbors):
            is_last = (i == len(neighbors) - 1)

            # Draw edge type
            connector = "└─[" if is_last else "├─["
            lines.append(connector + edge_type + "]")

            # Recurse
            render_node(neighbor_id, 1, "", is_last)

        return '\n'.join(lines)

    def visualize_neighborhood(self, center_node: str, radius: int = 2) -> str:
        """
        Visualize local neighborhood around a node.

        Args:
            center_node: Center node
            radius: Distance radius (1 = immediate neighbors, 2 = neighbors of neighbors)

        Returns:
            ASCII art string
        """
        lines = []
        lines.append(f"🎯 Neighborhood of: {self.get_node_label(center_node)}")
        lines.append(f"   Radius: {radius}")
        lines.append("")

        # BFS to find nodes within radius
        queue = deque([(center_node, 0)])
        visited = {center_node: 0}  # node_id -> distance
        edges_to_draw = []  # (source, target, edge_type, distance)

        while queue:
            node_id, distance = queue.popleft()

            if distance >= radius:
                continue

            # Get both outgoing and incoming neighbors
            neighbors = self.get_neighbors(node_id, 'both')

            for neighbor_id, edge_type, neighbor_label in neighbors:
                if neighbor_id not in visited:
                    visited[neighbor_id] = distance + 1
                    queue.append((neighbor_id, distance + 1))

                # Record edge
                edges_to_draw.append((node_id, neighbor_id, edge_type, distance))

        # Organize by distance
        by_distance = defaultdict(list)
        for node_id, distance in visited.items():
            by_distance[distance].append(node_id)

        # Draw nodes by distance
        for distance in sorted(by_distance.keys()):
            lines.append(f"Distance {distance}:")

            nodes = by_distance[distance]
            for i, node_id in enumerate(nodes):
                label = self.get_node_label(node_id)
                prefix = "  ├── " if i < len(nodes) - 1 else "  └── "

                if distance == 0:
                    prefix = "  🎯 "  # Mark center

                lines.append(prefix + label)

                # Show edges from this node
                node_edges = [e for e in edges_to_draw if e[0] == node_id and e[3] == distance]
                for j, (_, target, edge_type, _) in enumerate(node_edges):
                    target_label = self.get_node_label(target)
                    edge_prefix = "      └─[" if j == len(node_edges) - 1 else "      ├─["
                    lines.append(f"{edge_prefix}{edge_type}]→ {target_label}")

            lines.append("")

        lines.append(f"Total nodes: {len(visited)}")
        lines.append(f"Total edges: {len(edges_to_draw)}")

        return '\n'.join(lines)

    def visualize_path(self, path: List[str], with_edges: bool = True) -> str:
        """
        Visualize a path through the graph.

        Args:
            path: List of node IDs in path
            with_edges: Show edge types between nodes

        Returns:
            ASCII art string
        """
        if not path:
            return "Empty path"

        lines = []
        lines.append(f"🛤️  Path ({len(path)} nodes)")
        lines.append("")

        for i, node_id in enumerate(path):
            label = self.get_node_label(node_id)

            # First node
            if i == 0:
                lines.append(f"Start: {label}")
                if len(path) > 1:
                    lines.append("  │")
            # Last node
            elif i == len(path) - 1:
                lines.append(f"End:   {label}")
            # Middle nodes
            else:
                lines.append(f"       {label}")
                if i < len(path) - 1:
                    lines.append("  │")

            # Draw edge to next node
            if with_edges and i < len(path) - 1:
                next_node = path[i + 1]

                # Find edge type
                self.cursor.execute(
                    """
                    SELECT type FROM edges
                    WHERE from_node = ? AND to_node = ?
                    LIMIT 1
                    """,
                    (node_id, next_node)
                )
                row = self.cursor.fetchone()
                edge_type = row[0] if row else "???"

                lines.append(f"  ├─[{edge_type}]")
                lines.append("  ▼")

        return '\n'.join(lines)

    def visualize_subgraph(self, node_ids: List[str], max_edges: int = 20) -> str:
        """
        Visualize a subgraph (set of nodes and their connections).

        Args:
            node_ids: List of node IDs to include
            max_edges: Maximum edges to display

        Returns:
            ASCII art string
        """
        lines = []
        lines.append(f"📊 Subgraph ({len(node_ids)} nodes)")
        lines.append("")

        # Find edges within subgraph
        node_set = set(node_ids)
        edges = []

        for node_id in node_ids:
            neighbors = self.get_neighbors(node_id, 'outgoing')
            for neighbor_id, edge_type, _ in neighbors:
                if neighbor_id in node_set:
                    edges.append((node_id, neighbor_id, edge_type))

        if len(edges) > max_edges:
            lines.append(f"⚠️  Showing first {max_edges} of {len(edges)} edges")
            edges = edges[:max_edges]

        # Draw nodes
        lines.append("Nodes:")
        for i, node_id in enumerate(node_ids):
            label = self.get_node_label(node_id)
            lines.append(f"  {i+1}. {label}")

        lines.append("")
        lines.append("Edges:")

        # Draw edges
        for source, target, edge_type in edges:
            source_label = self.get_node_label(source, max_length=15)
            target_label = self.get_node_label(target, max_length=15)
            lines.append(f"  {source_label} ─[{edge_type}]→ {target_label}")

        lines.append("")
        lines.append(f"Total: {len(node_ids)} nodes, {len(edges)} edges")

        return '\n'.join(lines)

    def close(self):
        """Close database connection."""
        self.conn.close()


def main():
    """CLI for ASCII graph visualization."""
    parser = argparse.ArgumentParser(description="ASCII Graph Visualization")
    parser.add_argument('--db', default="/storage/emulated/0/Download/synthesis-rules/flags/unified-kg.db",
                       help="Path to database")

    subparsers = parser.add_subparsers(dest='command', help='Visualization type')

    # Tree visualization
    tree_parser = subparsers.add_parser('tree', help='Tree visualization')
    tree_parser.add_argument('root', help='Root node')
    tree_parser.add_argument('--depth', type=int, default=3, help='Maximum depth')
    tree_parser.add_argument('--direction', choices=['outgoing', 'incoming', 'both'],
                            default='outgoing', help='Edge direction')

    # Neighborhood visualization
    neighborhood_parser = subparsers.add_parser('neighborhood', help='Neighborhood visualization')
    neighborhood_parser.add_argument('center', help='Center node')
    neighborhood_parser.add_argument('--radius', type=int, default=2, help='Distance radius')

    # Path visualization
    path_parser = subparsers.add_parser('path', help='Path visualization')
    path_parser.add_argument('nodes', nargs='+', help='Nodes in path')
    path_parser.add_argument('--no-edges', action='store_true', help='Hide edge types')

    # Subgraph visualization
    subgraph_parser = subparsers.add_parser('subgraph', help='Subgraph visualization')
    subgraph_parser.add_argument('nodes', nargs='+', help='Nodes to include')
    subgraph_parser.add_argument('--max-edges', type=int, default=20, help='Max edges to show')

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        return

    # Create visualizer
    viz = ASCIIGraphVisualizer(args.db)

    try:
        if args.command == 'tree':
            output = viz.visualize_tree(args.root, args.depth, args.direction)
        elif args.command == 'neighborhood':
            output = viz.visualize_neighborhood(args.center, args.radius)
        elif args.command == 'path':
            output = viz.visualize_path(args.nodes, with_edges=not args.no_edges)
        elif args.command == 'subgraph':
            output = viz.visualize_subgraph(args.nodes, args.max_edges)

        print(output)

    finally:
        viz.close()


if __name__ == '__main__':
    main()
