"""Workflow 1 — Smart AI Graph Visualization Generator (`qwen35-router` + `llama31-8b` + deterministic offline renderers).

Compiles a natural-language visualization brief into a validated JSON `VizSpec`,
extracts strictly read-only graph data from the active KG, and renders into any of
6 self-contained offline formats inside `state_dir/visualizations/`:
  - `2d`        : Offline AntV G6 5.1.1 interactive HTML explorer
  - `3d`        : Offline Three.js 0.170.0 bounded 3D neighborhood HTML explorer
  - `mermaid`   : Clean Mermaid `flowchart TD` Markdown diagram grouped by node type
  - `dot`       : Graphviz DOT source with degree-weighted sizing & type palette
  - `svg`       : Zero-dependency standalone SVG vector graph diagram
  - `dashboard` : Single-file interactive HTML/SVG/JS cluster & hub explorer (zero CDN)
"""
from __future__ import annotations

from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import asdict, dataclass, field
from datetime import datetime
import html
import json
import math
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Tuple

from node_ai.graph_view import GRAPH_VIEW_SCHEMA, _layout, _layout_3d_neighborhood
from node_ai.graph_visualization import export_graph_html
from node_ai.graph_visualization_3d import export_graph_3d_html
from node_ai_runtime import state_dir as default_state_dir
from repl.graph_access import open_graph_connection
from repl.state_safety import assert_safe_state_target

VALID_VIZ_MODES = ("2d", "3d", "mermaid", "dot", "svg", "dashboard")
VALID_LAYOUTS = ("semantic", "radial")

VIZ_SPEC_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "mode": {"type": "string", "enum": list(VALID_VIZ_MODES)},
        "query": {"type": "string"},
        "center": {"type": "string"},
        "depth": {"type": "integer", "minimum": 1, "maximum": 3},
        "node_types": {"type": "array", "items": {"type": "string"}},
        "exclude_orphans": {"type": "boolean"},
        "sort_by": {"type": "string", "enum": ["degree", "name"]},
        "layout": {"type": "string", "enum": list(VALID_LAYOUTS)},
        "max_nodes": {"type": "integer", "minimum": 5, "maximum": 500},
        "highlight_terms": {"type": "array", "items": {"type": "string"}},
        "title": {"type": "string"},
    },
    "required": ["mode", "max_nodes"],
    "additionalProperties": False,
}

_PALETTE = (
    "#58a6ff", "#3fb950", "#f0883e", "#bc8cff", "#ff7b72",
    "#39c5cf", "#d29922", "#f778ba", "#79c0ff", "#56d364",
)


