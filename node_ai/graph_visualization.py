"""Offline HTML packaging for renderer-neutral graph-view payloads."""
from __future__ import annotations

import html
import json
from pathlib import Path
import shutil
from urllib.parse import quote

from .graph_view import GRAPH_VIEW_SCHEMA

ASSET_DIR = Path(__file__).with_name("assets")
G6_ASSET = "g6-5.1.1.min.js"
APP_ASSET = "graph-explorer-v1.js"


def _safe_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).replace("</", "<\\/")


def _static_fallback(view: dict) -> str:
    items = []
    for node in view["nodes"][:100]:
        citation = node.get("citation") or {}
        source = citation.get("source_id") or "aggregate"
        items.append(
            "<li><strong>" + html.escape(node["name"]) + "</strong> "
            + "<small>" + html.escape(node["type"]) + "</small>"
            + "<p>" + html.escape(node.get("description", "")) + "</p>"
            + "<code>" + html.escape(source) + "</code></li>"
        )
    omitted = max(0, len(view["nodes"]) - len(items))
    tail = f"<p>{omitted} additional projected nodes require JavaScript.</p>" if omitted else ""
    return "<section class=static><h1>Codex knowledge graph</h1><p>Interactive rendering is unavailable. The bounded projection remains inspectable.</p><ol>" + "".join(items) + "</ol>" + tail + "</section>"


def export_graph_html(view: dict, output: Path) -> dict:
    if view.get("schema_version") != GRAPH_VIEW_SCHEMA:
        raise ValueError("unsupported graph-view schema")
    output = output.expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    asset_output = output.parent / f"{output.stem}.assets"
    asset_output.mkdir(parents=True, exist_ok=True)
    for name in (G6_ASSET, APP_ASSET):
        source = ASSET_DIR / name
        if not source.is_file():
            raise FileNotFoundError(f"graph explorer asset missing: {source}")
        shutil.copyfile(source, asset_output / name)

    stats = view["stats"]
    title = html.escape(view["graph"]["title"])
    asset_prefix = quote(asset_output.name)
    document = f'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#071016">
