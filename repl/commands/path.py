"""
Path Command - Find shortest path between two nodes

Uses networkx shortest_path algorithm to find connections
between nodes in the unified knowledge graph.

Usage:
    path <from_node> <to_node> [--weighted]

Examples:
    path prompt_caching cost_optimization
    path "Prompt Caching" "Cost Optimization"
    path auth_oauth session_management --weighted

Performance: <50ms for path finding on 2K node graph
"""

import sqlite3
import networkx as nx
from pathlib import Path
from repl.graph_access import open_graph_connection
from typing import Optional, List, Dict, Any, Tuple


def load_graph_from_db(db_path: Path) -> nx.MultiDiGraph:
    """
    Load graph structure from database.

    Returns:
        NetworkX directed graph with nodes and edges
    """
    G = nx.MultiDiGraph()

    conn = open_graph_connection(db_path)
    cursor = conn.cursor()

    # Load nodes
    cursor.execute("""
        SELECT id, name, type, description
        FROM nodes
    """)

    for row in cursor.fetchall():
        node_id, name, node_type, description = row
        G.add_node(node_id, name=name, type=node_type, description=description)

    # Load edges
    cursor.execute("""
        SELECT from_node, to_node, type, weight
        FROM edges
    """)

    for row in cursor.fetchall():
        from_node, to_node, edge_type, weight = row
        G.add_edge(from_node, to_node, relationship=edge_type, weight=weight)

    conn.close()
    return G


def find_node_id(db_path: Path, query: str) -> Optional[str]:
    """
    Find node ID by name or partial match.

    Args:
        db_path: Path to database
        query: Node name or partial name

    Returns:
        Node ID if found, None otherwise
    """
    conn = open_graph_connection(db_path)
    cursor = conn.cursor()

    # Try exact match first (case-insensitive)
    cursor.execute("""
        SELECT id, name
        FROM nodes
        WHERE LOWER(name) = LOWER(?)
           OR LOWER(REPLACE(name, ' ', '_')) = LOWER(?)
           OR id = ?
        LIMIT 1
    """, (query, query, query))

    result = cursor.fetchone()
    if result:
        conn.close()
        return result[0]

    # Try partial match
    cursor.execute("""
        SELECT id, name
        FROM nodes
        WHERE LOWER(name) LIKE LOWER(?)
           OR LOWER(id) LIKE LOWER(?)
        ORDER BY LENGTH(name)
        LIMIT 1
    """, (f"%{query}%", f"%{query}%"))

    result = cursor.fetchone()
    conn.close()

    return result[0] if result else None


def get_node_details(db_path: Path, node_id: str) -> Optional[Dict[str, Any]]:
    """
    Get full node details.

    Args:
        db_path: Path to database
        node_id: Node ID

    Returns:
        Dict with node details or None
    """
    conn = open_graph_connection(db_path)
    cursor = conn.cursor()

    cursor.execute("""
        SELECT id, name, type, description, source_kg
        FROM nodes
        WHERE id = ?
    """, (node_id,))

    result = cursor.fetchone()
    conn.close()

    if not result:
        return None

    return {
        'id': result[0],
        'name': result[1],
        'type': result[2],
        'description': result[3] or '',
        'source_kg': result[4] or 'unknown'
    }


def execute_path(
    db_path: Path,
    from_query: str,
    to_query: str,
    weighted: bool = False
) -> Dict[str, Any]:
    """
    Find shortest path between two nodes.

    Args:
        db_path: Path to unified-kg.db
        from_query: Starting node name/ID
        to_query: Target node name/ID
        weighted: Use weighted edges (not implemented yet)

    Returns:
        Dict with path info or error
    """
    if weighted:
        return {'error': 'Weighted path is not supported: source edge weights have no common distance semantics. Use unweighted path.'}
    # Find node IDs
    from_id = find_node_id(db_path, from_query)
    if not from_id:
        return {'error': f"Could not find node: '{from_query}'"}

    to_id = find_node_id(db_path, to_query)
    if not to_id:
        return {'error': f"Could not find node: '{to_query}'"}

    # Get node details
    from_node = get_node_details(db_path, from_id)
    to_node = get_node_details(db_path, to_id)

    if not from_node or not to_node:
        return {'error': "Failed to load node details"}

    # Load graph
    G = load_graph_from_db(db_path)

    # Check if nodes exist in graph
    if from_id not in G:
        return {'error': f"Node '{from_node['name']}' not found in graph"}
    if to_id not in G:
        return {'error': f"Node '{to_node['name']}' not found in graph"}

    # Find shortest path
    try:
        path = nx.shortest_path(G, source=from_id, target=to_id)
        path_length = len(path) - 1  # Number of edges

        # Get details for each node in path
        path_nodes = []
        for node_id in path:
            node_details = get_node_details(db_path, node_id)
            if node_details:
                path_nodes.append(node_details)

        # Get edge relationships
        path_edges = []
        for i in range(len(path) - 1):
            from_n = path[i]
            to_n = path[i + 1]
            edge_data = G.get_edge_data(from_n, to_n)
            relationships = sorted({edge['relationship'] for edge in edge_data.values()}) if edge_data else ['unknown']
            relationship = ' | '.join(relationships)
            path_edges.append({
                'from': from_n,
                'to': to_n,
                'relationship': relationship,
                'relationships': relationships
            })

        return {
            'from_node': from_node,
            'to_node': to_node,
            'path': path,
            'path_length': path_length,
            'path_nodes': path_nodes,
            'path_edges': path_edges,
            'stats': {
                'total_nodes': len(G.nodes()),
                'total_edges': len(G.edges()),
                'path_length': path_length,
                'nodes_in_path': len(path_nodes)
            }
        }

    except nx.NetworkXNoPath:
        # No path exists between nodes
        return {
            'error': f"No path found between '{from_node['name']}' and '{to_node['name']}'",
            'from_node': from_node,
            'to_node': to_node,
            'reason': 'Nodes are in disconnected components'
        }

    except Exception as e:
        return {'error': f"Path finding error: {str(e)}"}


def format_path_description(path_nodes: List[Dict[str, Any]], path_edges: List[Dict[str, Any]]) -> str:
    """
    Format path as readable description.

    Args:
        path_nodes: List of node details
        path_edges: List of edge relationships

    Returns:
        Formatted string describing the path
    """
    if not path_nodes:
        return "No path"

    if len(path_nodes) == 1:
        return f"{path_nodes[0]['name']}"

    parts = []
    for i, node in enumerate(path_nodes):
        parts.append(node['name'])
        if i < len(path_edges):
            edge = path_edges[i]
            parts.append(f" -[{edge['relationship']}]-> ")

    return "".join(parts)