@dataclass
class VizSpec:
    mode: str = "2d"
    query: str = ""
    center: str = ""
    depth: int = 2
    node_types: List[str] = field(default_factory=list)
    exclude_orphans: bool = False
    sort_by: str = "degree"
    layout: str = "semantic"
    max_nodes: int = 120
    highlight_terms: List[str] = field(default_factory=list)
    title: str = "Knowledge Graph Visualization"

    @classmethod
    def from_dict(cls, raw: Dict[str, Any], *, default_mode: Optional[str] = None) -> "VizSpec":
        mode = str(raw.get("mode") or default_mode or "2d").lower()
        if mode not in VALID_VIZ_MODES:
            mode = default_mode if default_mode in VALID_VIZ_MODES else "2d"
        layout = str(raw.get("layout") or "semantic").lower()
        if layout not in VALID_LAYOUTS:
            layout = "semantic"
        sort_by = str(raw.get("sort_by") or "degree").lower()
        if sort_by not in ("degree", "name"):
            sort_by = "degree"
        try:
            depth = max(1, min(int(raw.get("depth", 2)), 3))
        except (TypeError, ValueError):
            depth = 2
        try:
            max_nodes = max(5, min(int(raw.get("max_nodes", 120)), 500))
        except (TypeError, ValueError):
            max_nodes = 120
        if mode == "3d":
            max_nodes = min(max_nodes, 150)
            depth = min(depth, 2)
        return cls(
            mode=mode,
            query=str(raw.get("query") or "").strip()[:200],
            center=str(raw.get("center") or "").strip()[:200],
            depth=depth,
            node_types=[str(x).strip() for x in (raw.get("node_types") or []) if str(x).strip()][:10],
            exclude_orphans=bool(raw.get("exclude_orphans", False)),
            sort_by=sort_by,
            layout=layout,
            max_nodes=max_nodes,
            highlight_terms=[str(x).strip() for x in (raw.get("highlight_terms") or []) if str(x).strip()][:8],
            title=str(raw.get("title") or "Knowledge Graph Visualization").strip()[:120],
        )

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def compile_viz_spec_deterministic(
    prompt: str,
    *,
    mode_override: Optional[str] = None,
    center_override: Optional[str] = None,
    max_nodes_override: Optional[int] = None,
) -> VizSpec:
    """Zero-dependency NL parser producing a valid VizSpec even without a local LLM."""
    text = (prompt or "").strip()
    lower = text.lower()

    mode = mode_override or "2d"
    if not mode_override:
        if "dashboard" in lower:
            mode = "dashboard"
        elif "mermaid" in lower:
            mode = "mermaid"
        elif "graphviz" in lower or " dot" in lower or lower.startswith("dot"):
            mode = "dot"
        elif "svg" in lower or "vector" in lower:
            mode = "svg"
        elif "3d" in lower:
            mode = "3d"

    layout = "radial" if "radial" in lower else "semantic"
    exclude_orphans = any(tok in lower for tok in ("hide orphan", "no orphan", "exclude orphan", "connected only"))
    sort_by = "name" if "alphabetical" in lower or "by name" in lower else "degree"

    max_nodes = max_nodes_override or (100 if mode == "3d" else (35 if mode in ("mermaid", "dot", "svg") else 120))
    m_max = re.search(r"\b(?:max|top|limit)\s+(\d{1,3})\b", lower)
    if m_max and not max_nodes_override:
        max_nodes = max(5, min(int(m_max.group(1)), 500))

    # Extract meaningful topic words (drop visualization boilerplate)
    boiler = {
        "show", "me", "visualize", "graph", "chart", "diagram", "map", "create", "build",
        "generate", "make", "as", "an", "a", "the", "of", "for", "with", "in", "on", "to",
        "2d", "3d", "mermaid", "dot", "svg", "dashboard", "radial", "semantic", "layout",
        "hide", "orphans", "orphan", "nodes", "edges", "interactive", "cluster", "clusters",
        "top", "max", "limit", "about", "around", "related", "highlight", "hubs",
    }
    words = [w for w in re.findall(r"[a-z0-9_-]{3,}", lower) if w not in boiler and not w.isdigit()]
    query = " ".join(words[:5])
    center = center_override or (words[0] if mode == "3d" and words else "")
    title = f"KG {mode.upper()}: {text[:64]}" if text else f"Knowledge Graph ({mode.upper()})"

    return VizSpec.from_dict(
        {
            "mode": mode,
            "query": query,
            "center": center,
            "depth": 2,
            "exclude_orphans": exclude_orphans,
            "sort_by": sort_by,
            "layout": layout,
            "max_nodes": max_nodes,
            "highlight_terms": words[:4],
            "title": title,
        },
        default_mode=mode,
    )


def compile_viz_spec(
    prompt: str,
    *,
    router=None,
    offline: bool = False,
    mode_override: Optional[str] = None,
    center_override: Optional[str] = None,
    max_nodes_override: Optional[int] = None,
) -> Tuple[VizSpec, str]:
    """Compile NL prompt into a validated VizSpec using `qwen35-router` if reachable, else deterministic."""
    if not offline and router is not None and prompt.strip() and router.is_reachable():
        llm = router.for_role("router")
        raw = llm.chat_json(
            f"Compile this Knowledge Graph visualization request into a JSON VizSpec:\nRequest: {prompt}",
            VIZ_SPEC_SCHEMA,
            max_tokens=384,
        )
        if isinstance(raw, dict):
            if mode_override:
                raw["mode"] = mode_override
            if center_override:
                raw["center"] = center_override
            if max_nodes_override:
                raw["max_nodes"] = max_nodes_override
            return VizSpec.from_dict(raw, default_mode=mode_override or "2d"), f"local:{llm.MODEL}"
    return (
        compile_viz_spec_deterministic(
            prompt,
            mode_override=mode_override,
            center_override=center_override,
            max_nodes_override=max_nodes_override,
        ),
        "deterministic",
    )