<meta http-equiv="Content-Security-Policy" content="default-src 'self'; script-src 'self'; style-src 'unsafe-inline'; img-src data:; connect-src 'none'; object-src 'none'; base-uri 'none'">
<title>{title} · 2D explorer</title>
<style>
:root{{--bg:#071016;--surface:#0e1a22;--surface2:#142630;--line:#29404a;--text:#eff8f5;--muted:#91a8a3;--accent:#63d5b0;--warn:#f3c979;--danger:#f29a92;--radius:10px;color-scheme:dark;font-family:Inter,"Avenir Next","Segoe UI",sans-serif}}
*{{box-sizing:border-box}} html,body{{width:100%;height:100%;margin:0;overflow:hidden;background:var(--bg);color:var(--text)}} button,input,select{{font:inherit;color:inherit}} button,select,input{{min-height:44px;border:1px solid var(--line);border-radius:8px;background:var(--surface);padding:0 12px}} button{{cursor:pointer}} button:focus-visible,input:focus-visible,select:focus-visible{{outline:2px solid var(--accent);outline-offset:2px}}
.app{{height:100dvh;display:grid;grid-template-rows:auto minmax(0,1fr) auto}} .bar{{z-index:10;display:grid;grid-template-columns:minmax(170px,1fr) minmax(180px,420px) auto;gap:10px;align-items:center;padding:10px max(10px,env(safe-area-inset-right)) 10px max(10px,env(safe-area-inset-left));background:#071016ee;border-bottom:1px solid var(--line);backdrop-filter:blur(12px)}}
.identity strong,.identity small{{display:block}} .identity small,.status,.hint{{color:var(--muted);font-size:12px}} .search{{width:100%}} .tools{{display:flex;gap:6px}} .tools button{{width:44px;padding:0;font-weight:800}} .workspace{{position:relative;min-height:0;overflow:hidden}} #graph{{position:absolute;inset:0;touch-action:none}} .empty{{position:absolute;inset:0;display:none;place-items:center;color:var(--muted)}}
.filters{{position:absolute;top:10px;left:10px;z-index:4;display:flex;gap:7px;max-width:calc(100% - 20px)}} .filters select{{max-width:190px;background:#0e1a22e8}} .legend{{position:absolute;right:10px;top:10px;z-index:4;max-width:min(290px,45vw);max-height:30vh;overflow:auto;padding:9px 11px;border:1px solid var(--line);border-radius:8px;background:#0e1a22e8;font-size:11px}} .legend div{{display:flex;gap:7px;align-items:center;margin:4px 0}} .swatch{{width:10px;height:10px;border-radius:50%;flex:none}}
.footer{{z-index:9;display:grid;grid-template-columns:minmax(0,1fr) auto;gap:12px;padding:7px max(10px,env(safe-area-inset-right)) calc(7px + env(safe-area-inset-bottom)) max(10px,env(safe-area-inset-left));border-top:1px solid var(--line);background:var(--surface);font:11px ui-monospace,monospace}} .warn{{color:var(--warn)}}
.sheet{{position:absolute;z-index:20;right:0;top:0;width:min(390px,92vw);height:100%;display:grid;grid-template-rows:auto minmax(0,1fr);background:#0e1a22f5;border-left:1px solid var(--line);transform:translateX(105%);transition:transform .2s ease;box-shadow:-18px 0 45px #0008}} .sheet.open{{transform:translateX(0)}} .sheet-head{{display:flex;justify-content:space-between;gap:10px;align-items:start;padding:16px;border-bottom:1px solid var(--line)}} .sheet-head h2{{font-size:18px;margin:0;overflow-wrap:anywhere}} .sheet-head button{{width:44px;padding:0}} .sheet-body{{overflow:auto;padding:16px 16px calc(24px + env(safe-area-inset-bottom))}} .field{{margin-bottom:16px}} .field b{{display:block;color:var(--accent);font:10px ui-monospace,monospace;text-transform:uppercase;letter-spacing:.08em;margin-bottom:5px}} .field p,.field code{{margin:0;white-space:pre-wrap;overflow-wrap:anywhere;font-size:13px;line-height:1.5}}
.static{{padding:24px;overflow:auto}} .static li{{margin-bottom:16px}} .static p{{color:var(--muted)}}
@media(max-width:720px){{.bar{{grid-template-columns:minmax(0,1fr) auto}} .identity small{{display:none}} .search-wrap{{grid-column:1/-1;grid-row:2}} .legend{{display:none}} .filters{{right:10px}} .filters select{{min-width:0;flex:1}} .sheet{{top:auto;bottom:0;width:100%;height:min(58dvh,560px);border-left:0;border-top:1px solid var(--line);border-radius:16px 16px 0 0;transform:translateY(105%)}} .sheet.open{{transform:translateY(0)}} .footer{{grid-template-columns:1fr;gap:2px}}}}
@media(prefers-reduced-motion:reduce){{*{{animation:none!important;transition:none!important}}}}
</style>
</head>
<body>
<noscript><style>.app{{display:none!important}}html,body{{height:auto;overflow:auto}}</style>{_static_fallback(view)}</noscript>
<div class="app" id="app">
  <header class="bar">
    <div class="identity"><strong>{title}</strong><small>{html.escape(view['scope']['kind'])} · {stats['included_nodes']} nodes · {stats['included_edges']} edges</small></div>
    <div class="search-wrap"><input class="search" id="search" type="search" inputmode="search" autocomplete="off" aria-label="Search projected nodes" placeholder="Search names, IDs, descriptions"></div>
    <div class="tools" aria-label="Viewport controls"><button id="zoom-in" title="Zoom in" aria-label="Zoom in">+</button><button id="zoom-out" title="Zoom out" aria-label="Zoom out">−</button><button id="fit" title="Fit graph" aria-label="Fit graph">◎</button></div>
  </header>
  <main class="workspace">
    <div id="graph" role="application" aria-label="Interactive knowledge graph. Drag to pan, pinch or wheel to zoom, and tap a node for evidence."></div>
    <div class="empty" id="empty">No projected nodes match these filters.</div>
    <div class="filters"><select id="type-filter" aria-label="Filter node type"><option value="">All node types</option></select><select id="group-filter" aria-label="Filter group"><option value="">All groups</option></select></div>
    <div class="legend" id="legend" aria-label="Node type legend"></div>
    <aside class="sheet" id="sheet" aria-hidden="true"><div class="sheet-head"><h2 id="detail-title">Selection</h2><button id="close" aria-label="Close details">×</button></div><div class="sheet-body" id="detail-body"></div></aside>
  </main>
  <footer class="footer"><span id="match-count">Preparing graph…</span><span class="{'warn' if stats['truncated'] else ''}">{'bounded projection · omissions recorded' if stats['truncated'] else 'complete selected projection'}</span></footer>
</div>
<script id="node-ai-graph-data" type="application/json">{_safe_json(view)}</script>
<script defer src="{asset_prefix}/{G6_ASSET}"></script>
<script defer src="{asset_prefix}/{APP_ASSET}"></script>
</body>
</html>
'''
    output.write_text(document, encoding="utf-8")
    return {
        "schema_version": "node-ai-graph-visualization-v2",
        "mode": "2d",
        "path": str(output),
        "assets_directory": str(asset_output),
        "nodes": stats["included_nodes"],
        "edges": stats["included_edges"],
        "bytes": output.stat().st_size,
        "package_bytes": output.stat().st_size + sum(path.stat().st_size for path in asset_output.iterdir()),
        "scope": view["scope"],
        "layout": view["layout"],
        "truncation": stats,
        "serve": {
            "directory": str(output.parent),
            "argv": ["python", "-m", "http.server", "8765", "--bind", "127.0.0.1", "--directory", str(output.parent)],
            "url": "http://127.0.0.1:8765/" + quote(output.name),
        },
        "proof_limit": view["proof_limit"],
    }
