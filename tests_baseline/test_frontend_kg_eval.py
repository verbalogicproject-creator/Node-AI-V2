"""Deterministic retrieval evaluation & deep taste-skill tests for Frontend-Design KG-RAG."""
from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path

from node_ai.os_harness import OSHarnessContext, execute_os_tool
from node_ai.workflows.frontend_kg_builder import build_frontend_design_kg
from repl.graph_access import open_graph_connection
from repl.utils.kg_tools import build_design_brief_pack, execute_readonly_kg_tool


def _make_mini_frontend_repos(root: Path) -> Path:
    # 1. taste-skill with palettes.json, type.json, references/*.md, assets/ui, scripts/*.mjs
    taste = root / "taste-skill-main" / "skills" / "taste-skill"
    (taste / "references").mkdir(parents=True)
    (taste / "library").mkdir(parents=True)
    (taste / "assets" / "ui" / "toggles").mkdir(parents=True)
    (taste / "scripts").mkdir(parents=True)

    (taste / "SKILL.md").write_text(
        "---\nname: design-taste-frontend\ndescription: Anti-slop frontend system\n---\n"
        "# Design Taste\n## 6. Never\nNever use purple gradients, neon glow, or generic hero blobs.\n",
        encoding="utf-8",
    )
    (taste / "references" / "copy-tells.md").write_text(
        "# Copy tells\n"
        "## Banned AI phrases\nNever write 'delve', 'elevate your workflow', or 'seamless experience'.\n"
        "## Dashboard labels\nUse concrete operational nouns instead of generic Overview titles.\n",
        encoding="utf-8",
    )
    (taste / "library" / "palettes.json").write_text(
        json.dumps([
            {
                "id": "white-link-blue",
                "name": "Sheet and biro",
                "tags": ["light-neutral", "mono-accent"],
                "trades": ["saas", "devtool", "fintech"],
                "bg": "#ffffff",
                "surface": "#f4f4f4",
                "ink": "#111111",
                "muted": "#6b6b6b",
                "accent": "#1a4be0",
                "accentInk": "#ffffff",
                "fields": [{"bg": "#111111", "ink": "#ffffff"}],
                "note": "White holds the whole page with black type and one blue accent.",
                "seenIn": ["opl-shawn-golden"],
            }
        ]),
        encoding="utf-8",
    )
    (taste / "library" / "type.json").write_text(
        json.dumps([
            {
                "id": "geist",
                "class": "neo-grotesk",
                "kinds": {"tech": 3, "software": 3},
                "moods": ["precise", "technical", "calm", "swiss"],
                "display": {"family": "Geist", "w": [400, 600], "tracking": -0.035, "trackingXl": -0.045},
                "text": {"family": "Geist", "w": [400, 500]},
                "mono": {"family": "Geist Mono"},
                "suits": ["saas", "dashboard"],
            }
        ]),
        encoding="utf-8",
    )
    (taste / "assets" / "ui" / "toggles" / "meta.json").write_text(
        json.dumps({
            "name": "toggles",
            "title": "Rules with switches",
            "shows": "A titled list of four rules with switches for SaaS settings.",
            "useFor": ["settings", "permissions", "saas", "dashboard"],
            "size": [380, 290],
            "edit": "Rows are HTML.",
            "place": "at-right",
        }),
        encoding="utf-8",
    )
    (taste / "assets" / "ui" / "toggles" / "fragment.html").write_text("<div>toggle</div>", encoding="utf-8")
    (taste / "scripts" / "copy-lint.mjs").write_text("// Lint AI copy tells\n", encoding="utf-8")

    # 2. ui-ux-pro-max minimal CSVs
    uipro = root / "ui-ux-pro-max-skill-main" / "src" / "ui-ux-pro-max" / "data"
    (uipro / "stacks").mkdir(parents=True)
    (uipro / "styles.csv").write_text(
        "Style ID,Style Category,Type,Best For,Do Not Use For,CSS/Technical Keywords,Design System Variables,Accessibility,Keywords\n"
        "swiss_modernism_2_0,Swiss Modernism 2.0,Minimalism,SaaS dashboards,Playful games,12-column grid 8px base Inter Helvetica,bw+1accent,4.5:1 contrast,swiss minimal grid\n",
        encoding="utf-8",
    )
    (uipro / "colors.csv").write_text(
        "Product Type,Primary,Secondary,Accent,Background,Foreground,Card,Muted,Border,Destructive,Notes\n"
        "SaaS General,#1D4ED8,#64748B,#0EA5E9,#FFFFFF,#0F172A,#F8FAFC,#F1F5F9,#E2E8F0,#DC2626,Clean SaaS dashboard palette\n",
        encoding="utf-8",
    )
    (uipro / "typography.csv").write_text(
        "Font Pairing Name,Heading Font,Body Font,Category,Mood/Style Keywords,Best For,Tailwind Config,CSS Import,Notes\n"
        "Minimal Swiss,Inter,Inter,Sans,swiss minimal clean precise,SaaS dashboards,font-sans,inter,Tabular numerals\n",
        encoding="utf-8",
    )
    (uipro / "ui-reasoning.csv").write_text(
        "UI_Category,Recommended_Pattern,Style_Priority,Color_Mood,Typography_Mood,Key_Effects,Anti_Patterns,Decision_Rules\n"
        "SaaS General,Sidebar + KPI Grid,Swiss Modernism 2.0,Neutral + 1 accent,Clean sans,Subtle hover,No rainbow KPI cards or neon blobs,style:swiss_modernism_2_0\n",
        encoding="utf-8",
    )
    (uipro / "stacks" / "react.csv").write_text(
        "No,Rule,Details\n1,Memoize heavy tables,Use React.memo for dense SaaS data tables\n",
        encoding="utf-8",
    )
    return root


