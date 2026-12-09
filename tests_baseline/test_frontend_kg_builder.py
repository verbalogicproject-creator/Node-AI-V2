"""Offline tests for multi-language kg_builder and curated Frontend-Design Expert KG-RAG builder."""
from __future__ import annotations

from contextlib import closing
from pathlib import Path

from node_ai.workflows.frontend_kg_builder import build_frontend_design_kg
from node_ai.workflows.kg_builder import build_kg_from_source
from repl.graph_access import open_graph_connection
from repl.utils.kg_retriever import retrieve_ranked_kg_hits


def test_generic_kg_builder_handles_frontend_languages_and_skips_translations(tmp_path):
    src = tmp_path / "web_repo"
    src.mkdir()
    (src / "README.md").write_text("# Design System\n## Tokens\nUses [[Swiss Grid]]\n", encoding="utf-8")
    (src / "README.fr.md").write_text("# Systeme\nShould be skipped\n", encoding="utf-8")
    (src / "Button.tsx").write_text(
        "import React from 'react';\n"
        "export function useRipple() { return true; }\n"
        "export const PrimaryButton = () => <button />;\n",
        encoding="utf-8",
    )
    (src / "tokens.css").write_text(
        ":root { --accent-color: #2563EB; --radius-md: 8px; }\n"
        "@keyframes fadeUp { from { opacity: 0; } to { opacity: 1; } }\n",
        encoding="utf-8",
    )
    (src / "palettes.csv").write_text(
        "No,Product Type,Primary,Accent\n1,SaaS,#2563EB,#EA580C\n",
        encoding="utf-8",
    )
    (src / "skill.yaml").write_text("name: frontend-skill\nversion: 2\n", encoding="utf-8")

    state_dir = tmp_path / "state"
    res = build_kg_from_source(src, "web_demo", state_root=state_dir, offline=True, max_files=50)
    assert res["files_processed"] == 5  # README.fr.md skipped!
    assert res["nodes"] >= 10
    assert res["edges"] >= 8

    with closing(open_graph_connection(Path(res["db_path"]))) as conn:
        types = {r[0] for r in conn.execute("SELECT DISTINCT type FROM nodes").fetchall()}
        assert {"component", "hook", "css_token", "motion_pattern", "config_key"}.issubset(types)


