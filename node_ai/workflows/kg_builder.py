"""Workflow 2 — Automated Docs / Repo -> Clean SQLite KG Builder (`qwen35-router` + `qwen25-1m` + deterministic parser).

Reads Markdown, text, Python, and JSON files from any source file/folder (strictly read-only),
extracts typed `(nodes, edges)` via `qwen35-router` strict-JSON (or deterministic Markdown/AST
extraction offline), deduplicates aliases & proposes cross-document bridges via `qwen25-1m`
(when reachable), and writes a clean Node-AI-compatible SQLite KG strictly into
`state_dir/built_kgs/<name>.db`.
"""
from __future__ import annotations

import ast
from contextlib import closing
import csv
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import re
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

from node_ai.workflows.ts_extractor import extract_cli_commands, extract_symbols_optional_ts
from node_ai_runtime import state_dir as default_state_dir
from repl.state_safety import assert_safe_state_target

SUPPORTED_EXTS = {
    ".md", ".txt", ".py", ".json",
    ".js", ".mjs", ".ts", ".jsx", ".tsx",
    ".css", ".scss", ".html", ".yaml", ".yml", ".csv",
    ".rs", ".go", ".c", ".h", ".cpp", ".hpp", ".cs", ".java", ".kt", ".sh",
}
MAX_FILES = 500
MAX_FILE_BYTES = 256_000
_SKIP_DIRS = frozenset({
    "__pycache__", "node_modules", ".git", "dist", "build", "target", "coverage", ".next", ".nuxt",
})
_TRANSLATED_README_RE = re.compile(r"^readme\.[a-z]{2}(?:-[a-z0-9]+)?\.md$", re.IGNORECASE)

EXTRACT_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "nodes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "name": {"type": "string"},
                    "type": {"type": "string"},
                    "description": {"type": "string"},
                },
                "required": ["id", "name", "type"],
            },
        },
        "edges": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "from_node": {"type": "string"},
                    "to_node": {"type": "string"},
                    "type": {"type": "string"},
                },
                "required": ["from_node", "to_node", "type"],
            },
        },
    },
    "required": ["nodes", "edges"],
    "additionalProperties": False,
}

BRIDGE_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "bridges": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "from_node": {"type": "string"},
                    "to_node": {"type": "string"},
                    "type": {"type": "string"},
                },
                "required": ["from_node", "to_node", "type"],
            },
        }
    },
    "required": ["bridges"],
    "additionalProperties": False,
}


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9_]+", "_", text.strip().lower()).strip("_")[:64] or "node"


def _collect_files(source: Path, *, max_files: int = MAX_FILES) -> List[Path]:
    limit = max(1, min(int(max_files), 2000))
    if source.is_file():
        return [source] if source.suffix.lower() in SUPPORTED_EXTS else []
    files: List[Path] = []
    for path in sorted(source.rglob("*")):
        if len(files) >= limit:
            break
        rel_parts = path.relative_to(source).parts
        if any(part.startswith(".") or part in _SKIP_DIRS for part in rel_parts):
            continue
        if _TRANSLATED_README_RE.match(path.name):
            continue
        if path.is_file() and path.suffix.lower() in SUPPORTED_EXTS:
            try:
                if path.stat().st_size <= MAX_FILE_BYTES:
                    files.append(path)
            except OSError:
                continue
    return files


def _extract_python_deterministic(path: Path, text: str, doc_id: str) -> Tuple[List[Dict[str, str]], List[Dict[str, str]]]:
    nodes: List[Dict[str, str]] = []
    edges: List[Dict[str, str]] = []
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return nodes, edges

    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            cid = f"cls:{_slug(path.stem)}_{_slug(node.name)}"
            doc = (ast.get_docstring(node) or f"Class {node.name} in {path.name}").splitlines()[0][:240]
            nodes.append({"id": cid, "name": node.name, "type": "class", "description": doc})
            edges.append({"from_node": doc_id, "to_node": cid, "type": "defines"})
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            fid = f"fn:{_slug(path.stem)}_{_slug(node.name)}"
            doc = (ast.get_docstring(node) or f"Function {node.name} in {path.name}").splitlines()[0][:240]
            nodes.append({"id": fid, "name": node.name, "type": "function", "description": doc})
            edges.append({"from_node": doc_id, "to_node": fid, "type": "defines"})
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            mod = getattr(node, "module", None) or (node.names[0].name if node.names else "")
            if mod:
                mid = f"mod:{_slug(mod)}"
                nodes.append({"id": mid, "name": mod, "type": "module", "description": f"Imported module {mod}"})
                edges.append({"from_node": doc_id, "to_node": mid, "type": "imports"})
    return nodes, edges


