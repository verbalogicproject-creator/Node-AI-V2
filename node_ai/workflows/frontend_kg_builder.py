"""Curated Frontend-Design Expert KG-RAG Builder.

Ingests the 3 complementary frontend-design skill repositories (strictly read-only):
  1. impeccable-main (skill/SKILL.src.md, skill/agents/*.md, skill/reference/*.md)
  2. taste-skill-main (skills/taste-skill/SKILL.md, skills/taste-skill/references/*.md)
  3. ui-ux-pro-max-skill-main (src/ui-ux-pro-max/data/*.csv, web stacks/*.csv, scripts/*.py)

Synthesizes a unified, cross-linked SQLite Knowledge Graph (`state_dir/built_kgs/<name>.db`),
builds its isolated TF-IDF index (`state_dir/indexes/tfidf-<hash>.db`), and generates an
interactive 2D dashboard (`state_dir/visualizations/`).
"""
from __future__ import annotations

import ast
from collections import Counter
from contextlib import closing
import csv
from datetime import datetime, timezone
import hashlib
import io
import json
import math
from pathlib import Path
import re
import sqlite3
from typing import Any, Dict, List, Optional, Sequence, Tuple

from node_ai.workflows.viz_generator import generate_visualization
from node_ai_runtime import state_dir as default_state_dir
from repl.state_safety import assert_safe_state_target
from repl.utils.kg_retriever import build_fts5_index

WEB_FRONTEND_STACKS = frozenset({
    "html-tailwind", "nextjs", "react", "shadcn", "vue",
    "nuxt-ui", "nuxtjs", "svelte", "astro", "angular",
})

CONCEPT_HUBS: Dict[str, Tuple[str, ...]] = {
    "motion": ("motion", "animate", "animation", "gsap", "transition", "hover", "keyframe", "micro-interaction"),
    "typography": ("typography", "font", "serif", "sans", "heading", "typeface", "letter-spacing", "readability"),
    "color": ("color", "palette", "contrast", "dark mode", "light mode", "accent", "hex", "colorize", "theme"),
    "layout": ("layout", "grid", "spacing", "responsive", "bento", "hero", "section", "whitespace", "adapt"),
    "cards": ("card", "surface", "glassmorphism", "elevation", "shadow", "border"),
    "accessibility": ("accessibility", "a11y", "aria", "wcag", "keyboard", "focus", "reduced-motion", "contrast"),
    "performance": ("performance", "perf", "core web vitals", "lcp", "cls", "lazy", "bundle", "compositor", "react"),
    "copywriting": ("copy", "voice", "microcopy", "cta", "headline", "clarify", "register", "tells"),
    "forms": ("form", "input", "validation", "button", "checkbox", "select", "checkout"),
    "navigation": ("navigation", "navbar", "sidebar", "menu", "scroll", "breadcrumb", "tab"),
    "audit": ("audit", "review", "checklist", "finish", "craft", "gate", "qa"),
    "anti_slop": ("slop", "taste", "bolder", "anti-pattern", "generic", "cliche", "avoid", "don't"),
    "interactive_cli": ("cli", "terminal", "repl", "xterm", "pyodide", "pyscript", "webcontainer", "wasm", "playground", "sandbox"),
}

BROWSER_RUNTIME_SPECS: Tuple[Dict[str, str], ...] = (
    {
        "id": "runtime:pyscript_terminal",
        "name": "Browser Runtime: PyScript Terminal (Python + SQLite WASM)",
        "description": (
            "Languages: Python 3 + stdlib sqlite3 (WASM) | Hosting: Static (GitHub Pages/Vercel/Cloudflare, zero backend) | "
            "Setup: Pin exact PyScript release CSS/JS (`https://pyscript.net/releases/2025.2.3/core.css` & `core.js`) and "
            "`<script type='py' terminal worker>` | Perf: LAZY-LOAD on user click (never block initial paint with 10-15 MB Pyodide download) | "
            "Limits: Sandboxed in browser; install pure-Python wheels via `micropip.install()`, no OS subprocesses."
        ),
    },
    {
        "id": "runtime:pyodide_xterm_cli",
        "name": "Browser Runtime: Pyodide Web Worker + Xterm.js Custom CLI",
        "description": (
            "Languages: Python 3 + sqlite3 + FTS5 + micropip | Hosting: Static (zero backend, zero RCE risk) | "
            "Setup: Custom Xterm.js terminal themed to match site hex tokens, communicating with Pyodide inside a Web Worker "
            "so execution never freezes the UI thread | Best for: RAG/KG-RAG live retrieval demos, interactive Python/SQLite sandboxes | "
            "Perf: Lazy-load worker on button click with explicit loading state."
        ),
    },
    {
        "id": "runtime:webcontainers_node_ts",
        "name": "Browser Runtime: StackBlitz WebContainers (Node.js + npm + TS)",
        "description": (
            "Languages: Real Node.js, npm, TypeScript, Vite inside browser | Hosting: Static with required COOP/COEP headers "
            "(`Cross-Origin-Opener-Policy: same-origin` and `Cross-Origin-Embedder-Policy: require-corp`) | "
            "Setup: `@webcontainer/api` boot + mount virtual FS + pipe process stdout/stdin to Xterm.js | "
            "Perf: Lazy-boot on user click; provide fallback notice if crossOriginIsolated is false."
        ),
    },
    {
        "id": "runtime:esbuild_wasm_sandbox",
        "name": "Browser Runtime: esbuild-wasm + Sandboxed Iframe JS/TS Runner",
        "description": (
            "Languages: JavaScript, TypeScript, JSX/React | Hosting: Static (no COOP/COEP headers required) | "
            "Setup: `esbuild-wasm` compiles TS/JSX in-browser in <50ms and runs inside `<iframe sandbox='allow-scripts'>` | "
            "Best for: Lightweight interactive TS/React code snippets and component playgrounds with fast cold start."
        ),
    },
    {
        "id": "runtime:xterm_fastapi_pty_local",
        "name": "Browser Runtime: Xterm.js + FastAPI WebSocket + PTY (Local/Container ONLY)",
        "description": (
            "Languages: Full OS shell (python, node, pip, npm, git) | Hosting: Localhost 127.0.0.1 or isolated Docker container ONLY | "
            "Setup: Xterm.js frontend over WebSocket to FastAPI/Starlette using `pywinpty` (Windows) or `pty` (Linux/WSL) | "
            "SECURITY RULE: Bind strictly to 127.0.0.1 or ephemeral container with auth token and command/idle timeouts; "
            "NEVER expose unauthenticated host PTY on the public internet."
        ),
    },
)

