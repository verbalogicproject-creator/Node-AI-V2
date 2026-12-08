"""Build renderer-neutral node-ai-graph-view-v1 payloads from any active read-only REPL KG."""
from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Optional

from node_ai.graph_view import GRAPH_VIEW_SCHEMA, _layout


def build_active_graph_view(
    db_conn,
    db_path: str | Path,
    *,
    center: Optional[str] = None,
    max_nodes: int = 300,
    max_edges: int = 1200,
) -> dict:
    """Build a bounded deterministic 2D graph-view projection for offline AntV G6 export."""
    total_nodes = int(db_conn.execute("SELECT COUNT(*) FROM nodes").fetchone()[0])
    total_edges = int(db_conn.execute("SELECT COUNT(*) FROM edges").fetchone()[0])

    deg_rows = db_conn.execute(
        "SELECT node_id, COUNT(*) FROM ("
        "SELECT CAST(from_node AS TEXT) AS node_id FROM edges "
        "UNION ALL SELECT CAST(to_node AS TEXT) AS node_id FROM edges"
        ") GROUP BY node_id"
    ).fetchall()
    degrees = {str(r[0]): int(r[1]) for r in deg_rows}

    if center:
        like = f"%{center}%"
        seed_rows = db_conn.execute(
            "SELECT CAST(id AS TEXT) AS id, CAST(name AS TEXT) AS name, "
            "CAST(type AS TEXT) AS type, CAST(description AS TEXT) AS description "
            "FROM nodes WHERE lower(id)=lower(?) OR lower(name)=lower(?) OR name LIKE ? OR description LIKE ? LIMIT ?",
            (center, center, like, like, max_nodes),
        ).fetchall()
    else:
        seed_rows = db_conn.execute(
            "SELECT CAST(id AS TEXT) AS id, CAST(name AS TEXT) AS name, "
            "CAST(type AS TEXT) AS type, CAST(description AS TEXT) AS description FROM nodes"
        ).fetchall()
        seed_rows = sorted(
            seed_rows,
            key=lambda r: (-degrees.get(str(r[0]), 0), str(r[1] or ""), str(r[0])),
        )[:max_nodes]

    db_file = Path(db_path).expanduser().resolve()
    nodes = []
    selected_ids = set()
    for r in seed_rows:
        nid = str(r[0])
        selected_ids.add(nid)
        ntype = str(r[2] or "node")
        nodes.append({
            "id": nid,
            "name": str(r[1] or nid),
            "type": ntype,
            "description": str(r[3] or "")[:1200],
            "group": ntype,
            "metrics": {"degree": degrees.get(nid, 0)},
            "citation": {"source_id": db_file.name, "line_start": None, "line_end": None},
            "aggregate": False,
        })

    edges = []
    if selected_ids:
        all_edges = db_conn.execute(
            "SELECT CAST(from_node AS TEXT), CAST(to_node AS TEXT), CAST(type AS TEXT) FROM edges"
        ).fetchall()
        for idx, (src, dst, etype) in enumerate(all_edges):
            if src in selected_ids and dst in selected_ids:
                edges.append({
                    "id": f"e{idx}",
                    "source": src,
                    "target": dst,
                    "type": str(etype or "related"),
                })
                if len(edges) >= max_edges:
                    break

    scope = "neighborhood" if center else "overview"
    _layout(nodes, scope, "semantic")
    node_types = Counter(n["type"] for n in nodes)
    edge_types = Counter(e["type"] for e in edges)
    groups = Counter(n["group"] for n in nodes)
    return {
        "schema_version": GRAPH_VIEW_SCHEMA,
        "graph": {
            "title": f"{db_file.name} knowledge graph",
            "source_uri": db_file.as_uri(),
            "database_schema": "normalized-repl",
            "database_digest": None,
        },
        "scope": {
            "kind": scope,
            "center": nodes[0]["id"] if (center and nodes) else None,
            "requested_center": center,
            "depth": 1 if center else None,
            "selection_recipe": "degree-desc/v1",
            "node_limit": max_nodes,
            "edge_limit": max_edges,
        },
        "layout": {"profile": "semantic", "coordinates": "deterministic-server-side-v1"},
        "stats": {
            "total_nodes": total_nodes,
            "total_edges": total_edges,
            "included_nodes": len(nodes),
            "included_edges": len(edges),
            "represented_nodes": len(nodes),
            "represented_edges": len(edges),
            "eligible_edges": len(edges),
            "eligible_edge_groups": None,
            "omitted_nodes": max(0, total_nodes - len(nodes)),
            "omitted_edges": max(0, total_edges - len(edges)),
            "omitted_eligible_edges": 0,
            "omitted_edge_groups": None,
            "truncated": len(nodes) < total_nodes or len(edges) < total_edges,
        },
        "facets": {
            "node_types": dict(sorted(node_types.items())),
            "edge_types": dict(sorted(edge_types.items())),
            "groups": dict(sorted(groups.items())),
        },
        "nodes": nodes,
        "edges": edges,
        "proof_limit": "Deterministic bounded offline 2D projection from the active read-only KG.",
    }


def render_ascii_graph(db_conn, db_path: str | Path, last_query_results, *, focus: Optional[str] = None, depth: int = 2):
    """Render terminal ASCII tree using stdlib tools/ascii_graph_viz.py (read-only)."""
    from tools.ascii_graph_viz import ASCIIGraphVisualizer

    viz = ASCIIGraphVisualizer(str(db_path))
    try:
        root_id = focus
        if not root_id and last_query_results:
            root_id = str(last_query_results[0].get("id") or last_query_results[0].get("name") or "")
        if not root_id:
            row = db_conn.execute("SELECT CAST(id AS TEXT) FROM nodes LIMIT 1").fetchone()
            root_id = row[0] if row else None
        if not root_id:
            return None, ""
        return root_id, viz.visualize_tree(root_id, max_depth=max(1, min(depth, 3)), direction="both")
    finally:
        viz.conn.close()