def _extract_subgraph(db_path: Path, spec: VizSpec) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], int, int]:
    """Read-only SQL subgraph extraction obeying VizSpec filters and limits."""
    with closing(open_graph_connection(db_path)) as conn:
        total_nodes = int(conn.execute("SELECT COUNT(*) FROM nodes").fetchone()[0])
        total_edges = int(conn.execute("SELECT COUNT(*) FROM edges").fetchone()[0])
        deg_rows = conn.execute(
            "SELECT node_id, COUNT(*) FROM ("
            "SELECT CAST(from_node AS TEXT) AS node_id FROM edges "
            "UNION ALL SELECT CAST(to_node AS TEXT) AS node_id FROM edges"
            ") GROUP BY node_id"
        ).fetchall()
        degrees = {str(r[0]): int(r[1]) for r in deg_rows}

        all_rows = conn.execute(
            "SELECT CAST(id AS TEXT) AS id, CAST(name AS TEXT) AS name, "
            "CAST(type AS TEXT) AS type, CAST(description AS TEXT) AS description FROM nodes"
        ).fetchall()
        by_id = {str(r["id"]): r for r in all_rows}
        all_edges = conn.execute(
            "SELECT CAST(from_node AS TEXT), CAST(to_node AS TEXT), CAST(type AS TEXT) FROM edges"
        ).fetchall()

        filtered = []
        q_terms = [t.lower() for t in spec.query.split() if t.strip()]
        type_set = {t.lower() for t in spec.node_types}

        # Neighborhood BFS when center is specified (or required for 3D)
        selected_ids: List[str] = []
        distances: Dict[str, int] = {}
        center_id: Optional[str] = None
        if spec.center:
            c_low = spec.center.lower()
            for r in all_rows:
                if str(r["id"]).lower() == c_low or str(r["name"] or "").lower() == c_low:
                    center_id = str(r["id"])
                    break
            if center_id is None:
                for r in all_rows:
                    if c_low in str(r["name"] or "").lower() or c_low in str(r["description"] or "").lower():
                        center_id = str(r["id"])
                        break
        if center_id is None and spec.mode == "3d" and all_rows:
            # Pick highest-degree hub matching query (or overall) as 3D center
            ranked = sorted(all_rows, key=lambda r: (-degrees.get(str(r["id"]), 0), str(r["id"])))
            if q_terms:
                matching = [
                    r for r in ranked
                    if any(t in (str(r["name"] or "") + " " + str(r["description"] or "")).lower() for t in q_terms)
                ]
                center_id = str((matching or ranked)[0]["id"])
            else:
                center_id = str(ranked[0]["id"])

        if center_id is not None:
            adj: Dict[str, List[str]] = defaultdict(list)
            for s, t, _et in all_edges:
                if s in by_id and t in by_id:
                    adj[s].append(t)
                    adj[t].append(s)
            distances[center_id] = 0
            frontier = [center_id]
            selected_ids.append(center_id)
            for d in range(1, spec.depth + 1):
                nxt = []
                for nid in frontier:
                    for nb in sorted(set(adj.get(nid, [])), key=lambda x: (-degrees.get(x, 0), x)):
                        if nb not in distances and len(selected_ids) < spec.max_nodes:
                            distances[nb] = d
                            selected_ids.append(nb)
                            nxt.append(nb)
                frontier = nxt
                if not frontier or len(selected_ids) >= spec.max_nodes:
                    break
            filtered = [by_id[nid] for nid in selected_ids if nid in by_id]
        else:
            for r in all_rows:
                nid = str(r["id"])
                if spec.exclude_orphans and degrees.get(nid, 0) == 0:
                    continue
                if type_set and str(r["type"] or "").lower() not in type_set:
                    continue
                if q_terms:
                    hay = (str(r["name"] or "") + " " + str(r["description"] or "")).lower()
                    if not any(t in hay for t in q_terms):
                        continue
                filtered.append(r)
            if not filtered:
                filtered = list(all_rows)
            if spec.sort_by == "name":
                filtered.sort(key=lambda r: (str(r["name"] or "").lower(), str(r["id"])))
            else:
                filtered.sort(key=lambda r: (-degrees.get(str(r["id"]), 0), str(r["name"] or ""), str(r["id"])))
            filtered = filtered[: spec.max_nodes]

        id_set = {str(r["id"]) for r in filtered}
        hl = [h.lower() for h in spec.highlight_terms]
        nodes: List[Dict[str, Any]] = []
        for r in filtered:
            nid = str(r["id"])
            name = str(r["name"] or nid)
            ntype = str(r["type"] or "node")
            desc = str(r["description"] or "")[:800]
            metrics: Dict[str, Any] = {"degree": degrees.get(nid, 0)}
            if nid in distances:
                metrics["distance"] = distances[nid]
            nodes.append({
                "id": nid,
                "name": name,
                "type": ntype,
                "description": desc,
                "group": ntype,
                "highlighted": any(t in name.lower() or t in desc.lower() for t in hl) if hl else False,
                "metrics": metrics,
                "citation": {"source_id": db_path.name, "line_start": None, "line_end": None},
                "aggregate": False,
            })

        edge_cap = 320 if spec.mode == "3d" else 2000
        edges: List[Dict[str, Any]] = []
        for idx, (s, t, etype) in enumerate(all_edges):
            if s in id_set and t in id_set:
                edges.append({"id": f"e{idx}", "source": s, "target": t, "type": str(etype or "related")})
                if len(edges) >= edge_cap:
                    break
        return nodes, edges, total_nodes, total_edges


