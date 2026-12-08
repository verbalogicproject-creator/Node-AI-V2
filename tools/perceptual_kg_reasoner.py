#!/usr/bin/env python3
"""
Perceptual KG Reasoner - Local Over Global Knowledge Reasoning

Implements Insight #29: Reason like human perception
- Don't load entire KG
- Start from current node
- Load local neighborhood (view frustum)
- Explore through movement (traversal)

Week 6 Implementation: Core perceptual reasoning engine
Week 7 Plan: Enhanced with predictive focus suggestions

Usage:
    reasoner = PerceptualKGReasoner(db_path)
    reasoner.focus("prompt_caching")  # Move to node
    neighbors = reasoner.show_neighbors()  # View local
    reasoner.follow("requires")  # Explore direction
    view = reasoner.visualize_2d()  # Project to 2D
"""

import sqlite3
import json
from pathlib import Path
from typing import List, Dict, Optional, Any, Tuple
from collections import deque


class PerceptualKGReasoner:
    """
    Reason over KG using local exploration, like human perception.

    Insight #29: "same as humans precive 3d space due to movement,
    thatd how you reason in my system"

    Key Principles:
    - Local over global (don't load everything)
    - Movement builds understanding (traverse to learn)
    - 2D projection from any node (local visualization)
    - Everything connected, not everything loaded
    """

    def __init__(self, db_path: Path, view_depth: int = 2):
        """
        Initialize perceptual reasoner.

        Args:
            db_path: Path to unified-kg.db
            view_depth: How far to "see" (default: 2 hops)
        """
        self.db_path = db_path
        from repl.graph_access import open_graph_connection
        self.conn = open_graph_connection(db_path)
        self.cursor = self.conn.cursor()

        # Perceptual state
        self.current_node = None      # Where you are (camera position)
        self.view_depth = view_depth  # How far you can see
        self.cached_neighborhood = {} # What's currently loaded (frustum)

        # Navigation history (for movement understanding)
        self.history = []  # Stack of visited nodes

    def focus(self, node_id: str) -> Dict[str, Any]:
        """
        Move perception to a new node (change camera position).

        Args:
            node_id: Node to focus on

        Returns:
            Dict with node details and local neighborhood
        """
        # Get node details
        self.cursor.execute("""
            SELECT id, name, type, description
            FROM nodes
            WHERE id = ? OR name = ?
        """, (node_id, node_id))

        row = self.cursor.fetchone()
        if not row:
            return {
                'success': False,
                'error': f'Node not found: {node_id}'
            }

        node_id, name, node_type, description = row

        # Add to history
        self.history.append(self.current_node)

        # Move perception
        self.current_node = node_id

        # Load local neighborhood (what's visible from here)
        self.cached_neighborhood = self._load_local_subgraph(
            node_id,
            depth=self.view_depth
        )

        return {
            'success': True,
            'current_node': {
                'id': node_id,
                'name': name,
                'type': node_type,
                'description': description
            },
            'neighborhood_size': len(self.cached_neighborhood['nodes']),
            'edges_count': len(self.cached_neighborhood['edges']),
            'view_depth': self.view_depth
        }

    def _load_local_subgraph(self, start_node: str, depth: int) -> Dict:
        """
        Load only what's visible from current position (view frustum).

        Uses BFS to explore local neighborhood to specified depth.

        Args:
            start_node: Center of perception
            depth: How far to see

        Returns:
            Dict with local nodes and edges
        """
        subgraph = {
            'center': start_node,
            'nodes': [],
            'edges': [],
            'node_map': {}  # For fast lookup
        }

        # BFS to depth N
        to_visit = deque([(start_node, 0)])
        visited = set()

        while to_visit:
            node_id, current_depth = to_visit.popleft()

            if node_id in visited or current_depth > depth:
                continue

            visited.add(node_id)

            # Load this node (in view)
            self.cursor.execute("""
                SELECT id, name, type, description
                FROM nodes
                WHERE id = ?
            """, (node_id,))

            row = self.cursor.fetchone()
            if row:
                node_data = {
                    'id': row[0],
                    'name': row[1],
                    'type': row[2],
                    'description': row[3],
                    'depth': current_depth
                }
                subgraph['nodes'].append(node_data)
                subgraph['node_map'][node_id] = node_data

            # Get edges from this node (connections in view)
            if current_depth < depth:
                self.cursor.execute("""
                    SELECT from_node, to_node, type, weight
                    FROM edges
                    WHERE from_node = ?
                """, (node_id,))

                for from_node, to_node, edge_type, weight in self.cursor.fetchall():
                    edge_data = {
                        'from': from_node,
                        'to': to_node,
                        'type': edge_type,
                        'weight': weight
                    }
                    subgraph['edges'].append(edge_data)

                    # Queue neighbors for exploration
                    to_visit.append((to_node, current_depth + 1))

        return subgraph

    def show_neighbors(self, depth: Optional[int] = None) -> Dict[str, Any]:
        """
        Show what's visible from current position.

        Args:
            depth: Override view depth (default: use current view_depth)

        Returns:
            Dict with visible nodes grouped by distance
        """
        if not self.current_node:
            return {'error': 'No node focused. Use focus() first.'}

        if depth and depth != self.view_depth:
            # Reload with different depth
            self.cached_neighborhood = self._load_local_subgraph(
                self.current_node,
                depth
            )

        # Group nodes by depth (distance from current)
        by_depth = {}
        for node in self.cached_neighborhood['nodes']:
            d = node['depth']
            if d not in by_depth:
                by_depth[d] = []
            by_depth[d].append(node)

        # Group edges by type
        edge_types = {}
        for edge in self.cached_neighborhood['edges']:
            edge_type = edge['type']
            if edge_type not in edge_types:
                edge_types[edge_type] = []
            edge_types[edge_type].append(edge)

        return {
            'current': self.cached_neighborhood.get('center'),
            'nodes_by_depth': by_depth,
            'total_nodes': len(self.cached_neighborhood['nodes']),
            'edge_types': {k: len(v) for k, v in edge_types.items()},
            'total_edges': len(self.cached_neighborhood['edges'])
        }

    def follow(self, edge_type: str) -> Dict[str, Any]:
        """
        Move perception in a direction (follow edge type).

        Like walking north or looking left - move along an edge.

        Args:
            edge_type: Type of edge to follow (requires, enables, etc.)

        Returns:
            Dict with new focused node
        """
        if not self.current_node:
            return {'error': 'No node focused. Use focus() first.'}

        # Find edges of this type from current node
        matching_edges = [
            e for e in self.cached_neighborhood['edges']
            if e['type'] == edge_type and e['from'] == self.current_node
        ]

        if not matching_edges:
            return {
                'success': False,
                'error': f'No {edge_type} edges from current node',
                'available_types': list(set(
                    e['type'] for e in self.cached_neighborhood['edges']
                    if e['from'] == self.current_node
                ))
            }

        # Follow first matching edge
        next_node_id = matching_edges[0]['to']

        # Move perception to that node
        return self.focus(next_node_id)

    def back(self) -> Dict[str, Any]:
        """
        Go back to previous node (undo movement).

        Returns:
            Dict with previous focused node
        """
        if not self.history:
            return {'error': 'No history to go back to'}

        previous_node = self.history.pop()

        if previous_node:
            return self.focus(previous_node)
        else:
            return {'error': 'Already at start'}

    def search_local(self, query: str) -> List[Dict]:
        """
        Search only in current view (local neighborhood).

        Like asking "what do you see?" - only searches visible nodes.

        Args:
            query: Search query (keyword matching)

        Returns:
            List of matching nodes in current view
        """
        if not self.current_node:
            return []

        query_lower = query.lower()
        matches = []

        for node in self.cached_neighborhood['nodes']:
            # Check name and description
            if (query_lower in node['name'].lower() or
                query_lower in (node['description'] or '').lower()):
                matches.append({
                    **node,
                    'distance': node['depth']  # How far from current
                })

        # Sort by distance (closer first)
        matches.sort(key=lambda x: x['distance'])

        return matches

    def expand_view(self, new_depth: int):
        """
        Expand view depth (see farther).

        Args:
            new_depth: New view depth
        """
        if new_depth != self.view_depth:
            self.view_depth = new_depth
            if self.current_node:
                # Reload with new depth
                self.cached_neighborhood = self._load_local_subgraph(
                    self.current_node,
                    new_depth
                )

    def get_path_to(self, target_node: str, max_depth: int = 5) -> Optional[List[str]]:
        """
        Find path from current node to target (within view or nearby).

        Args:
            target_node: Target node ID or name
            max_depth: Maximum path length

        Returns:
            List of node IDs forming path, or None if not reachable
        """
        if not self.current_node:
            return None

        # BFS to find shortest path
        queue = deque([(self.current_node, [self.current_node])])
        visited = {self.current_node}

        while queue:
            current, path = queue.popleft()

            if len(path) > max_depth:
                continue

            # Check if we reached target
            if current == target_node:
                return path

            # Get neighbors
            self.cursor.execute("""
                SELECT to_node FROM edges WHERE from_node = ?
            """, (current,))

            for (neighbor,) in self.cursor.fetchall():
                if neighbor not in visited:
                    visited.add(neighbor)
                    queue.append((neighbor, path + [neighbor]))

        return None  # Not reachable within max_depth

    def visualize_2d(self) -> Dict[str, Any]:
        """
        Project current neighborhood to 2D for visualization.

        Only projects what's currently loaded (local subgraph).
        Each node has different 2D projection (different "view").

        Returns:
            Dict with nodes and 2D positions for visualization
        """
        if not self.current_node:
            return {'error': 'No node focused'}

        # Simple layout: circular by depth
        # Depth 0 (center) at origin
        # Depth 1 in inner circle
        # Depth 2 in outer circle

        import math

        positions = {}

        by_depth = {}
        for node in self.cached_neighborhood['nodes']:
            d = node['depth']
            if d not in by_depth:
                by_depth[d] = []
            by_depth[d].append(node)

        # Center node at (0, 0)
        if 0 in by_depth:
            positions[by_depth[0][0]['id']] = (0, 0)

        # Place other depths in concentric circles
        for depth in sorted(by_depth.keys()):
            if depth == 0:
                continue

            nodes_at_depth = by_depth[depth]
            n = len(nodes_at_depth)

            radius = depth * 3  # Scale by depth

            for i, node in enumerate(nodes_at_depth):
                angle = (2 * math.pi * i) / n
                x = radius * math.cos(angle)
                y = radius * math.sin(angle)
                positions[node['id']] = (x, y)

        return {
            'center': self.current_node,
            'view_depth': self.view_depth,
            'nodes': self.cached_neighborhood['nodes'],
            'edges': self.cached_neighborhood['edges'],
            'positions': positions
        }

    def get_stats(self) -> Dict[str, Any]:
        """Get statistics about current perceptual state."""
        return {
            'current_node': self.current_node,
            'view_depth': self.view_depth,
            'loaded_nodes': len(self.cached_neighborhood.get('nodes', [])),
            'loaded_edges': len(self.cached_neighborhood.get('edges', [])),
            'history_length': len(self.history)
        }

    def close(self):
        """Close database connection."""
        if self.conn:
            self.conn.close()


