"""Deterministic, renderer-neutral graph-view projections."""
from __future__ import annotations

from collections import Counter, defaultdict
import hashlib
import math
from pathlib import Path
import sqlite3
from typing import Any

from .contracts import ServiceError

GRAPH_VIEW_SCHEMA = "node-ai-graph-view-v1"


def _row_node(row: sqlite3.Row, degree: int = 0, *, distance: int | None = None) -> dict[str, Any]:
    metrics: dict[str, Any] = {"degree": int(degree)}
    if distance is not None:
        metrics["distance"] = int(distance)
    return {
        "id": row["id"],
        "name": row["name"],
        "type": row["type"],
        "description": row["description"][:1200],
        "group": row["type"],
        "metrics": metrics,
        "citation": {
            "source_id": row["source_id"],
            "line_start": row["source_line_start"],
            "line_end": row["source_line_end"],
        },
        "aggregate": False,
    }


def _degrees(conn: sqlite3.Connection) -> dict[str, int]:
    return {
        row["node_id"]: int(row["degree"])
        for row in conn.execute(
            "SELECT node_id,COUNT(*) AS degree FROM ("
            "SELECT source AS node_id FROM edges UNION ALL SELECT target AS node_id FROM edges"
            ") GROUP BY node_id"
        )
    }


def _resolve_center(conn: sqlite3.Connection, value: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT DISTINCT n.* FROM nodes n LEFT JOIN aliases a ON a.node_id=n.id "
        "WHERE lower(n.id)=lower(?) OR lower(n.name)=lower(?) OR lower(a.alias)=lower(?) "
        "ORDER BY CASE WHEN lower(n.id)=lower(?) THEN 0 WHEN lower(n.name)=lower(?) THEN 1 ELSE 2 END,n.id LIMIT 1",
        (value, value, value, value, value),
    ).fetchone()
    if not row:
        raise ServiceError("CODEX_VISUALIZATION_CENTER_NOT_FOUND", "No Codex record matches the visualization center.", 2)
    return row


def _overview_nodes(conn: sqlite3.Connection, limit: int, degrees: dict[str, int]) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM nodes ORDER BY type,name,id"
    ).fetchall()
    rows = sorted(rows, key=lambda row: (-degrees.get(row["id"], 0), row["type"], row["name"], row["id"]))[:limit]
    return [_row_node(row, degrees.get(row["id"], 0)) for row in rows]


def _neighborhood_nodes(
    conn: sqlite3.Connection, center: str, depth: int, limit: int, degrees: dict[str, int]
) -> tuple[list[dict[str, Any]], str]:
    root = _resolve_center(conn, center)
    root_id = root["id"]
    distances = {root_id: 0}
    frontier = [root_id]
    for distance in range(1, depth + 1):
        candidates: set[str] = set()
        for node_id in frontier:
            for edge in conn.execute(
                "SELECT source,target,edge_type,id FROM edges WHERE source=? OR target=? "
                "ORDER BY edge_type,source,target,id",
                (node_id, node_id),
            ):
                candidates.add(edge["target"] if edge["source"] == node_id else edge["source"])
        ranked = sorted(
            (node_id for node_id in candidates if node_id not in distances),
            key=lambda node_id: (-degrees.get(node_id, 0), node_id),
        )
        available = limit - len(distances)
        if available <= 0:
            break
        frontier = ranked[:available]
        for node_id in frontier:
            distances[node_id] = distance
        if not frontier:
            break
    rows = {
        row["id"]: row
        for row in conn.execute("SELECT * FROM nodes ORDER BY id")
        if row["id"] in distances
    }
    ordered = sorted(distances, key=lambda node_id: (distances[node_id], -degrees.get(node_id, 0), node_id))
    return [
        _row_node(rows[node_id], degrees.get(node_id, 0), distance=distances[node_id])
        for node_id in ordered
    ], root_id


def _cluster_projection(
    conn: sqlite3.Connection, limit: int, edge_limit: int
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int, int]:
    counts = [
        (row["type"], int(row["count"]))
        for row in conn.execute("SELECT type,COUNT(*) AS count FROM nodes GROUP BY type ORDER BY count DESC,type")
    ][:limit]
    retained = {kind for kind, _ in counts}
    nodes = [
        {
            "id": f"cluster:{kind}",
            "name": f"{kind} · {count}",
            "type": "cluster",
            "description": f"Aggregate of {count} {kind} nodes. Generate an overview or neighborhood to inspect records.",
            "group": kind,
            "metrics": {"members": count, "degree": 0},
            "citation": None,
            "aggregate": True,
        }
        for kind, count in counts
    ]
    aggregate: Counter[tuple[str, str, str]] = Counter()
    for row in conn.execute(
        "SELECT s.type AS source_type,t.type AS target_type,e.edge_type "
        "FROM edges e JOIN nodes s ON s.id=e.source JOIN nodes t ON t.id=e.target"
    ):
        if row["source_type"] in retained and row["target_type"] in retained:
            aggregate[(row["source_type"], row["target_type"], row["edge_type"])] += 1
    ranked = sorted(aggregate.items(), key=lambda item: (-item[1], *item[0]))
    edges = []
    for (source_type, target_type, edge_type), count in ranked[:edge_limit]:
        raw = f"{source_type}\0{target_type}\0{edge_type}"
        edges.append({
            "id": "aggregate:" + hashlib.sha256(raw.encode()).hexdigest()[:20],
            "source": f"cluster:{source_type}",
            "target": f"cluster:{target_type}",
            "type": edge_type,
            "weight": float(count),
            "count": count,
            "source_id": None,
            "aggregate": True,
        })
    node_degree: Counter[str] = Counter()
    for edge in edges:
        node_degree[edge["source"]] += edge["count"]
        node_degree[edge["target"]] += edge["count"]
    for node in nodes:
        node["metrics"]["degree"] = node_degree[node["id"]]
    return nodes, edges, sum(aggregate.values()), len(aggregate)


