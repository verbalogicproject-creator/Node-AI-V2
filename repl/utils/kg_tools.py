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


def get_node_type_counts(db_conn, limit: int = 20) -> Dict[str, int]:
    """Return top {node_type: count} in the active KG for schema-aware tool guidance."""
    rows = db_conn.execute(
        "SELECT CAST(type AS TEXT) AS t, COUNT(*) AS c FROM nodes GROUP BY type ORDER BY c DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return {str(r[0]): int(r[1]) for r in rows if r[0]}


def _compact_hit(h: Dict[str, Any], *, desc_chars: int = 480) -> Dict[str, Any]:
    return {
        "id": str(h["id"]),
        "name": str(h.get("name") or h["id"]),
        "type": str(h.get("type") or ""),
        "description": str(h.get("description") or "")[:desc_chars],
    }


def _query_typed_hits(
    db_conn,
    db_path: str | Path,
    resolved_state: Path,
    term: str,
    node_types: tuple[str, ...],
    limit: int,
) -> List[Dict[str, Any]]:
    wanted = {t.lower() for t in node_types}
    ranked = retrieve_ranked_kg_hits(db_conn, db_path, resolved_state, term, limit=max(24, limit * 6))
    matched = [h for h in ranked if (h.get("type") or "").lower() in wanted]
    if len(matched) >= limit:
        return matched[:limit]
    seen = {str(h["id"]) for h in matched}
    toks = [t for t in term.lower().split() if len(t) >= 2][:6] or [term.lower()]
    type_ph = ",".join("?" for _ in wanted)
    clauses = " OR ".join("(lower(name) LIKE ? OR lower(description) LIKE ?)" for _ in toks)
    params: List[Any] = list(wanted) + [v for t in toks for v in (f"%{t}%", f"%{t}%")] + [limit * 2]
    rows = db_conn.execute(
        f"SELECT CAST(id AS TEXT) AS id, CAST(name AS TEXT) AS name, "
        f"CAST(type AS TEXT) AS type, CAST(description AS TEXT) AS description "
        f"FROM nodes WHERE lower(CAST(type AS TEXT)) IN ({type_ph}) AND ({clauses}) ORDER BY id LIMIT ?",
        params,
    ).fetchall()
    for r in rows:
        d = dict(r)
        if str(d["id"]) not in seen:
            seen.add(str(d["id"]))
            matched.append(d)
            if len(matched) >= limit:
                break
    return matched[:limit]


def build_design_brief_pack(
    db_conn,
    db_path: str | Path,
    *,
    domain: str,
    aesthetic: str = "",
    stack: str = "",
    state_dir: Optional[str | Path] = None,
) -> Dict[str, Any]:
    """One-call multi-facet frontend design brief bundle from the active KG."""
    resolved_state = Path(state_dir) if state_dir is not None else default_state_dir()
    base_query = f"{aesthetic} {domain}".strip()
    if not base_query:
        return {"error": "domain or aesthetic is required"}

    styles_raw = _query_typed_hits(db_conn, db_path, resolved_state, base_query, ("ui_style",), 2)
    styles = []
    for s in styles_raw:
        item = _compact_hit(s, desc_chars=520)
        nb = _fetch_node_neighbors(db_conn, str(s["id"]), limit=5)
        item["linked"] = [
            {"edge": e["type"], "id": e["neighbor_id"], "name": e["neighbor_name"], "type": e["neighbor_type"]}
            for e in nb
            if e["type"] in {"pairs_with_font", "parent_style", "recommends_style", "uses_palette"}
        ]
        styles.append(item)

    palettes = [
        _compact_hit(h, desc_chars=460)
        for h in _query_typed_hits(db_conn, db_path, resolved_state, f"{base_query} palette hex color", ("color_palette",), 3)
    ]
    typography = [
        _compact_hit(h, desc_chars=460)
        for h in _query_typed_hits(db_conn, db_path, resolved_state, f"{base_query} font typography", ("font_pairing",), 3)
    ]
    reasoning = [
        _compact_hit(h, desc_chars=420)
        for h in _query_typed_hits(
            db_conn,
            db_path,
            resolved_state,
            f"{base_query} anti slop generic rules",
            ("ui_reasoning_rule", "design_rule", "ux_guideline"),
            4,
        )
    ]
    # Also surface 2 concrete anti-slop rules from hub:anti_slop if present
    anti_slop_nb = _fetch_node_neighbors(db_conn, "hub:anti_slop", limit=6)
    anti_slop_rules = [
        {"id": e["neighbor_id"], "name": e["neighbor_name"], "type": e["neighbor_type"], "description": e["neighbor_description"]}
        for e in anti_slop_nb
        if e["neighbor_type"] in {"design_rule", "reference_guide", "ui_reasoning_rule"}
    ][:3]

    components = [
        _compact_hit(h, desc_chars=360)
        for h in _query_typed_hits(db_conn, db_path, resolved_state, f"{domain} {aesthetic} ui component", ("ui_component",), 3)
    ]
    stack_rules: List[Dict[str, Any]] = []
    if stack.strip():
        stack_rules = [
            _compact_hit(h, desc_chars=360)
            for h in _query_typed_hits(db_conn, db_path, resolved_state, f"{stack} {domain}", ("stack_rule", "performance_rule"), 4)
        ]

    browser_runtimes: List[Dict[str, Any]] = []
    combined_low = f"{domain} {aesthetic} {stack}".lower()
    if any(k in combined_low for k in ("cli", "terminal", "repl", "python", "node", "playground", "sandbox", "rag", "interactive", "sqlite")):
        browser_runtimes = [
            _compact_hit(h, desc_chars=440)
            for h in _query_typed_hits(db_conn, db_path, resolved_state, f"{domain} {stack} cli terminal wasm", ("browser_runtime",), 3)
        ]

    return {
        "db": Path(db_path).name,
        "query": {"domain": domain, "aesthetic": aesthetic, "stack": stack},
        "styles": styles,
        "palettes": palettes,
        "typography": typography,
        "reasoning_and_rules": reasoning,
        "anti_slop_rules": anti_slop_rules,
        "components": components,
        "stack_rules": stack_rules,
        "browser_runtimes": browser_runtimes,
    }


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
            out: Dict[str, Any] = {
                "db": Path(db_path).name,
                "retriever": retriever_used,
                "count": len(enriched),
                "matches": enriched,
            }
            if not enriched and node_type:
                out["available_node_types"] = get_node_type_counts(db_conn, limit=18)
                if term:
                    fb = retrieve_ranked_kg_hits(db_conn, db_path, resolved_state, term, limit=min(4, limit))
                    if fb:
                        out["retriever"] = "type-miss-fallback"
                        out["fallback_matches"] = [_compact_hit(h, desc_chars=480) for h in fb]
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