def main():
    """CLI interface for perceptual reasoner."""
    import argparse

    parser = argparse.ArgumentParser(
        description='Perceptual KG reasoning - explore locally, understand globally'
    )
    parser.add_argument('--db', type=str, default='flags/unified-kg.db')
    parser.add_argument('--focus', type=str, help='Start node to focus on')
    parser.add_argument('--depth', type=int, default=2, help='View depth')
    parser.add_argument('--show', action='store_true', help='Show neighbors')
    parser.add_argument('--search', type=str, help='Search in current view')

    args = parser.parse_args()

    reasoner = PerceptualKGReasoner(Path(args.db), view_depth=args.depth)

    try:
        if args.focus:
            result = reasoner.focus(args.focus)
            if result['success']:
                print(f"✓ Focused on: {result['current_node']['name']}")
                print(f"  Type: {result['current_node']['type']}")
                print(f"  Neighborhood: {result['neighborhood_size']} nodes, {result['edges_count']} edges")

                if args.show:
                    neighbors = reasoner.show_neighbors()
                    print(f"\nVisible nodes by distance:")
                    for depth in sorted(neighbors['nodes_by_depth'].keys()):
                        nodes = neighbors['nodes_by_depth'][depth]
                        print(f"  Distance {depth}: {len(nodes)} nodes")
                        for node in nodes[:3]:
                            print(f"    - {node['name']} ({node['type']})")
            else:
                print(f"❌ {result['error']}")

        elif args.search:
            if not reasoner.current_node:
                print("Error: Must focus on a node first")
            else:
                matches = reasoner.search_local(args.search)
                print(f"\nFound {len(matches)} matches in current view:")
                for match in matches:
                    print(f"  - {match['name']} (distance: {match['distance']})")

    finally:
        reasoner.close()


if __name__ == "__main__":
    exit(main())