def _induced_edges(conn: sqlite3.Connection, node_ids: set[str], limit: int) -> tuple[list[dict[str, Any]], int]:
    candidates = []
    for row in conn.execute("SELECT id,source,target,edge_type,weight,source_id FROM edges ORDER BY id"):
        if row["source"] in node_ids and row["target"] in node_ids:
            candidates.append({
                "id": row["id"],
                "source": row["source"],
                "target": row["target"],
                "type": row["edge_type"],
                "weight": float(row["weight"]),
                "count": 1,
                "source_id": row["source_id"],
                "aggregate": False,
            })
    candidates.sort(key=lambda edge: (-edge["weight"], edge["type"], edge["source"], edge["target"], edge["id"]))
    return candidates[:limit], len(candidates)


def _layout(nodes: list[dict[str, Any]], scope: str, profile: str) -> None:
    if not nodes:
        return
    if scope == "clusters":
        radius = max(180.0, 42.0 * len(nodes))
        for index, node in enumerate(nodes):
            angle = (2 * math.pi * index / len(nodes)) - math.pi / 2
            node["position"] = {"x": round(radius * math.cos(angle), 3), "y": round(radius * math.sin(angle), 3)}
        return
    if scope == "neighborhood":
        rings: dict[int, list[dict[str, Any]]] = defaultdict(list)
        for node in nodes:
            rings[int(node["metrics"].get("distance", 0))].append(node)
        for distance, items in sorted(rings.items()):
            if distance == 0:
                items[0]["position"] = {"x": 0.0, "y": 0.0}
                continue
            radius = 210.0 * distance
            for index, node in enumerate(items):
                angle = (2 * math.pi * index / len(items)) - math.pi / 2
                node["position"] = {"x": round(radius * math.cos(angle), 3), "y": round(radius * math.sin(angle), 3)}
        return
    if profile == "radial":
        for index, node in enumerate(nodes):
            angle = index * 2.399963229728653
            radius = 42.0 * math.sqrt(index)
            node["position"] = {
                "x": round(radius * math.cos(angle), 3),
                "y": round(radius * math.sin(angle), 3),
            }
        return
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for node in nodes:
        groups[node["group"]].append(node)
    group_names = sorted(groups)
    orbit = max(320.0, 125.0 * len(group_names))
    for group_index, group in enumerate(group_names):
        angle = (2 * math.pi * group_index / max(1, len(group_names))) - math.pi / 2
        center_x, center_y = orbit * math.cos(angle), orbit * math.sin(angle)
        for index, node in enumerate(groups[group]):
            theta = index * 2.399963229728653
            radius = 34.0 * math.sqrt(index)
            node["position"] = {
                "x": round(center_x + radius * math.cos(theta), 3),
                "y": round(center_y + radius * math.sin(theta), 3),
            }


def _layout_3d_neighborhood(nodes: list[dict[str, Any]]) -> None:
    """Assign stable spherical hop shells without implying semantic distance."""
    rings: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for node in nodes:
        rings[int(node["metrics"].get("distance", 0))].append(node)
    golden_angle = math.pi * (3.0 - math.sqrt(5.0))
    for distance, items in sorted(rings.items()):
        if distance == 0:
            items[0]["position"] = {"x": 0.0, "y": 0.0, "z": 0.0}
            continue
        radius = 210.0 * distance
        for index, node in enumerate(items):
            if len(items) == 1:
                x, y, z = radius, 0.0, 0.0
            else:
                z = radius * (1.0 - 2.0 * (index + 0.5) / len(items))
                planar_radius = math.sqrt(max(0.0, radius * radius - z * z))
                theta = index * golden_angle
                x = planar_radius * math.cos(theta)
                y = planar_radius * math.sin(theta)
            node["position"] = {"x": round(x, 3), "y": round(y, 3), "z": round(z, 3)}


