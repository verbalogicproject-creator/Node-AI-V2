"""Read-only KG function tool definitions and executors for OpenAI Responses API & MCP."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from node_ai_runtime import state_dir as default_state_dir
from repl.utils.kg_retriever import retrieve_ranked_kg_hits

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


def _fetch_node_neighbors(db_conn, nid: str, limit: int = 4) -> List[Dict[str, str]]:
    rows = db_conn.execute(
        "SELECT CAST(e.from_node AS TEXT) AS from_node, CAST(e.to_node AS TEXT) AS to_node, "
        "CAST(e.type AS TEXT) AS edge_type, "
        "CAST(n.id AS TEXT) AS nid, CAST(n.name AS TEXT) AS nname, "
        "CAST(n.type AS TEXT) AS ntype, substr(CAST(n.description AS TEXT), 1, 300) AS ndesc "
        "FROM edges e "
        "LEFT JOIN nodes n ON CAST(n.id AS TEXT) = CASE WHEN CAST(e.from_node AS TEXT)=? "
        "THEN CAST(e.to_node AS TEXT) ELSE CAST(e.from_node AS TEXT) END "
        "WHERE CAST(e.from_node AS TEXT)=? OR CAST(e.to_node AS TEXT)=? LIMIT ?",
        (nid, nid, nid, limit),
    ).fetchall()
    out: List[Dict[str, str]] = []
    for r in rows:
        is_out = str(r["from_node"]) == nid
        other_id = str(r["to_node"]) if is_out else str(r["from_node"])
        out.append({
            "from_node": str(r["from_node"]),
            "to_node": str(r["to_node"]),
            "type": str(r["edge_type"] or ""),
            "direction": "out" if is_out else "in",
            "neighbor_id": str(r["nid"] or other_id),
            "neighbor_name": str(r["nname"] or other_id),
            "neighbor_type": str(r["ntype"] or ""),
            "neighbor_description": str(r["ndesc"] or ""),
        })
    return out


def execute_readonly_kg_tool(
    name: str,
    arguments: Dict[str, Any],
    db_conn,
    db_path: str | Path,
    *,
    state_dir: Optional[str | Path] = None,
) -> str:
    """Execute one strictly read-only KG tool and return bounded JSON text."""
    try:
        if name == "kg_query":
            term = str(arguments.get("term", "")).strip()
            node_type = str(arguments.get("node_type", "")).strip().lower()
            limit = max(1, min(int(arguments.get("limit", 8)), 15))
            if not term and not node_type:
                return json.dumps({"error": "term or node_type is required"})

            resolved_state = Path(state_dir) if state_dir is not None else default_state_dir()
            hits: List[Dict[str, Any]] = []
            retriever_used = "none"

            if term:
                fetch_k = min(20, limit * 3 if node_type else limit)
                ranked = retrieve_ranked_kg_hits(db_conn, db_path, resolved_state, term, limit=fetch_k)
                if node_type:
                    ranked = [h for h in ranked if (h.get("type") or "").lower() == node_type]
                if ranked:
                    hits = ranked[:limit]
                    retriever_used = str(hits[0].get("retriever") or "ranked")

            if not hits and node_type:
                if term:
                    toks = [t for t in term.lower().split() if len(t) >= 2][:6] or [term.lower()]
                    clauses = " OR ".join("(lower(name) LIKE ? OR lower(description) LIKE ?)" for _ in toks)
                    params: List[Any] = [node_type] + [v for t in toks for v in (f"%{t}%", f"%{t}%")] + [limit]
                    rows = db_conn.execute(
                        f"SELECT CAST(id AS TEXT) AS id, CAST(name AS TEXT) AS name, "
                        f"CAST(type AS TEXT) AS type, CAST(description AS TEXT) AS description "
                        f"FROM nodes WHERE lower(CAST(type AS TEXT))=? AND ({clauses}) ORDER BY id LIMIT ?",
                        params,
                    ).fetchall()
                else:
                    rows = db_conn.execute(
                        "SELECT CAST(id AS TEXT) AS id, CAST(name AS TEXT) AS name, "
                        "CAST(type AS TEXT) AS type, CAST(description AS TEXT) AS description "
                        "FROM nodes WHERE lower(CAST(type AS TEXT))=? ORDER BY id LIMIT ?",
                        (node_type, limit),
                    ).fetchall()
                hits = [dict(r) for r in rows]
                retriever_used = "type-filter"

            enriched = []
            for h in hits[:limit]:
                nid = str(h["id"])
                nb = _fetch_node_neighbors(db_conn, nid, limit=4)
                enriched.append({
                    "id": nid,
                    "name": str(h.get("name") or nid),
                    "type": str(h.get("type") or ""),
                    "description": str(h.get("description") or "")[:750],
                    "neighbors": [
                        {
                            "direction": e["direction"],
                            "edge": e["type"],
                            "id": e["neighbor_id"],
                            "name": e["neighbor_name"],
                            "type": e["neighbor_type"],
                        }
                        for e in nb
                    ],
                })
            out = {
                "db": Path(db_path).name,
                "retriever": retriever_used,
                "count": len(enriched),
                "matches": enriched,
            }
            return json.dumps(out, ensure_ascii=False)[:MAX_TOOL_OUTPUT_CHARS]

        if name == "kg_neighbors":
            target = str(arguments.get("node", "")).strip()
            limit = max(1, min(int(arguments.get("limit", 15)), 25))
            nid = _resolve_node_id(db_conn, target)
            if not nid:
                return json.dumps({"error": f"Node not found: {target}"})
            edges = _fetch_node_neighbors(db_conn, nid, limit=limit)
            return json.dumps(
                {"node_id": nid, "count": len(edges), "edges": edges},
                ensure_ascii=False,
            )[:MAX_TOOL_OUTPUT_CHARS]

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
