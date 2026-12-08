"""Productive AI + offline-deterministic workflows for Node-AI-V2.

Provides:
  1. `summarize_target`: Summarize active KG, workspace file/folder, or multi-KG topic.
  2. `scaffold_project`: KG-grounded multi-file blueprint preview + approval-gated write
     (refuses .db/.sqlite/.env and path traversal).
  3. `review_code_path`: Deterministic Python AST complexity/safety checks + KG pattern
     lookup + optional LLM review.
"""
from __future__ import annotations

import ast
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import re
from typing import Any, Dict, List, Optional

from node_ai.workflows.multi_kg_search import search_all_kgs
from repl.graph_access import open_graph_connection

_SUPPORTED_REVIEW_EXTS = {".py"}
_SUPPORTED_SUMMARIZE_EXTS = {".py", ".md", ".txt", ".json", ".yaml", ".yml", ".toml", ".ps1"}


def _slugify(text: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "_", (text or "app").strip().lower()).strip("_")
    return cleaned[:32] or "app"


def _deterministic_kg_outline(db_path: Path) -> str:
    with closing(open_graph_connection(db_path)) as conn:
        node_count = int(conn.execute("SELECT COUNT(*) FROM nodes").fetchone()[0])
        edge_count = int(conn.execute("SELECT COUNT(*) FROM edges").fetchone()[0])
        types = conn.execute(
            "SELECT COALESCE(CAST(type AS TEXT), 'unknown') AS t, COUNT(*) AS c "
            "FROM nodes GROUP BY t ORDER BY c DESC LIMIT 8"
        ).fetchall()
        hubs = conn.execute(
            "SELECT CAST(n.name AS TEXT) AS name, COUNT(e.from_node) AS deg "
            "FROM nodes n LEFT JOIN edges e ON n.id = e.from_node OR n.id = e.to_node "
            "GROUP BY n.id ORDER BY deg DESC LIMIT 10"
        ).fetchall()
    lines = [
        f"## Knowledge Graph Summary: `{db_path.name}`",
        f"- **Nodes:** {node_count:,} | **Edges:** {edge_count:,}",
        "",
        "### Top Node Types",
    ]
    for row in types:
        lines.append(f"- `{row['t']}`: {row['c']:,}")
    lines.append("")
    lines.append("### Top Hub Concepts")
    for row in hubs:
        lines.append(f"- **{row['name']}** (degree {row['deg']})")
    return "\n".join(lines)


def _collect_summary_text(target_path: Path, max_files: int = 20) -> tuple[str, int]:
    if target_path.is_file():
        files = [target_path]
    else:
        files = [
            p
            for p in sorted(target_path.rglob("*"))
            if p.is_file()
            and p.suffix.lower() in _SUPPORTED_SUMMARIZE_EXTS
            and not any(part.startswith(".") or part == "__pycache__" for part in p.relative_to(target_path).parts)
        ][:max_files]
    chunks: List[str] = []
    for fp in files:
        try:
            text = fp.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        rel = fp.name if target_path.is_file() else str(fp.relative_to(target_path))
        headings = [ln.strip() for ln in text.splitlines() if ln.lstrip().startswith(("#", "def ", "class "))][:12]
        snippet = "\n".join(headings) if headings else text[:400].strip()
        chunks.append(f"### `{rel}` ({len(text.splitlines())} lines)\n{snippet}")
    return "\n\n".join(chunks), len(files)