_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9_]{1,}")


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9_]+", "_", (text or "").strip().lower()).strip("_")[:64] or "node"


def _find_repo_root(base: Path, marker_rel: str) -> Optional[Path]:
    """Find a repo root even when GitHub zip extraction nests <repo>/<repo>/."""
    if (base / marker_rel).exists():
        return base
    for child in sorted(base.iterdir()) if base.is_dir() else []:
        if not child.is_dir() or child.name.startswith("."):
            continue
        if (child / marker_rel).exists():
            return child
        nested = child / child.name
        if nested.is_dir() and (nested / marker_rel).exists():
            return nested
    return None


def _parse_markdown_guide(path: Path) -> Tuple[str, str, List[Tuple[str, str]]]:
    """Return (title, summary_description, [(section_title, section_excerpt), ...])."""
    text = path.read_text(encoding="utf-8", errors="replace")
    # Strip optional YAML frontmatter and capture name/description if present
    fm_desc = ""
    fm_name = ""
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) == 3:
            fm = parts[1]
            m_name = re.search(r"^name\s*:\s*(.+)$", fm, flags=re.MULTILINE)
            m_desc = re.search(r"^description\s*:\s*(.+)$", fm, flags=re.MULTILINE)
            if m_name:
                fm_name = m_name.group(1).strip().strip("'\"")
            if m_desc:
                fm_desc = m_desc.group(1).strip().strip("'\"")
            text = parts[2]

    lines = text.splitlines()
    title = fm_name
    if not title:
        for ln in lines:
            if ln.startswith("# "):
                title = ln[2:].strip()
                break
    if not title:
        title = path.stem.replace("-", " ").replace("_", " ").title()

    sections: List[Tuple[str, str]] = []
    cur_heading: Optional[str] = None
    cur_buf: List[str] = []
    for ln in lines:
        m = re.match(r"^##\s+(.+)$", ln)
        if m:
            if cur_heading is not None:
                sections.append((cur_heading, " ".join(cur_buf).strip()[:900]))
            cur_heading = m.group(1).strip().strip("#").strip()
            cur_buf = []
        elif cur_heading is not None and len(cur_buf) < 20:
            stripped = ln.strip()
            if stripped and not stripped.startswith("```"):
                cur_buf.append(stripped)
    if cur_heading is not None:
        sections.append((cur_heading, " ".join(cur_buf).strip()[:900]))

    body_preview = " ".join(ln.strip() for ln in lines if ln.strip() and not ln.startswith("#"))[:750]
    summary = f"{fm_desc} | {body_preview}".strip(" |") if fm_desc else body_preview
    return title[:140], summary[:1100], sections[:30]