def build_codex_graph_view(
    conn: sqlite3.Connection,
    path: Path,
    *,
    scope: str = "overview",
    center: str | None = None,
    depth: int = 1,
    node_limit: int = 1500,
    edge_limit: int = 5000,
    layout: str = "semantic",
    dimensions: int = 2,
) -> dict[str, Any]:
    if scope not in {"overview", "clusters", "neighborhood"}:
        raise ServiceError("INVALID_ARGUMENT", "Visualization scope must be overview, clusters, or neighborhood.", 2)
    if not 1 <= node_limit <= 5000:
        raise ServiceError("INVALID_LIMIT", "Visualization node limit must be between 1 and 5000.", 2)
    if not 1 <= edge_limit <= 20000:
        raise ServiceError("INVALID_LIMIT", "Visualization edge limit must be between 1 and 20000.", 2)
    if not 1 <= depth <= 3:
        raise ServiceError("INVALID_ARGUMENT", "Visualization depth must be between 1 and 3.", 2)
    if layout not in {"semantic", "radial"}:
        raise ServiceError("INVALID_ARGUMENT", "Visualization layout must be semantic or radial.", 2)
    if dimensions not in {2, 3}:
        raise ServiceError("INVALID_ARGUMENT", "Visualization dimensions must be 2 or 3.", 2)
    if dimensions == 3 and scope != "neighborhood":
        raise ServiceError("CODEX_3D_REQUIRES_NEIGHBORHOOD", "3D visualization requires a bounded neighborhood center.", 2)
    if dimensions == 3 and layout != "semantic":
        raise ServiceError("INVALID_ARGUMENT", "3D visualization uses the deterministic spatial neighborhood layout.", 2)
    if scope == "neighborhood" and not center:
        raise ServiceError("INVALID_ARGUMENT", "Neighborhood visualization requires --center or positional text.", 2)

    metadata = dict(conn.execute("SELECT key,value FROM metadata ORDER BY key"))
    total_nodes = int(conn.execute("SELECT COUNT(*) FROM nodes").fetchone()[0])
    total_edges = int(conn.execute("SELECT COUNT(*) FROM edges").fetchone()[0])
    degrees = _degrees(conn)
    resolved_center = None
    eligible_edge_groups: int | None = None
    if scope == "clusters":
        nodes, edges, selected_edge_total, eligible_edge_groups = _cluster_projection(
            conn, node_limit, edge_limit
        )
        represented_nodes = sum(node["metrics"]["members"] for node in nodes)
        represented_edges = sum(edge["count"] for edge in edges)
        recipe = "type-aggregate-count-desc/v1"
    else:
        if scope == "neighborhood":
            nodes, resolved_center = _neighborhood_nodes(conn, center or "", depth, node_limit, degrees)
            recipe = "exact-center+bounded-bfs+degree-tiebreak/v1"
        else:
            nodes = _overview_nodes(conn, node_limit, degrees)
            recipe = "degree-desc+type-name-id/v1"
        edges, selected_edge_total = _induced_edges(conn, {node["id"] for node in nodes}, edge_limit)
        represented_nodes = len(nodes)
        represented_edges = len(edges)
    if dimensions == 3:
        _layout_3d_neighborhood(nodes)
    else:
        _layout(nodes, scope, layout)

    node_types = Counter(node["type"] for node in nodes)
    edge_types = Counter(edge["type"] for edge in edges)
    groups = Counter(node["group"] for node in nodes)
    omitted_eligible_edges = max(0, selected_edge_total - represented_edges)
    truncated = represented_nodes < total_nodes or represented_edges < total_edges
    return {
        "schema_version": GRAPH_VIEW_SCHEMA,
        "graph": {
            "title": "Codex knowledge graph",
            "source_uri": path.resolve().as_uri(),
            "database_schema": metadata.get("schema_version"),
            "database_digest": metadata.get("logical_digest"),
        },
        "scope": {
            "kind": scope,
            "center": resolved_center,
            "requested_center": center,
            "depth": depth if scope == "neighborhood" else None,
            "selection_recipe": recipe,
            "node_limit": node_limit,
            "edge_limit": edge_limit,
        },
        "layout": (
            {"profile": "spatial-neighborhood", "coordinates": "deterministic-server-side-3d-v1", "dimensions": 3}
            if dimensions == 3 else
            {"profile": layout, "coordinates": "deterministic-server-side-v1"}
        ),
        "stats": {
            "total_nodes": total_nodes,
            "total_edges": total_edges,
            "included_nodes": len(nodes),
            "included_edges": len(edges),
            "represented_nodes": represented_nodes,
            "represented_edges": represented_edges,
            "eligible_edges": selected_edge_total,
            "eligible_edge_groups": eligible_edge_groups,
            "omitted_nodes": max(0, total_nodes - represented_nodes),
            "omitted_edges": max(0, total_edges - represented_edges),
            "omitted_eligible_edges": omitted_eligible_edges,
            "omitted_edge_groups": (
                max(0, eligible_edge_groups - len(edges)) if eligible_edge_groups is not None else None
            ),
            "truncated": truncated,
        },
        "facets": {
            "node_types": dict(sorted(node_types.items())),
            "edge_types": dict(sorted(edge_types.items())),
            "groups": dict(sorted(groups.items())),
        },
        "nodes": nodes,
        "edges": edges,
        "proof_limit": "A deterministic bounded projection for exploration. Spatial proximity is a layout choice and does not establish semantic similarity or truth.",
    }