def _extract_markdown_deterministic(path: Path, text: str, doc_id: str) -> Tuple[List[Dict[str, str]], List[Dict[str, str]]]:
    nodes: List[Dict[str, str]] = []
    edges: List[Dict[str, str]] = []
    headings = re.findall(r"^(#{1,3})\s+(.+)$", text, flags=re.MULTILINE)
    prev_id = doc_id
    for hashes, title in headings[:25]:
        clean = title.strip().strip("#").strip()
        if not clean:
            continue
        sid = f"sec:{_slug(path.stem)}_{_slug(clean)}"
        nodes.append({"id": sid, "name": clean[:120], "type": "section", "description": f"Section '{clean}' in {path.name}"})
        edges.append({"from_node": doc_id if len(hashes) <= 2 else prev_id, "to_node": sid, "type": "contains"})
        prev_id = sid
    for target in re.findall(r"\[\[([^\]]+)\]\]", text)[:20]:
        tid = f"concept:{_slug(target)}"
        nodes.append({"id": tid, "name": target.strip()[:100], "type": "concept", "description": f"Wiki-linked concept from {path.name}"})
        edges.append({"from_node": doc_id, "to_node": tid, "type": "references"})
    return nodes, edges


def _extract_js_ts_deterministic(path: Path, text: str, doc_id: str) -> Tuple[List[Dict[str, str]], List[Dict[str, str]]]:
    nodes: List[Dict[str, str]] = []
    edges: List[Dict[str, str]] = []
    seen: set[str] = set()
    for match in re.finditer(
        r"(?:export\s+(?:default\s+)?)?(?:async\s+)?(?:function|class|const|let)\s+([A-Za-z_$][A-Za-z0-9_$]{1,60})",
        text,
    ):
        sym = match.group(1)
        if sym in seen or len(seen) >= 25:
            continue
        seen.add(sym)
        if sym.startswith("use") and len(sym) > 3 and sym[3].isupper():
            ntype = "hook"
        elif sym[0].isupper():
            ntype = "component"
        else:
            ntype = "function"
        sid = f"{ntype}:{_slug(path.stem)}_{_slug(sym)}"
        nodes.append({"id": sid, "name": sym, "type": ntype, "description": f"Frontend {ntype} `{sym}` in {path.name}"})
        edges.append({"from_node": doc_id, "to_node": sid, "type": "defines"})
    for match in re.finditer(r"""from\s+['"]([^'"]+)['"]""", text):
        mod = match.group(1).strip()
        if mod and not mod.startswith("."):
            mid = f"pkg:{_slug(mod)}"
            nodes.append({"id": mid, "name": mod[:100], "type": "package", "description": f"Frontend package `{mod}`"})
            edges.append({"from_node": doc_id, "to_node": mid, "type": "imports"})
    return nodes, edges


def _extract_css_deterministic(path: Path, text: str, doc_id: str) -> Tuple[List[Dict[str, str]], List[Dict[str, str]]]:
    nodes: List[Dict[str, str]] = []
    edges: List[Dict[str, str]] = []
    for token, val in re.findall(r"(--[a-zA-Z0-9_-]+)\s*:\s*([^;}{]+);", text)[:30]:
        tid = f"css_token:{_slug(path.stem)}_{_slug(token)}"
        nodes.append({"id": tid, "name": token, "type": "css_token", "description": f"{token}: {val.strip()[:160]} ({path.name})"})
        edges.append({"from_node": doc_id, "to_node": tid, "type": "defines_token"})
    for kf in re.findall(r"@keyframes\s+([a-zA-Z0-9_-]+)", text)[:15]:
        kid = f"keyframes:{_slug(path.stem)}_{_slug(kf)}"
        nodes.append({"id": kid, "name": f"@keyframes {kf}", "type": "motion_pattern", "description": f"CSS keyframes `{kf}` in {path.name}"})
        edges.append({"from_node": doc_id, "to_node": kid, "type": "defines"})
    return nodes, edges


