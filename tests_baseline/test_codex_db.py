import hashlib
import json
from pathlib import Path
import sqlite3

import pytest

from node_ai import codex_knowledge
from node_ai.contracts import ServiceError
from tools import codex_db_build, codex_db_evaluate


def _sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()


def test_build_is_byte_deterministic_and_integral(tmp_path):
    one=tmp_path/"one.db"; two=tmp_path/"two.db"
    a=codex_db_build.build(one); b=codex_db_build.build(two)
    assert a["logical_digest"]==b["logical_digest"]
    frozen = json.loads((Path(__file__).parents[1] / "docs/codex-db/blind-eval-v1.json").read_text())
    assert a["logical_digest"] == frozen["database_logical_digest"]
    assert _sha(one)==_sha(two)
    assert a["integrity_check"]=="ok" and a["foreign_key_violations"]==0
    assert a["counts"]["commands"]==72
    assert a["counts"]["features"]==135
    assert a["counts"]["unresolved_fragments"]==35


def test_command_lookup_conflict_and_abstention(tmp_path):
    db=tmp_path/"codex.db"; codex_db_build.build(db)
    result=codex_knowledge.query(db,"mcp-server",5)
    assert result["matches"][0]["id"]=="command:codex mcp-server"
    assert codex_knowledge.show(db,"e")["record"]["id"]=="command:codex exec"
    conflict=codex_knowledge.conflicts(db)["conflicts"]
    assert len(conflict)==1 and conflict[0]["subject"]=="codex mcp-server"
    empty=codex_knowledge.query(db,"zzzxqvnonexistent",5)
    assert empty["matches"]==[] and empty["no_evidence"] is True
    answer=codex_knowledge.ask(db,"zzzxqvnonexistent")
    assert answer["answer"] is None and answer["sufficient"] is False
    db_status = codex_knowledge.status(db)
    assert db_status["runtime_retrieval_default"] == codex_knowledge.RETRIEVAL_RECIPE
    assert db_status["counts"]["chunk_terms"] == 144324
    assert db_status["retrieval_acceleration"] == {
        "profile": "precomputed-terms+nocase-exact/v1",
        "precomputed_chunk_terms": True,
        "nocase_exact_lookup": True,
    }


def test_field_aware_ranking_handles_natural_intents_and_unknown_terms(tmp_path):
    db=tmp_path/"codex.db"; codex_db_build.build(db)
    cases = {
        "When should commands pause and ask me for approval?": {"docs:agent-approvals-security"},
        "How do I sign in to an OAuth MCP server?": {"command:codex mcp login", "docs:mcp"},
        "How do I grant access to another writable directory?": {"option:codex:--add-dir", "option:codex exec:--add-dir"},
        "How can I disable one feature flag?": {"command:codex features disable"},
        "How do I start a code review from the command line?": {"command:codex review", "docs:code-review"},
    }
    for query, expected in cases.items():
        result=codex_knowledge.query(db,query,5)
        returned={item["id"] for item in result["matches"]} | {
            item["citation"]["source_id"] for item in result["matches"]
        }
        assert returned & expected, (query, returned)
        assert result["recipe"] == codex_knowledge.RETRIEVAL_RECIPE
    empty=codex_knowledge.query(db,"quasarquilt protocol",5)
    assert empty["no_evidence"] is True and empty["matches"] == []


def test_all_chunks_have_valid_provenance_and_graph_compatibility(tmp_path):
    db=tmp_path/"codex.db"; codex_db_build.build(db)
    conn=sqlite3.connect(db)
    invalid=conn.execute("SELECT COUNT(*) FROM chunks c JOIN sources s ON s.id=c.source_id WHERE c.line_start<1 OR c.line_end<c.line_start OR c.line_end>s.line_count").fetchone()[0]
    assert invalid==0
    assert conn.execute("PRAGMA integrity_check").fetchone()[0]=="ok"
    assert conn.execute("PRAGMA foreign_key_check").fetchall()==[]
    conn.close()
    from repl.graph_access import inspect_graph
    assert inspect_graph(db)["supported"] is True


def test_regression_evaluation_and_small_2d_visual(tmp_path):
    db=tmp_path/"codex.db"; codex_db_build.build(db)
    report=codex_db_evaluate.evaluate(db)
    assert report["regression_passed"] is True
    assert report["quality_qualification"]=="NOT_ESTABLISHED"
    out=tmp_path/"graph.html"; visual=codex_knowledge.visualize(db,out,100)
    assert visual["mode"]=="2d" and visual["bytes"]<300_000
    assert visual["package_bytes"]<2_000_000
    text=out.read_text()
    assert "node-ai-graph-view-v1" in text
    assert "Interactive knowledge graph" in text
    assert '.app{display:none!important}' in text
    assert 'src="https://' not in text and 'src="http://' not in text
    assets=Path(visual["assets_directory"])
    assert (assets/"g6-5.1.1.min.js").is_file()
    assert (assets/"graph-explorer-v1.js").is_file()
    assert visual["serve"]["url"].startswith("http://127.0.0.1:8765/")


