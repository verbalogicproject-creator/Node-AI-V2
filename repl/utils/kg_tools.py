"""Read-only KG function tool definitions and executors for OpenAI Responses API & MCP."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

MAX_TOOL_OUTPUT_CHARS = 6000

RESPONSES_KG_TOOLS: List[Dict[str, Any]] = [
    {
        "type": "function",
        "name": "kg_query",
        "description": "Search nodes in the active read-only Knowledge Graph by keyword/topic.",
        "parameters": {
            "type": "object",
            "properties": {
                "term": {"type": "string", "description": "Search term or concept name"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 15, "description": "Max nodes to return"},
            },
            "required": ["term"],
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "name": "kg_neighbors",
        "description": "Inspect 1-hop incoming and outgoing relationships around a node ID or exact name.",
        "parameters": {
            "type": "object",
            "properties": {
                "node": {"type": "string", "description": "Node ID or name"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 25, "description": "Max edges to return"},
            },
            "required": ["node"],
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "name": "kg_path",
        "description": "Find shortest relationship path between two nodes in the active Knowledge Graph.",
        "parameters": {
            "type": "object",
            "properties": {
                "from_node": {"type": "string", "description": "Starting node ID or name"},
                "to_node": {"type": "string", "description": "Destination node ID or name"},
            },
            "required": ["from_node", "to_node"],
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "name": "kg_stats",
        "description": "Return node count, edge count, and top node types for the active Knowledge Graph.",
        "parameters": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
]


def _resolve_node_id(db_conn, identifier: str) -> str | None:
    row = db_conn.execute(
        "SELECT CAST(id AS TEXT) FROM nodes WHERE lower(CAST(id AS TEXT))=lower(?) OR lower(CAST(name AS TEXT))=lower(?) LIMIT 1",
        (identifier, identifier),
    ).fetchone()
    if row:
        return str(row[0])
    like = f"%{identifier}%"
    row = db_conn.execute(
        "SELECT CAST(id AS TEXT) FROM nodes WHERE name LIKE ? LIMIT 1",
        (like,),
    ).fetchone()
    return str(row[0]) if row else None


def execute_readonly_kg_tool(name: str, arguments: Dict[str, Any], db_conn, db_path: str | Path) -> str:
    """Execute one strictly read-only KG tool and return bounded JSON text."""
    try:
        if name == "kg_query":
            term = str(arguments.get("term", "")).strip()
            limit = max(1, min(int(arguments.get("limit", 8)), 15))
            if not term:
                return json.dumps({"error": "term is required"})
            like = f"%{term}%"
            rows = db_conn.execute(
                "SELECT CAST(id AS TEXT) AS id, CAST(name AS TEXT) AS name, "
                "CAST(type AS TEXT) AS type, substr(CAST(description AS TEXT), 1, 400) AS description "
                "FROM nodes WHERE lower(name) LIKE lower(?) OR lower(description) LIKE lower(?) "
                "ORDER BY CASE WHEN lower(name)=lower(?) THEN 0 ELSE 1 END, id LIMIT ?",
                (like, like, term, limit),
            ).fetchall()
            out = {"db": Path(db_path).name, "matches": [dict(r) for r in rows]}
            return json.dumps(out)[:MAX_TOOL_OUTPUT_CHARS]

        if name == "kg_neighbors":
            target = str(arguments.get("node", "")).strip()
            limit = max(1, min(int(arguments.get("limit", 15)), 25))
            nid = _resolve_node_id(db_conn, target)
            if not nid:
                return json.dumps({"error": f"Node not found: {target}"})
            edges = db_conn.execute(
                "SELECT CAST(from_node AS TEXT) AS from_node, CAST(to_node AS TEXT) AS to_node, "
                "CAST(type AS TEXT) AS type FROM edges "
                "WHERE CAST(from_node AS TEXT)=? OR CAST(to_node AS TEXT)=? LIMIT ?",
                (nid, nid, limit),
            ).fetchall()
            return json.dumps({"node_id": nid, "edges": [dict(e) for e in edges]})[:MAX_TOOL_OUTPUT_CHARS]

        if name == "kg_path":
            from_node = str(arguments.get("from_node", "")).strip()
            to_node = str(arguments.get("to_node", "")).strip()
            from repl.commands.path import execute_path
            result = execute_path(str(db_path), from_node, to_node)
            return json.dumps(result, default=str)[:MAX_TOOL_OUTPUT_CHARS]

        if name == "kg_stats":
            n_cnt = db_conn.execute("SELECT COUNT(*) FROM nodes").fetchone()[0]
            e_cnt = db_conn.execute("SELECT COUNT(*) FROM edges").fetchone()[0]
            top_types = db_conn.execute(
                "SELECT CAST(type AS TEXT), COUNT(*) AS c FROM nodes GROUP BY type ORDER BY c DESC LIMIT 10"
            ).fetchall()
            return json.dumps({
                "db": Path(db_path).name,
                "nodes": n_cnt,
                "edges": e_cnt,
                "top_types": [{"type": r[0], "count": r[1]} for r in top_types],
            })

        return json.dumps({"error": f"Unknown read-only tool '{name}'"})
    except Exception as exc:
        return json.dumps({"error": f"Tool '{name}' failed: {type(exc).__name__}: {exc}"})[:500]
