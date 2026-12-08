"""
Traverse Command Module - Graph multi-hop traversal for Node AI REPL

Implements graph traversal operations:
- Single-hop: Direct neighbors
- Multi-hop: Follow relationships through depth
- Filtered: By edge type or node type
- Bidirectional: Incoming or outgoing edges

Usage (from REPL):
    traverse prompt_caching --via requires
    traverse auth_oauth --via enables --depth 2
    traverse "Prompt Caching" --incoming --depth 1
"""

import sqlite3
from typing import List, Dict, Optional, Set, Tuple
from collections import deque
from pathlib import Path
from repl.graph_access import open_graph_connection


class TraverseCommand:
    """
    Graph traversal command for Node AI REPL.

    Supports:
    - Single-hop and multi-hop traversal
    - Edge type filtering
    - Node type filtering
    - Bidirectional traversal (incoming/outgoing)
    - Cycle detection
    """

    def __init__(self, db_path: str):
        """
        Initialize traverse command.

        Args:
            db_path: Path to unified-kg.db
        """
        self.db_path = db_path
        self.conn = open_graph_connection(db_path)
        self.conn.row_factory = sqlite3.Row
        self.cursor = self.conn.cursor()

    def traverse(
        self,
        start_node: str,
        edge_type: Optional[str] = None,
        depth: int = 1,
        direction: str = 'outgoing',
        node_type_filter: Optional[str] = None
    ) -> Dict:
        """
        Traverse the graph from a starting node.

        Args:
            start_node: Starting node ID or name
            edge_type: Filter by edge type (e.g., 'requires', 'enables')
            depth: Maximum traversal depth
            direction: 'outgoing', 'incoming', or 'both'
            node_type_filter: Filter target nodes by type

        Returns:
            Dict with traversal results: nodes visited, edges traversed, paths
        """
        if direction not in ('outgoing', 'incoming', 'both'):
            raise ValueError('direction must be outgoing, incoming, or both')
        if depth < 0:
            raise ValueError('depth must be nonnegative')
        # Find starting node
        start_node_data = self._find_node(start_node)
        if not start_node_data:
            return {
                'error': f"Starting node not found: {start_node}",
                'nodes': [],
                'edges': [],
                'paths': []
            }

        start_id = start_node_data['id']

        # Perform BFS traversal
        visited_nodes = {}
        visited_edges = []
        paths = []

        # Queue: (node_id, current_depth, path)
        queue = deque([(start_id, 0, [start_id])])
        visited_ids = {start_id}

        while queue:
            current_id, current_depth, path = queue.popleft()

            # Stop if we've reached max depth
            if current_depth >= depth:
                continue

            # Get neighbors based on direction
            neighbors = self._get_neighbors(
                current_id,
                edge_type,
                direction,
                node_type_filter
            )

            for neighbor in neighbors:
                neighbor_id = neighbor['node_id']
                edge_data = {
                    'from': neighbor['edge_from'],
                    'to': neighbor['edge_to'],
                    'type': neighbor['edge_type'],
                    'weight': neighbor.get('weight', 1.0)
                }

                # Record edge
                visited_edges.append(edge_data)

                # Add node if not visited
                if neighbor_id not in visited_ids:
                    visited_ids.add(neighbor_id)
                    visited_nodes[neighbor_id] = {
                        'id': neighbor_id,
                        'name': neighbor['name'],
                        'type': neighbor['node_type'],
                        'description': neighbor.get('description', ''),
                        'depth': current_depth + 1
                    }

                    # Add to queue for further traversal
                    new_path = path + [neighbor_id]
                    queue.append((neighbor_id, current_depth + 1, new_path))

                    # Record path
                    paths.append({
                        'path': new_path,
                        'length': len(new_path),
                        'depth': current_depth + 1
                    })

        # Include starting node in results
        visited_nodes[start_id] = {
            'id': start_id,
            'name': start_node_data['name'],
            'type': start_node_data['type'],
            'description': start_node_data.get('description', ''),
            'depth': 0
        }

        return {
            'start_node': start_node_data,
            'nodes': list(visited_nodes.values()),
            'edges': visited_edges,
            'paths': paths,
            'stats': {
                'nodes_visited': len(visited_nodes),
                'edges_traversed': len(visited_edges),
                'max_depth_reached': max([n['depth'] for n in visited_nodes.values()]) if visited_nodes else 0,
                'paths_found': len(paths)
            }
        }

    def _find_node(self, identifier: str) -> Optional[Dict]:
        """
        Find a node by ID or name.

        Args:
            identifier: Node ID or name

        Returns:
            Node dict or None
        """
        # Try exact ID match first
        query = "SELECT * FROM nodes WHERE id = ?"
        self.cursor.execute(query, (identifier,))
        row = self.cursor.fetchone()

        if row:
            return dict(row)

        # Try exact name match
        query = "SELECT * FROM nodes WHERE name = ?"
        self.cursor.execute(query, (identifier,))
        row = self.cursor.fetchone()

        if row:
            return dict(row)

        # Try case-insensitive name match
        query = "SELECT * FROM nodes WHERE LOWER(name) = LOWER(?)"
        self.cursor.execute(query, (identifier,))
        row = self.cursor.fetchone()

        if row:
            return dict(row)

        # Try partial match
        query = "SELECT * FROM nodes WHERE LOWER(name) LIKE LOWER(?) LIMIT 1"
        search_pattern = f"%{identifier}%"
        self.cursor.execute(query, (search_pattern,))
        row = self.cursor.fetchone()

        if row:
            return dict(row)

        return None

    def _get_neighbors(
        self,
        node_id: str,
        edge_type: Optional[str],
        direction: str,
        node_type_filter: Optional[str]
    ) -> List[Dict]:
        """
        Get neighboring nodes based on direction and filters.

        Args:
            node_id: Current node ID
            edge_type: Filter by edge type
            direction: 'outgoing', 'incoming', or 'both'
            node_type_filter: Filter by node type

        Returns:
            List of neighbor dicts with edge info
        """
        neighbors = []

        if direction in ['outgoing', 'both']:
            neighbors.extend(self._get_outgoing_neighbors(node_id, edge_type, node_type_filter))

        if direction in ['incoming', 'both']:
            neighbors.extend(self._get_incoming_neighbors(node_id, edge_type, node_type_filter))

        return neighbors

    def _get_outgoing_neighbors(
        self,
        node_id: str,
        edge_type: Optional[str],
        node_type_filter: Optional[str]
    ) -> List[Dict]:
        """Get outgoing neighbors."""
        if edge_type and node_type_filter:
            query = """
                SELECT e.to_node as node_id, e.type as edge_type, e.weight, e.from_node as edge_from, e.to_node as edge_to,
                       n.name, n.type as node_type, n.description
                FROM edges e
                JOIN nodes n ON e.to_node = n.id
                WHERE e.from_node = ? AND e.type = ? AND n.type = ?
            """
            self.cursor.execute(query, (node_id, edge_type, node_type_filter))
        elif edge_type:
            query = """
                SELECT e.to_node as node_id, e.type as edge_type, e.weight, e.from_node as edge_from, e.to_node as edge_to,
                       n.name, n.type as node_type, n.description
                FROM edges e
                JOIN nodes n ON e.to_node = n.id
                WHERE e.from_node = ? AND e.type = ?
            """
            self.cursor.execute(query, (node_id, edge_type))
        elif node_type_filter:
            query = """
                SELECT e.to_node as node_id, e.type as edge_type, e.weight, e.from_node as edge_from, e.to_node as edge_to,
                       n.name, n.type as node_type, n.description
                FROM edges e
                JOIN nodes n ON e.to_node = n.id
                WHERE e.from_node = ? AND n.type = ?
            """
            self.cursor.execute(query, (node_id, node_type_filter))
        else:
            query = """
                SELECT e.to_node as node_id, e.type as edge_type, e.weight, e.from_node as edge_from, e.to_node as edge_to,
                       n.name, n.type as node_type, n.description
                FROM edges e
                JOIN nodes n ON e.to_node = n.id
                WHERE e.from_node = ?
            """
            self.cursor.execute(query, (node_id,))

        return [dict(row) for row in self.cursor.fetchall()]

    def _get_incoming_neighbors(
        self,
        node_id: str,
        edge_type: Optional[str],
        node_type_filter: Optional[str]
    ) -> List[Dict]:
        """Get incoming neighbors."""
        if edge_type and node_type_filter:
            query = """
                SELECT e.from_node as node_id, e.type as edge_type, e.weight, e.from_node as edge_from, e.to_node as edge_to,
                       n.name, n.type as node_type, n.description
                FROM edges e
                JOIN nodes n ON e.from_node = n.id
                WHERE e.to_node = ? AND e.type = ? AND n.type = ?
            """
            self.cursor.execute(query, (node_id, edge_type, node_type_filter))
        elif edge_type:
            query = """
                SELECT e.from_node as node_id, e.type as edge_type, e.weight, e.from_node as edge_from, e.to_node as edge_to,
                       n.name, n.type as node_type, n.description
                FROM edges e
                JOIN nodes n ON e.from_node = n.id
                WHERE e.to_node = ? AND e.type = ?
            """
            self.cursor.execute(query, (node_id, edge_type))
        elif node_type_filter:
            query = """
                SELECT e.from_node as node_id, e.type as edge_type, e.weight, e.from_node as edge_from, e.to_node as edge_to,
                       n.name, n.type as node_type, n.description
                FROM edges e
                JOIN nodes n ON e.from_node = n.id
                WHERE e.to_node = ? AND n.type = ?
            """
            self.cursor.execute(query, (node_id, node_type_filter))
        else:
            query = """
                SELECT e.from_node as node_id, e.type as edge_type, e.weight, e.from_node as edge_from, e.to_node as edge_to,
                       n.name, n.type as node_type, n.description
                FROM edges e
                JOIN nodes n ON e.from_node = n.id
                WHERE e.to_node = ?
            """
            self.cursor.execute(query, (node_id,))

        return [dict(row) for row in self.cursor.fetchall()]

    def close(self):
        """Close database connection."""
        if self.conn:
            self.conn.close()


# Helper function for REPL integration
def execute_traverse(
    db_path: str,
    start_node: str,
    edge_type: Optional[str] = None,
    depth: int = 1,
    direction: str = 'outgoing',
    node_type_filter: Optional[str] = None
) -> Dict:
    """
    Execute a graph traversal (convenience wrapper for REPL).

    Args:
        db_path: Path to unified-kg.db
        start_node: Starting node ID or name
        edge_type: Filter by edge type
        depth: Maximum traversal depth
        direction: 'outgoing', 'incoming', or 'both'
        node_type_filter: Filter target nodes by type

    Returns:
        Traversal results dict
    """
    traverse_cmd = TraverseCommand(db_path)
    try:
        results = traverse_cmd.traverse(
            start_node,
            edge_type,
            depth,
            direction,
            node_type_filter
        )
        return results
    finally:
        traverse_cmd.close()