def _extract_csv_deterministic(path: Path, text: str, doc_id: str) -> Tuple[List[Dict[str, str]], List[Dict[str, str]]]:
    nodes: List[Dict[str, str]] = []
    edges: List[Dict[str, str]] = []
    try:
        reader = csv.DictReader(io.StringIO(text))
        headers = [h for h in (reader.fieldnames or []) if h]
        if not headers:
            return nodes, edges
        name_col = next(
            (h for h in headers if any(k in h.lower() for k in ("name", "style", "product", "category", "issue", "pattern", "title", "font"))),
            headers[0],
        )
        for idx, row in enumerate(reader):
            if idx >= 40:
                break
            title = (row.get(name_col) or f"{path.stem}_{idx + 1}").strip()
            if not title:
                continue
            parts = [f"{k}: {(v or '').strip()}" for k, v in row.items() if k and (v or "").strip()][:8]
            desc = " | ".join(parts)[:800]
            rid = f"row:{_slug(path.stem)}_{idx + 1}_{_slug(title)[:32]}"
            nodes.append({"id": rid, "name": title[:140], "type": f"csv_{_slug(path.stem)[:24]}", "description": desc})
            edges.append({"from_node": doc_id, "to_node": rid, "type": "contains"})
    except csv.Error:
        pass
    return nodes, edges


def _extract_yaml_deterministic(path: Path, text: str, doc_id: str) -> Tuple[List[Dict[str, str]], List[Dict[str, str]]]:
    nodes: List[Dict[str, str]] = []
    edges: List[Dict[str, str]] = []
    for key, val in re.findall(r"^([A-Za-z0-9_-]+)\s*:\s*(.*)$", text, flags=re.MULTILINE)[:20]:
        kid = f"yaml:{_slug(path.stem)}_{_slug(key)}"
        nodes.append({"id": kid, "name": key, "type": "config_key", "description": f"{key}: {val.strip()[:200]} ({path.name})"})
        edges.append({"from_node": doc_id, "to_node": kid, "type": "contains"})
    return nodes, edges


