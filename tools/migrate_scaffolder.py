#!/usr/bin/env python3
"""
Scaffolder Knowledge Graph Migration Script
Migrates knowledge_graph.yaml from Scaffolder system to unified-kg.db

Creates Dimension 4: source_kg='scaffolder'
"""

import sqlite3
import yaml
import json
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Any, Optional

# Paths
SCAFFOLDER_YAML = Path("/storage/emulated/0/Download/full-original-system/scaffolder/knowledge_graph/knowledge_graph/knowledge_graph.yaml")
UNIFIED_DB = Path("/storage/emulated/0/Download/synthesis-rules/flags/unified-kg.db")

# Node type mapping
NODE_TYPE_MAP = {
    'template_openapi': 'OpenAPI Template',
    'template_frontend': 'Frontend Template',
    'feature': 'Feature',
    'use_case': 'Use Case'
}

# Edge type mapping
EDGE_TYPE_MAP = {
    'compatible_with': 'compatible_with',
    'enhances': 'enhances',
    'part_of': 'part_of',
    'recommends': 'recommends',
    'requires': 'requires',
    'implements': 'implements'  # For feature → template relationships
}


def load_yaml(yaml_path: Path) -> Dict[str, Any]:
    """Load and parse the YAML knowledge graph"""
    print(f"Loading YAML from {yaml_path}")
    with open(yaml_path, 'r') as f:
        data = yaml.safe_load(f)
    return data['knowledge_graph']


def connect_db(db_path: Path) -> sqlite3.Connection:
    """Connect to unified-kg.db"""
    print(f"Connecting to {db_path}")
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def extract_nodes(kg_data: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Extract all nodes from YAML structure"""
    nodes = []

    for node_type_key, node_list in kg_data['nodes'].items():
        node_type = NODE_TYPE_MAP.get(node_type_key, node_type_key)

        for node in node_list:
            nodes.append({
                'id': node['id'],
                'name': node['name'],
                'type': node_type,
                'description': node.get('description', ''),
                'metadata': node.get('metadata', {})
            })

    print(f"Extracted {len(nodes)} nodes")
    return nodes


def resolve_node_id(name: str, nodes: List[Dict[str, Any]]) -> Optional[str]:
    """Resolve a node name to its full ID by searching through nodes"""
    for node in nodes:
        if node['name'] == name:
            return node['id']
    return None


def extract_relationships(kg_data: Dict[str, Any], nodes: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Extract all relationships (edges) from YAML structure"""
    edges = []

    for edge_type_key, edge_list in kg_data.get('relationships', {}).items():
        edge_type = EDGE_TYPE_MAP.get(edge_type_key, edge_type_key)

        for edge in edge_list:
            # Resolve source/target names to full node IDs
            from_node_id = resolve_node_id(edge['source'], nodes)
            to_node_id = resolve_node_id(edge['target'], nodes)

            if not from_node_id or not to_node_id:
                print(f"Warning: Could not resolve edge {edge['source']} -> {edge['target']}")
                continue

            edges.append({
                'from_node': from_node_id,
                'to_node': to_node_id,
                'type': edge_type,  # Use 'type' not 'relationship'
                'weight': edge.get('confidence', 1.0),
                'metadata': {'reason': edge.get('reason', '')}
            })

    print(f"Extracted {len(edges)} relationship edges")
    return edges


def extract_feature_implementations(kg_data: Dict[str, Any], nodes: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Extract feature → template 'implements' edges"""
    edges = []

    for feature_name, feature_data in kg_data.get('features', {}).items():
        # Resolve feature ID
        feature_id = resolve_node_id(feature_name, nodes)
        if not feature_id:
            print(f"Warning: Feature '{feature_name}' not found")
            continue

        for template_name in feature_data.get('implemented_by', []):
            # Resolve template ID
            template_id = resolve_node_id(template_name, nodes)
            if not template_id:
                print(f"Warning: Template '{template_name}' not found")
                continue

            edges.append({
                'from_node': template_id,
                'to_node': feature_id,
                'type': 'implements',  # Use 'type' not 'relationship'
                'weight': 1.0,
                'metadata': {'category': feature_data.get('category', '')}
            })

    print(f"Extracted {len(edges)} feature implementation edges")
    return edges


def insert_nodes(conn: sqlite3.Connection, nodes: List[Dict[str, Any]], source_kg: str = 'scaffolder'):
    """Insert nodes into unified-kg.db"""
    cursor = conn.cursor()

    inserted = 0
    skipped = 0

    for node in nodes:
        # Check if node already exists
        cursor.execute("SELECT id FROM nodes WHERE id = ?", (node['id'],))
        if cursor.fetchone():
            skipped += 1
            continue

        # Insert node
        try:
            cursor.execute("""
                INSERT INTO nodes (id, name, type, description, metadata, source_kg)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                node['id'],
                node['name'],
                node['type'],
                node['description'],
                json.dumps(node['metadata']),
                source_kg
            ))
            inserted += 1
        except sqlite3.Error as e:
            print(f"Error inserting node {node['id']}: {e}")

    conn.commit()
    print(f"Inserted {inserted} nodes, skipped {skipped} duplicates")
    return inserted, skipped