def summarize_target(
    target: str,
    *,
    db_path: Path,
    kg_root: Path,
    workspace_root: Path,
    state_root: Path,
    llm: Any = None,
    offline: bool = False,
) -> Dict[str, Any]:
    """Summarize active KG (`kg`), a file/folder path, or a multi-KG topic (`topic:<query>`)."""
    raw_target = (target or "kg").strip()
    source_excerpt = ""
    source_kind = "kg"

    if raw_target.lower() == "kg":
        source_kind = "kg"
        source_excerpt = _deterministic_kg_outline(db_path)
    elif raw_target.lower().startswith("topic:"):
        source_kind = "topic"
        topic = raw_target.split(":", 1)[1].strip()
        res = search_all_kgs(topic, kg_root, state_root=state_root, top_kgs=5, limit=15, no_llm=True)
        hits = res.get("hits") or []
        lines = [f"## Multi-KG Topic Summary: `{topic}`", f"- **Matched hits:** {len(hits)}"]
        for h in hits[:12]:
            lines.append(f"- **{h.get('name')}** (`{h.get('kg')}`): {(h.get('description') or '')[:180]}")
        source_excerpt = "\n".join(lines)
    else:
        source_kind = "path"
        path = Path(raw_target)
        if not path.is_absolute():
            path = (workspace_root / path).resolve()
        if not path.exists():
            raise FileNotFoundError(f"Summarize target not found: {raw_target}")
        excerpt, count = _collect_summary_text(path)
        source_excerpt = f"## Path Summary: `{raw_target}` ({count} file(s))\n\n{excerpt}"

    mode = "offline-deterministic"
    summary_text = source_excerpt
    if not offline and llm is not None and getattr(llm, "_ensure_initialized", None):
        try:
            if llm._ensure_initialized():
                prompt = (
                    "Produce a concise, structured executive summary (key themes, architecture/hubs, "
                    "and actionable next steps) from the following material:\n\n"
                    f"{source_excerpt[:9000]}"
                )
                generated = llm.chat(prompt, "", mode="chat")
                if generated and not generated.lower().startswith(("openai (", "local model (")):
                    summary_text = generated
                    mode = getattr(llm, "display_name", getattr(llm, "MODEL", "llm"))
        except Exception:
            pass

    return {
        "schema_version": "node-ai-summarize-v1",
        "target": raw_target,
        "kind": source_kind,
        "mode": mode,
        "summary": summary_text,
    }


def _default_scaffold_blueprint(spec: str, kg_hints: List[str]) -> Dict[str, Any]:
    pkg = _slugify(spec)
    hints_md = "\n".join(f"- {h}" for h in kg_hints) if kg_hints else "- Grounded in Node-AI-V2 clean architecture"
    files = [
        {
            "path": "README.md",
            "content": (
                f"# {pkg}\n\n"
                f"Generated from specification: **{spec}**\n\n"
                f"## KG Grounding Notes\n{hints_md}\n\n"
                f"## Quick Start\n```bash\npython -m {pkg}.cli --help\npytest -q\n```\n"
            ),
        },
        {
            "path": f"{pkg}/__init__.py",
            "content": f'"""Scaffolded package for: {spec}."""\n\n__all__ = ["run_task"]\n\nfrom .core import run_task\n',
        },
        {
            "path": f"{pkg}/core.py",
            "content": (
                f'"""Core logic for {pkg}."""\n'
                "from __future__ import annotations\n\n"
                "from typing import Any, Dict\n\n\n"
                "def run_task(payload: str) -> Dict[str, Any]:\n"
                '    """Process one input payload deterministically."""\n'
                "    cleaned = (payload or '').strip()\n"
                '    return {"ok": bool(cleaned), "input": cleaned, "length": len(cleaned)}\n'
            ),
        },
        {
            "path": f"{pkg}/cli.py",
            "content": (
                f'"""CLI entrypoint for {pkg}."""\n'
                "import argparse\n"
                "import json\n"
                "from .core import run_task\n\n\n"
                "def main(argv=None) -> int:\n"
                f'    parser = argparse.ArgumentParser(description="{spec}")\n'
                '    parser.add_argument("payload", nargs="?", default="hello")\n'
                "    args = parser.parse_args(argv)\n"
                "    print(json.dumps(run_task(args.payload), indent=2))\n"
                "    return 0\n\n\n"
                'if __name__ == "__main__":\n'
                "    raise SystemExit(main())\n"
            ),
        },
        {
            "path": f"tests/test_{pkg}.py",
            "content": (
                f"from {pkg}.core import run_task\n\n\n"
                "def test_run_task_basic():\n"
                '    res = run_task("sample")\n'
                '    assert res["ok"] is True\n'
                '    assert res["length"] == 6\n'
            ),
        },
    ]
    return {"files": files, "notes": f"Deterministic Python package blueprint for '{spec}'."}