def _build_view_payload(db_path: Path, spec: VizSpec, nodes: List[Dict[str, Any]], edges: List[Dict[str, Any]], total_nodes: int, total_edges: int) -> Dict[str, Any]:
    is_3d = spec.mode == "3d"
    scope_kind = "neighborhood" if (is_3d or spec.center) else "overview"
    if is_3d:
        _layout_3d_neighborhood(nodes)
    else:
        _layout(nodes, scope_kind, spec.layout)
    return {
        "schema_version": GRAPH_VIEW_SCHEMA,
        "graph": {
            "title": spec.title,
            "source_uri": db_path.resolve().as_uri(),
            "database_schema": "normalized-repl",
            "database_digest": None,
        },
        "scope": {
            "kind": scope_kind,
            "center": nodes[0]["id"] if (scope_kind == "neighborhood" and nodes) else None,
            "requested_center": spec.center or None,
            "depth": spec.depth if scope_kind == "neighborhood" else None,
            "selection_recipe": f"viz-spec-{spec.mode}/v1",
            "node_limit": spec.max_nodes,
            "edge_limit": 320 if is_3d else 2000,
        },
        "layout": (
            {"profile": "spatial-neighborhood", "coordinates": "deterministic-server-side-3d-v1", "dimensions": 3}
            if is_3d else
            {"profile": spec.layout, "coordinates": "deterministic-server-side-v1"}
        ),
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
            "node_types": dict(sorted(Counter(n["type"] for n in nodes).items())),
            "edge_types": dict(sorted(Counter(e["type"] for e in edges).items())),
            "groups": dict(sorted(Counter(n["group"] for n in nodes).items())),
        },
        "nodes": nodes,
        "edges": edges,
        "proof_limit": "Deterministic bounded visualization rendered from read-only KG data.",
    }


def _safe_mermaid_id(raw: str, idx: int) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_]", "_", raw)
    return f"N_{idx}_{cleaned[:24]}" if cleaned else f"N_{idx}"


def _render_mermaid(spec: VizSpec, nodes: List[Dict[str, Any]], edges: List[Dict[str, Any]]) -> str:
    id_map = {n["id"]: _safe_mermaid_id(n["id"], i) for i, n in enumerate(nodes)}
    by_type: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for n in nodes:
        by_type[n["type"]].append(n)
    lines = [f"# {spec.title}", "", "```mermaid", "flowchart TD"]
    for t_idx, (ntype, group) in enumerate(sorted(by_type.items())):
        lines.append(f'    subgraph G{t_idx}["{ntype.replace(chr(34), "")}"]')
        for n in group:
            mid = id_map[n["id"]]
            label = n["name"].replace('"', "'")[:40]
            lines.append(f'        {mid}["{label}"]')
        lines.append("    end")
    for e in edges[:120]:
        if e["source"] in id_map and e["target"] in id_map:
            etype = e["type"].replace('"', "'")[:24]
            lines.append(f'    {id_map[e["source"]]} -->|"{etype}"| {id_map[e["target"]]}')
    for n in nodes:
        if n.get("highlighted"):
            lines.append(f"    style {id_map[n['id']]} fill:#f0883e,stroke:#fff,stroke-width:2px,color:#000")
    lines.append("```")
    return "\n".join(lines) + "\n"


