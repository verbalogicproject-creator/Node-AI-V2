"""Obsidian/Cosmograph-grade zero-CDN interactive HTML/Canvas dashboard renderer for Node-AI-V2."""
from __future__ import annotations

import html
import json
from typing import Any, Dict, List

DASHBOARD_PALETTE = (
    "#38bdf8",  # sky cyan
    "#34d399",  # emerald
    "#a78bfa",  # violet
    "#fb923c",  # warm amber
    "#f472b6",  # rose pink
    "#facc15",  # gold
    "#2dd4bf",  # teal
    "#818cf8",  # indigo
    "#fb7185",  # coral
    "#4ade80",  # green
)


def render_dashboard_html(title: str, nodes: List[Dict[str, Any]], edges: List[Dict[str, Any]]) -> str:
    """Render a self-contained, zero-CDN, HiDPI interactive KG explorer dashboard."""
    payload = json.dumps(
        {"title": title, "nodes": nodes, "edges": edges},
        ensure_ascii=False,
    ).replace("</", "<\\/")
    safe_title = html.escape(title)
    palette_json = json.dumps(list(DASHBOARD_PALETTE))

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{safe_title}</title>
<style>
:root {{
  --bg: #070b14;
  --bg2: #0d1322;
  --panel: rgba(13, 19, 34, 0.94);
  --card: rgba(20, 29, 49, 0.85);
  --line: rgba(148, 163, 184, 0.18);
  --fg: #e2e8f0;
  --muted: #94a3b8;
  --accent: #38bdf8;
  --glow: #fbbf24;
}}
* {{ box-sizing: border-box; }}
html, body {{
  margin: 0; height: 100%; overflow: hidden;
  background: radial-gradient(circle at 38% 42%, #111a2e 0%, var(--bg) 72%);
  color: var(--fg);
  font: 13px/1.45 "Segoe UI", Inter, system-ui, -apple-system, sans-serif;
}}
.shell {{
  display: grid;
  grid-template-rows: 52px 1fr;
  height: 100vh;
}}
header {{
  display: flex; align-items: center; gap: 10px;
  padding: 0 14px;
  background: var(--panel);
  border-bottom: 1px solid var(--line);
  backdrop-filter: blur(12px);
  z-index: 10;
}}
.brand {{
  display: flex; align-items: center; gap: 8px;
  min-width: 0; flex: 1;
}}
.dot {{
  width: 10px; height: 10px; border-radius: 50%;
  background: linear-gradient(135deg, #38bdf8, #a78bfa);
  box-shadow: 0 0 10px #38bdf8;
  flex: none;
}}
header h1 {{
  font-size: 14px; font-weight: 600; margin: 0;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}}
.stats-badge {{
  font-size: 11px; color: var(--muted);
  background: rgba(148,163,184,0.08);
  border: 1px solid var(--line);
  padding: 3px 9px; border-radius: 999px;
  white-space: nowrap;
}}
.controls {{
  display: flex; align-items: center; gap: 6px; flex-wrap: nowrap;
}}
input[type="search"], select {{
  background: var(--bg); color: var(--fg);
  border: 1px solid var(--line); border-radius: 7px;
  padding: 5px 10px; font-size: 12px; outline: none;
}}
input[type="search"] {{ width: 210px; }}
input[type="search"]:focus, select:focus {{ border-color: var(--accent); }}
button {{
  background: rgba(56, 189, 248, 0.10); color: var(--fg);
  border: 1px solid var(--line); border-radius: 7px;
  padding: 5px 9px; font-size: 12px; cursor: pointer;
  transition: background .15s, border-color .15s;
  white-space: nowrap;
}}
button:hover {{ background: rgba(56, 189, 248, 0.22); border-color: var(--accent); }}
button.active {{ background: var(--accent); color: #06101c; border-color: var(--accent); font-weight: 600; }}

main {{
  display: grid;
  grid-template-columns: 1fr 340px;
  min-height: 0;
  position: relative;
}}
.stage {{ position: relative; min-width: 0; min-height: 0; overflow: hidden; }}
#canvas {{ width: 100%; height: 100%; display: block; cursor: grab; }}
#canvas.dragging {{ cursor: grabbing; }}

.hud-bottom {{
  position: absolute; left: 14px; bottom: 14px;
  display: flex; gap: 8px; align-items: center;
  background: var(--panel); border: 1px solid var(--line);
  border-radius: 10px; padding: 6px 10px;
  font-size: 11px; color: var(--muted);
  backdrop-filter: blur(8px);
  pointer-events: none;
}}
.legend-float {{
  position: absolute; left: 14px; top: 14px;
  max-width: 240px; max-height: 44vh; overflow: auto;
  background: var(--panel); border: 1px solid var(--line);
  border-radius: 10px; padding: 8px 10px;
  backdrop-filter: blur(8px);
  font-size: 11px;
}}
.legend-title {{
  font-weight: 600; color: var(--muted);
  text-transform: uppercase; letter-spacing: .06em;
  font-size: 10px; margin-bottom: 6px;
}}
.legend-item {{
  display: flex; align-items: center; gap: 7px;
  padding: 3px 5px; border-radius: 6px; cursor: pointer;
}}
.legend-item:hover {{ background: rgba(148,163,184,0.12); }}
.legend-item.active {{ background: rgba(56,189,248,0.18); color: #fff; }}
.swatch {{ width: 9px; height: 9px; border-radius: 50%; flex: none; }}
.legend-cnt {{ margin-left: auto; color: var(--muted); font-size: 10px; }}

aside {{
  border-left: 1px solid var(--line);
  background: var(--panel);
  padding: 12px;
  overflow-y: auto;
  display: flex; flex-direction: column; gap: 10px;
}}
.card {{
  background: var(--card);
  border: 1px solid var(--line);
  border-radius: 10px;
  padding: 11px 12px;
}}
.card h3 {{
  margin: 0 0 8px 0; font-size: 11px;
  text-transform: uppercase; letter-spacing: .07em;
  color: var(--muted);
}}
.node-title {{ font-size: 15px; font-weight: 600; margin: 0 0 6px 0; color: #f8fafc; overflow-wrap: anywhere; }}
.badges {{ display: flex; flex-wrap: wrap; gap: 5px; margin-bottom: 8px; }}
.badge {{
  font-size: 10px; padding: 2px 7px; border-radius: 999px;
  background: rgba(148,163,184,0.12); border: 1px solid var(--line); color: var(--fg);
}}
.desc {{ color: #cbd5e1; font-size: 12px; line-height: 1.5; margin: 6px 0 10px 0; white-space: pre-wrap; overflow-wrap: anywhere; }}
.nb-list {{ display: flex; flex-direction: column; gap: 4px; max-height: 185px; overflow-y: auto; }}
.nb-item {{
  display: flex; align-items: center; gap: 6px;
  padding: 4px 7px; border-radius: 6px;
  background: rgba(7, 11, 20, 0.55); border: 1px solid transparent;
  cursor: pointer; font-size: 11.5px;
}}
.nb-item:hover {{ border-color: var(--accent); background: rgba(56, 189, 248, 0.12); }}
.nb-rel {{
  font-size: 10px; color: var(--accent);
  background: rgba(56,189,248,0.12); padding: 1px 5px; border-radius: 4px;
  flex: none;
}}
.nb-name {{ overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
.hub-row {{
  display: grid; grid-template-columns: 1fr auto; gap: 6px; align-items: center;
  padding: 4px 6px; border-radius: 6px; cursor: pointer; font-size: 12px;
}}
.hub-row:hover {{ background: rgba(56,189,248,0.12); }}
.bar-bg {{ height: 3px; background: rgba(148,163,184,0.15); border-radius: 2px; margin-top: 3px; }}
.bar-fg {{ height: 3px; border-radius: 2px; background: linear-gradient(90deg, #38bdf8, #a78bfa); }}
.pill-wrap {{ display: flex; flex-wrap: wrap; gap: 4px; }}
.pill {{
  font-size: 11px; padding: 2px 8px; border-radius: 999px;
  border: 1px solid var(--line); cursor: pointer; color: var(--muted);
}}
.pill.active {{ background: var(--accent); color: #06101c; border-color: var(--accent); font-weight: 600; }}
@media (max-width: 900px) {{
  main {{ grid-template-columns: 1fr; grid-template-rows: 1fr 260px; }}
  aside {{ border-left: 0; border-top: 1px solid var(--line); }}
}}
</style>
</head>
<body>
<div class="shell">
  <header>
    <div class="brand">
      <span class="dot"></span>
      <h1>{safe_title}</h1>
      <span class="stats-badge" id="stats">Loading…</span>
    </div>
    <div class="controls">
      <input id="q" type="search" placeholder="Search nodes (Enter to focus)…">
      <select id="layoutSel" title="Graph Layout">
        <option value="force">Layout: Force Clusters</option>
        <option value="communities">Layout: Community Orbits</option>
        <option value="radial">Layout: Radial Hub</option>
      </select>
      <select id="colorSel" title="Node Coloring">
        <option value="community">Color: Community</option>
        <option value="type">Color: Node Type</option>
      </select>
      <button id="btnPhysics" class="active" title="Toggle live physics">Physics</button>
      <button id="btnFit" title="Fit graph to view">Fit</button>
      <button id="btnPng" title="Download high-res PNG">PNG</button>
    </div>
  </header>
  <main>
    <div class="stage">
      <canvas id="canvas"></canvas>
      <div class="legend-float" id="legendBox"></div>
      <div class="hud-bottom">
        <span>Scroll: Zoom</span> · <span>Drag BG: Pan</span> · <span>Drag Node: Pin</span> · <span>Hover/Click: Neighbor Spotlight</span>
      </div>
    </div>
    <aside>
      <div class="card" id="detailCard">
        <h3>Inspector</h3>
        <div class="desc" style="color:var(--muted)">Hover or click any node to illuminate its 1-hop neighborhood, edge directions, and relationship types.</div>
      </div>
      <div class="card">
        <h3>Edge Filter</h3>
        <div class="pill-wrap" id="edgeFilters"></div>
      </div>
      <div class="card">
        <h3>Top Hubs (by degree)</h3>
        <div id="hubsList"></div>
      </div>
    </aside>
  </main>
</div>

<script id="kg-data" type="application/json">{payload}</script>
<script>
(() => {{
  const RAW = JSON.parse(document.getElementById('kg-data').textContent);
  const PALETTE = {palette_json};
  const canvas = document.getElementById('canvas');
  const ctx = canvas.getContext('2d');

  // Normalize nodes & adjacency
  const nodes = RAW.nodes.map((n, idx) => ({{
    ...n,
    idx,
    degree: Number(n.metrics?.degree ?? 0),
    pagerank: Number(n.metrics?.pagerank ?? 0),
    community: Number(n.metrics?.community ?? 0),
    x: Number.isFinite(n.x) ? n.x : Math.cos(idx * 2.39996) * (60 + idx * 4),
    y: Number.isFinite(n.y) ? n.y : Math.sin(idx * 2.39996) * (60 + idx * 4),
    vx: 0, vy: 0,
    pinned: false,
    r: 7,
  }}));
  const byId = new Map(nodes.map(n => [n.id, n]));
  const edges = RAW.edges.filter(e => byId.has(e.source) && byId.has(e.target));

  // Compute display radius from degree/pagerank
  const maxDeg = Math.max(1, ...nodes.map(n => n.degree));
  nodes.forEach(n => {{
    const norm = Math.sqrt(Math.max(0, n.degree) / maxDeg);
    n.r = 6 + norm * 16;
  }});

  // Adjacency lookup
  const adjOut = new Map(nodes.map(n => [n.id, []]));
  const adjIn = new Map(nodes.map(n => [n.id, []]));
  const neighborSet = new Map(nodes.map(n => [n.id, new Set()]));
  edges.forEach(e => {{
    adjOut.get(e.source).push(e);
    adjIn.get(e.target).push(e);
    neighborSet.get(e.source).add(e.target);
    neighborSet.get(e.target).add(e.source);
  }});

  const types = [...new Set(nodes.map(n => n.type))].sort();
  const communities = [...new Set(nodes.map(n => n.community))].sort((a,b) => a - b);
  const edgeTypes = [...new Set(edges.map(e => e.type))].sort();

  let layoutMode = 'force';
  let colorMode = communities.length > 1 ? 'community' : 'type';
  document.getElementById('colorSel').value = colorMode;
  let activeGroup = null;
  let activeEdgeType = '';
  let searchTerm = '';
  let hovered = null;
  let selected = null;
  let physicsOn = true;
  let alpha = 1.0;

  // Camera state (world -> screen: sx = x * cam.k + cam.x)
  const cam = {{ x: 0, y: 0, k: 1, tx: 0, ty: 0, tk: 1, animating: false }};

  function nodeColor(n) {{
    if (colorMode === 'community') {{
      const i = communities.indexOf(n.community);
      return PALETTE[Math.max(0, i) % PALETTE.length];
    }}
    const i = types.indexOf(n.type);
    return PALETTE[Math.max(0, i) % PALETTE.length];
  }}

  function smartTrunc(str, maxLen) {{
    if (!str || str.length <= maxLen) return str || '';
    const cut = str.slice(0, maxLen - 1);
    const sp = cut.lastIndexOf(' ');
    return (sp > maxLen * 0.45 ? cut.slice(0, sp) : cut).trim() + '…';
  }}

  function visibleNodes() {{
    return nodes.filter(n => {{
      if (activeGroup !== null) {{
        const key = colorMode === 'community' ? n.community : n.type;
        if (key !== activeGroup) return false;
      }}
      return true;
    }});
  }}

  function matchesSearch(n) {{
    if (!searchTerm) return false;
    return (n.name + ' ' + n.type + ' ' + (n.description || '') + ' ' + n.id).toLowerCase().includes(searchTerm);
  }}

  // Layouts
  function applyLayout(mode) {{
    layoutMode = mode;
    nodes.forEach(n => {{ n.vx = 0; n.vy = 0; n.pinned = false; }});
    if (mode === 'communities') {{
      const groups = new Map();
      nodes.forEach(n => {{
        const k = n.community;
        if (!groups.has(k)) groups.set(k, []);
        groups.get(k).push(n);
      }});
      const gList = [...groups.values()].sort((a,b) => b.length - a.length);
      const bigR = Math.max(180, gList.length * 46);
      gList.forEach((grp, gi) => {{
        grp.sort((a,b) => b.degree - a.degree);
        const cx = gList.length === 1 ? 0 : Math.cos((2 * Math.PI * gi) / gList.length) * bigR;
        const cy = gList.length === 1 ? 0 : Math.sin((2 * Math.PI * gi) / gList.length) * bigR;
        const subR = Math.max(42, Math.sqrt(grp.length) * 32);
        grp.forEach((n, i) => {{
          if (i === 0 && grp.length > 2) {{ n.x = cx; n.y = cy; }}
          else {{
            const a = (2 * Math.PI * i) / Math.max(1, grp.length - 1);
            const r = subR * (0.55 + 0.45 * ((i % 3) / 2));
            n.x = cx + Math.cos(a) * r;
            n.y = cy + Math.sin(a) * r;
          }}
        }});
      }});
      physicsOn = false;
      alpha = 0;
    }} else if (mode === 'radial') {{
      const sorted = [...nodes].sort((a,b) => b.degree - a.degree);
      const rings = [1, 8, 18, 32, 64, 128, 999];
      let cursor = 0;
      rings.forEach((cap, ri) => {{
        const slice = sorted.slice(cursor, cursor + cap);
        cursor += cap;
        const radius = ri === 0 ? 0 : ri * 105;
        slice.forEach((n, i) => {{
          const a = (2 * Math.PI * i) / Math.max(1, slice.length) + ri * 0.35;
          n.x = Math.cos(a) * radius;
          n.y = Math.sin(a) * radius;
        }});
      }});
      physicsOn = false;
      alpha = 0;
    }} else {{
      // Seed force layout by community clusters so clusters separate cleanly
      const gCount = Math.max(1, communities.length);
      nodes.forEach((n, i) => {{
        const ci = Math.max(0, communities.indexOf(n.community));
        const ca = (2 * Math.PI * ci) / gCount;
        const cr = gCount > 1 ? 150 : 0;
        const jitterA = i * 2.39996;
        const jitterR = 25 + Math.sqrt(i + 1) * 14;
        n.x = Math.cos(ca) * cr + Math.cos(jitterA) * jitterR;
        n.y = Math.sin(ca) * cr + Math.sin(jitterA) * jitterR;
      }});
      physicsOn = true;
      alpha = 1.0;
    }}
    document.getElementById('btnPhysics').classList.toggle('active', physicsOn);
    // Run 60 synchronous warmup ticks in force mode so initial render is already crisp!
    if (layoutMode === 'force') {{
      for (let t = 0; t < 65; t++) stepPhysics();
    }}
    fitView(false);
  }}

  function stepPhysics() {{
    if (!physicsOn || alpha < 0.015) return;
    const N = nodes.length;
    const repulse = N > 200 ? 1100 : 2200;
    const linkDist = N > 120 ? 95 : 120;

    // Community centroids for subtle cluster cohesion
    const cSum = new Map();
    nodes.forEach(n => {{
      const entry = cSum.get(n.community) || {{ x: 0, y: 0, c: 0 }};
      entry.x += n.x; entry.y += n.y; entry.c += 1;
      cSum.set(n.community, entry);
    }});

    // Pairwise repulsion + collision padding
    for (let i = 0; i < N; i++) {{
      const a = nodes[i];
      for (let j = i + 1; j < N; j++) {{
        const b = nodes[j];
        let dx = b.x - a.x, dy = b.y - a.y;
        let d2 = dx * dx + dy * dy;
        if (d2 < 0.01) {{ dx = 0.5; dy = 0.5; d2 = 0.5; }}
        if (d2 > 220000) continue;
        const d = Math.sqrt(d2);
        const minGap = a.r + b.r + 22;
        let f = (repulse / d2) * alpha;
        if (d < minGap) f += (minGap - d) * 0.28;
        const fx = (dx / d) * f, fy = (dy / d) * f;
        if (!a.pinned) {{ a.vx -= fx; a.vy -= fy; }}
        if (!b.pinned) {{ b.vx += fx; b.vy += fy; }}
      }}
    }}

    // Edge springs
    edges.forEach(e => {{
      if (activeEdgeType && e.type !== activeEdgeType) return;
      const a = byId.get(e.source), b = byId.get(e.target);
      const dx = b.x - a.x, dy = b.y - a.y;
      const d = Math.max(1, Math.hypot(dx, dy));
      const sameComm = a.community === b.community;
      const target = sameComm ? linkDist * 0.85 : linkDist * 1.45;
      const k = (sameComm ? 0.022 : 0.007) * alpha;
      const f = (d - target) * k;
      const fx = (dx / d) * f, fy = (dy / d) * f;
      if (!a.pinned) {{ a.vx += fx; a.vy += fy; }}
      if (!b.pinned) {{ b.vx -= fx; b.vy -= fy; }}
    }});

    // Center & community pull + velocity integration
    nodes.forEach(n => {{
      if (n.pinned) return;
      const cen = cSum.get(n.community);
      if (cen && cen.c > 1) {{
        n.vx += ((cen.x / cen.c) - n.x) * 0.004 * alpha;
        n.vy += ((cen.y / cen.c) - n.y) * 0.004 * alpha;
      }}
      n.vx += (0 - n.x) * 0.003 * alpha;
      n.vy += (0 - n.y) * 0.003 * alpha;
      n.vx *= 0.82; n.vy *= 0.82;
      n.x += Math.max(-24, Math.min(24, n.vx));
      n.y += Math.max(-24, Math.min(24, n.vy));
    }});
    alpha *= 0.988;
  }}

  function resize() {{
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const w = canvas.clientWidth, h = canvas.clientHeight;
    canvas.width = Math.max(1, Math.floor(w * dpr));
    canvas.height = Math.max(1, Math.floor(h * dpr));
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }}

  function fitView(animate = true) {{
    const vis = visibleNodes();
    if (!vis.length) return;
    let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
    vis.forEach(n => {{
      minX = Math.min(minX, n.x - n.r - 30);
      maxX = Math.max(maxX, n.x + n.r + 30);
      minY = Math.min(minY, n.y - n.r - 30);
      maxY = Math.max(maxY, n.y + n.r + 30);
    }});
    const w = canvas.clientWidth, h = canvas.clientHeight;
    const pad = 64;
    const k = Math.max(0.25, Math.min(2.4, Math.min((w - pad * 2) / Math.max(1, maxX - minX), (h - pad * 2) / Math.max(1, maxY - minY))));
    const tx = w / 2 - ((minX + maxX) / 2) * k;
    const ty = h / 2 - ((minY + maxY) / 2) * k;
    if (animate) {{
      cam.tx = tx; cam.ty = ty; cam.tk = k; cam.animating = true;
    }} else {{
      cam.x = cam.tx = tx; cam.y = cam.ty = ty; cam.k = cam.tk = k; cam.animating = false;
    }}
  }}

  function focusNode(n) {{
    selected = n;
    renderInspector(n);
    const w = canvas.clientWidth, h = canvas.clientHeight;
    cam.tk = Math.max(cam.k, 1.35);
    cam.tx = w / 2 - n.x * cam.tk;
    cam.ty = h / 2 - n.y * cam.tk;
    cam.animating = true;
  }}

  function toWorld(sx, sy) {{
    return {{ x: (sx - cam.x) / cam.k, y: (sy - cam.y) / cam.k }};
  }}
  function toScreen(wx, wy) {{
    return {{ x: wx * cam.k + cam.x, y: wy * cam.k + cam.y }};
  }}

  function drawCurvedEdge(a, b, color, width, alphaVal, arrow, label) {{
    const sa = toScreen(a.x, a.y), sb = toScreen(b.x, b.y);
    const dx = sb.x - sa.x, dy = sb.y - sa.y;
    const dist = Math.hypot(dx, dy);
    if (dist < 2) return;
    const curve = Math.min(28, dist * 0.12);
    const mx = (sa.x + sb.x) / 2 - (dy / dist) * curve;
    const my = (sa.y + sb.y) / 2 + (dx / dist) * curve;

    ctx.save();
    ctx.globalAlpha = alphaVal;
    ctx.strokeStyle = color;
    ctx.lineWidth = width;
    ctx.beginPath();
    ctx.moveTo(sa.x, sa.y);
    ctx.quadraticCurveTo(mx, my, sb.x, sb.y);
    ctx.stroke();

    if (arrow) {{
      const tr = b.r * cam.k + 4;
      const t = Math.max(0.1, 1 - tr / dist);
      const ax = (1 - t) * (1 - t) * sa.x + 2 * (1 - t) * t * mx + t * t * sb.x;
      const ay = (1 - t) * (1 - t) * sa.y + 2 * (1 - t) * t * my + t * t * sb.y;
      const angle = Math.atan2(sb.y - my, sb.x - mx);
      const head = Math.max(5, Math.min(9, 6.5 * Math.sqrt(cam.k)));
      ctx.fillStyle = color;
      ctx.beginPath();
      ctx.moveTo(ax, ay);
      ctx.lineTo(ax - head * Math.cos(angle - 0.42), ay - head * Math.sin(angle - 0.42));
      ctx.lineTo(ax - head * Math.cos(angle + 0.42), ay - head * Math.sin(angle + 0.42));
      ctx.closePath();
      ctx.fill();
    }}

    if (label && dist > 65) {{
      const lx = 0.25 * sa.x + 0.5 * mx + 0.25 * sb.x;
      const ly = 0.25 * sa.y + 0.5 * my + 0.25 * sb.y;
      ctx.font = '600 10px "Segoe UI", system-ui, sans-serif';
      const tw = ctx.measureText(label).width;
      ctx.fillStyle = 'rgba(7, 11, 20, 0.88)';
      ctx.fillRect(lx - tw / 2 - 4, ly - 7, tw + 8, 14);
      ctx.fillStyle = '#bae6fd';
      ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
      ctx.fillText(label, lx, ly);
    }}
    ctx.restore();
  }}

  function draw() {{
    const w = canvas.clientWidth, h = canvas.clientHeight;
    ctx.clearRect(0, 0, w, h);

    if (cam.animating) {{
      cam.x += (cam.tx - cam.x) * 0.16;
      cam.y += (cam.ty - cam.y) * 0.16;
      cam.k += (cam.tk - cam.k) * 0.16;
      if (Math.abs(cam.tx - cam.x) < 0.4 && Math.abs(cam.ty - cam.y) < 0.4 && Math.abs(cam.tk - cam.k) < 0.004) {{
        cam.x = cam.tx; cam.y = cam.ty; cam.k = cam.tk; cam.animating = false;
      }}
    }}

    const vis = visibleNodes();
    const visSet = new Set(vis.map(n => n.id));
    const focus = hovered || selected;
    const focusNeighbors = focus ? neighborSet.get(focus.id) : null;
    const hasSearch = Boolean(searchTerm);

    const visEdges = edges.filter(e =>
      visSet.has(e.source) && visSet.has(e.target) && (!activeEdgeType || e.type === activeEdgeType)
    );
    document.getElementById('stats').textContent = `${{vis.length}} nodes · ${{visEdges.length}} edges · ${{communities.length}} clusters`;

    // 1. Background edges first
    visEdges.forEach(e => {{
      const a = byId.get(e.source), b = byId.get(e.target);
      const active = focus && (e.source === focus.id || e.target === focus.id);
      if (active) return; // drawn on top in pass 2
      const dim = focus ? 0.045 : (visEdges.length > 250 ? 0.12 : 0.22);
      drawCurvedEdge(a, b, '#64748b', 1.0, dim, false, null);
    }});

    // 2. Highlighted spotlight edges on top with arrowheads & relation labels
    if (focus) {{
      let shownLabels = 0;
      visEdges.forEach(e => {{
        if (e.source !== focus.id && e.target !== focus.id) return;
        const a = byId.get(e.source), b = byId.get(e.target);
        const isOut = e.source === focus.id;
        const col = isOut ? '#38bdf8' : '#a78bfa';
        const showLbl = shownLabels < 14 ? e.type : null;
        if (showLbl) shownLabels++;
        drawCurvedEdge(a, b, col, 1.9, 0.92, true, showLbl);
      }});
    }}

    // 3. Nodes (with glow halos & spotlight dimming)
    vis.forEach(n => {{
      const p = toScreen(n.x, n.y);
      if (p.x < -60 || p.x > w + 60 || p.y < -60 || p.y > h + 60) return;
      const r = Math.max(3.5, n.r * cam.k);
      const isFocus = focus && n.id === focus.id;
      const isNb = focusNeighbors && focusNeighbors.has(n.id);
      const isSearchHit = hasSearch && matchesSearch(n);
      const dimmed = (focus && !isFocus && !isNb) || (hasSearch && !isSearchHit && !isFocus);
      const col = nodeColor(n);

      ctx.save();
      ctx.globalAlpha = dimmed ? 0.16 : 1.0;

      // Soft outer glow for hubs, focus, or query/search matches
      if (isFocus || isSearchHit || n.highlighted || n.degree >= maxDeg * 0.55) {{
        const grad = ctx.createRadialGradient(p.x, p.y, r * 0.6, p.x, p.y, r * 2.1);
        grad.addColorStop(0, isSearchHit ? 'rgba(251, 191, 36, 0.55)' : col + '55');
        grad.addColorStop(1, 'rgba(0,0,0,0)');
        ctx.fillStyle = grad;
        ctx.beginPath(); ctx.arc(p.x, p.y, r * 2.1, 0, Math.PI * 2); ctx.fill();
      }}

      // Node body
      ctx.beginPath(); ctx.arc(p.x, p.y, r, 0, Math.PI * 2);
      ctx.fillStyle = col;
      ctx.fill();

      // Subtle rim / selection halo
      if (isFocus) {{
        ctx.lineWidth = 2.6; ctx.strokeStyle = '#ffffff'; ctx.stroke();
      }} else if (isSearchHit || n.highlighted) {{
        ctx.lineWidth = 2.0; ctx.strokeStyle = '#fbbf24'; ctx.stroke();
      }} else {{
        ctx.lineWidth = 1.0; ctx.strokeStyle = 'rgba(255,255,255,0.28)'; ctx.stroke();
      }}
      ctx.restore();
    }});

    // 4. Collision-free, priority-ranked labels with crisp dark pill backdrops
    const labelPriority = [...vis].sort((a, b) => {{
      const pa = (focus && a.id === focus.id ? 1e6 : 0) + (focusNeighbors?.has(a.id) ? 5e4 : 0) + (matchesSearch(a) ? 2e4 : 0) + a.degree;
      const pb = (focus && b.id === focus.id ? 1e6 : 0) + (focusNeighbors?.has(b.id) ? 5e4 : 0) + (matchesSearch(b) ? 2e4 : 0) + b.degree;
      return pb - pa;
    }});
    const placedBoxes = [];
    const maxLabels = cam.k > 1.3 ? 120 : (cam.k > 0.8 ? 55 : 28);
    let labelCount = 0;

    for (const n of labelPriority) {{
      if (labelCount >= maxLabels) break;
      const isFocus = focus && n.id === focus.id;
      const isNb = focusNeighbors && focusNeighbors.has(n.id);
      const isSearchHit = hasSearch && matchesSearch(n);
      if (focus && !isFocus && !isNb) continue;

      const p = toScreen(n.x, n.y);
      if (p.x < 10 || p.x > w - 10 || p.y < 10 || p.y > h - 10) continue;
      const r = Math.max(3.5, n.r * cam.k);
      const text = smartTrunc(n.name, isFocus ? 42 : 24);
      const fontSize = isFocus ? 12.5 : (cam.k > 1.1 ? 11.5 : 10.5);
      ctx.font = `${{isFocus || isNb ? 600 : 500}} ${{fontSize}}px "Segoe UI", system-ui, sans-serif`;
      const tw = ctx.measureText(text).width;
      const bw = tw + 10, bh = fontSize + 6;
      const bx = p.x - bw / 2, by = p.y + r + 5;

      // Skip colliding lower-priority labels (never skip focused node)
      if (!isFocus && placedBoxes.some(b => !(bx + bw < b.x || bx > b.x + b.w || by + bh < b.y || by > b.y + b.h))) {{
        continue;
      }}
      placedBoxes.push({{ x: bx - 3, y: by - 2, w: bw + 6, h: bh + 4 }});
      labelCount++;

      ctx.save();
      ctx.fillStyle = isFocus ? 'rgba(15, 23, 42, 0.95)' : 'rgba(7, 11, 20, 0.78)';
      ctx.beginPath();
      ctx.roundRect(bx, by, bw, bh, 4);
      ctx.fill();
      if (isFocus || isSearchHit) {{
        ctx.strokeStyle = isFocus ? '#38bdf8' : '#fbbf24';
        ctx.lineWidth = 1; ctx.stroke();
      }}
      ctx.fillStyle = isFocus ? '#ffffff' : (isNb ? '#e2e8f0' : '#cbd5e1');
      ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
      ctx.fillText(text, p.x, by + bh / 2 + 0.5);
      ctx.restore();
    }}
  }}

  function renderLegend() {{
    const box = document.getElementById('legendBox');
    const counts = new Map();
    nodes.forEach(n => {{
      const k = colorMode === 'community' ? n.community : n.type;
      counts.set(k, (counts.get(k) || 0) + 1);
    }});
    const keys = [...counts.keys()].sort((a,b) => (counts.get(b) - counts.get(a)));
    const title = colorMode === 'community' ? 'Louvain Communities' : 'Node Types';
    box.innerHTML = `<div class="legend-title">${{title}}</div>`;
    const allRow = document.createElement('div');
    allRow.className = 'legend-item' + (activeGroup === null ? ' active' : '');
    allRow.innerHTML = `<span class="swatch" style="background:#94a3b8"></span><span>All</span><span class="legend-cnt">${{nodes.length}}</span>`;
    allRow.onclick = () => {{ activeGroup = null; renderLegend(); }};
    box.appendChild(allRow);
    keys.slice(0, 14).forEach((k, idx) => {{
      const row = document.createElement('div');
      row.className = 'legend-item' + (activeGroup === k ? ' active' : '');
      const col = colorMode === 'community'
        ? PALETTE[Math.max(0, communities.indexOf(k)) % PALETTE.length]
        : PALETTE[Math.max(0, types.indexOf(k)) % PALETTE.length];
      const label = colorMode === 'community' ? `Cluster #${{k + 1}}` : String(k);
      row.innerHTML = `<span class="swatch" style="background:${{col}}"></span><span>${{label}}</span><span class="legend-cnt">${{counts.get(k)}}</span>`;
      row.onclick = () => {{ activeGroup = activeGroup === k ? null : k; renderLegend(); }};
      box.appendChild(row);
    }});
  }}

  function renderEdgeFilters() {{
    const el = document.getElementById('edgeFilters');
    el.innerHTML = '';
    ['', ...edgeTypes.slice(0, 12)].forEach(et => {{
      const s = document.createElement('span');
      s.className = 'pill' + (activeEdgeType === et ? ' active' : '');
      s.textContent = et || 'All edges';
      s.onclick = () => {{ activeEdgeType = et; renderEdgeFilters(); }};
      el.appendChild(s);
    }});
  }}

  function renderHubs() {{
    const el = document.getElementById('hubsList');
    el.innerHTML = '';
    [...nodes].sort((a,b) => b.degree - a.degree).slice(0, 8).forEach(n => {{
      const pct = Math.round((n.degree / maxDeg) * 100);
      const row = document.createElement('div');
      row.className = 'hub-row';
      row.innerHTML = `<div><div>${{smartTrunc(n.name, 28)}}</div><div class="bar-bg"><div class="bar-fg" style="width:${{pct}}%"></div></div></div><span class="badge">${{n.degree}}</span>`;
      row.onclick = () => focusNode(n);
      el.appendChild(row);
    }});
  }}

  function renderInspector(n) {{
    const card = document.getElementById('detailCard');
    if (!n) {{
      card.innerHTML = '<h3>Inspector</h3><div class="desc" style="color:var(--muted)">Click any node to inspect details & navigate neighbors.</div>';
      return;
    }}
    const outs = adjOut.get(n.id) || [];
    const ins = adjIn.get(n.id) || [];
    card.innerHTML = `
      <h3>Selected Node</h3>
      <div class="node-title">${{n.name}}</div>
      <div class="badges">
        <span class="badge" style="border-color:${{nodeColor(n)}}">${{n.type}}</span>
        <span class="badge">Cluster #${{n.community + 1}}</span>
        <span class="badge">deg ${{n.degree}}</span>
        <span class="badge">id: ${{smartTrunc(n.id, 18)}}</span>
      </div>
      <div class="desc">${{n.description || 'No description recorded.'}}</div>
      <h3>Connections (${{outs.length}} out · ${{ins.length}} in)</h3>
      <div class="nb-list" id="nbList"></div>
    `;
    const nbList = card.querySelector('#nbList');
    outs.slice(0, 15).forEach(e => {{
      const target = byId.get(e.target);
      if (!target) return;
      const item = document.createElement('div');
      item.className = 'nb-item';
      item.innerHTML = `<span class="nb-rel">→ ${{e.type}}</span><span class="nb-name">${{target.name}}</span>`;
      item.onclick = () => focusNode(target);
      nbList.appendChild(item);
    }});
    ins.slice(0, 15).forEach(e => {{
      const src = byId.get(e.source);
      if (!src) return;
      const item = document.createElement('div');
      item.className = 'nb-item';
      item.innerHTML = `<span class="nb-rel" style="color:#c4b5fd;background:rgba(167,139,250,0.14)">← ${{e.type}}</span><span class="nb-name">${{src.name}}</span>`;
      item.onclick = () => focusNode(src);
      nbList.appendChild(item);
    }});
  }}

  // Mouse / Wheel Interactions
  let dragNode = null, panning = false, lastMouse = {{ x: 0, y: 0 }}, moved = false;

  function hitTest(sx, sy) {{
    const vis = visibleNodes();
    for (let i = vis.length - 1; i >= 0; i--) {{
      const n = vis[i];
      const p = toScreen(n.x, n.y);
      const r = Math.max(6, n.r * cam.k + 4);
      if (Math.hypot(p.x - sx, p.y - sy) <= r) return n;
    }}
    return null;
  }}

  canvas.addEventListener('mousedown', ev => {{
    const rect = canvas.getBoundingClientRect();
    const sx = ev.clientX - rect.left, sy = ev.clientY - rect.top;
    lastMouse = {{ x: sx, y: sy }};
    moved = false;
    cam.animating = false;
    const hit = hitTest(sx, sy);
    if (hit) {{
      dragNode = hit;
      hit.pinned = true;
    }} else {{
      panning = true;
    }}
    canvas.classList.add('dragging');
  }});

  window.addEventListener('mousemove', ev => {{
    const rect = canvas.getBoundingClientRect();
    const sx = ev.clientX - rect.left, sy = ev.clientY - rect.top;
    if (dragNode) {{
      const w = toWorld(sx, sy);
      dragNode.x = w.x; dragNode.y = w.y;
      alpha = Math.max(alpha, 0.35);
      moved = true;
    }} else if (panning) {{
      cam.x += sx - lastMouse.x;
      cam.y += sy - lastMouse.y;
      lastMouse = {{ x: sx, y: sy }};
      moved = true;
    }} else if (sx >= 0 && sy >= 0 && sx <= rect.width && sy <= rect.height) {{
      hovered = hitTest(sx, sy);
      canvas.style.cursor = hovered ? 'pointer' : 'grab';
    }}
  }});

  window.addEventListener('mouseup', () => {{
    if (dragNode && !moved) {{
      selected = dragNode;
      renderInspector(selected);
    }} else if (panning && !moved) {{
      selected = null;
      renderInspector(null);
    }}
    dragNode = null;
    panning = false;
    canvas.classList.remove('dragging');
  }});

  canvas.addEventListener('wheel', ev => {{
    ev.preventDefault();
    cam.animating = false;
    const rect = canvas.getBoundingClientRect();
    const sx = ev.clientX - rect.left, sy = ev.clientY - rect.top;
    const factor = ev.deltaY < 0 ? 1.14 : 0.88;
    const newK = Math.max(0.2, Math.min(5.0, cam.k * factor));
    cam.x = sx - ((sx - cam.x) / cam.k) * newK;
    cam.y = sy - ((sy - cam.y) / cam.k) * newK;
    cam.k = newK;
  }}, {{ passive: false }});

  // Toolbar bindings
  document.getElementById('q').addEventListener('input', ev => {{
    searchTerm = ev.target.value.trim().toLowerCase();
  }});
  document.getElementById('q').addEventListener('keydown', ev => {{
    if (ev.key === 'Enter' && searchTerm) {{
      const match = visibleNodes().find(matchesSearch);
      if (match) focusNode(match);
    }}
  }});
  document.getElementById('layoutSel').addEventListener('change', ev => applyLayout(ev.target.value));
  document.getElementById('colorSel').addEventListener('change', ev => {{
    colorMode = ev.target.value; activeGroup = null; renderLegend();
  }});
  document.getElementById('btnPhysics').addEventListener('click', () => {{
    physicsOn = !physicsOn;
    if (physicsOn) alpha = 0.7;
    document.getElementById('btnPhysics').classList.toggle('active', physicsOn);
  }});
  document.getElementById('btnFit').addEventListener('click', () => fitView(true));
  document.getElementById('btnPng').addEventListener('click', () => {{
    const link = document.createElement('a');
    link.download = 'node-ai-graph.png';
    link.href = canvas.toDataURL('image/png');
    link.click();
  }});

  window.addEventListener('resize', () => {{ resize(); fitView(false); }});

  // Boot
  resize();
  renderLegend();
  renderEdgeFilters();
  renderHubs();
  applyLayout('force');

  function loop() {{
    stepPhysics();
    draw();
    requestAnimationFrame(loop);
  }}
  requestAnimationFrame(loop);
}})();
</script>
</body>
</html>
"""
