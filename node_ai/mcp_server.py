"""Zero-dependency, strictly read-only MCP (Model Context Protocol) JSON-RPC 2.0 stdio server.

Exposes Node-AI-V2's read-only KG and Codex inspection tools to external MCP hosts
(Claude Desktop, Cursor, Antigravity, Codex CLI, or Node-AI's own `MCPAssistant`):
  - kg_query      : Ranked keyword search over the active read-only KG
  - kg_neighbors  : 1-hop incoming/outgoing edges around a node
  - kg_path       : Shortest path between two nodes
  - kg_stats      : Node/edge counts and top node types
  - codex_query   : Deterministic Codex knowledge search (if codex.db present)

Run:
    python -m node_ai.mcp_server --db <path-to-kg.db>
"""
from __future__ import annotations

import argparse
from contextlib import closing
import json
from pathlib import Path
import sys
from typing import Any, Dict, List

from repl.graph_access import open_graph_connection
from repl.utils.kg_tools import execute_readonly_kg_tool

PROTOCOL_VERSION = "2024-11-05"

MCP_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "kg_query",
        "description": "Search nodes in the configured read-only Node-AI Knowledge Graph.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "term": {"type": "string", "description": "Search query text"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 15, "default": 8},
            },
            "required": ["term"],
        },
    },
    {
        "name": "kg_neighbors",
        "description": "Inspect 1-hop incoming/outgoing relationships around a node ID or name.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "node": {"type": "string", "description": "Node ID or name"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 25, "default": 15},
            },
            "required": ["node"],
        },
    },
    {
        "name": "kg_path",
        "description": "Find shortest relationship path between two nodes.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "from_node": {"type": "string"},
                "to_node": {"type": "string"},
            },
            "required": ["from_node", "to_node"],
        },
    },
    {
        "name": "kg_stats",
        "description": "Show node count, edge count, and top node types.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "codex_query",
        "description": "Search the deterministic local codex.db knowledge database.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 20, "default": 5},
            },
            "required": ["text"],
        },
    },
]


def handle_jsonrpc_message(message: Dict[str, Any], db_path: Path, *, workspace=None, graph_root=None, state=None) -> Dict[str, Any] | None:
    """Process one JSON-RPC 2.0 request dict and return response dict (or None for notifications)."""
    req_id = message.get("id")
    method = message.get("method", "")
    params = message.get("params") or {}

    if method == "notifications/initialized" or (req_id is None and method.startswith("notifications/")):
        return None

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "node-ai-v2-readonly-mcp", "version": "2.0.0"},
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}

    scoped = {}
    if workspace:
        scoped["impact_query"] = ("Query a prepared workspace impact index", ["symbol"])
    if graph_root:
        scoped["bridge_lookup"] = ("Inspect accepted outgoing bridges", ["graph", "node"])
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": MCP_TOOLS + [
            {"name": name, "description": desc, "inputSchema": {"type": "object", "properties":
             {key: {"type": "string"} for key in keys}, "required": keys, "additionalProperties": False}}
            for name, (desc, keys) in scoped.items()]}}

    if method == "tools/call":
        tool_name = str(params.get("name") or "")
        tool_args = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
        if tool_name in {"impact_query", "bridge_lookup"}:
            error = False
            try:
                if tool_name not in scoped or set(tool_args) != set(scoped[tool_name][1]):
                    raise ValueError("Tool or arguments outside configured scope")
                if not all(isinstance(v, str) and v.strip() for v in tool_args.values()):
                    raise ValueError("Expected nonempty string arguments")
                if tool_name == "impact_query":
                    from .impact import query
                    result = query(tool_args["symbol"], workspace, state, prepared=True)
                else:
                    from .bridges import lookup
                    from node_ai_runtime import state_dir
                    result = lookup([{"source_kg": tool_args["graph"], "id": tool_args["node"]}], graph_root, state or state_dir())
            except (ValueError, OSError) as exc:
                error, result = True, {"error": str(exc)}
            return {"jsonrpc": "2.0", "id": req_id, "result": {
                "content": [{"type": "text", "text": json.dumps(result)}], "isError": error}}
        if tool_name == "codex_query":
            try:
                from . import codex_knowledge
                cpath = codex_knowledge.resolve_db(None)
                out = json.dumps(codex_knowledge.query(cpath, str(tool_args.get("text", "")), int(tool_args.get("limit", 5))))
            except Exception as exc:
                out = json.dumps({"error": str(exc)})
        else:
            with closing(open_graph_connection(db_path)) as conn:
                out = execute_readonly_kg_tool(tool_name, tool_args, conn, db_path)
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"content": [{"type": "text", "text": out}], "isError": False},
        }

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def serve_stdio(db_path: Path, stdin=None, stdout=None, **scope) -> int:
    """Run newline-delimited JSON-RPC 2.0 loop over stdio."""
    inp = stdin or sys.stdin
    out = stdout or sys.stdout
    for raw_line in inp:
        line = raw_line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            err = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
            out.write(json.dumps(err) + "\n")
            out.flush()
            continue
        resp = handle_jsonrpc_message(msg, db_path, **scope)
        if resp is not None:
            out.write(json.dumps(resp) + "\n")
            out.flush()
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Node-AI-V2 strictly read-only MCP stdio server")
    parser.add_argument("--db", help="Path to read-only SQLite KG (defaults to configured NLKE_NODE_AI_DB)")
    parser.add_argument("--workspace", type=Path)
    parser.add_argument("--graph-root", type=Path)
    parser.add_argument("--state-dir", type=Path)
    opts = parser.parse_args(argv)
    if opts.db:
        db_path = Path(opts.db).expanduser().resolve()
    else:
        from node_ai_runtime import bootstrap
        from shared_config import get_kg_paths
        bootstrap([])
        db_path = get_kg_paths().node_ai
    return serve_stdio(db_path, workspace=opts.workspace, graph_root=opts.graph_root, state=opts.state_dir)


if __name__ == "__main__":
    raise SystemExit(main())