def test_curated_frontend_design_kg_builder_cross_links_all_3_repos(tmp_path):
    root = tmp_path / "frontend_repos"

    # 1. impeccable-main (nested zip layout + duplicate .claude mirror)
    imp = root / "impeccable-main" / "impeccable-main"
    (imp / "skill" / "agents").mkdir(parents=True)
    (imp / "skill" / "reference").mkdir(parents=True)
    (imp / ".claude" / "reference").mkdir(parents=True)
    (imp / "skill" / "SKILL.src.md").write_text(
        "---\nname: impeccable\ndescription: Craft-floor UI engineering\n---\n# Impeccable\n## Typography\nClear hierarchy.\n",
        encoding="utf-8",
    )
    (imp / "skill" / "agents" / "impeccable-motion-reviewer.md").write_text(
        "# Motion Reviewer\nAudit GSAP and compositor-only animation performance.\n",
        encoding="utf-8",
    )
    (imp / "skill" / "reference" / "craft.md").write_text(
        "# Craft Floor\nAvoid generic AI slop layouts and enforce contrast.\n",
        encoding="utf-8",
    )
    (imp / ".claude" / "reference" / "duplicate.md").write_text("# Duplicate Mirror\n", encoding="utf-8")

    # 2. taste-skill-main
    taste = root / "taste-skill-main" / "taste-skill-main"
    (taste / "skills" / "taste-skill" / "references").mkdir(parents=True)
    (taste / "skills" / "taste-skill" / "SKILL.md").write_text(
        "# Taste Skill\n## Anti-Slop Gate\nBan default purple gradients.\n",
        encoding="utf-8",
    )
    (taste / "skills" / "taste-skill" / "references" / "cards.md").write_text(
        "# Cards Reference\nUse crisp borders and restrained elevation.\n",
        encoding="utf-8",
    )

    # 3. ui-ux-pro-max-skill-main
    uipro = root / "ui-ux-pro-max-skill-main" / "ui-ux-pro-max-skill-main"
    data_dir = uipro / "src" / "ui-ux-pro-max" / "data"
    (data_dir / "stacks").mkdir(parents=True)
    (uipro / "src" / "ui-ux-pro-max" / "scripts").mkdir(parents=True)
    (data_dir / "styles.csv").write_text(
        "No,Style Category,Type,Keywords,Best For,Do Not Use For,CSS/Technical Keywords,Design System Variables,Accessibility,Style ID,Aliases,Parent Style ID\n"
        "1,Minimalism & Swiss Style,General,\"clean, grid, sans-serif, high contrast, editorial\",SaaS dashboards,Playful games,\"display: grid\",--spacing: 2rem,contrast-4.5,minimalism-and-swiss-style,Minimal,\n",
        encoding="utf-8",
    )
    (data_dir / "colors.csv").write_text(
        "No,Product Type,Primary,Secondary,Accent,Background,Foreground,Card,Muted,Border,Destructive,Notes\n"
        "1,SaaS (General),#2563EB,#3B82F6,#EA580C,#F8FAFC,#1E293B,#FFFFFF,#E9EFF8,#E2E8F0,#DC2626,Trust blue + orange CTA\n",
        encoding="utf-8",
    )
    (data_dir / "typography.csv").write_text(
        "No,Font Pairing Name,Category,Heading Font,Body Font,Mood/Style Keywords,Best For,CSS Import,Tailwind Config,Notes\n"
        "1,Swiss Clean,Sans,Inter,Inter,\"clean, grid, editorial, high contrast\",SaaS dashboards,@import url('inter');,fontFamily: sans,Crisp legibility\n",
        encoding="utf-8",
    )
    (data_dir / "ui-reasoning.csv").write_text(
        "No,UI_Category,Recommended_Pattern,Style_Priority,Color_Mood,Typography_Mood,Key_Effects,Decision_Rules,Anti_Patterns\n"
        "1,SaaS (General),Hero + Bento + CTA,Minimalism & Swiss Style,Trust blue,Clean hierarchy,Subtle hover,\"{\"\"if_ux\"\":[\"\"style:minimalism-and-swiss-style\"\"]}\",Generic purple gradient slop\n",
        encoding="utf-8",
    )
    (data_dir / "ux-guidelines.csv").write_text(
        "No,Category,Issue,Platform,Description,Do,Don't,Code Example Good,Code Example Bad,Severity\n"
        "1,Navigation,Smooth Scroll,Web,Smooth anchor scrolling,scroll-behavior: smooth,Jump abruptly,html{scroll-behavior:smooth},<a>,High\n",
        encoding="utf-8",
    )
    (data_dir / "motion.csv").write_text(
        "No,Category,Intensity Tier,Trigger,Duration,Easing,GSAP Snippet,Do,Don't,Performance Notes\n"
        "1,Hover Lift,Subtle,hover,150ms,power1.out,gsap.to(el,{y:-1}),Transform only,Animate layout,Compositor thread\n",
        encoding="utf-8",
    )
    (data_dir / "stacks" / "html-tailwind.csv").write_text(
        "No,Rule,Guidance\n1,Grid Spacing,Use gap-6 for card grids\n",
        encoding="utf-8",
    )
    (data_dir / "stacks" / "javafx.csv").write_text(
        "No,Rule,Guidance\n1,JavaFX Rule,Should be excluded by web-only default\n",
        encoding="utf-8",
    )
    (uipro / "src" / "ui-ux-pro-max" / "scripts" / "search.py").write_text(
        "def search_design(query: str):\n    '''Search design system CSVs.'''\n    return []\n",
        encoding="utf-8",
    )

    state_dir = tmp_path / "state"
    res = build_frontend_design_kg(root, kg_name="frontend_design_kg", state_root=state_dir)

    assert set(res["repos"]) == {"impeccable-main", "taste-skill-main", "ui-ux-pro-max-skill-main"}
    assert Path(res["db_path"]).is_file()
    assert Path(res["tfidf_index"]).is_file()
    assert res["dashboard_path"] and Path(res["dashboard_path"]).is_file()

    with closing(open_graph_connection(Path(res["db_path"]))) as conn:
        edge_types = {r[0] for r in conn.execute("SELECT DISTINCT type FROM edges").fetchall()}
        assert {"uses_palette", "recommends_style", "pairs_with_font", "covers_domain"}.issubset(edge_types)
        names = {r[0] for r in conn.execute("SELECT name FROM nodes").fetchall()}
        assert "Duplicate Mirror" not in names
        assert "Stack: javafx" not in names
        assert "Stack: html-tailwind" in names

        # Verify grounded TF-IDF retrieval works immediately
        hits = retrieve_ranked_kg_hits(conn, Path(res["db_path"]), state_dir, "SaaS color palette #2563EB", limit=5)
        assert hits
        assert any("SaaS" in h["name"] for h in hits)

        # Verify OS Harness kg_query returns ranked TF-IDF hits with 1-hop neighbors + node_type filter
        import json as _json
        from repl.utils.kg_tools import execute_readonly_kg_tool

        raw_q = execute_readonly_kg_tool(
            "kg_query",
            {"term": "Swiss minimalist SaaS color palette", "limit": 5},
            conn,
            Path(res["db_path"]),
            state_dir=state_dir,
        )
        parsed_q = _json.loads(raw_q)
        assert parsed_q["retriever"] in {"fts5-bm25", "isolated-tfidf"}
        assert parsed_q["count"] >= 1
        assert all("neighbors" in m for m in parsed_q["matches"])

        raw_pal = execute_readonly_kg_tool(
            "kg_query",
            {"term": "SaaS", "node_type": "color_palette", "limit": 5},
            conn,
            Path(res["db_path"]),
            state_dir=state_dir,
        )
        parsed_pal = _json.loads(raw_pal)
        assert parsed_pal["count"] == 1
        assert parsed_pal["matches"][0]["type"] == "color_palette"
        assert "#2563EB" in parsed_pal["matches"][0]["description"]

        # Verify kg_neighbors returns resolved neighbor names and descriptions
        raw_nb = execute_readonly_kg_tool(
            "kg_neighbors",
            {"node": "reasoning:saas_general", "limit": 10},
            conn,
            Path(res["db_path"]),
            state_dir=state_dir,
        )
        parsed_nb = _json.loads(raw_nb)
        nb_names = {e["neighbor_name"] for e in parsed_nb["edges"]}
        assert "Palette: SaaS (General)" in nb_names
        assert any("#2563EB" in e["neighbor_description"] for e in parsed_nb["edges"])
