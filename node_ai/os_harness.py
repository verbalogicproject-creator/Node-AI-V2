"""Conversational OS Harness for Node-AI-V2.

Lets GPT-6-Luna (OpenAI `/v1/responses`, medium effort) or a local tool-calling GGUF
(`llama31-8b-q4`, `llama31-8b`, `minicpm5-15b` via Chat Completions `--jinja`)
operate Node-AI-V2 autonomously through a 20-tool, 3-tier permissioned tool bus:

  - Tier 1 (Auto Read-Only, 13 tools): KG queries/traversal/clustering/auditing,
    multi-KG search, Codex/Atlas/Memory recall, safe workspace file reading.
  - Tier 2 (Auto Isolated state_dir/, 5 tools): visualizations, KG building,
    cross-KG bridges, KG enrichment proposals, isolated memory recording.
  - Tier 3 (Strict Approval Gate, 2 tools): multi-file scaffolding (refuses .db/.env)
    and bounded shell execution (30s timeout). Fails closed unless explicitly approved.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import subprocess
from typing import Any, Callable, Dict, List, Optional, Tuple
import urllib.request

from node_ai import atlas_bridge, memory_store
from node_ai.providers import common as provider_common
from node_ai.workflows.cross_kg_auditor import discover_cross_kg_bridges, serialize_kg_compact
from node_ai.workflows.frontend_gate import run_frontend_gate
from node_ai.workflows.kg_builder import build_kg_from_source
from node_ai.workflows.kg_enrichment import draft_missing_descriptions
from node_ai.workflows.multi_kg_search import search_all_kgs
from node_ai.workflows.viz_generator import generate_visualization
from repl.graph_access import open_graph_connection
from repl.utils.kg_tools import build_design_brief_pack, execute_readonly_kg_tool, get_node_type_counts

MAX_TOOL_OUTPUT_CHARS = 6000
MAX_ROUNDS_CAP = 12
MAX_SHELL_TIMEOUT = 30

FORBIDDEN_EXTENSIONS = {".db", ".sqlite", ".sqlite3"}
FORBIDDEN_BASENAMES = {".env"}

ApprovalCallback = Callable[[str, str, Dict[str, Any]], bool]
TraceCallback = Callable[[Dict[str, Any]], None]
TokenCallback = Callable[[str], None]

PROMPT_CACHE_KEY = "node-ai-v2-os-harness-v1"
_SEQUENTIAL_ONLY_TOOLS = frozenset({"use_kg", "scaffold_write_files", "run_shell_command"})


def _tool(
    name: str,
    tier: int,
    description: str,
    properties: Dict[str, Any],
    required: Optional[List[str]] = None,
) -> Dict[str, Any]:
    return {
        "name": name,
        "tier": tier,
        "description": description,
        "parameters": {
            "type": "object",
            "properties": properties,
            "required": required or [],
            "additionalProperties": False,
        },
    }


OS_TOOL_SPECS: List[Dict[str, Any]] = [
    # ---- Tier 1: Auto Read-Only (13 tools) ----
    _tool("kg_query", 1, "Ranked FTS5/TF-IDF/semantic search on active KG, or search Node-AI capabilities with scope=home (returns 1-hop neighbors; optional node_type filter with schema fallback).",
          {"term": {"type": "string"}, "scope": {"type": "string", "enum": ["active", "home"]}, "node_type": {"type": "string"}, "limit": {"type": "integer", "minimum": 1, "maximum": 15}}, ["term"]),
    _tool("design_brief_pack", 1, "1-call frontend design brief bundle: styles, hex palettes, font pairings, anti-slop rules, UI components, and stack rules.",
          {"domain": {"type": "string"}, "aesthetic": {"type": "string"}, "stack": {"type": "string"}}, ["domain"]),
    _tool("kg_neighbors", 1, "1-hop edges around a node ID or name.",
          {"node": {"type": "string"}, "limit": {"type": "integer", "minimum": 1, "maximum": 25}}, ["node"]),
    _tool("kg_path", 1, "Shortest path between two nodes.",
          {"from_node": {"type": "string"}, "to_node": {"type": "string"}}, ["from_node", "to_node"]),
    _tool("kg_stats", 1, "Active KG node/edge counts and top types.", {}),
    _tool("list_kgs", 1, "List available KG .db files.", {}),
    _tool("use_kg", 1, "Switch active KG by filename or stem.",
          {"name": {"type": "string"}}, ["name"]),
    _tool("search_all_kgs", 1, "Search across all KGs in KG root.",
          {"query": {"type": "string"}, "top_kgs": {"type": "integer", "minimum": 1, "maximum": 12},
           "limit": {"type": "integer", "minimum": 1, "maximum": 25}}, ["query"]),
    _tool("cluster_kg", 1, "Louvain communities & hubs in active KG.",
          {"limit": {"type": "integer", "minimum": 20, "maximum": 500}}),
    _tool("audit_kg", 1, "Audit active KG orphans, missing descriptions, types.",
          {"full": {"type": "boolean"}}),
    _tool("codex_query", 1, "Search published Codex JSON entries.",
          {"term": {"type": "string"}, "limit": {"type": "integer", "minimum": 1, "maximum": 15}}, ["term"]),
    _tool("atlas_context", 1, "Filter curated Atlas markdown context.",
          {"query": {"type": "string"}, "limit": {"type": "integer", "minimum": 1, "maximum": 15}}),
    _tool("memory_recall", 1, "Recall saved notes from state_dir/memory.db.",
          {"query": {"type": "string"}, "limit": {"type": "integer", "minimum": 1, "maximum": 20}}),
    _tool("read_workspace_file", 1, "Read workspace text file (refuses .env/.db).",
          {"path": {"type": "string"}, "max_lines": {"type": "integer", "minimum": 10, "maximum": 300}}, ["path"]),
    _tool("frontend_gate_check", 1, "Audit scaffolded HTML/CSS/JS dir for AI-slop copy tells, a11y, focus, and reduced-motion.",
          {"target_dir": {"type": "string"}}, ["target_dir"]),
    # ---- Tier 2: Auto Isolated state_dir/ (5 tools) ----
    _tool("viz_generate", 2, "Generate KG viz into state_dir/visualizations/.",
          {"format": {"type": "string", "enum": ["dashboard", "3d", "2d", "svg", "mermaid", "dot"]},
           "center": {"type": "string"}, "max_nodes": {"type": "integer", "minimum": 10, "maximum": 400},
           "title": {"type": "string"}}),
    _tool("kg_build", 2, "Build new SQLite KG from file/dir into state_dir/built_kgs/.",
          {"source_path": {"type": "string"}, "name": {"type": "string"}}, ["source_path"]),
    _tool("bridge_kgs", 2, "Find cross-KG bridge proposals into state_dir/proposals/.",
          {"kg_a": {"type": "string"}, "kg_b": {"type": "string"},
           "top_k": {"type": "integer", "minimum": 1, "maximum": 30}}, ["kg_a", "kg_b"]),
    _tool("enrich_kg", 2, "Draft missing KG descriptions into state_dir/proposals/.",
          {"limit": {"type": "integer", "minimum": 1, "maximum": 25}}),
    _tool("memory_record", 2, "Save note/insight to state_dir/memory.db.",
          {"kind": {"type": "string"}, "content": {"type": "string"}, "tags": {"type": "string"}}, ["kind", "content"]),
    # ---- Tier 3: Strict Approval Gate (2 tools) ----
    _tool("scaffold_write_files", 3, "Write files to output_dir (requires approval; refuses .db/.env).",
          {"output_dir": {"type": "string"},
           "files": {"type": "array", "items": {"type": "object",
                     "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
                     "required": ["path", "content"], "additionalProperties": False}}},
          ["output_dir", "files"]),
    _tool("run_shell_command", 3, "Run bounded shell command (requires approval; <=30s).",
          {"command": {"type": "string"}, "timeout_seconds": {"type": "integer", "minimum": 1, "maximum": 30}},
          ["command"]),
]

OS_TOOL_BY_NAME: Dict[str, Dict[str, Any]] = {spec["name"]: spec for spec in OS_TOOL_SPECS}


def responses_tool_schemas() -> List[Dict[str, Any]]:
    """Return all 20 OS tools formatted for OpenAI Responses API (`/v1/responses`)."""
    return [
        {
            "type": "function",
            "name": spec["name"],
            "description": f"[Tier {spec['tier']}] {spec['description']}",
            "parameters": spec["parameters"],
        }
        for spec in OS_TOOL_SPECS
    ]


def chat_tool_schemas() -> List[Dict[str, Any]]:
    """Return all 20 OS tools formatted for OpenAI-compatible Chat Completions (`--jinja`)."""
    return [
        {
            "type": "function",
            "function": {
                "name": spec["name"],
                "description": f"[Tier {spec['tier']}] {spec['description']}",
                "parameters": spec["parameters"],
            },
        }
        for spec in OS_TOOL_SPECS
    ]


def is_forbidden_write_path(path: Path) -> bool:
    """Return True if a path targets a protected .db/.sqlite or .env file."""
    name_lower = path.name.lower()
    if name_lower in FORBIDDEN_BASENAMES or name_lower.startswith(".env."):
        return True
    if path.suffix.lower() in FORBIDDEN_EXTENSIONS:
        return True
    return False


def validate_safe_relative_file(output_dir: Path, rel_path: str) -> Path:
    """Validate that `rel_path` stays strictly inside `output_dir` and is not .db/.env."""
    if not rel_path or not isinstance(rel_path, str):
        raise ValueError("File path must be a non-empty relative string.")
    rel = Path(rel_path)
    if rel.is_absolute() or ".." in rel.parts:
        raise ValueError(f"Unsafe relative path rejected: {rel_path}")
    base = output_dir.resolve()
    target = (base / rel).resolve()
    try:
        target.relative_to(base)
    except ValueError as exc:
        raise ValueError(f"Path escapes output directory: {rel_path}") from exc
    if is_forbidden_write_path(target):
        raise ValueError(f"Refused protected file target (.db/.env): {rel_path}")
    return target


@dataclass
class OSHarnessContext:
    """Runtime bindings supplied to the OS Tool Bus."""

    db_path: Path
    state_dir: Path
    kg_root: Path
    workspace_root: Path
    approval_callback: Optional[ApprovalCallback] = None
    on_switch_kg: Optional[Callable[[Path], None]] = None
    local_router: Any = None
    build_root: Optional[Path] = None
    on_output: Optional[Callable[[str], None]] = None
    cancelled: Optional[Callable[[], bool]] = None

    def resolve_kg_path(self, name_or_path: str) -> Optional[Path]:
        raw = (name_or_path or "").strip()
        if not raw:
            return None
        direct = Path(raw)
        if direct.is_file() and direct.suffix.lower() == ".db":
            return direct
        if self.kg_root.is_dir():
            for candidate in sorted(self.kg_root.glob("*.db")):
                if candidate.name.lower() == raw.lower() or candidate.stem.lower() == raw.lower():
                    return candidate
            for candidate in sorted(self.kg_root.glob("*.db")):
                if raw.lower() in candidate.stem.lower():
                    return candidate
        built_dir = self.state_dir / "built_kgs"
        if built_dir.is_dir():
            for candidate in sorted(built_dir.glob("*.db")):
                if candidate.name.lower() == raw.lower() or candidate.stem.lower() == raw.lower():
                    return candidate
        return None


def _bounded_json(obj: Any, max_chars: int = MAX_TOOL_OUTPUT_CHARS) -> str:
    return json.dumps(obj, default=str, ensure_ascii=False)[:max_chars]


def _cluster_active_kg(db_path: Path, limit: int = 300) -> Dict[str, Any]:
    import networkx as nx

    limit = max(20, min(int(limit), 500))
    with closing(open_graph_connection(db_path)) as conn:
        nodes = conn.execute(
            "SELECT CAST(id AS TEXT) AS id, CAST(name AS TEXT) AS name, CAST(type AS TEXT) AS type "
            "FROM nodes LIMIT ?",
            (limit,),
        ).fetchall()
        node_ids = {r["id"] for r in nodes}
        name_map = {r["id"]: r["name"] for r in nodes}
        edges = conn.execute(
            "SELECT CAST(from_node AS TEXT) AS s, CAST(to_node AS TEXT) AS t FROM edges LIMIT ?",
            (limit * 8,),
        ).fetchall()
    graph = nx.Graph()
    for r in nodes:
        graph.add_node(r["id"])
    for e in edges:
        if e["s"] in node_ids and e["t"] in node_ids and e["s"] != e["t"]:
            graph.add_edge(e["s"], e["t"])
    if graph.number_of_nodes() == 0:
        return {"db": db_path.name, "communities": [], "hubs": []}
    try:
        comms = list(nx.community.louvain_communities(graph, seed=42))
    except Exception:
        comms = [set(graph.nodes())]
    comms.sort(key=len, reverse=True)
    deg = sorted(graph.degree(), key=lambda kv: kv[1], reverse=True)
    return {
        "db": db_path.name,
        "sampled_nodes": graph.number_of_nodes(),
        "sampled_edges": graph.number_of_edges(),
        "community_count": len(comms),
        "top_communities": [
            {
                "index": idx,
                "size": len(c),
                "sample_nodes": [name_map.get(nid, nid) for nid in list(c)[:5]],
            }
            for idx, c in enumerate(comms[:8])
        ],
        "top_hubs": [{"id": nid, "name": name_map.get(nid, nid), "degree": d} for nid, d in deg[:10]],
    }


def execute_os_tool(
    name: str,
    arguments: Dict[str, Any],
    ctx: OSHarnessContext,
) -> Tuple[str, Dict[str, Any]]:
    """Execute one permission-tiered OS tool. Returns (bounded_json_output, trace_entry)."""
    spec = OS_TOOL_BY_NAME.get(name)
    if spec is None:
        out = _bounded_json({"error": f"Unknown OS tool: {name}"})
        return out, {"tool": name, "tier": 0, "status": "error", "summary": "unknown tool"}

    tier = int(spec["tier"])
    args = arguments if isinstance(arguments, dict) else {}

    try:
        # ---- Tier 1: Read-Only ----
        if name == "kg_query" and args.get("scope") == "home":
            from node_ai.home_graph import inspect
            result = inspect("query", str(args.get("term","")), ctx.state_dir)
            rows = result.get("matches",[])
            limit = max(1,min(15,int(args.get("limit",5))))
            result["matches"] = rows[:limit]
            return _bounded_json(result, max_chars=7500), {
                "tool":name,"tier":tier,"status":"ok","summary":f"Home graph: {len(result['matches'])} matches"}
        if name in {"kg_query", "kg_neighbors", "kg_path", "kg_stats"}:
            with closing(open_graph_connection(ctx.db_path)) as conn:
                out = execute_readonly_kg_tool(name, args, conn, ctx.db_path, state_dir=ctx.state_dir)
            summary = f"db={ctx.db_path.name}"
            try:
                parsed = json.loads(out)
                if name == "kg_query":
                    q = str(args.get("term", ""))[:32]
                    nt = f" type={args['node_type']}" if args.get("node_type") else ""
                    summary = f"'{q}'{nt} -> {parsed.get('count', 0)} hits ({parsed.get('retriever', '?')})"
                elif name == "kg_neighbors":
                    summary = f"'{str(args.get('node', ''))[:28]}' -> {parsed.get('count', 0)} edges"
            except Exception:
                pass
            return out, {"tool": name, "tier": tier, "status": "ok", "summary": summary}

        if name == "list_kgs":
            dbs = []
            if ctx.kg_root.is_dir():
                dbs = [p.name for p in sorted(ctx.kg_root.glob("*.db"))]
            built_dir = ctx.state_dir / "built_kgs"
            built = [p.name for p in sorted(built_dir.glob("*.db"))] if built_dir.is_dir() else []
            out = _bounded_json({"active": ctx.db_path.name, "kg_root_dbs": dbs, "built_kgs": built})
            return out, {"tool": name, "tier": tier, "status": "ok", "summary": f"{len(dbs)} kgs"}

        if name == "design_brief_pack":
            domain = str(args.get("domain", "")).strip()
            aesthetic = str(args.get("aesthetic", "")).strip()
            stack = str(args.get("stack", "")).strip()
            with closing(open_graph_connection(ctx.db_path)) as conn:
                res = build_design_brief_pack(
                    conn,
                    ctx.db_path,
                    domain=domain,
                    aesthetic=aesthetic,
                    stack=stack,
                    state_dir=ctx.state_dir,
                )
            out = _bounded_json(res, max_chars=7500)
            summary = (
                f"{len(res.get('styles', []))} styles, {len(res.get('palettes', []))} palettes, "
                f"{len(res.get('typography', []))} fonts, {len(res.get('components', []))} comps"
            )
            return out, {"tool": name, "tier": tier, "status": "ok", "summary": summary}

        if name == "use_kg":
            target_name = str(args.get("name", "")).strip()
            resolved = ctx.resolve_kg_path(target_name)
            if not resolved:
                out = _bounded_json({"error": f"Knowledge Graph not found: {target_name}"})
                return out, {"tool": name, "tier": tier, "status": "error", "summary": "not found"}
            ctx.db_path = resolved
            if ctx.on_switch_kg is not None:
                ctx.on_switch_kg(resolved)
            meta_info: Dict[str, Any] = {"switched_to": resolved.name, "path": str(resolved)}
            try:
                with closing(open_graph_connection(resolved)) as conn:
                    meta_info["nodes"] = int(conn.execute("SELECT COUNT(*) FROM nodes").fetchone()[0])
                    meta_info["edges"] = int(conn.execute("SELECT COUNT(*) FROM edges").fetchone()[0])
                    meta_info["node_types"] = get_node_type_counts(conn, limit=15)
            except Exception:
                pass
            out = _bounded_json(meta_info)
            return out, {"tool": name, "tier": tier, "status": "ok", "summary": f"-> {resolved.name}"}

        if name == "search_all_kgs":
            query = str(args.get("query", "")).strip()
            top_kgs = max(1, min(int(args.get("top_kgs", 5)), 12))
            limit = max(1, min(int(args.get("limit", 15)), 25))
            res = search_all_kgs(
                query,
                ctx.kg_root,
                state_root=ctx.state_dir,
                top_kgs=top_kgs,
                limit=limit,
                router=None,
                no_llm=True,
            )
            out = _bounded_json(res)
            hits = len(res.get("hits") or [])
            return out, {"tool": name, "tier": tier, "status": "ok", "summary": f"{hits} hits"}

        if name == "cluster_kg":
            limit = int(args.get("limit", 300))
            res = _cluster_active_kg(ctx.db_path, limit=limit)
            out = _bounded_json(res)
            return out, {
                "tool": name,
                "tier": tier,
                "status": "ok",
                "summary": f"{res.get('community_count', 0)} communities",
            }

        if name == "audit_kg":
            full = bool(args.get("full", False))
            compact = serialize_kg_compact(ctx.db_path, max_nodes=600 if full else 250)
            with closing(open_graph_connection(ctx.db_path)) as conn:
                total_nodes = int(conn.execute("SELECT COUNT(*) FROM nodes").fetchone()[0])
                total_edges = int(conn.execute("SELECT COUNT(*) FROM edges").fetchone()[0])
                missing_desc = int(
                    conn.execute(
                        "SELECT COUNT(*) FROM nodes WHERE description IS NULL OR length(trim(CAST(description AS TEXT))) < 15"
                    ).fetchone()[0]
                )
                orphans = int(
                    conn.execute(
                        "SELECT COUNT(*) FROM nodes n WHERE NOT EXISTS ("
                        "SELECT 1 FROM edges e WHERE e.from_node = n.id OR e.to_node = n.id)"
                    ).fetchone()[0]
                )
            res = {
                "db": ctx.db_path.name,
                "total_nodes": total_nodes,
                "total_edges": total_edges,
                "missing_descriptions": missing_desc,
                "orphan_nodes": orphans,
                "top_types": compact.get("type_counts", {}),
                "full": full,
            }
            out = _bounded_json(res)
            return out, {"tool": name, "tier": tier, "status": "ok", "summary": f"orphans={orphans}"}

        if name == "codex_query":
            term = str(args.get("term", "")).strip().lower()
            limit = max(1, min(int(args.get("limit", 8)), 15))
            codex_dir = ctx.state_dir / "codex"
            matches = []
            if codex_dir.is_dir():
                for fp in sorted(codex_dir.glob("*.json"))[:50]:
                    try:
                        text = fp.read_text(encoding="utf-8", errors="replace")
                        if not term or term in text.lower():
                            matches.append({"file": fp.name, "excerpt": text[:350]})
                            if len(matches) >= limit:
                                break
                    except OSError:
                        continue
            out = _bounded_json({"matches": matches})
            return out, {"tool": name, "tier": tier, "status": "ok", "summary": f"{len(matches)} matches"}

        if name == "atlas_context":
            query = str(args.get("query", "")).strip()
            limit = max(1, min(int(args.get("limit", 6)), 15))
            bridge_res = atlas_bridge.query_workspace_atlas(ctx.workspace_root, query, limit=limit)
            items = list(bridge_res.get("items") or [])
            atlas_dir = ctx.workspace_root / "atlas"
            if atlas_dir.is_dir() and len(items) < limit:
                q_low = query.lower()
                for fp in sorted(atlas_dir.rglob("*.md"))[:60]:
                    try:
                        text = fp.read_text(encoding="utf-8", errors="replace")
                        if not q_low or q_low in fp.name.lower() or q_low in text.lower():
                            items.append({"path": str(fp.relative_to(ctx.workspace_root)), "excerpt": text[:350]})
                            if len(items) >= limit:
                                break
                    except OSError:
                        continue
            out = _bounded_json({
                "items": items[:limit],
                "sources_checked": bridge_res.get("sources_checked", []),
                "atlas_core_available": bridge_res.get("atlas_core_available", False),
            })
            return out, {"tool": name, "tier": tier, "status": "ok", "summary": f"{len(items[:limit])} items"}

        if name == "frontend_gate_check":
            target_raw = str(args.get("target_dir", "")).strip()
            if not target_raw:
                out = _bounded_json({"error": "target_dir is required"})
                return out, {"tool": name, "tier": tier, "status": "error", "summary": "missing dir"}
            target = Path(target_raw)
            if not target.is_absolute():
                target = (ctx.workspace_root / target).resolve()
            res = run_frontend_gate(target)
            out = _bounded_json(res)
            summary = f"{'PASS' if res.get('ok') else 'FAIL'} ({res.get('fail_count', 0)} fail, {res.get('warn_count', 0)} warn)"
            return out, {"tool": name, "tier": tier, "status": "ok", "summary": summary}

        if name == "memory_recall":
            query = str(args.get("query", "")).strip()
            limit = max(1, min(int(args.get("limit", 8)), 20))
            if query:
                res = memory_store.recall(query, limit=limit, state_root=ctx.state_dir)
            else:
                res = memory_store.inspect_entries(limit=limit, state_root=ctx.state_dir)
            rows = res.get("entries") or []
            out = _bounded_json({"entries": rows})
            return out, {"tool": name, "tier": tier, "status": "ok", "summary": f"{len(rows)} entries"}

        if name == "read_workspace_file":
            rel_path = str(args.get("path", "")).strip()
            max_lines = max(10, min(int(args.get("max_lines", 120)), 300))
            target = validate_safe_relative_file(ctx.workspace_root, rel_path)
            if not target.is_file():
                out = _bounded_json({"error": f"File not found: {rel_path}"})
                return out, {"tool": name, "tier": tier, "status": "error", "summary": "not found"}
            lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
            excerpt = "\n".join(lines[:max_lines])
            out = _bounded_json({
                "path": rel_path,
                "total_lines": len(lines),
                "shown_lines": min(len(lines), max_lines),
                "content": excerpt[:MAX_TOOL_OUTPUT_CHARS - 256],
            })
            return out, {"tool": name, "tier": tier, "status": "ok", "summary": f"{rel_path} ({len(lines)}L)"}

        # ---- Tier 2: Safe Isolated state_dir/ ----
        if name == "viz_generate":
            fmt = str(args.get("format", "dashboard")).strip().lower()
            center = str(args.get("center", "")).strip() or None
            max_nodes = max(10, min(int(args.get("max_nodes", 200)), 400))
            title = str(args.get("title", "")).strip() or ""
            res = generate_visualization(
                ctx.db_path,
                title,
                state_root=ctx.state_dir,
                router=ctx.local_router,
                offline=True,
                mode_override=fmt,
                center_override=center,
                max_nodes_override=max_nodes,
            )
            out = _bounded_json(res)
            viz_file = res.get("path") or res.get("output_path") or ""
            return out, {"tool": name, "tier": tier, "status": "ok", "summary": f"{fmt} -> {Path(viz_file).name}"}

        if name == "kg_build":
            src = Path(str(args.get("source_path", "")).strip())
            if not src.is_absolute():
                src = (ctx.workspace_root / src).resolve()
            kg_name = str(args.get("name", "")).strip() or src.stem
            res = build_kg_from_source(src, kg_name, state_root=ctx.state_dir, router=ctx.local_router, offline=True)
            out = _bounded_json(res)
            return out, {"tool": name, "tier": tier, "status": "ok", "summary": f"{res.get('nodes_count', res.get('nodes', 0))} nodes"}

        if name == "bridge_kgs":
            ka = ctx.resolve_kg_path(str(args.get("kg_a", "")))
            kb = ctx.resolve_kg_path(str(args.get("kg_b", "")))
            if not ka or not kb:
                out = _bounded_json({"error": "Both kg_a and kg_b must resolve to existing .db files."})
                return out, {"tool": name, "tier": tier, "status": "error", "summary": "missing kg"}
            top_k = max(1, min(int(args.get("top_k", 15)), 30))
            res = discover_cross_kg_bridges(
                ka, kb, state_root=ctx.state_dir, router=ctx.local_router, offline=True, max_proposals=top_k
            )
            out = _bounded_json(res)
            return out, {"tool": name, "tier": tier, "status": "ok", "summary": f"{len(res.get('proposals', []))} bridges"}

        if name == "enrich_kg":
            limit = max(1, min(int(args.get("limit", 10)), 25))
            res = draft_missing_descriptions(
                ctx.db_path, state_root=ctx.state_dir, limit=limit, router=ctx.local_router, offline=True
            )
            out = _bounded_json(res)
            return out, {"tool": name, "tier": tier, "status": "ok", "summary": f"{len(res.get('proposals', []))} proposals"}

        if name == "memory_record":
            kind = str(args.get("kind", "note")).strip() or "note"
            content = str(args.get("content", "")).strip()
            tags_str = str(args.get("tags", "")).strip()
            if not content:
                out = _bounded_json({"error": "content is required"})
                return out, {"tool": name, "tier": tier, "status": "error", "summary": "empty content"}
            entry = memory_store.record(kind, content, tags=tags_str, state_root=ctx.state_dir)
            out = _bounded_json(entry)
            return out, {"tool": name, "tier": tier, "status": "ok", "summary": f"saved #{entry.get('id', '?')}"}

        # ---- Tier 3: Strict Approval Gate ----
        if ctx.cancelled and ctx.cancelled():
            raise InterruptedError("Build cancellation requested")
        if name == "scaffold_write_files":
            out_dir_raw = str(args.get("output_dir", "")).strip()
            files = args.get("files") or []
            if not out_dir_raw or not isinstance(files, list) or not files:
                out = _bounded_json({"error": "output_dir and non-empty files list are required"})
                return out, {"tool": name, "tier": tier, "status": "error", "summary": "invalid args"}
            out_dir = Path(out_dir_raw)
            if not out_dir.is_absolute():
                out_dir = (ctx.workspace_root / out_dir).resolve()
            if ctx.build_root and out_dir.resolve() != ctx.build_root:
                raise ValueError("Output differs from the approved build directory")
            validated: List[Tuple[Path, str]] = []
            for item in files:
                rel_p = str(item.get("path", "")).strip()
                content = str(item.get("content", ""))
                target = validate_safe_relative_file(out_dir, rel_p)
                validated.append((target, content))

            from node_ai.changes import plan,change
            proposal = plan(out_dir.resolve() if out_dir.exists() else out_dir, ctx.state_dir,
                            [{"op":"write","path":item["path"],"content":item["content"]} for item in files])
            preview = "Write files in " + str(out_dir) + "\n" + "\n".join(
                item["diff"] or item["path"] for item in proposal["items"])
            approved = ctx.approval_callback and ctx.approval_callback(name, preview, {**args, "proposal":proposal})
            if not approved:
                return _bounded_json({"status":"denied","change_id":proposal["id"]}), {"tool":name,"tier":tier,"status":"denied","summary":"approval denied"}
            if ctx.build_root and ctx.build_root != out_dir.resolve():
                raise ValueError("Build root changed")
            change(ctx.state_dir,proposal["id"],"apply",approved if isinstance(approved,dict) else None)
            written=[str(path) for i,(path,_) in enumerate(validated) if not isinstance(approved,dict) or str(i) in approved]
            return _bounded_json({"status":"written","output_dir":str(out_dir),"files":written,"change_id":proposal["id"]}), {
                "tool":name,"tier":tier,"status":"ok","files":written,"change_id":proposal["id"],"summary":f"wrote {len(written)} files"}

        if name == "run_shell_command":
            command = str(args.get("command", "")).strip()
            timeout = max(1, min(int(args.get("timeout_seconds", MAX_SHELL_TIMEOUT)), MAX_SHELL_TIMEOUT))
            if not command:
                out = _bounded_json({"error": "command is required"})
                return out, {"tool": name, "tier": tier, "status": "error", "summary": "empty command"}
            preview = f"Run shell command (timeout {timeout}s): {command}"
            approved = bool(ctx.approval_callback and ctx.approval_callback(name, preview, args))
            if not approved:
                out = _bounded_json({"status": "denied", "reason": "User approval required for Tier-3 shell command.", "preview": preview})
                return out, {"tool": name, "tier": tier, "status": "denied", "summary": "approval denied"}
            from node_ai.shell_check import check
            result = check(command, ctx.build_root or ctx.workspace_root, ctx.state_dir, timeout,
                           notify=ctx.on_output, cancelled=ctx.cancelled)
            rc = result["exit_code"]
            return _bounded_json({"status":"completed", **result}), {
                "tool": name, "tier": tier, "status": "ok" if rc == 0 else "error",
                **result, "summary": f"rc={rc}"}

    except Exception as exc:
        out = _bounded_json({"error": str(exc)})
        return out, {"tool": name, "tier": tier, "status": "error", "summary": str(exc)[:60]}

    out = _bounded_json({"error": f"Unhandled tool: {name}"})
    return out, {"tool": name, "tier": tier, "status": "error", "summary": "unhandled"}


OS_SYSTEM_PROMPT = (
    "You are Node-AI-V2 OS Harness — an intelligent Knowledge-Graph Operating System assistant. "
    "You operate the user's Knowledge Graphs, visualizations, workflows, memory, and workspace "
    "via permission-tiered tools:\n"
    "For questions about your own commands, features, image models, availability or evidence, use kg_query with scope=home. Cite the source and distinguish recorded from candidate capabilities.\n"
    "- Tier 1 (auto read-only): kg_query, design_brief_pack, kg_neighbors, kg_path, kg_stats, list_kgs, use_kg, "
    "search_all_kgs, cluster_kg, audit_kg, codex_query, atlas_context, memory_recall, read_workspace_file.\n"
    "- Tier 2 (auto safe state_dir/): viz_generate, kg_build, bridge_kgs, enrich_kg, memory_record.\n"
    "- Tier 3 (approval-gated): scaffold_write_files, run_shell_command.\n"
    "Always inspect real KG evidence via tools before making claims, cite node IDs and file paths, "
    "prefer `design_brief_pack` for 1-call frontend design/scaffolding briefs on frontend_design_kg.db, "
    "use `use_kg`'s `node_types` map instead of guessing `node_type` names in `kg_query`, "
    "never attempt to mutate source .db files or .env, and keep answers concise and actionable."
)


@dataclass
class OSHarnessTurnResult:
    answer: str
    trace: List[Dict[str, Any]] = field(default_factory=list)
    backend: str = ""
    rounds: int = 0
    response_id: Optional[str] = None
    input_tokens: int = 0
    cached_tokens: int = 0
    auto_compacted: bool = False
    exhausted: bool = False


class OSHarnessSession:
    """Multi-turn conversational OS Harness supporting OpenAI Responses, NVIDIA/OpenRouter & Local models."""

    def __init__(
        self,
        llm: Any,
        ctx: OSHarnessContext,
        *,
        max_rounds: int = 8,
        on_trace: Optional[TraceCallback] = None,
        on_token: Optional[TokenCallback] = None,
        tool_reasoning_effort: Optional[str] = "low",
        show_thinking: bool = False,
    ):
        self.llm = llm
        self.ctx = ctx
        self.max_rounds = max(1, min(int(max_rounds), MAX_ROUNDS_CAP))
        self.on_trace = on_trace
        self.on_token = on_token
        self.tool_reasoning_effort = tool_reasoning_effort
        self.show_thinking = bool(show_thinking)
        self.last_response_id: Optional[str] = None
        self.messages: List[Dict[str, Any]] = [{"role": "system", "content": OS_SYSTEM_PROMPT}]
        self.history_traces: List[Dict[str, Any]] = []

    def clear(self) -> None:
        self.last_response_id = None
        self.messages = [{"role": "system", "content": OS_SYSTEM_PROMPT}]
        self.history_traces = []

    def compact(self) -> Dict[str, Any]:
        """Compact server-side Responses API conversation state via `POST /v1/responses/compact`."""
        if not self._is_openai() or not hasattr(self.llm, "compact_response"):
            return {"ok": False, "error": "Server-side compaction requires an active OpenAI Responses session."}
        res = self.llm.compact_response(self.last_response_id)
        if res.get("ok") and res.get("response_id"):
            self.last_response_id = str(res["response_id"])
        return res

    def _emit_trace(self, entry: Dict[str, Any], turn_trace: List[Dict[str, Any]]) -> None:
        turn_trace.append(entry)
        self.history_traces.append(entry)
        if self.on_trace is not None:
            self.on_trace(entry)

    def _execute_tool_batch(
        self,
        calls: List[Tuple[str, str, Dict[str, Any]]],
        turn_trace: List[Dict[str, Any]],
    ) -> List[Tuple[str, str]]:
        """Execute independent Tier-1/Tier-2 tool calls in parallel; keep Tier-3/use_kg sequential."""
        can_parallel = (
            len(calls) > 1
            and all(fn_name not in _SEQUENTIAL_ONLY_TOOLS for _cid, fn_name, _args in calls)
        )
        if can_parallel:
            with ThreadPoolExecutor(max_workers=min(4, len(calls))) as pool:
                results = list(
                    pool.map(lambda item: execute_os_tool(item[1], item[2], self.ctx), calls)
                )
            outputs: List[Tuple[str, str]] = []
            for (call_id, _fn, _args), (output_json, trace_entry) in zip(calls, results):
                self._emit_trace(trace_entry, turn_trace)
                outputs.append((call_id, output_json))
            return outputs

        outputs = []
        for call_id, fn_name, parsed_args in calls:
            output_json, trace_entry = execute_os_tool(fn_name, parsed_args, self.ctx)
            self._emit_trace(trace_entry, turn_trace)
            outputs.append((call_id, output_json))
        return outputs

    def _is_openai(self) -> bool:
        return getattr(self.llm, "PROVIDER", "") == "openai" and hasattr(self.llm, "_build_responses_payload")

    def _is_local(self) -> bool:
        return getattr(self.llm, "PROVIDER", "") == "local" and hasattr(self.llm, "_chat_url")

    def _is_remote_tool_capable(self) -> bool:
        return getattr(self.llm, "PROVIDER", "") in {"nvidia", "openrouter"} and isinstance(
            getattr(self.llm, "_cfg", None), dict
        )

    def run_turn(self, user_request: str, *, on_token: Optional[TokenCallback] = None) -> OSHarnessTurnResult:
        """Run one conversational OS Harness turn with autonomous multi-step tool calling."""
        if not self.llm._ensure_initialized():
            label = getattr(self.llm, "display_name", getattr(self.llm, "MODEL", "LLM"))
            return OSHarnessTurnResult(
                answer=f"Backend {label} is unavailable: {getattr(self.llm, 'last_error', 'not initialized')}.",
                backend=str(label),
            )

        token_cb = on_token if on_token is not None else self.on_token
        if self._is_openai():
            return self._run_openai_responses_turn(user_request, token_cb=token_cb)
        if self._is_remote_tool_capable():
            return self._run_remote_chat_turn(user_request, token_cb=token_cb)
        if self._is_local():
            return self._run_local_chat_turn(user_request)

        # Graceful fallback for non-tool-calling providers (e.g., Gemini/Claude/Remote)
        label = getattr(self.llm, "display_name", getattr(self.llm, "MODEL", "LLM"))
        answer = self.llm.chat(user_request, f"Active KG: {self.ctx.db_path.name}", mode="chat")
        if token_cb is not None:
            token_cb(answer)
        return OSHarnessTurnResult(answer=answer, backend=str(label), rounds=1)

    def _stream_openai_round(
        self,
        url: str,
        headers: Dict[str, str],
        body: bytes,
        token_cb: TokenCallback,
    ) -> Tuple[Optional[str], str, List[Dict[str, Any]]]:
        """Execute one streaming `/v1/responses` round over the warm keep-alive pool."""
        req = urllib.request.Request(
            url,
            data=body,
            headers={**headers, "Accept": "text/event-stream"},
            method="POST",
        )
        opener = self.llm._opener or provider_common.default_opener()
        text_parts: List[str] = []
        tool_calls: List[Dict[str, Any]] = []
        resp_id: Optional[str] = None
        seen_call_ids: set[str] = set()

        with opener.open(req, timeout=self.llm.TIMEOUT_SECONDS) as resp:
            for raw_line in resp:
                line = raw_line.decode("utf-8", errors="replace").strip()
                if not line.startswith("data:"):
                    continue
                data_str = line[5:].strip()
                if data_str == "[DONE]":
                    break
                try:
                    event = json.loads(data_str)
                except ValueError:
                    continue
                etype = event.get("type")
                if etype == "response.output_text.delta" and isinstance(event.get("delta"), str):
                    delta = event["delta"]
                    text_parts.append(delta)
                    token_cb(delta)
                elif etype == "response.output_item.done" and isinstance(event.get("item"), dict):
                    item = event["item"]
                    if item.get("type") == "function_call":
                        cid = str(item.get("call_id") or item.get("id") or "")
                        if cid not in seen_call_ids:
                            seen_call_ids.add(cid)
                            tool_calls.append(item)
                elif etype == "response.completed" and isinstance(event.get("response"), dict):
                    resp_obj = event["response"]
                    self.llm._record_responses_usage(resp_obj)
                    if isinstance(resp_obj.get("id"), str):
                        resp_id = resp_obj["id"]
                    final_text, final_calls = self.llm._extract_responses_output(resp_obj)
                    for fc in final_calls:
                        cid = str(fc.get("call_id") or fc.get("id") or "")
                        if cid not in seen_call_ids:
                            seen_call_ids.add(cid)
                            tool_calls.append(fc)
                    if not text_parts and final_text:
                        text_parts.append(final_text)
                        token_cb(final_text)
        return resp_id, "".join(text_parts), tool_calls

    def _run_openai_responses_turn(
        self,
        user_request: str,
        *,
        token_cb: Optional[TokenCallback] = None,
    ) -> OSHarnessTurnResult:
        from repl.assistants.openai_assistant import ORIGIN, RESPONSES_URL, _STATUS_CODE_MAP

        turn_trace: List[Dict[str, Any]] = []
        tools = responses_tool_schemas()
        prev_id = self.last_response_id
        next_input: Any = (
            f"[Active KG: {self.ctx.db_path.name}]\n{user_request}"
            if prev_id is None
            else user_request
        )
        headers = {
            "Accept": "application/json",
            "Authorization": "Bearer " + str(self.llm._api_key),
            "Content-Type": "application/json",
        }
        provider_common.assert_exact_origin(RESPONSES_URL, ORIGIN)
        use_stream = token_cb is not None

        rounds_used = 0
        for round_idx in range(1, self.max_rounds + 1):
            rounds_used = round_idx
            body = self.llm._build_responses_payload(
                next_input,
                mode="chat",
                tools=tools,
                previous_response_id=prev_id,
                stream=use_stream,
            )
            payload_obj = json.loads(body.decode("utf-8"))
            payload_obj["instructions"] = OS_SYSTEM_PROMPT
            payload_obj["prompt_cache_key"] = PROMPT_CACHE_KEY
            if self.tool_reasoning_effort is not None:
                if self.tool_reasoning_effort == "none":
                    payload_obj.pop("reasoning", None)
                else:
                    payload_obj["reasoning"] = {"effort": self.tool_reasoning_effort}
            body = json.dumps(payload_obj, ensure_ascii=True, separators=(",", ":")).encode("utf-8")

            if use_stream and token_cb is not None:
                new_id, text, tool_calls = self._stream_openai_round(RESPONSES_URL, headers, body, token_cb)
                if new_id:
                    prev_id = new_id
                    self.last_response_id = prev_id
            else:
                result = provider_common.execute_request(
                    RESPONSES_URL,
                    headers=headers,
                    body=body,
                    timeout_seconds=self.llm.TIMEOUT_SECONDS,
                    status_code_map=_STATUS_CODE_MAP,
                    opener=self.llm._opener,
                )
                data = json.loads(result.raw.decode("utf-8"))
                self.llm._record_responses_usage(data)
                if isinstance(data.get("id"), str):
                    prev_id = data["id"]
                    self.last_response_id = prev_id
                text, tool_calls = self.llm._extract_responses_output(data)

            self.llm.live_verified = True
            self.llm.last_error = None

            if not tool_calls:
                in_tok = int(getattr(self.llm, "last_input_tokens", 0) or 0)
                cached_tok = int(getattr(self.llm, "last_cached_tokens", 0) or 0)
                auto_compacted = False
                try:
                    compact_thresh = int(os.environ.get("NODE_AI_COMPACT_THRESHOLD", "0") or 0)
                except ValueError:
                    compact_thresh = 0
                if compact_thresh >= 4096 and in_tok >= compact_thresh and prev_id:
                    comp_res = self.compact()
                    if comp_res.get("ok") and comp_res.get("response_id"):
                        prev_id = str(comp_res["response_id"])
                        auto_compacted = True
                return OSHarnessTurnResult(
                    answer=text or "(No text returned by OpenAI Responses API.)",
                    trace=turn_trace,
                    backend=self.llm.display_name,
                    rounds=rounds_used,
                    response_id=prev_id,
                    input_tokens=in_tok,
                    cached_tokens=cached_tok,
                    auto_compacted=auto_compacted,
                )

            parsed_calls: List[Tuple[str, str, Dict[str, Any]]] = []
            for call in tool_calls:
                call_id = str(call.get("call_id") or call.get("id") or "")
                fn_name = str(call.get("name") or "")
                raw_args = call.get("arguments") or "{}"
                try:
                    parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
                except (ValueError, TypeError):
                    parsed_args = {}
                parsed_calls.append((call_id, fn_name, parsed_args))

            batch_out = self._execute_tool_batch(parsed_calls, turn_trace)
            next_input = [
                {"type": "function_call_output", "call_id": cid, "output": out_json}
                for cid, out_json in batch_out
            ]

        return OSHarnessTurnResult(
            exhausted=True,
            answer="Reached maximum OS tool rounds without a final response.",
            trace=turn_trace,
            backend=self.llm.display_name,
            rounds=rounds_used,
            response_id=prev_id,
        )

    def _run_local_chat_turn(self, user_request: str) -> OSHarnessTurnResult:
        turn_trace: List[Dict[str, Any]] = []
        tools = chat_tool_schemas()
        self.messages.append({"role": "user", "content": f"[Active KG: {self.ctx.db_path.name}]\n{user_request}"})
        if len(self.messages) > 24:
            self.messages = [self.messages[0]] + self.messages[-20:]

        rounds_used = 0
        for round_idx in range(1, self.max_rounds + 1):
            rounds_used = round_idx
            payload: Dict[str, Any] = {
                "model": self.llm.MODEL,
                "messages": self.messages,
                "tools": tools,
                "tool_choice": "auto",
                "max_tokens": self.llm.MAX_TOKENS,
                "temperature": 0.15,
                "stream": False,
            }
            req = urllib.request.Request(
                self.llm._chat_url(),
                data=json.dumps(payload, ensure_ascii=True, separators=(",", ":")).encode("utf-8"),
                headers={"Accept": "application/json", "Content-Type": "application/json"},
                method="POST",
            )
            with self.llm._open(req) as resp:
                raw = resp.read(2_097_152)
            data = json.loads(raw.decode("utf-8"))
            usage = data.get("usage") or {}
            self.llm.total_input_tokens += int(usage.get("prompt_tokens") or 0)
            self.llm.total_output_tokens += int(usage.get("completion_tokens") or 0)
            self.llm.live_verified = True
            self.llm.last_error = None

            msg = data["choices"][0]["message"]
            tool_calls = msg.get("tool_calls") or []
            if not tool_calls:
                answer = (msg.get("content") or "").strip() or "(No text returned by local model.)"
                self.messages.append({"role": "assistant", "content": answer})
                return OSHarnessTurnResult(
                    answer=answer,
                    trace=turn_trace,
                    backend=self.llm.display_name,
                    rounds=rounds_used,
                )

            self.messages.append(msg)
            parsed_calls: List[Tuple[str, str, Dict[str, Any]]] = []
            for call in tool_calls:
                call_id = str(call.get("id") or "call_0")
                fn = call.get("function") or {}
                fn_name = str(fn.get("name") or "")
                raw_args = fn.get("arguments") or "{}"
                try:
                    parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
                except (ValueError, TypeError):
                    parsed_args = {}
                parsed_calls.append((call_id, fn_name, parsed_args))

            for cid, out_json in self._execute_tool_batch(parsed_calls, turn_trace):
                self.messages.append({"role": "tool", "tool_call_id": cid, "content": out_json})

        return OSHarnessTurnResult(
            exhausted=True,
            answer="Reached maximum local OS tool rounds without a final response.",
            trace=turn_trace,
            backend=self.llm.display_name,
            rounds=rounds_used,
        )

    def _run_remote_chat_turn(
        self,
        user_request: str,
        *,
        token_cb: Optional[TokenCallback] = None,
    ) -> OSHarnessTurnResult:
        """Run autonomous 22-tool OS Harness loop over NVIDIA NIM / OpenRouter Chat Completions."""
        from repl.assistants.remote_assistant import _NVIDIA_EFFORT_MODELS, _NVIDIA_THINKING_MODELS

        cfg = self.llm._cfg
        api_key = next((os.environ.get(var) for var in cfg["env_vars"] if os.environ.get(var)), "")
        if not api_key:
            return OSHarnessTurnResult(
                answer=f"{cfg['label']} is missing API credentials ({'/'.join(cfg['env_vars'])}).",
                backend=self.llm.display_name,
            )

        turn_trace: List[Dict[str, Any]] = []
        tools = chat_tool_schemas()
        self.messages.append({"role": "user", "content": f"[Active KG: {self.ctx.db_path.name}]\n{user_request}"})
        if len(self.messages) > 28:
            self.messages = [self.messages[0]] + self.messages[-24:]

        headers = {
            "Accept": "application/json",
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        opener = getattr(self.llm, "_opener", None) or provider_common.default_opener()
        rounds_used = 0
        for round_idx in range(1, self.max_rounds + 1):
            rounds_used = round_idx
            payload: Dict[str, Any] = {
                "model": self.llm.MODEL,
                "messages": self.messages,
                "tools": tools,
                "tool_choice": "auto",
                "max_tokens": min(int(getattr(self.llm, "MAX_TOKENS", 16384)), 16384),
                "temperature": 0.6 if self.llm.MODEL in _NVIDIA_THINKING_MODELS else 0.25,
                "stream": False,
            }
            if self.llm.MODEL in _NVIDIA_THINKING_MODELS:
                payload["chat_template_kwargs"] = {"enable_thinking": True}
                payload["parallel_tool_calls"] = True
            elif self.llm.MODEL in _NVIDIA_EFFORT_MODELS:
                eff = self.tool_reasoning_effort or getattr(self.llm, "reasoning_effort", "low")
                if eff and eff != "none":
                    payload["reasoning_effort"] = eff

            req = urllib.request.Request(
                cfg["chat_url"],
                data=json.dumps(payload, ensure_ascii=True, separators=(",", ":")).encode("utf-8"),
                headers=headers,
                method="POST",
            )
            with opener.open(req, timeout=float(getattr(self.llm, "TIMEOUT_SECONDS", 180.0))) as resp:
                raw = resp.read(4_194_304)
            data = json.loads(raw.decode("utf-8"))
            usage = data.get("usage") or {}
            in_tok = int(usage.get("prompt_tokens") or 0)
            out_tok = int(usage.get("completion_tokens") or 0)
            self.llm.total_input_tokens += in_tok
            self.llm.total_output_tokens += out_tok
            self.llm.live_verified = True
            self.llm.last_error = None

            msg = (data.get("choices") or [{}])[0].get("message") or {}
            tool_calls = msg.get("tool_calls") or []
            if not tool_calls:
                reasoning = (msg.get("reasoning_content") or "").strip()
                answer = (msg.get("content") or "").strip() or "(No text returned by remote model.)"
                self.messages.append({"role": "assistant", "content": answer})
                if token_cb is not None:
                    if self.show_thinking and reasoning:
                        token_cb(f"[thinking]\n{reasoning}\n[/thinking]\n\n")
                    token_cb(answer)
                return OSHarnessTurnResult(
                    answer=answer,
                    trace=turn_trace,
                    backend=self.llm.display_name,
                    rounds=rounds_used,
                    input_tokens=in_tok,
                )

            self.messages.append(msg)
            parsed_calls: List[Tuple[str, str, Dict[str, Any]]] = []
            for call in tool_calls:
                call_id = str(call.get("id") or "call_0")
                fn = call.get("function") or {}
                fn_name = str(fn.get("name") or "")
                raw_args = fn.get("arguments") or "{}"
                try:
                    parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
                except (ValueError, TypeError):
                    parsed_args = {}
                parsed_calls.append((call_id, fn_name, parsed_args))

            for cid, out_json in self._execute_tool_batch(parsed_calls, turn_trace):
                self.messages.append({"role": "tool", "tool_call_id": cid, "content": out_json})

        return OSHarnessTurnResult(
            exhausted=True,
            answer="Reached maximum remote OS tool rounds without a final response.",
            trace=turn_trace,
            backend=self.llm.display_name,
            rounds=rounds_used,
        )