def _extract_file_deterministic(path: Path, text: str) -> Tuple[List[Dict[str, str]], List[Dict[str, str]]]:
    doc_id = f"doc:{_slug(path.stem)}"
    first_line = next((ln.strip().lstrip("#").strip() for ln in text.splitlines() if ln.strip()), path.name)[:240]
    nodes = [{"id": doc_id, "name": path.name, "type": "document", "description": first_line}]
    edges: List[Dict[str, str]] = []
    ext = path.suffix.lower()
    if ext == ".py":
        n2, e2 = _extract_python_deterministic(path, text, doc_id)
        nodes.extend(n2)
        edges.extend(e2)
    elif ext in (".md", ".txt", ".html"):
        n2, e2 = _extract_markdown_deterministic(path, text, doc_id)
        nodes.extend(n2)
        edges.extend(e2)
    elif ext in (".js", ".mjs", ".ts", ".jsx", ".tsx"):
        n2, e2 = _extract_js_ts_deterministic(path, text, doc_id)
        nodes.extend(n2)
        edges.extend(e2)
    elif ext in (".css", ".scss"):
        n2, e2 = _extract_css_deterministic(path, text, doc_id)
        nodes.extend(n2)
        edges.extend(e2)
    elif ext == ".csv":
        n2, e2 = _extract_csv_deterministic(path, text, doc_id)
        nodes.extend(n2)
        edges.extend(e2)
    elif ext in (".yaml", ".yml"):
        n2, e2 = _extract_yaml_deterministic(path, text, doc_id)
        nodes.extend(n2)
        edges.extend(e2)
    elif ext == ".json":
        try:
            obj = json.loads(text)
            if isinstance(obj, dict):
                for key in list(obj.keys())[:20]:
                    kid = f"key:{_slug(path.stem)}_{_slug(str(key))}"
                    nodes.append({"id": kid, "name": str(key)[:100], "type": "schema_key", "description": f"Top-level JSON key in {path.name}"})
                    edges.append({"from_node": doc_id, "to_node": kid, "type": "contains"})
        except ValueError:
            pass
    elif ext in (".rs", ".go", ".c", ".h", ".cpp", ".hpp", ".cs", ".java", ".kt", ".sh"):
        syms, _mode = extract_symbols_optional_ts(path, text, path.name)
        for sym in syms:
            sid = f"{sym['type'][:3]}:{_slug(path.stem)}_{_slug(sym['name'])}"
            nodes.append({"id": sid, "name": sym["name"], "type": sym["type"], "description": sym["description"]})
            edges.append({"from_node": doc_id, "to_node": sid, "type": "defines"})

    # Deterministic CLI command-surface extraction across all code files
    if ext in (".py", ".js", ".mjs", ".ts", ".jsx", ".tsx", ".rs", ".go", ".c", ".cpp", ".cs", ".java", ".kt", ".sh"):
        for cmd in extract_cli_commands(text, path.name):
            cid = f"cli:{_slug(path.stem)}_{_slug(cmd['name'])}"
            nodes.append({"id": cid, "name": cmd["name"], "type": "cli_command", "description": cmd["description"]})
            edges.append({"from_node": doc_id, "to_node": cid, "type": "defines_cli"})
    return nodes, edges