def insert_edges(conn: sqlite3.Connection, edges: List[Dict[str, Any]]):
    """Insert edges into unified-kg.db"""
    cursor = conn.cursor()

    inserted = 0
    skipped = 0
    errors = 0

    for edge in edges:
        # Check if both nodes exist
        cursor.execute("SELECT id FROM nodes WHERE id = ?", (edge['from_node'],))
        if not cursor.fetchone():
            print(f"Warning: from_node '{edge['from_node']}' not found, skipping edge")
            errors += 1
            continue

        cursor.execute("SELECT id FROM nodes WHERE id = ?", (edge['to_node'],))
        if not cursor.fetchone():
            print(f"Warning: to_node '{edge['to_node']}' not found, skipping edge")
            errors += 1
            continue

        # Check if edge already exists
        cursor.execute("""
            SELECT id FROM edges
            WHERE from_node = ? AND to_node = ? AND type = ?
        """, (edge['from_node'], edge['to_node'], edge['type']))

        if cursor.fetchone():
            skipped += 1
            continue

        # Insert edge
        try:
            cursor.execute("""
                INSERT INTO edges (from_node, to_node, type, weight, source_kg)
                VALUES (?, ?, ?, ?, ?)
            """, (
                edge['from_node'],
                edge['to_node'],
                edge['type'],
                edge.get('weight', 1.0),
                'scaffolder'  # Track edge origin
            ))
            inserted += 1
        except sqlite3.Error as e:
            print(f"Error inserting edge {edge['from_node']} -> {edge['to_node']}: {e}")
            errors += 1

    conn.commit()
    print(f"Inserted {inserted} edges, skipped {skipped} duplicates, {errors} errors")
    return inserted, skipped, errors


def validate_migration(conn: sqlite3.Connection):
    """Validate the migration by querying dimensional statistics"""
    cursor = conn.cursor()

    print("\n" + "="*60)
    print("MIGRATION VALIDATION")
    print("="*60)

    # Dimension counts
    cursor.execute("""
        SELECT source_kg AS dimension,
               COUNT(*) AS nodes,
               ROUND(COUNT(*) * 100.0 / (SELECT COUNT(*) FROM nodes), 1) AS percentage
        FROM nodes
        GROUP BY source_kg
        ORDER BY nodes DESC
    """)

    print("\nDimensional Structure:")
    print("-" * 60)
    dimensions = cursor.fetchall()
    for row in dimensions:
        bar_length = int(row['percentage'] / 2.5)
        bar = "█" * bar_length
        print(f"{row['dimension']:20s} {row['percentage']:5.1f}% [{bar}] ({row['nodes']} nodes)")

    print(f"\nTotal Dimensions: {len(dimensions)}")

    # Cross-dimensional edges
    cursor.execute("""
        SELECT COUNT(*) AS cross_edges FROM edges e
        JOIN nodes n1 ON e.from_node = n1.id
        JOIN nodes n2 ON e.to_node = n2.id
        WHERE n1.source_kg != n2.source_kg
    """)

    cross_edges = cursor.fetchone()['cross_edges']
    print(f"Cross-Dimensional Projections: {cross_edges} edges")

    # Scaffolder node types
    cursor.execute("""
        SELECT type, COUNT(*) AS count
        FROM nodes
        WHERE source_kg = 'scaffolder'
        GROUP BY type
        ORDER BY count DESC
    """)

    print("\nScaffolder Node Types:")
    print("-" * 60)
    for row in cursor.fetchall():
        print(f"  {row['type']:25s} {row['count']:3d} nodes")

    # Scaffolder edge types
    cursor.execute("""
        SELECT e.type, COUNT(*) AS count
        FROM edges e
        JOIN nodes n1 ON e.from_node = n1.id
        WHERE n1.source_kg = 'scaffolder'
        GROUP BY e.type
        ORDER BY count DESC
    """)

    print("\nScaffolder Edge Types:")
    print("-" * 60)
    for row in cursor.fetchall():
        print(f"  {row['type']:25s} {row['count']:3d} edges")

    print("="*60 + "\n")


def main():
    """Main migration workflow"""
    print("\n" + "="*60)
    print("SCAFFOLDER KNOWLEDGE GRAPH MIGRATION")
    print("="*60 + "\n")

    # 1. Load YAML
    kg_data = load_yaml(SCAFFOLDER_YAML)

    # 2. Connect to database
    conn = connect_db(UNIFIED_DB)

    # 3. Extract data
    nodes = extract_nodes(kg_data)
    relationship_edges = extract_relationships(kg_data, nodes)
    feature_edges = extract_feature_implementations(kg_data, nodes)
    all_edges = relationship_edges + feature_edges

    # 4. Insert nodes
    print("\nInserting nodes...")
    nodes_inserted, nodes_skipped = insert_nodes(conn, nodes, source_kg='scaffolder')

    # 5. Insert edges
    print("\nInserting edges...")
    edges_inserted, edges_skipped, edges_errors = insert_edges(conn, all_edges)

    # 6. Validate
    validate_migration(conn)

    # 7. Summary
    print("MIGRATION SUMMARY")
    print("-" * 60)
    print(f"Nodes inserted:  {nodes_inserted}")
    print(f"Nodes skipped:   {nodes_skipped}")
    print(f"Edges inserted:  {edges_inserted}")
    print(f"Edges skipped:   {edges_skipped}")
    print(f"Edges errors:    {edges_errors}")
    print(f"Status:          {'✓ SUCCESS' if nodes_inserted > 0 else '✗ FAILED'}")
    print("="*60 + "\n")

    conn.close()


if __name__ == "__main__":
    main()