def _read_csv_rows(path: Path) -> List[Dict[str, str]]:
    text = path.read_text(encoding="utf-8", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    return [
        {str(k).strip(): (v or "").strip() for k, v in row.items() if k is not None}
        for row in reader
    ]


def _build_isolated_tfidf(db_path: Path, state_root: Path) -> Dict[str, Any]:
    graph_hash = hashlib.sha256(str(db_path.resolve()).encode("utf-8")).hexdigest()[:16]
    idx_dir = state_root / "indexes"
    idx_dir.mkdir(parents=True, exist_ok=True)
    out_db = idx_dir / f"tfidf-{graph_hash}.db"
    assert_safe_state_target(out_db, [db_path])

    with closing(sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True)) as src_conn:
        rows = src_conn.execute(
            "SELECT CAST(id AS TEXT), CAST(name AS TEXT), CAST(description AS TEXT) FROM nodes"
        ).fetchall()

    doc_count = len(rows)
    df: Counter = Counter()
    doc_tfs: List[Tuple[str, Counter]] = []
    for nid, name, desc in rows:
        counts = Counter(_TOKEN_RE.findall(f"{name or ''} {name or ''} {desc or ''}".lower()))
        if counts:
            doc_tfs.append((nid, counts))
            for tok in counts:
                df[tok] += 1

    batch = []
    for nid, counts in doc_tfs:
        total = sum(counts.values()) or 1
        for tok, cnt in counts.items():
            idf = math.log((doc_count + 1) / (df[tok] + 1)) + 1.0
            batch.append((nid, tok, round((cnt / total) * idf, 6)))

    with closing(sqlite3.connect(out_db)) as conn, conn:
        conn.executescript(
            "DROP TABLE IF EXISTS tfidf_index;"
            "DROP TABLE IF EXISTS index_meta;"
            "CREATE TABLE index_meta (key TEXT PRIMARY KEY, value TEXT);"
            "CREATE TABLE tfidf_index (node_id TEXT NOT NULL, term TEXT NOT NULL, score REAL NOT NULL);"
            "CREATE INDEX idx_tfidf_term ON tfidf_index(term);"
            "CREATE INDEX idx_tfidf_node ON tfidf_index(node_id);"
        )
        conn.executemany("INSERT INTO tfidf_index VALUES (?, ?, ?)", batch)
        conn.executemany(
            "INSERT INTO index_meta VALUES (?, ?)",
            [
                ("source_db", str(db_path.resolve())),
                ("doc_count", str(doc_count)),
                ("term_count", str(len(df))),
                ("entries", str(len(batch))),
            ],
        )
    return {"index_path": str(out_db), "docs": doc_count, "terms": len(df), "entries": len(batch)}