def scaffold_project(
    spec: str,
    output_dir: str | Path,
    *,
    db_path: Path,
    workspace_root: Path,
    llm: Any = None,
    offline: bool = False,
    approved: bool = False,
) -> Dict[str, Any]:
    """Generate a KG-grounded multi-file blueprint and write only when `approved=True`."""
    clean_spec = (spec or "").strip()
    if not clean_spec:
        raise ValueError("Scaffold specification is required.")

    out_path = Path(output_dir)
    if not out_path.is_absolute():
        out_path = (workspace_root / out_path).resolve()

    kg_hints: List[str] = []
    if db_path.is_file():
        try:
            terms = [t for t in re.findall(r"[a-zA-Z0-9_]{3,}", clean_spec.lower())][:5]
            if terms:
                clauses = " OR ".join("lower(name) LIKE ?" for _ in terms)
                params = [f"%{t}%" for t in terms]
                with closing(open_graph_connection(db_path)) as conn:
                    rows = conn.execute(
                        f"SELECT CAST(name AS TEXT) AS name, substr(CAST(description AS TEXT), 1, 140) AS d "
                        f"FROM nodes WHERE {clauses} LIMIT 5",
                        params,
                    ).fetchall()
                kg_hints = [f"{r['name']}: {r['d']}" for r in rows]
        except Exception:
            kg_hints = []

    blueprint = _default_scaffold_blueprint(clean_spec, kg_hints)
    generator = "offline-deterministic"

    if not offline and llm is not None and getattr(llm, "_ensure_initialized", None):
        try:
            if llm._ensure_initialized():
                prompt = (
                    f"Return ONLY valid JSON with shape {{\"files\": [{{\"path\": \"...\", \"content\": \"...\"}}], \"notes\": \"...\"}} "
                    f"for scaffolding: {clean_spec}\n"
                    f"KG patterns: {json.dumps(kg_hints)}\n"
                    "Keep it concise (3-6 files), clean Python, never include .db or .env files."
                )
                raw = llm.chat(prompt, "", mode="code")
                start, end = raw.find("{"), raw.rfind("}")
                if start >= 0 and end > start:
                    parsed = json.loads(raw[start : end + 1])
                    if isinstance(parsed, dict) and isinstance(parsed.get("files"), list) and parsed["files"]:
                        blueprint = parsed
                        generator = getattr(llm, "display_name", getattr(llm, "MODEL", "llm"))
        except Exception:
            pass

    from node_ai.os_harness import validate_safe_relative_file

    validated: List[tuple[Path, str, str]] = []
    for item in blueprint["files"]:
        rel_path = str(item.get("path", "")).strip()
        content = str(item.get("content", ""))
        target = validate_safe_relative_file(out_path, rel_path)
        validated.append((target, rel_path, content))

    written_paths: List[str] = []
    status = "preview"
    if approved:
        for target, _rel, content in validated:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
            written_paths.append(str(target))
        status = "written"

    return {
        "schema_version": "node-ai-scaffold-v1",
        "spec": clean_spec,
        "output_dir": str(out_path),
        "status": status,
        "generator": generator,
        "notes": blueprint.get("notes", ""),
        "files": [{"path": rel, "content": content} for _t, rel, content in validated],
        "written": written_paths,
    }