def test_visual_scopes_are_deterministic_bounded_and_endpoint_complete(tmp_path):
    db=tmp_path/"codex.db"; codex_db_build.build(db)
    overview_path=tmp_path/"overview.html"
    overview_a=codex_knowledge.visualize(db,overview_path,80,edge_limit=120)
    first=overview_path.read_bytes()
    overview_b=codex_knowledge.visualize(db,overview_path,80,edge_limit=120)
    assert first==overview_path.read_bytes()
    assert overview_a["scope"]["selection_recipe"]=="degree-desc+type-name-id/v1"
    assert overview_a["nodes"]==80 and overview_a["edges"]<=120
    assert overview_a["truncation"]["omitted_edges"] == (
        overview_a["truncation"]["total_edges"] - overview_a["truncation"]["represented_edges"]
    )

    radial_path=tmp_path/"radial.html"
    radial=codex_knowledge.visualize(db,radial_path,80,edge_limit=120,layout="radial")
    assert radial["layout"]["profile"]=="radial"
    assert radial_path.read_text()!=overview_path.read_text()

    clustered=codex_knowledge.visualize(db,tmp_path/"clusters.html",100,scope="clusters",edge_limit=100)
    assert clustered["scope"]["kind"]=="clusters"
    assert clustered["truncation"]["represented_nodes"]==clustered["truncation"]["total_nodes"]
    assert clustered["truncation"]["represented_edges"]==clustered["truncation"]["total_edges"]
    assert clustered["truncation"]["omitted_edges"]==0

    neighborhood=codex_knowledge.visualize(
        db,tmp_path/"neighborhood.html",100,scope="neighborhood",center="e",depth=2,edge_limit=200
    )
    assert neighborhood["scope"]["center"]=="command:codex exec"
    payload=(tmp_path/"neighborhood.html").read_text()
    assert '"distance":0' in payload
    assert neighborhood["nodes"]<=100 and neighborhood["edges"]<=200


def test_bounded_3d_neighborhood_is_deterministic_offline_and_hard_limited(tmp_path):
    db = tmp_path / "codex.db"
    codex_db_build.build(db)
    output = tmp_path / "exec-neighborhood-3d.html"
    first = codex_knowledge.visualize(
        db, output, 120, edge_limit=240, scope="neighborhood", center="e", depth=2, mode="3d"
    )
    first_bytes = output.read_bytes()
    second = codex_knowledge.visualize(
        db, output, 120, edge_limit=240, scope="neighborhood", center="e", depth=2, mode="3d"
    )
    assert output.read_bytes() == first_bytes
    assert first == second
    assert first["schema_version"] == "node-ai-graph-visualization-v3"
    assert first["mode"] == "3d"
    assert first["nodes"] <= 120 and first["edges"] <= 240
    assert first["layout"] == {
        "profile": "spatial-neighborhood",
        "coordinates": "deterministic-server-side-3d-v1",
        "dimensions": 3,
    }
    assert first["bytes"] < 350_000 and first["package_bytes"] < 1_100_000
    assert first["spatial_contract"]["projection"] == {
        "scope": "neighborhood",
        "max_nodes": 160,
        "max_edges": 320,
        "max_depth": 2,
        "max_html_bytes": 350000,
        "max_package_bytes": 1100000,
    }
    text = output.read_text()
    assert '"dimensions":3' in text and '"z":' in text
    assert 'src="https://' not in text and 'src="http://' not in text
    assert "complete bounded projection remains inspectable" in text
    assets = Path(first["assets_directory"])
    assert (assets / "three-0.170.0.module.min.js").is_file()
    renderer = (assets / "graph-explorer-3d-v1.js").read_text()
    assert 'node_color_transport = "fixed-material-batches"' in renderer
    assert "setColorAt" not in renderer
    assert "color: colorFor(type)" in renderer
    assert (assets / "graph-spatial-v1.json").is_file()

    with pytest.raises(ServiceError, match="bounded neighborhood") as overview:
        codex_knowledge.visualize(db, tmp_path / "bad.html", 120, edge_limit=240, mode="3d")
    assert overview.value.code == "CODEX_3D_REQUIRES_NEIGHBORHOOD"
    with pytest.raises(ServiceError, match="160 nodes") as oversized:
        codex_knowledge.visualize(
            db, tmp_path / "large.html", 161, edge_limit=240,
            scope="neighborhood", center="e", mode="3d",
        )
    assert oversized.value.code == "CODEX_3D_LIMIT_EXCEEDED"
    with pytest.raises(ServiceError, match="limited to 2") as too_deep:
        codex_knowledge.visualize(
            db, tmp_path / "deep.html", 120, edge_limit=240,
            scope="neighborhood", center="e", depth=3, mode="3d",
        )
    assert too_deep.value.code == "CODEX_3D_DEPTH_EXCEEDED"


def test_precomputed_chunk_terms_match_runtime_normalization(tmp_path):
    db = tmp_path / "codex.db"
    codex_db_build.build(db)
    conn = sqlite3.connect(db)
    indexes = {row[0] for row in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='index'"
    )}
    assert {"nodes_id_nocase", "nodes_name_nocase", "aliases_alias_nocase"} <= indexes
    plan = " ".join(row[3] for row in conn.execute(
        "EXPLAIN QUERY PLAN SELECT id FROM nodes WHERE id=? COLLATE NOCASE", ("COMMAND:CODEX",)
    ))
    assert "nodes_id_nocase" in plan
    rows = conn.execute(
        "SELECT id,node_id,content FROM chunks ORDER BY id LIMIT 25"
    ).fetchall()
    selected = {chunk_id for chunk_id, _, _ in rows}
    indexed = {chunk_id: set() for chunk_id in selected}
    for chunk_id, term in conn.execute("SELECT chunk_id,term FROM chunk_terms"):
        if chunk_id in indexed:
            indexed[chunk_id].add(term)
    for chunk_id, node_id, content in rows:
        rank_content = content.split("Usage:", 1)[0] if (node_id or "").startswith("command:") else content
        expected = set(codex_knowledge._meaningful_terms(rank_content))
        assert indexed[chunk_id] == expected
    conn.close()