def build_frontend_design_kg(
    source_root: str | Path,
    *,
    kg_name: str = "frontend_design_kg",
    state_root: str | Path | None = None,
    include_all_stacks: bool = False,
    generate_dashboard: bool = True,
) -> Dict[str, Any]:
    """Build a curated, cross-linked Frontend-Design Expert KG from the 3 repos under `source_root`."""
    root = Path(source_root).expanduser().resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"Frontend-design source directory not found: {root}")

    nodes_by_id: Dict[str, Dict[str, str]] = {}
    edges_seen: set[Tuple[str, str, str]] = set()
    edges: List[Dict[str, str]] = []
    files_processed = 0
    repos_found: List[str] = []

    def add_node(nid: str, name: str, ntype: str, desc: str) -> str:
        clean_id = nid.strip()[:120]
        clean_name = (name or clean_id).strip()[:160]
        clean_desc = (desc or "").strip()[:1200]
        if clean_id not in nodes_by_id:
            nodes_by_id[clean_id] = {
                "id": clean_id,
                "name": clean_name,
                "type": ntype[:60],
                "description": clean_desc,
            }
        elif len(clean_desc) > len(nodes_by_id[clean_id]["description"]):
            nodes_by_id[clean_id]["description"] = clean_desc
        return clean_id

    def add_edge(src_id: str, dst_id: str, etype: str) -> None:
        if src_id and dst_id and src_id != dst_id:
            key = (src_id, dst_id, etype[:60])
            if key not in edges_seen:
                edges_seen.add(key)
                edges.append({"from_node": src_id, "to_node": dst_id, "type": etype[:60]})

    def link_concept_hubs(nid: str, text_blob: str) -> None:
        low = text_blob.lower()
        for hub_key, kws in CONCEPT_HUBS.items():
            if any(kw in low for kw in kws):
                add_edge(nid, f"hub:{hub_key}", "covers_domain")

    # Seed the 13 canonical cross-repo concept hubs
    for hub_key, kws in CONCEPT_HUBS.items():
        add_node(
            f"hub:{hub_key}",
            hub_key.replace("_", " ").title(),
            "concept_hub",
            f"Cross-repo frontend design hub for {hub_key.replace('_', ' ')} ({', '.join(kws[:6])}).",
        )

    # Seed curated interactive in-browser CLI / code-execution runtime patterns
    for rt in BROWSER_RUNTIME_SPECS:
        rt_id = add_node(rt["id"], rt["name"], "browser_runtime", rt["description"])
        add_edge(rt_id, "hub:interactive_cli", "covers_domain")
        add_edge(rt_id, "hub:performance", "covers_domain")
        add_edge(rt_id, "hub:audit", "covers_domain")

    # ------------------------------------------------------------------
    # Repo 1: impeccable-main
    # ------------------------------------------------------------------
    impeccable_root = _find_repo_root(root, "skill/SKILL.src.md") or _find_repo_root(root, "skill/reference")
    if impeccable_root is not None:
        repos_found.append("impeccable-main")
        r_id = add_node(
            "repo:impeccable",
            "Impeccable Frontend Skill",
            "repo",
            "Craft-floor frontend engineering skill, specialist reviewers, and reference specifications.",
        )
        skill_md = impeccable_root / "skill" / "SKILL.src.md"
        if skill_md.is_file():
            files_processed += 1
            title, desc, sections = _parse_markdown_guide(skill_md)
            sid = add_node("skill:impeccable_core", title, "skill", desc)
            add_edge(r_id, sid, "contains")
            link_concept_hubs(sid, f"{title} {desc}")
            for sec_title, sec_desc in sections:
                sec_id = add_node(f"sec:impeccable_{_slug(sec_title)}", sec_title, "reference_guide", sec_desc)
                add_edge(sid, sec_id, "defines_section")
                link_concept_hubs(sec_id, f"{sec_title} {sec_desc}")

        agents_dir = impeccable_root / "skill" / "agents"
        if agents_dir.is_dir():
            for fp in sorted(agents_dir.glob("*.md")):
                files_processed += 1
                title, desc, _ = _parse_markdown_guide(fp)
                aid = add_node(f"agent:{_slug(fp.stem)}", title, "reviewer_agent", desc)
                add_edge(r_id, aid, "provides_reviewer")
                link_concept_hubs(aid, f"{fp.stem} {title} {desc}")

        ref_dir = impeccable_root / "skill" / "reference"
        if ref_dir.is_dir():
            for fp in sorted(ref_dir.glob("*.md")):
                files_processed += 1
                title, desc, ref_sections = _parse_markdown_guide(fp)
                gid = add_node(f"ref:impeccable_{_slug(fp.stem)}", f"Impeccable: {title}", "reference_guide", desc)
                add_edge(r_id, gid, "contains")
                link_concept_hubs(gid, f"{fp.stem} {title} {desc}")
                for sec_title, sec_desc in ref_sections:
                    if not sec_desc:
                        continue
                    sec_id = add_node(
                        f"rule:imp_{_slug(fp.stem)[:20]}_{_slug(sec_title)[:32]}",
                        f"Impeccable [{fp.stem}]: {sec_title}",
                        "design_rule",
                        sec_desc,
                    )
                    add_edge(gid, sec_id, "defines_section")
                    link_concept_hubs(sec_id, f"{fp.stem} {sec_title} {sec_desc}")

    # Shared lookups populated across taste-skill and ui-ux-pro-max
    style_lookup: Dict[str, str] = {}
    palette_lookup: Dict[str, str] = {}
    font_nodes: List[Tuple[str, str]] = []

    # ------------------------------------------------------------------
    # Repo 2: taste-skill-main
    # ------------------------------------------------------------------
    taste_root = _find_repo_root(root, "skills/taste-skill/SKILL.md") or _find_repo_root(root, "skills/taste-skill/references")
    if taste_root is not None:
        repos_found.append("taste-skill-main")
        r_id = add_node(
            "repo:taste_skill",
            "Taste-Skill Anti-Slop Design System",
            "repo",
            "High-taste anti-slop frontend references covering layout, cards, copywriting, motion, effects, palettes, typography, UI components, and quality gates.",
        )
        taste_skill_dir = taste_root / "skills" / "taste-skill"
        skill_md = taste_skill_dir / "SKILL.md"
        if skill_md.is_file():
            files_processed += 1
            title, desc, sections = _parse_markdown_guide(skill_md)
            sid = add_node("skill:taste_skill_core", title, "skill", desc)
            add_edge(r_id, sid, "contains")
            link_concept_hubs(sid, f"{title} {desc}")
            for sec_title, sec_desc in sections:
                sec_id = add_node(f"sec:taste_{_slug(sec_title)}", sec_title, "design_rule", sec_desc)
                add_edge(sid, sec_id, "defines_section")
                link_concept_hubs(sec_id, f"{sec_title} {sec_desc}")

        ref_dir = taste_skill_dir / "references"
        if ref_dir.is_dir():
            for fp in sorted(ref_dir.glob("*.md")):
                files_processed += 1
                title, desc, ref_sections = _parse_markdown_guide(fp)
                gid = add_node(f"ref:taste_{_slug(fp.stem)}", f"Taste: {title}", "reference_guide", desc)
                add_edge(r_id, gid, "contains")
                link_concept_hubs(gid, f"{fp.stem} {title} {desc}")
                for sec_title, sec_desc in ref_sections:
                    if not sec_desc:
                        continue
                    sec_id = add_node(
                        f"rule:taste_{_slug(fp.stem)[:20]}_{_slug(sec_title)[:32]}",
                        f"Taste [{fp.stem}]: {sec_title}",
                        "design_rule",
                        sec_desc,
                    )
                    add_edge(gid, sec_id, "defines_section")
                    link_concept_hubs(sec_id, f"{fp.stem} {sec_title} {sec_desc}")

        # 2a. Curated palettes.json
        palettes_json = taste_skill_dir / "library" / "palettes.json"
        if palettes_json.is_file():
            files_processed += 1
            try:
                pal_items = json.loads(palettes_json.read_text(encoding="utf-8", errors="replace"))
            except Exception:
                pal_items = []
            if isinstance(pal_items, list):
                for item in pal_items:
                    if not isinstance(item, dict):
                        continue
                    pid = _slug(str(item.get("id") or item.get("name") or ""))
                    if not pid:
                        continue
                    pname = str(item.get("name") or pid)
                    trades = ", ".join(str(t) for t in (item.get("trades") or []))
                    tags = ", ".join(str(t) for t in (item.get("tags") or []))
                    fields = item.get("fields") or []
                    fields_str = ", ".join(
                        f"{f.get('bg','')}/{f.get('ink','')}" for f in fields if isinstance(f, dict)
                    )
                    seen_in = ", ".join(str(s) for s in (item.get("seenIn") or [])[:4])
                    desc = (
                        f"Bg={item.get('bg','')} Surface={item.get('surface','')} Ink={item.get('ink','')} "
                        f"Muted={item.get('muted','')} Accent={item.get('accent','')} AccentInk={item.get('accentInk','')} "
                        f"Fields=[{fields_str}] | Trades: {trades} | Tags: {tags} | "
                        f"Note: {item.get('note','')} | SeenIn: {seen_in}"
                    )
                    nid = add_node(f"palette:taste_{pid}", f"Taste Palette: {pname} ({pid})", "color_palette", desc)
                    add_edge(r_id, nid, "defines_palette")
                    add_edge(nid, "hub:color", "covers_domain")
                    for tr in (item.get("trades") or []):
                        palette_lookup.setdefault(str(tr).strip().lower(), nid)

        # 2b. Curated type.json
        type_json = taste_skill_dir / "library" / "type.json"
        if type_json.is_file():
            files_processed += 1
            try:
                type_items = json.loads(type_json.read_text(encoding="utf-8", errors="replace"))
            except Exception:
                type_items = []
            if isinstance(type_items, list):
                for item in type_items:
                    if not isinstance(item, dict):
                        continue
                    tid = _slug(str(item.get("id") or ""))
                    if not tid:
                        continue
                    disp = item.get("display") if isinstance(item.get("display"), dict) else {}
                    txt = item.get("text") if isinstance(item.get("text"), dict) else {}
                    mono = item.get("mono") if isinstance(item.get("mono"), dict) else {}
                    disp_fam = str(disp.get("family") or tid)
                    txt_fam = str(txt.get("family") or disp_fam)
                    mono_fam = str(mono.get("family") or "")
                    moods = ", ".join(str(m) for m in (item.get("moods") or []))
                    kinds = ", ".join(
                        f"{k}:{v}" for k, v in (item.get("kinds") or {}).items()
                    ) if isinstance(item.get("kinds"), dict) else ""
                    suits = ", ".join(str(s) for s in (item.get("suits") or [])) if isinstance(item.get("suits"), list) else str(item.get("suits") or "")
                    desc = (
                        f"Class: {item.get('class','')} | Display: {disp_fam} w={disp.get('w','')} "
                        f"tracking={disp.get('tracking','')} trackingXl={disp.get('trackingXl','')} | "
                        f"Text: {txt_fam} w={txt.get('w','')} | Mono: {mono_fam} | "
                        f"Moods: {moods} | Kinds: {kinds} | Suits: {suits}"
                    )
                    nid = add_node(
                        f"font:taste_{tid}",
                        f"Taste Font: {disp_fam} + {txt_fam} ({item.get('class','')})",
                        "font_pairing",
                        desc,
                    )
                    add_edge(r_id, nid, "defines_typography")
                    add_edge(nid, "hub:typography", "covers_domain")
                    font_nodes.append((nid, f"{item.get('class','')} {moods} {kinds} {suits}".lower()))

        # 2c. UI Component Library (assets/ui/*/meta.json)
        ui_dir = taste_skill_dir / "assets" / "ui"
        if ui_dir.is_dir():
            for meta_fp in sorted(ui_dir.glob("*/meta.json")):
                files_processed += 1
                try:
                    meta = json.loads(meta_fp.read_text(encoding="utf-8", errors="replace"))
                except Exception:
                    continue
                if not isinstance(meta, dict):
                    continue
                comp_name = _slug(str(meta.get("name") or meta_fp.parent.name))
                title = str(meta.get("title") or comp_name)
                use_for = ", ".join(str(u) for u in (meta.get("useFor") or []))
                frags = [
                    p.name for p in sorted(meta_fp.parent.iterdir())
                    if p.is_file() and p.name.startswith("fragment.")
                ]
                rel_dir = f"skills/taste-skill/assets/ui/{meta_fp.parent.name}"
                desc = (
                    f"Shows: {meta.get('shows','')} | UseFor: {use_for} | "
                    f"Size: {meta.get('size','')} | Place: {meta.get('place','')} | "
                    f"Edit: {meta.get('edit','')} | Files: {rel_dir}/({', '.join(frags)})"
                )
                nid = add_node(f"comp:taste_{comp_name}", f"UI Component: {title} ({comp_name})", "ui_component", desc)
                add_edge(r_id, nid, "provides_component")
                link_concept_hubs(nid, f"{comp_name} {title} {desc}")

        # 2d. Quality gate scripts (scripts/*.mjs)
        t_scripts_dir = taste_skill_dir / "scripts"
        if t_scripts_dir.is_dir():
            for fp in sorted(t_scripts_dir.glob("*.mjs")):
                files_processed += 1
                head = " ".join(fp.read_text(encoding="utf-8", errors="replace").splitlines()[:12])[:400]
                nid = add_node(
                    f"qscript:taste_{_slug(fp.stem)}",
                    f"Taste Script: {fp.name}",
                    "quality_script",
                    f"Path: skills/taste-skill/scripts/{fp.name} | {head}",
                )
                add_edge(r_id, nid, "provides_script")
                add_edge(nid, "hub:audit", "covers_domain")
                link_concept_hubs(nid, f"{fp.stem} {head}")

    # ------------------------------------------------------------------
    # Repo 3: ui-ux-pro-max-skill-main
    # ------------------------------------------------------------------
    uipro_root = _find_repo_root(root, "src/ui-ux-pro-max/data/styles.csv") or _find_repo_root(root, "src/ui-ux-pro-max/data")

    if uipro_root is not None:
        repos_found.append("ui-ux-pro-max-skill-main")
        r_id = add_node(
            "repo:ui_ux_pro_max",
            "UI/UX Pro Max Design Intelligence",
            "repo",
            "Structured CSV design intelligence: UI styles, hex color palettes, typography pairings, reasoning rules, UX guidelines, motion patterns, and stack playbooks.",
        )
        data_dir = uipro_root / "src" / "ui-ux-pro-max" / "data"

        # 3a. styles.csv
        styles_csv = data_dir / "styles.csv"
        pending_parents: List[Tuple[str, str]] = []
        if styles_csv.is_file():
            files_processed += 1
            for row in _read_csv_rows(styles_csv):
                name = row.get("Style Category") or ""
                if not name:
                    continue
                style_slug = _slug(row.get("Style ID") or name)
                nid = add_node(
                    f"style:{style_slug}",
                    name,
                    "ui_style",
                    f"Type: {row.get('Type', '')} | Best for: {row.get('Best For', '')} | "
                    f"Avoid: {row.get('Do Not Use For', '')} | CSS: {row.get('CSS/Technical Keywords', '')} | "
                    f"Vars: {row.get('Design System Variables', '')} | A11y: {row.get('Accessibility', '')}",
                )
                add_edge(r_id, nid, "defines_style")
                link_concept_hubs(nid, f"{name} {row.get('Keywords', '')} {row.get('Effects & Animation', '')}")
                style_lookup[name.lower()] = nid
                style_lookup[style_slug] = nid
                for alias in (row.get("Aliases") or "").split("|"):
                    if alias.strip():
                        style_lookup[alias.strip().lower()] = nid
                parent_id = (row.get("Parent Style ID") or "").strip()
                if parent_id:
                    pending_parents.append((nid, _slug(parent_id)))
            for child_nid, parent_slug in pending_parents:
                if parent_slug in style_lookup:
                    add_edge(child_nid, style_lookup[parent_slug], "parent_style")

        # 3b. colors.csv
        colors_csv = data_dir / "colors.csv"
        if colors_csv.is_file():
            files_processed += 1
            for row in _read_csv_rows(colors_csv):
                ptype = row.get("Product Type") or ""
                if not ptype:
                    continue
                nid = add_node(
                    f"palette:{_slug(ptype)}",
                    f"Palette: {ptype}",
                    "color_palette",
                    f"Primary={row.get('Primary','')} Secondary={row.get('Secondary','')} "
                    f"Accent={row.get('Accent','')} Bg={row.get('Background','')} Fg={row.get('Foreground','')} "
                    f"Card={row.get('Card','')} Muted={row.get('Muted','')} Border={row.get('Border','')} "
                    f"Destructive={row.get('Destructive','')} | {row.get('Notes','')}",
                )
                add_edge(r_id, nid, "defines_palette")
                add_edge(nid, "hub:color", "covers_domain")
                palette_lookup[ptype.lower()] = nid

        # 3c. typography.csv
        typo_csv = data_dir / "typography.csv"
        if typo_csv.is_file():
            files_processed += 1
            for row in _read_csv_rows(typo_csv):
                fname = row.get("Font Pairing Name") or ""
                if not fname:
                    continue
                mood = f"{row.get('Mood/Style Keywords','')} {row.get('Best For','')}"
                nid = add_node(
                    f"font:{_slug(fname)}",
                    f"Font: {fname} ({row.get('Heading Font','')} + {row.get('Body Font','')})",
                    "font_pairing",
                    f"Category: {row.get('Category','')} | Mood: {row.get('Mood/Style Keywords','')} | "
                    f"Best for: {row.get('Best For','')} | Tailwind: {row.get('Tailwind Config','')} | "
                    f"CSS: {row.get('CSS Import','')} | {row.get('Notes','')}",
                )
                add_edge(r_id, nid, "defines_typography")
                add_edge(nid, "hub:typography", "covers_domain")
                font_nodes.append((nid, mood.lower()))

        # 3d. ui-reasoning.csv (links to styles & palettes!)
        reason_csv = data_dir / "ui-reasoning.csv"
        if reason_csv.is_file():
            files_processed += 1
            for row in _read_csv_rows(reason_csv):
                cat = row.get("UI_Category") or ""
                if not cat:
                    continue
                nid = add_node(
                    f"reasoning:{_slug(cat)}",
                    f"UI Reasoning: {cat}",
                    "ui_reasoning_rule",
                    f"Pattern: {row.get('Recommended_Pattern','')} | Style Priority: {row.get('Style_Priority','')} | "
                    f"Color Mood: {row.get('Color_Mood','')} | Typography: {row.get('Typography_Mood','')} | "
                    f"Effects: {row.get('Key_Effects','')} | Anti-Patterns: {row.get('Anti_Patterns','')} | "
                    f"Rules: {row.get('Decision_Rules','')}",
                )
                add_edge(r_id, nid, "defines_reasoning")
                if cat.lower() in palette_lookup:
                    add_edge(nid, palette_lookup[cat.lower()], "uses_palette")
                for part in re.split(r"[+,|]", row.get("Style_Priority") or ""):
                    clean = part.strip().lower()
                    if clean in style_lookup:
                        add_edge(nid, style_lookup[clean], "recommends_style")
                for style_ref in re.findall(r"style:([a-z0-9_-]+)", row.get("Decision_Rules") or ""):
                    s_slug = _slug(style_ref)
                    if s_slug in style_lookup:
                        add_edge(nid, style_lookup[s_slug], "recommends_style")
                if row.get("Anti_Patterns"):
                    add_edge(nid, "hub:anti_slop", "covers_domain")

        # 3e. ux-guidelines.csv
        ux_csv = data_dir / "ux-guidelines.csv"
        if ux_csv.is_file():
            files_processed += 1
            for idx, row in enumerate(_read_csv_rows(ux_csv), 1):
                issue = row.get("Issue") or ""
                if not issue:
                    continue
                cat = row.get("Category") or "UX"
                dont_val = row.get("Don't", "")
                nid = add_node(
                    f"ux:{idx}_{_slug(issue)[:40]}",
                    f"UX [{cat}]: {issue}",
                    "ux_guideline",
                    f"Severity: {row.get('Severity','')} | Platform: {row.get('Platform','')} | "
                    f"{row.get('Description','')} | DO: {row.get('Do','')} | DON'T: {dont_val} | "
                    f"Good: {row.get('Code Example Good','')} | Bad: {row.get('Code Example Bad','')}",
                )
                add_edge(r_id, nid, "defines_guideline")
                link_concept_hubs(nid, f"{cat} {issue} {row.get('Description','')}")

        # 3f. motion.csv
        motion_csv = data_dir / "motion.csv"
        if motion_csv.is_file():
            files_processed += 1
            for idx, row in enumerate(_read_csv_rows(motion_csv), 1):
                cat = row.get("Category") or f"Motion {idx}"
                dont_val = row.get("Don't", "")
                nid = add_node(
                    f"motion:{idx}_{_slug(cat)[:40]}",
                    f"Motion: {cat} ({row.get('Intensity Tier','')})",
                    "motion_pattern",
                    f"Trigger: {row.get('Trigger','')} | Duration: {row.get('Duration','')} | Easing: {row.get('Easing','')} | "
                    f"GSAP: {row.get('GSAP Snippet','')} | DO: {row.get('Do','')} | DON'T: {dont_val} | "
                    f"Perf: {row.get('Performance Notes','')}",
                )
                add_edge(r_id, nid, "defines_motion")
                add_edge(nid, "hub:motion", "covers_domain")
                add_edge(nid, "hub:performance", "covers_domain")

        # 3g. Additional data CSVs (charts, landing, react-performance, icons, products, app-interface)
        for extra_name, ntype in (
            ("landing.csv", "layout_pattern"),
            ("charts.csv", "data_viz_pattern"),
            ("react-performance.csv", "performance_rule"),
            ("icons.csv", "icon_pattern"),
            ("products.csv", "product_archetype"),
            ("app-interface.csv", "interface_pattern"),
        ):
            fp = data_dir / extra_name
            if not fp.is_file():
                continue
            files_processed += 1
            for idx, row in enumerate(_read_csv_rows(fp)[:100], 1):
                vals = [v for v in row.values() if v]
                if not vals:
                    continue
                title = next((v for k, v in row.items() if k.lower() != "no" and v), vals[0])[:120]
                desc = " | ".join(f"{k}: {v}" for k, v in row.items() if k.lower() != "no" and v)[:900]
                nid = add_node(f"{ntype}:{_slug(fp.stem)}_{idx}_{_slug(title)[:28]}", title, ntype, desc)
                add_edge(r_id, nid, "contains")
                link_concept_hubs(nid, f"{extra_name} {title} {desc}")

        # 3h. Stack CSVs (web frontend stacks by default)
        stacks_dir = data_dir / "stacks"
        if stacks_dir.is_dir():
            for fp in sorted(stacks_dir.glob("*.csv")):
                if not include_all_stacks and fp.stem.lower() not in WEB_FRONTEND_STACKS:
                    continue
                files_processed += 1
                stack_hub = add_node(
                    f"stack:{_slug(fp.stem)}",
                    f"Stack: {fp.stem}",
                    "stack_playbook",
                    f"Frontend implementation guidelines for {fp.stem}.",
                )
                add_edge(r_id, stack_hub, "supports_stack")
                for idx, row in enumerate(_read_csv_rows(fp)[:60], 1):
                    title = next((v for k, v in row.items() if k.lower() != "no" and v), f"{fp.stem}_{idx}")[:120]
                    desc = " | ".join(f"{k}: {v}" for k, v in row.items() if k.lower() != "no" and v)[:800]
                    nid = add_node(f"srule:{_slug(fp.stem)}_{idx}_{_slug(title)[:28]}", f"[{fp.stem}] {title}", "stack_rule", desc)
                    add_edge(stack_hub, nid, "defines_rule")
                    link_concept_hubs(nid, f"{title} {desc}")

        # 3i. Python helper scripts in src/ui-ux-pro-max/scripts/
        scripts_dir = uipro_root / "src" / "ui-ux-pro-max" / "scripts"
        if scripts_dir.is_dir():
            for fp in sorted(scripts_dir.glob("*.py")):
                files_processed += 1
                src_text = fp.read_text(encoding="utf-8", errors="replace")
                pid = add_node(f"pytool:{_slug(fp.stem)}", fp.name, "python_tool", f"UI/UX Pro Max script `{fp.name}`")
                add_edge(r_id, pid, "provides_script")
                try:
                    tree = ast.parse(src_text)
                    for node in tree.body:
                        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                            doc = (ast.get_docstring(node) or f"{node.name} in {fp.name}").splitlines()[0][:240]
                            fn_id = add_node(f"pyfn:{_slug(fp.stem)}_{_slug(node.name)}", node.name, "python_tool", doc)
                            add_edge(pid, fn_id, "defines")
                except SyntaxError:
                    pass

        # Cross-link styles -> font pairings via shared mood keywords
        style_nodes = [n for n in nodes_by_id.values() if n["type"] == "ui_style"]
        for sn in style_nodes:
            s_toks = set(_TOKEN_RE.findall(f"{sn['name']} {sn['description']}".lower()))
            matches = []
            for fid, f_mood in font_nodes:
                overlap = len(s_toks & set(_TOKEN_RE.findall(f_mood)))
                if overlap >= 2:
                    matches.append((overlap, fid))
            matches.sort(key=lambda item: -item[0])
            for _score, fid in matches[:2]:
                add_edge(sn["id"], fid, "pairs_with_font")

    if not repos_found:
        raise ValueError(
            f"None of impeccable-main, taste-skill-main, or ui-ux-pro-max-skill-main were detected under {root}."
        )

    valid_edges = [e for e in edges if e["from_node"] in nodes_by_id and e["to_node"] in nodes_by_id]

    safe_name = _slug(kg_name)
    base = Path(state_root).expanduser().resolve() if state_root else default_state_dir()
    out_dir = base / "built_kgs"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_db = out_dir / f"{safe_name}.db"
    tmp_db = out_dir / f".{safe_name}.db.tmp"
    if tmp_db.exists():
        tmp_db.unlink()
    assert_safe_state_target(tmp_db, [])

    with closing(sqlite3.connect(tmp_db)) as conn, conn:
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
                ("source_path", str(root)),
                ("preset", "frontend-design"),
                ("repos", ",".join(repos_found)),
                ("files_processed", str(files_processed)),
            ],
        )
    tmp_db.replace(out_db)

    tfidf_stats = _build_isolated_tfidf(out_db, base)
    fts5_stats = build_fts5_index(out_db, base)
    dashboard_path = None
    if generate_dashboard:
        viz = generate_visualization(
            out_db,
            "Frontend-Design Expert Knowledge Graph",
            state_root=base,
            offline=True,
            mode_override="dashboard",
            max_nodes_override=260,
        )
        dashboard_path = viz.get("path")

    type_counts = dict(Counter(n["type"] for n in nodes_by_id.values()))
    return {
        "schema_version": "node-ai-kg-build-v1",
        "preset": "frontend-design",
        "db_path": str(out_db),
        "kg_name": safe_name,
        "source_path": str(root),
        "repos": repos_found,
        "files_processed": files_processed,
        "nodes": len(nodes_by_id),
        "edges": len(valid_edges),
        "type_counts": type_counts,
        "tfidf_index": tfidf_stats["index_path"],
        "fts5_index": fts5_stats["index_path"],
        "dashboard_path": dashboard_path,
        "pass1_mode": "curated-frontend-design",
        "pass2_mode": "relational-cross-repo",
    }