def test_deep_taste_skill_ingestion_and_design_brief_pack(tmp_path: Path):
    src = _make_mini_frontend_repos(tmp_path / "repos")
    state = tmp_path / "state"
    res = build_frontend_design_kg(src, kg_name="fe_eval", state_root=state, generate_dashboard=False)
    db_path = Path(res["db_path"])
    assert db_path.is_file()

    # Deep taste-skill node types must be present
    tc = res["type_counts"]
    assert tc.get("color_palette", 0) >= 2  # taste-skill + ui-ux-pro-max
    assert tc.get("font_pairing", 0) >= 2   # taste-skill + ui-ux-pro-max
    assert tc.get("ui_component", 0) >= 1
    assert tc.get("quality_script", 0) >= 1
    assert tc.get("design_rule", 0) >= 2    # ## subsections from references/*.md

    with closing(open_graph_connection(db_path)) as conn:
        # 1. Schema-aware fallback on bad node_type guess ("typography_pairing" instead of "font_pairing")
        raw = execute_readonly_kg_tool(
            "kg_query",
            {"term": "Swiss minimalist typography", "node_type": "typography_pairing", "limit": 5},
            conn,
            db_path,
            state_dir=state,
        )
        payload = json.loads(raw)
        assert payload["count"] == 0
        assert "available_node_types" in payload
        assert "font_pairing" in payload["available_node_types"]
        assert payload["retriever"] == "type-miss-fallback"
        assert len(payload.get("fallback_matches", [])) >= 1

        # 2. 1-call design_brief_pack returns all facets
        pack = build_design_brief_pack(
            conn,
            db_path,
            domain="SaaS dashboard",
            aesthetic="Swiss minimalist",
            stack="react",
            state_dir=state,
        )
        assert any("swiss" in s["id"] for s in pack["styles"])
        assert len(pack["palettes"]) >= 2
        assert any("#1a4be0" in p["description"].lower() or "#1d4ed8" in p["description"].lower() for p in pack["palettes"])
        assert len(pack["typography"]) >= 2
        assert any("geist" in f["name"].lower() or "inter" in f["name"].lower() for f in pack["typography"])
        assert len(pack["components"]) >= 1
        assert len(pack["stack_rules"]) >= 1
        assert len(pack["reasoning_and_rules"]) >= 1

    # 3. OS Harness use_kg includes node_types schema hints + design_brief_pack tool executes
    ctx = OSHarnessContext(
        db_path=db_path,
        kg_root=db_path.parent,
        state_dir=state,
        workspace_root=tmp_path,
    )
    out_use, tr_use = execute_os_tool("use_kg", {"name": "fe_eval"}, ctx)
    assert tr_use["status"] == "ok"
    use_data = json.loads(out_use)
    assert "node_types" in use_data
    assert "font_pairing" in use_data["node_types"]

    out_pack, tr_pack = execute_os_tool(
        "design_brief_pack",
        {"domain": "SaaS dashboard", "aesthetic": "Swiss minimalist", "stack": "react"},
        ctx,
    )
    assert tr_pack["status"] == "ok"
    pack_data = json.loads(out_pack)
    assert len(pack_data["styles"]) >= 1
    assert len(pack_data["palettes"]) >= 2