def build_kg_from_source(
    source_path: str | Path,
    kg_name: str,
    *,
    state_root: str | Path | None = None,
    router=None,
    offline: bool = False,
    max_files: int = MAX_FILES,
) -> Dict[str, Any]:
    """Ingest a file or folder into a fresh Node-AI-compatible SQLite KG under state_dir/built_kgs/."""
    src = Path(source_path).expanduser().resolve()
    if not src.exists():
        raise FileNotFoundError(f"Source path not found: {src}")

    files = _collect_files(src, max_files=max_files)
    if not files:
        raise ValueError(f"No supported files ({', '.join(sorted(SUPPORTED_EXTS))}) found under {src}")

    use_local = (not offline) and router is not None and router.is_reachable()
    pass1_mode = "deterministic"
    pass2_mode = "deterministic"

    nodes_by_id: Dict[str, Dict[str, str]] = {}
    edges_seen: set[Tuple[str, str, str]] = set()
    edges: List[Dict[str, str]] = []

    def add_node(item: Dict[str, Any]) -> None:
        nid = str(item.get("id") or "").strip()
        name = str(item.get("name") or nid).strip()
        if not nid or not name:
            return
        if nid not in nodes_by_id:
            nodes_by_id[nid] = {
                "id": nid[:120],
                "name": name[:160],
                "type": str(item.get("type") or "concept")[:60],
                "description": str(item.get("description") or "")[:1200],
            }
        elif len(str(item.get("description") or "")) > len(nodes_by_id[nid]["description"]):
            nodes_by_id[nid]["description"] = str(item.get("description") or "")[:1200]

    def add_edge(item: Dict[str, Any]) -> None:
        s = str(item.get("from_node") or "").strip()
        t = str(item.get("to_node") or "").strip()
        et = str(item.get("type") or "related").strip()[:60]
        if s and t and s != t and (s, t, et) not in edges_seen:
            edges_seen.add((s, t, et))
            edges.append({"from_node": s, "to_node": t, "type": et})

    # Pass 1: per-file extraction (deterministic base + optional qwen35-router enrichment)
    extractor = router.for_role("router") if use_local else None
    for fpath in files:
        try:
            text = fpath.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        det_nodes, det_edges = _extract_file_deterministic(fpath, text)
        for n in det_nodes:
            add_node(n)
        for e in det_edges:
            add_edge(e)

        if extractor is not None and len(text.strip()) >= 40:
            extracted = extractor.chat_json(
                f"Extract key technical entities (nodes) and typed relationships (edges) from `{fpath.name}`:\n\n{text[:3500]}",
                EXTRACT_SCHEMA,
                max_tokens=768,
            )
            if isinstance(extracted, dict):
                pass1_mode = f"local:{extractor.MODEL}"
                for n in extracted.get("nodes") or []:
                    if isinstance(n, dict):
                        add_node(n)
                for e in extracted.get("edges") or []:
                    if isinstance(e, dict):
                        add_edge(e)

    # Filter edges to valid endpoints
    valid_edges = [e for e in edges if e["from_node"] in nodes_by_id and e["to_node"] in nodes_by_id]

    # Pass 2: cross-document bridge discovery (qwen25-1m single pass if reachable, else shared-name links)
    if use_local and len(nodes_by_id) >= 2:
        long_llm = router.for_role("long_ctx")
        node_lines = "\n".join(
            f"- {n['id']}: {n['name']} ({n['type']}) — {n['description'][:120]}"
            for n in list(nodes_by_id.values())[:250]
        )
        bridge_res = long_llm.chat_json(
            "Propose up to 15 high-value missing cross-document bridge edges connecting related nodes below:\n\n" + node_lines,
            BRIDGE_SCHEMA,
            max_tokens=768,
        )
        if isinstance(bridge_res, dict):
            pass2_mode = f"local:{long_llm.MODEL}"
            for b in bridge_res.get("bridges") or []:
                if isinstance(b, dict):
                    s, t, et = str(b.get("from_node") or ""), str(b.get("to_node") or ""), str(b.get("type") or "related")
                    if s in nodes_by_id and t in nodes_by_id and s != t and (s, t, et) not in edges_seen:
                        edges_seen.add((s, t, et))
                        valid_edges.append({"from_node": s, "to_node": t, "type": et})

    # Write clean normalized SQLite KG strictly inside state_dir/built_kgs/
    safe_name = _slug(kg_name)
    base = Path(state_root).expanduser().resolve() if state_root else default_state_dir()
    out_dir = base / "built_kgs"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_db = out_dir / f"{safe_name}.db"
    assert_safe_state_target(out_db, [src] if src.is_file() else [])

    with closing(sqlite3.connect(out_db)) as conn, conn:
        conn.executescript(
            """
            DROP TABLE IF EXISTS edges;
            DROP TABLE IF EXISTS nodes;
            DROP TABLE IF EXISTS metadata;
            CREATE TABLE nodes (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                type TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                source_kg TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE edges (
                from_node TEXT NOT NULL,
                to_node TEXT NOT NULL,
                type TEXT NOT NULL
            );
            CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE INDEX idx_nodes_name ON nodes(name);
            CREATE INDEX idx_edges_from ON edges(from_node);
            CREATE INDEX idx_edges_to ON edges(to_node);
            """
        )
        conn.executemany(
            "INSERT INTO nodes (id, name, type, description, source_kg) VALUES (?, ?, ?, ?, ?)",
            [(n["id"], n["name"], n["type"], n["description"], safe_name) for n in nodes_by_id.values()],
        )
        conn.executemany(
            "INSERT INTO edges (from_node, to_node, type) VALUES (?, ?, ?)",
            [(e["from_node"], e["to_node"], e["type"]) for e in valid_edges],
        )
        conn.executemany(
            "INSERT INTO metadata (key, value) VALUES (?, ?)",
            [
                ("built_at", datetime.now(timezone.utc).isoformat()),
                ("source_path", str(src)),
                ("files_processed", str(len(files))),
                ("pass1_mode", pass1_mode),
                ("pass2_mode", pass2_mode),
            ],
        )

    return {
        "schema_version": "node-ai-kg-build-v1",
        "db_path": str(out_db),
        "kg_name": safe_name,
        "source_path": str(src),
        "files_processed": len(files),
        "nodes": len(nodes_by_id),
        "edges": len(valid_edges),
        "pass1_mode": pass1_mode,
        "pass2_mode": pass2_mode,
    }
