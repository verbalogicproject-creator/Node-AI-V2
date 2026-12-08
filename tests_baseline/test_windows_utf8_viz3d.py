"""Regression tests for Windows UTF-8 file I/O safety and ThreeJS 3D visualization fixes."""
from __future__ import annotations

import ast
from contextlib import closing
from pathlib import Path
import sqlite3

from node_ai_repl import NodeAIREPL, REPLConfig
from repl.threejs_graph_renderer import ThreeJSGraphRenderer

ROOT = Path(__file__).resolve().parents[1]


def test_threejs_renderer_writes_utf8_caps_edges_batches_lines_and_defers_init(tmp_path):
    db = tmp_path / "dense-kg.db"
    with closing(sqlite3.connect(db)) as conn:
        conn.executescript(
            """
            CREATE TABLE nodes (id TEXT PRIMARY KEY, name TEXT, type TEXT, description TEXT);
            CREATE TABLE edges (from_node TEXT, to_node TEXT, type TEXT);
            """
        )
        conn.executemany(
            "INSERT INTO nodes VALUES (?, ?, ?, ?)",
            [(f"n{i}", f"Node {i} — 🚀", "pattern", f"Description {i} with arrows → ✓") for i in range(12)],
        )
        edges = [(f"n{i}", f"n{j}", "related") for i in range(12) for j in range(12) if i != j]
        conn.executemany("INSERT INTO edges VALUES (?, ?, ?)", edges)
        conn.commit()
    before = db.read_bytes()

    renderer = ThreeJSGraphRenderer(str(db))
    try:
        renderer.load_graph_subset(max_nodes=12, max_edges=25)
        assert len(renderer.nodes) == 12
        assert len(renderer.edges) == 25
        assert renderer.total_edges_available == len(edges)
        out_html = tmp_path / "out_3d.html"
        saved = renderer.generate_html(str(out_html), title="Unicode Test 🚀")
    finally:
        renderer.close()

    html_text = Path(saved).read_text(encoding="utf-8")
    assert "Unicode Test 🚀" in html_text
    assert "THREE.LineSegments" in html_text
    assert "startVisualization()" in html_text
    assert "createLabelSprite" in html_text
    assert "paintEdgeColors" in html_text
    assert "search3d" in html_text
    assert db.read_bytes() == before

    # Verify upgraded interactive Dashboard & SVG include Louvain communities, force layout, curved edges & PNG export
    from node_ai.workflows.viz_generator import generate_visualization

    dash = generate_visualization(db, "show nodes as dashboard", state_root=tmp_path / "viz_state", offline=True, mode_override="dashboard")
    dash_html = Path(dash["path"]).read_text(encoding="utf-8")
    assert "Layout: Force Clusters" in dash_html
    assert "Louvain Communities" in dash_html
    assert "drawCurvedEdge" in dash_html
    assert "placedBoxes" in dash_html
    assert "btnPng" in dash_html

    svg_res = generate_visualization(db, "show nodes as svg", state_root=tmp_path / "viz_state", offline=True, mode_override="svg")
    svg_text = Path(svg_res["path"]).read_text(encoding="utf-8")
    assert "<path d=" in svg_text and "Louvain clusters" in svg_text


def test_repl_visualize_3d_and_viz3d_succeed_with_utf8_and_readonly_kg(tmp_path):
    db = tmp_path / "repl-viz.db"
    state = tmp_path / "state"
    with closing(sqlite3.connect(db)) as conn:
        conn.executescript(
            """
            CREATE TABLE nodes (id TEXT PRIMARY KEY, name TEXT, type TEXT, description TEXT);
            CREATE TABLE edges (from_node TEXT, to_node TEXT, type TEXT);
            INSERT INTO nodes VALUES ('a', 'Caching ✓', 'pattern', 'Saves cost → fast'), ('b', 'Batching', 'pattern', 'Bulk API');
            INSERT INTO edges VALUES ('a', 'b', 'complements');
            """
        )
        conn.commit()
    before = db.read_bytes()

    cfg = REPLConfig(
        db_path=str(db),
        state_dir=str(state),
        error_db_path=str(state / "error.db"),
        history_file=str(state / "history.txt"),
    )
    repl = NodeAIREPL(config=cfg)
    try:
        repl.do_visualize_3d("")
        repl.do_viz3d("--all")
    finally:
        repl.close()

    assert list(state.glob("graph_3d_*.html"))
    assert list(state.glob("kg_viz_*.html"))
    assert db.read_bytes() == before


def test_no_unencoded_text_io_in_repl_and_root_modules():
    """AST guard preventing Windows cp1252 UnicodeEncodeError regressions across repl/ and root .py."""
    targets = list((ROOT / "repl").rglob("*.py")) + [p for p in ROOT.glob("*.py")]
    violations = []
    for path in sorted(targets):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            fn = node.func
            name = fn.attr if isinstance(fn, ast.Attribute) else (fn.id if isinstance(fn, ast.Name) else "")
            if name in ("read_text", "write_text"):
                if not any(k.arg == "encoding" for k in node.keywords):
                    violations.append(f"{path.relative_to(ROOT)}:{node.lineno} {name}")
            elif name == "open":
                # Skip os.open / webbrowser.open / opener.open / Path.open("rb")
                if isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name) and fn.value.id in ("os", "opener", "webbrowser"):
                    continue
                if isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Attribute) and "opener" in fn.value.attr.lower():
                    continue
                mode = "r"
                mode_idx = 0 if isinstance(fn, ast.Attribute) else 1
                if len(node.args) > mode_idx and isinstance(node.args[mode_idx], ast.Constant) and isinstance(node.args[mode_idx].value, str):
                    mode = node.args[mode_idx].value
                for k in node.keywords:
                    if k.arg == "mode" and isinstance(k.value, ast.Constant) and isinstance(k.value.value, str):
                        mode = k.value.value
                if "b" not in mode and not any(k.arg == "encoding" for k in node.keywords):
                    violations.append(f"{path.relative_to(ROOT)}:{node.lineno} open({mode})")
    assert violations == [], f"Missing explicit encoding='utf-8': {violations}"