def test_phase2_fts5_bm25_and_bge_rerank_fusion(tmp_path: Path):
    import io
    from repl.utils.kg_retriever import retrieve_ranked_kg_hits

    src = _make_mini_frontend_repos(tmp_path / "repos")
    state = tmp_path / "state"
    res = build_frontend_design_kg(src, kg_name="fe_fts", state_root=state, generate_dashboard=False)
    db_path = Path(res["db_path"])
    assert Path(res["fts5_index"]).is_file()

    with closing(open_graph_connection(db_path)) as conn:
        hits = retrieve_ranked_kg_hits(conn, db_path, state, "Swiss minimalist color palette hex", limit=5)
        assert hits
        assert hits[0]["retriever"] == "fts5-bm25"
        assert any(h["type"] == "color_palette" for h in hits[:3])

        # Verify optional bge-reranker-v2 cross-encoder reranking with mock opener
        class _FakeResp:
            status = 200
            headers: dict = {}
            def __init__(self, body: bytes):
                self._buf = io.BytesIO(body)
            def read(self, n=-1):
                return self._buf.read(n)
            def getcode(self):
                return 200
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False

        class _FakeOpener:
            def open(self, req, timeout=15):
                # Boost index 1 above index 0
                payload = json.dumps({"results": [{"index": 1, "relevance_score": 4.2}, {"index": 0, "relevance_score": -0.5}]}).encode("utf-8")
                return _FakeResp(payload)

        reranked = retrieve_ranked_kg_hits(
            conn,
            db_path,
            state,
            "Swiss minimalist color palette hex",
            limit=2,
            rerank_endpoint="http://127.0.0.1:8090",
            rerank_opener=_FakeOpener(),
        )
        assert len(reranked) == 2
        assert reranked[0]["retriever"].endswith("+bge-rerank")
        assert reranked[0]["id"] == hits[1]["id"]


def test_phase2_memory_wal_and_anti_convergence_governance(tmp_path: Path):
    import pytest
    from node_ai import memory_store
    from node_ai.contracts import ServiceError

    state = tmp_path / "state"
    saved = memory_store.record(
        "design_constraint",
        "Client uses Tailwind v4 and forbids purple gradients.",
        tags="frontend,saas",
        category="constraint",
        project="acme-saas",
        confidence=0.95,
        state_root=state,
    )
    assert saved["recorded"] is True
    assert saved["category"] == "constraint"
    assert saved["project"] == "acme-saas"

    recalled = memory_store.recall("purple gradients", category="constraint", project="acme-saas", state_root=state)
    assert len(recalled["matches"]) == 1

    # Anti-convergence guard rejects template category and raw HTML blobs >1500 chars
    with pytest.raises(ServiceError) as exc1:
        memory_store.record("bad", "layout", category="template", state_root=state)
    assert exc1.value.code == "MEMORY_GOVERNANCE_REJECTED"

    with pytest.raises(ServiceError) as exc2:
        memory_store.record("bad_html", "<!doctype html><div class='hero'>" + ("x" * 1600) + "</div>", state_root=state)
    assert exc2.value.code == "MEMORY_GOVERNANCE_REJECTED"


def test_phase3_atlas_bridge_ts_cli_extractor_and_frontend_gate(tmp_path: Path):
    from node_ai.atlas_bridge import query_workspace_atlas
    from node_ai.workflows.frontend_gate import run_frontend_gate
    from node_ai.workflows.ts_extractor import extract_cli_commands, extract_symbols_optional_ts

    # 1. Context-Atlas bridge reads .atlas/context/project-atlas.json
    atlas_dir = tmp_path / ".atlas" / "context"
    atlas_dir.mkdir(parents=True)
    (atlas_dir / "project-atlas.json").write_text(
        json.dumps({"modules": [{"title": "billing-api", "summary": "Stripe invoice webhook router", "path": "src/billing.py"}]}),
        encoding="utf-8",
    )
    atlas_res = query_workspace_atlas(tmp_path, "invoice webhook")
    assert atlas_res["count"] == 1
    assert atlas_res["items"][0]["title"] == "billing-api"

    # 2. Multi-language CLI surface + symbol extractor
    rust_src = '#[command(name = "deploy")]\npub fn run_deploy() {}\npub struct DeployConfig {}\n'
    cmds = extract_cli_commands(rust_src, "main.rs")
    assert any(c["name"] == "deploy" and c["framework"] == "clap" for c in cmds)
    syms, _mode = extract_symbols_optional_ts(Path("main.rs"), rust_src, "main.rs")
    assert any(s["name"] == "run_deploy" for s in syms)

    # 3. Frontend quality gate catches banned AI-slop copy and missing alt/focus/reduced-motion
    ui_dir = tmp_path / "scaffold"
    ui_dir.mkdir()
    (ui_dir / "index.html").write_text(
        "<html><head></head><body><h1>Elevate your workflow with a seamless experience</h1><img src='a.png'></body></html>",
        encoding="utf-8",
    )
    (ui_dir / "styles.css").write_text("body { color: #111; }\n", encoding="utf-8")
    gate = run_frontend_gate(ui_dir, run_node_lint=False)
    assert gate["ok"] is False
    rules = {f["rule"] for f in gate["findings"]}
    assert "anti-slop-copy" in rules
    assert "a11y-img-alt" in rules
    assert "a11y-focus" in rules
    assert "a11y-reduced-motion" in rules