def _analyze_python_file(path: Path, rel_label: str) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    source = path.read_text(encoding="utf-8", errors="replace")
    lines = source.splitlines()
    if len(lines) > 550:
        findings.append({
            "severity": "medium",
            "file": rel_label,
            "line": 1,
            "rule": "file-length",
            "message": f"File has {len(lines)} lines (>550 modularity threshold).",
        })
    try:
        tree = ast.parse(source, filename=rel_label)
    except SyntaxError as exc:
        findings.append({
            "severity": "high",
            "file": rel_label,
            "line": exc.lineno or 1,
            "rule": "syntax-error",
            "message": f"SyntaxError: {exc.msg}",
        })
        return findings

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            end_ln = getattr(node, "end_lineno", node.lineno) or node.lineno
            fn_len = end_ln - node.lineno + 1
            if fn_len > 90:
                findings.append({
                    "severity": "medium",
                    "file": rel_label,
                    "line": node.lineno,
                    "rule": "long-function",
                    "message": f"Function `{node.name}` spans {fn_len} lines; consider extracting helpers.",
                })
        elif isinstance(node, ast.ExceptHandler) and node.type is None:
            findings.append({
                "severity": "high",
                "file": rel_label,
                "line": node.lineno,
                "rule": "bare-except",
                "message": "Bare `except:` swallows KeyboardInterrupt/SystemExit; catch `Exception` or specific types.",
            })
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in {"eval", "exec"}:
                findings.append({
                    "severity": "high",
                    "file": rel_label,
                    "line": node.lineno,
                    "rule": "dynamic-exec",
                    "message": f"Use of `{node.func.id}()` carries code-injection risk.",
                })
            elif isinstance(node.func, ast.Attribute) and node.func.attr in {"read_text", "write_text"}:
                has_enc = any(kw.arg == "encoding" for kw in node.keywords)
                if not has_enc:
                    findings.append({
                        "severity": "medium",
                        "file": rel_label,
                        "line": node.lineno,
                        "rule": "missing-utf8-encoding",
                        "message": f"`{node.func.attr}()` without explicit `encoding=\"utf-8\"` risks Windows cp1252 crashes.",
                    })
    return findings


def review_code_path(
    target_path: str | Path,
    *,
    db_path: Path,
    workspace_root: Path,
    llm: Any = None,
    offline: bool = False,
) -> Dict[str, Any]:
    """Run deterministic Python AST review + optional LLM review on a file or directory."""
    path = Path(target_path)
    if not path.is_absolute():
        path = (workspace_root / path).resolve()
    if not path.exists():
        raise FileNotFoundError(f"Review target not found: {target_path}")

    if path.is_file():
        py_files = [path] if path.suffix.lower() in _SUPPORTED_REVIEW_EXTS else []
    else:
        py_files = [
            p
            for p in sorted(path.rglob("*.py"))
            if not any(part.startswith(".") or part == "__pycache__" for part in p.relative_to(path).parts)
        ][:40]

    findings: List[Dict[str, Any]] = []
    for fp in py_files:
        try:
            rel = str(fp.relative_to(workspace_root))
        except ValueError:
            rel = fp.name
        findings.extend(_analyze_python_file(fp, rel))

    sev_rank = {"high": 0, "medium": 1, "low": 2}
    findings.sort(key=lambda item: (sev_rank.get(item["severity"], 3), item["file"], item["line"]))
    counts = dict(Counter(f["severity"] for f in findings))

    llm_review = None
    mode = "offline-ast"
    if not offline and llm is not None and getattr(llm, "_ensure_initialized", None):
        try:
            if llm._ensure_initialized():
                prompt = (
                    f"Review these static AST findings for `{target_path}` and provide 3 concise, "
                    f"high-impact refactoring recommendations:\n{json.dumps(findings[:15], indent=2)}"
                )
                resp = llm.chat(prompt, "", mode="code")
                if resp and not resp.lower().startswith(("openai (", "local model (")):
                    llm_review = resp
                    mode = getattr(llm, "display_name", getattr(llm, "MODEL", "llm"))
        except Exception:
            pass

    return {
        "schema_version": "node-ai-review-v1",
        "target": str(target_path),
        "files_scanned": len(py_files),
        "severity_counts": counts,
        "findings": findings,
        "mode": mode,
        "llm_review": llm_review,
    }