def _render_dot(spec: VizSpec, nodes: List[Dict[str, Any]], edges: List[Dict[str, Any]]) -> str:
    types = sorted({n["type"] for n in nodes})
    color_of = {t: _PALETTE[i % len(_PALETTE)] for i, t in enumerate(types)}
    lines = [
        f'digraph "{spec.title.replace(chr(34), "")}" {{',
        '  graph [bgcolor="#0d1117", overlap=false, splines=true];',
        '  node [style=filled, fontname="Segoe UI", fontcolor="#ffffff", shape=box, margin="0.12,0.06"];',
        '  edge [color="#6e7681", fontcolor="#8b949e", fontsize=9];',
    ]
    for n in nodes:
        nid = n["id"].replace('"', "'")
        label = n["name"].replace('"', "'")[:36]
        col = "#f0883e" if n.get("highlighted") else color_of[n["type"]]
        lines.append(f'  "{nid}" [label="{label}", fillcolor="{col}"];')
    for e in edges[:200]:
        s = e["source"].replace('"', "'")
        t = e["target"].replace('"', "'")
        el = e["type"].replace('"', "'")[:24]
        lines.append(f'  "{s}" -> "{t}" [label="{el}"];')
    lines.append("}")
    return "\n".join(lines) + "\n"


def _render_svg(spec: VizSpec, nodes: List[Dict[str, Any]], edges: List[Dict[str, Any]]) -> str:
    width, height = 1000, 700
    cx, cy = width / 2.0, height / 2.0
    types = sorted({n["type"] for n in nodes})
    color_of = {t: _PALETTE[i % len(_PALETTE)] for i, t in enumerate(types)}
    pos: Dict[str, Tuple[float, float]] = {}
    count = max(len(nodes), 1)
    for i, n in enumerate(nodes):
        ring = 0.0 if (i == 0 and count > 3) else (150.0 + 140.0 * ((i % 3) / 2.0))
        angle = (2.0 * math.pi * i) / count
        pos[n["id"]] = (cx + ring * math.cos(angle), cy + ring * math.sin(angle))

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
        'style="background:#0d1117;font-family:Segoe UI,sans-serif">',
        f'<text x="24" y="34" fill="#e6edf3" font-size="18" font-weight="600">{html.escape(spec.title)}</text>',
        f'<text x="24" y="54" fill="#8b949e" font-size="12">{len(nodes)} nodes · {len(edges)} edges</text>',
    ]
    for e in edges[:200]:
        if e["source"] in pos and e["target"] in pos:
            x1, y1 = pos[e["source"]]
            x2, y2 = pos[e["target"]]
            parts.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="#30363d" stroke-width="1.2"/>')
    for n in nodes:
        x, y = pos[n["id"]]
        deg = int((n.get("metrics") or {}).get("degree", 0))
        r = max(8.0, min(22.0, 8.0 + deg * 0.9))
        col = "#f0883e" if n.get("highlighted") else color_of[n["type"]]
        parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r:.1f}" fill="{col}" stroke="#e6edf3" stroke-width="1.2"/>')
        parts.append(
            f'<text x="{x:.1f}" y="{y + r + 13:.1f}" text-anchor="middle" fill="#c9d1d9" font-size="11">'
            f'{html.escape(n["name"][:24])}</text>'
        )
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def _render_dashboard_html(spec: VizSpec, nodes: List[Dict[str, Any]], edges: List[Dict[str, Any]]) -> str:
    payload = json.dumps({"title": spec.title, "nodes": nodes, "edges": edges}, ensure_ascii=False).replace("</", "<\\/")
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(spec.title)}</title>
<style>
:root{{--bg:#0d1117;--panel:#161b22;--line:#30363d;--fg:#e6edf3;--muted:#8b949e;--accent:#58a6ff}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--fg);font:13px/1.45 "Segoe UI",system-ui,sans-serif;display:grid;grid-template-rows:auto 1fr;height:100vh}}
header{{display:flex;gap:12px;align-items:center;padding:10px 16px;border-bottom:1px solid var(--line);background:var(--panel)}}
header h1{{font-size:15px;margin:0;flex:1}}header input{{background:var(--bg);color:var(--fg);border:1px solid var(--line);border-radius:6px;padding:6px 10px;width:260px}}
main{{display:grid;grid-template-columns:1fr 330px;min-height:0}}
#canvas{{width:100%;height:100%;display:block;cursor:grab}}
aside{{border-left:1px solid var(--line);background:var(--panel);padding:14px;overflow:auto}}
.pill{{display:inline-block;padding:2px 8px;border-radius:12px;border:1px solid var(--line);margin:2px;font-size:11px;cursor:pointer}}
.pill.active{{background:var(--accent);color:#000;border-color:var(--accent)}}
.card{{margin-top:12px;padding:10px;border:1px solid var(--line);border-radius:8px;background:var(--bg)}}
.muted{{color:var(--muted);font-size:12px}}
</style></head><body>
<header><h1>{html.escape(spec.title)}</h1><span class="muted" id="stats"></span>
<input id="q" type="search" placeholder="Filter nodes by name/type..."></header>
<main><canvas id="canvas"></canvas><aside>
<div id="filters"></div><div class="card" id="detail"><strong>Click any node</strong><p class="muted">Interactive zero-CDN KG dashboard generated by Node-AI-V2.</p></div>
<div class="card"><strong>Top Hubs</strong><ol id="hubs"></ol></div></aside></main>
<script id="kg-data" type="application/json">{payload}</script>
<script>
const data=JSON.parse(document.getElementById('kg-data').textContent);
const colors={json.dumps(list(_PALETTE))};
const types=[...new Set(data.nodes.map(n=>n.type))].sort();
const colorOf=t=>colors[Math.max(0,types.indexOf(t))%colors.length];
const canvas=document.getElementById('canvas'),ctx=canvas.getContext('2d');
let activeType='',term='',selected=null;
const pos=new Map();
function layout(){{
  const w=canvas.width=canvas.clientWidth,h=canvas.height=canvas.clientHeight,cx=w/2,cy=h/2;
  const n=Math.max(data.nodes.length,1),rad=Math.min(w,h)*0.38;
  data.nodes.forEach((node,i)=>{{const a=2*Math.PI*i/n,r=i===0&&n>4?0:rad*(0.45+0.55*((i%4)/3));pos.set(node.id,{{x:cx+r*Math.cos(a),y:cy+r*Math.sin(a),r:Math.max(6,Math.min(18,6+(node.metrics?.degree||0)*0.7))}})}});
}}
function visibleNodes(){{return data.nodes.filter(n=>(!activeType||n.type===activeType)&&(!term||(n.name+' '+n.description+' '+n.type).toLowerCase().includes(term)))}}
function draw(){{
  ctx.clearRect(0,0,canvas.width,canvas.height);
  const vis=visibleNodes(),visSet=new Set(vis.map(n=>n.id));
  document.getElementById('stats').textContent=vis.length+' / '+data.nodes.length+' nodes · '+data.edges.length+' edges';
  ctx.strokeStyle='#30363d';ctx.lineWidth=1;
  data.edges.forEach(e=>{{if(visSet.has(e.source)&&visSet.has(e.target)){{const a=pos.get(e.source),b=pos.get(e.target);ctx.beginPath();ctx.moveTo(a.x,a.y);ctx.lineTo(b.x,b.y);ctx.stroke()}}}});
  vis.forEach(n=>{{const p=pos.get(n.id);ctx.beginPath();ctx.arc(p.x,p.y,p.r,0,Math.PI*2);ctx.fillStyle=n.highlighted?'#f0883e':colorOf(n.type);ctx.fill();if(selected&&selected.id===n.id){{ctx.strokeStyle='#fff';ctx.lineWidth=2.5;ctx.stroke()}}ctx.fillStyle='#c9d1d9';ctx.font='11px Segoe UI';ctx.textAlign='center';ctx.fillText(n.name.slice(0,22),p.x,p.y+p.r+12)}});
}}
const fEl=document.getElementById('filters');
['',...types].forEach(t=>{{const s=document.createElement('span');s.className='pill'+(t===''?' active':'');s.textContent=t||'All';s.onclick=()=>{{activeType=t;document.querySelectorAll('.pill').forEach(p=>p.classList.remove('active'));s.classList.add('active');draw()}};fEl.appendChild(s)}});
const hubsEl=document.getElementById('hubs');
[...data.nodes].sort((a,b)=>(b.metrics?.degree||0)-(a.metrics?.degree||0)).slice(0,8).forEach(n=>{{const li=document.createElement('li');li.textContent=n.name+' ('+(n.metrics?.degree||0)+')';li.style.cursor='pointer';li.onclick=()=>{{selected=n;showDetail(n);draw()}};hubsEl.appendChild(li)}});
function showDetail(n){{document.getElementById('detail').innerHTML='<strong>'+n.name+'</strong><div class="muted">'+n.id+' · '+n.type+' · degree '+(n.metrics?.degree||0)+'</div><p>'+(n.description||'No description.')+'</p>'}}
canvas.onclick=ev=>{{const r=canvas.getBoundingClientRect(),x=ev.clientX-r.left,y=ev.clientY-r.top;const hit=visibleNodes().find(n=>{{const p=pos.get(n.id);return Math.hypot(p.x-x,p.y-y)<=p.r+4}});if(hit){{selected=hit;showDetail(hit);draw()}}}};
document.getElementById('q').oninput=ev=>{{term=ev.target.value.trim().toLowerCase();draw()}};
window.onresize=()=>{{layout();draw()}};layout();draw();
</script></body></html>
"""


def generate_visualization(
    db_path: str | Path,
    prompt: str = "",
    *,
    state_root: str | Path | None = None,
    router=None,
    offline: bool = False,
    mode_override: Optional[str] = None,
    center_override: Optional[str] = None,
    max_nodes_override: Optional[int] = None,
) -> Dict[str, Any]:
    """Compile prompt -> VizSpec -> extract read-only subgraph -> write artifact in state_dir/visualizations/."""
    source_db = Path(db_path).expanduser().resolve()
    spec, compiler = compile_viz_spec(
        prompt,
        router=router,
        offline=offline,
        mode_override=mode_override,
        center_override=center_override,
        max_nodes_override=max_nodes_override,
    )
    nodes, edges, total_nodes, total_edges = _extract_subgraph(source_db, spec)

    base = Path(state_root).expanduser().resolve() if state_root else default_state_dir()
    out_dir = base / "visualizations"
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:19]
    ext = {"2d": "html", "3d": "html", "dashboard": "html", "mermaid": "md", "dot": "dot", "svg": "svg"}[spec.mode]
    out_path = out_dir / f"viz_{spec.mode}_{ts}.{ext}"
    assert_safe_state_target(out_path, [source_db])

    if spec.mode == "2d":
        view = _build_view_payload(source_db, spec, nodes, edges, total_nodes, total_edges)
        export_graph_html(view, out_path)
    elif spec.mode == "3d":
        view = _build_view_payload(source_db, spec, nodes, edges, total_nodes, total_edges)
        export_graph_3d_html(view, out_path)
    elif spec.mode == "mermaid":
        out_path.write_text(_render_mermaid(spec, nodes, edges), encoding="utf-8")
    elif spec.mode == "dot":
        out_path.write_text(_render_dot(spec, nodes, edges), encoding="utf-8")
    elif spec.mode == "svg":
        out_path.write_text(_render_svg(spec, nodes, edges), encoding="utf-8")
    else:
        out_path.write_text(_render_dashboard_html(spec, nodes, edges), encoding="utf-8")

    return {
        "schema_version": "node-ai-viz-gen-v1",
        "path": str(out_path),
        "mode": spec.mode,
        "compiler": compiler,
        "spec": spec.to_dict(),
        "nodes": len(nodes),
        "edges": len(edges),
        "source_db": source_db.name,
    }
