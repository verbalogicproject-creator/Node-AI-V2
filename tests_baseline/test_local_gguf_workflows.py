"""Offline unit tests for all 7 productive local GGUF workflows, RTX 3060 registry, and CLI/REPL parity."""
from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import sqlite3

import pytest

from node_ai import cli, runtime_registry
from node_ai.workflows.cross_kg_auditor import discover_cross_kg_bridges, serialize_kg_compact
from node_ai.workflows.kg_builder import build_kg_from_source
from node_ai.workflows.kg_enrichment import distill_session_memory, draft_missing_descriptions
from node_ai.workflows.multi_kg_search import search_all_kgs
from node_ai.workflows.viz_generator import generate_visualization
from node_ai_repl import LocalAssistant, NodeAIREPL, REPLConfig
from repl.assistants.local_router import LocalModelRouter


class _SeqResp:
    def __init__(self, payload: bytes):
        self._payload = payload
        self.headers = {"Content-Length": str(len(payload))}
        self.status = 200

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, size=-1):
        return self._payload if size < 0 else self._payload[:size]


class _SeqOpener:
    def __init__(self, payloads: list[bytes]):
        self._payloads = list(payloads)
        self.requests = []

    def open(self, request, timeout=None):
        self.requests.append((request, timeout))
        return _SeqResp(self._payloads.pop(0))


def _chat_bytes(content: str, *, tool_calls=None) -> bytes:
    msg = {"content": content}
    if tool_calls is not None:
        msg["tool_calls"] = tool_calls
    return json.dumps({
        "model": "mock-local",
        "choices": [{"message": msg, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 12, "completion_tokens": 8, "total_tokens": 20},
    }).encode("utf-8")


@pytest.fixture
def two_sample_kgs(tmp_path):
    kg_dir = tmp_path / "kgs"
    kg_dir.mkdir()
    kg_a = kg_dir / "patterns.db"
    kg_b = kg_dir / "code.db"
    with closing(sqlite3.connect(kg_a)) as conn:
        conn.executescript(
            """
            CREATE TABLE nodes (id TEXT PRIMARY KEY, name TEXT, type TEXT, description TEXT);
            CREATE TABLE edges (from_node TEXT, to_node TEXT, type TEXT);
            INSERT INTO nodes VALUES
                ('p1', 'Prompt Caching', 'pattern', 'Caches repeated prompt prefixes to lower API cost and latency.'),
                ('p2', 'Batch Processing', 'pattern', 'Groups async requests for 50% cost savings.'),
                ('p3', 'Cost Optimization', 'category', 'Strategies for reducing LLM token spend across caching and batching.'),
                ('p4', 'Sparse Node', 'note', '');
            INSERT INTO edges VALUES
                ('p1', 'p3', 'optimizes'),
                ('p2', 'p3', 'optimizes'),
                ('p4', 'p1', 'references');
            """
        )
        conn.commit()
    with closing(sqlite3.connect(kg_b)) as conn:
        conn.executescript(
            """
            CREATE TABLE nodes (id TEXT PRIMARY KEY, name TEXT, type TEXT, description TEXT);
            CREATE TABLE edges (from_node TEXT, to_node TEXT, type TEXT);
            INSERT INTO nodes VALUES
                ('c1', 'Prompt Caching', 'module', 'Python helper implementing prefix prompt caching for API calls.'),
                ('c2', 'Token Counter', 'function', 'Counts input and output tokens for cost tracking.');
            INSERT INTO edges VALUES ('c1', 'c2', 'uses');
            """
        )
        conn.commit()
    return kg_dir, kg_a, kg_b


def test_local_assistant_chat_json_and_offline_agentic_kg_tools(two_sample_kgs):
    _, kg_a, _ = two_sample_kgs
    before = kg_a.read_bytes()

    # 1. Strict JSON Schema chat_json
    opener = _SeqOpener([_chat_bytes('{"mode":"svg","max_nodes":25}')])
    local = LocalAssistant(model="qwen35-router", opener=opener)
    parsed = local.chat_json("svg graph", {"type": "object", "properties": {"mode": {"type": "string"}}})
    assert parsed == {"mode": "svg", "max_nodes": 25}
    req_body = json.loads(opener.requests[0][0].data)
    assert req_body["response_format"]["type"] == "json_schema"

    # 2. Offline local agentic KG tool-calling loop (llama31-8b --jinja)
    round1 = _chat_bytes(
        "",
        tool_calls=[{
            "id": "call_local_1",
            "type": "function",
            "function": {"name": "kg_query", "arguments": json.dumps({"term": "Caching", "limit": 5})},
        }],
    )
    round2 = _chat_bytes("Prompt Caching [node:p1] optimizes Cost Optimization [node:p3].")
    opener2 = _SeqOpener([round1, round2])
    agent = LocalAssistant(model="llama31-8b", opener=opener2)
    with closing(sqlite3.connect(kg_a.as_uri() + "?mode=ro", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        ans = agent.chat_agentic("How does caching save cost?", conn, kg_a)
    assert "[node:p1]" in ans
    assert len(opener2.requests) == 2
    second_body = json.loads(opener2.requests[1][0].data)
    assert any(m.get("role") == "tool" and "Prompt Caching" in m.get("content", "") for m in second_body["messages"])
    assert kg_a.read_bytes() == before


def test_workflow1_viz_generator_all_6_formats_and_mocked_router(two_sample_kgs, tmp_path):
    _, kg_a, _ = two_sample_kgs
    state = tmp_path / "state"
    before = kg_a.read_bytes()

    for mode in ("2d", "3d", "mermaid", "dot", "svg", "dashboard"):
        res = generate_visualization(
            kg_a,
            f"show caching hubs as {mode}",
            state_root=state,
            offline=True,
            mode_override=mode,
            center_override="p1" if mode == "3d" else None,
        )
        out_file = Path(res["path"])
        assert out_file.is_file(), f"Missing output for mode={mode}"
        assert res["nodes"] >= 1
        text = out_file.read_text(encoding="utf-8")
        if mode == "mermaid":
            assert "```mermaid" in text
        elif mode == "dot":
            assert "digraph" in text
        elif mode == "svg":
            assert "<svg" in text
        elif mode == "dashboard":
            assert "<canvas" in text and "Prompt Caching" in text

    # Mocked qwen35-router VizSpec JSON compilation
    router = LocalModelRouter(opener=_SeqOpener([
        _chat_bytes(json.dumps({
            "mode": "mermaid",
            "query": "caching",
            "max_nodes": 10,
            "exclude_orphans": True,
            "title": "AI Compiled Caching Map",
        }))
    ]))
    ai_res = generate_visualization(kg_a, "diagram caching", state_root=state, router=router, offline=False)
    assert ai_res["compiler"] == "local:qwen35-router"
    assert ai_res["mode"] == "mermaid"
    assert kg_a.read_bytes() == before


def test_workflow2_kg_builder_offline_and_llm_passes(tmp_path):
    src_dir = tmp_path / "sample_repo"
    src_dir.mkdir()
    (src_dir / "guide.md").write_text("# Caching Guide\n## Prefix Reuse\nLinks to [[Token Budget]].\n", encoding="utf-8")
    (src_dir / "helper.py").write_text('"""Cache helper."""\nimport json\n\nclass CacheManager:\n    """Manages cache."""\n    pass\n\ndef compute_savings():\n    return 0.5\n', encoding="utf-8")
    state = tmp_path / "state"

    # Deterministic offline pass
    res_off = build_kg_from_source(src_dir, "repo-off", state_root=state, offline=True)
    db_off = Path(res_off["db_path"])
    assert db_off.is_file()
    assert res_off["nodes"] >= 5 and res_off["edges"] >= 3

    # Mocked qwen35-router + qwen25-1m pass
    opener = _SeqOpener([
        _chat_bytes(json.dumps({"nodes": [{"id": "c:cache", "name": "Prefix Cache", "type": "concept", "description": "Reuses KV cache"}], "edges": []})),
        _chat_bytes(json.dumps({"nodes": [{"id": "c:mgr", "name": "CacheManager", "type": "class", "description": "Implements cache"}], "edges": []})),
        _chat_bytes(json.dumps({"bridges": [{"from_node": "c:mgr", "to_node": "c:cache", "type": "implements"}]})),
    ])
    res_ai = build_kg_from_source(src_dir, "repo-ai", state_root=state, router=LocalModelRouter(opener=opener), offline=False)
    assert res_ai["pass1_mode"] == "local:qwen35-router"
    assert res_ai["pass2_mode"] == "local:qwen25-1m"
    assert Path(res_ai["db_path"]).is_file()


def test_workflow3_cross_kg_bridges_and_whole_kg_serialization(two_sample_kgs, tmp_path):
    _, kg_a, kg_b = two_sample_kgs
    state = tmp_path / "state"
    before_a, before_b = kg_a.read_bytes(), kg_b.read_bytes()

    ser = serialize_kg_compact(kg_a)
    assert ser["node_count"] == 4 and ser["fits_64k"] is True

    # Deterministic exact-name bridge ("Prompt Caching")
    report = discover_cross_kg_bridges(kg_a, kg_b, state_root=state, offline=True)
    assert report["proposal_count"] >= 1
    assert any(p["from_id"] == "p1" and p["to_id"] == "c1" for p in report["proposals"])
    assert Path(report["proposal_path"]).is_file()

    # Mocked qwen25-1m synthesis
    opener = _SeqOpener([_chat_bytes(json.dumps({
        "bridges": [{"from_id": "p3", "to_id": "c2", "relation": "uses", "rationale": "Token Counter supports Cost Optimization"}],
        "conflicts": [],
    }))])
    ai_rep = discover_cross_kg_bridges(kg_a, kg_b, state_root=state, router=LocalModelRouter(opener=opener), offline=False)
    assert ai_rep["synthesizer"] == "local:qwen25-1m"
    assert any(p["from_id"] == "p3" and p["to_id"] == "c2" for p in ai_rep["proposals"])
    assert kg_a.read_bytes() == before_a and kg_b.read_bytes() == before_b


def test_workflow4_multi_kg_search_dispatcher_and_local_rag(two_sample_kgs, tmp_path):
    kg_dir, kg_a, kg_b = two_sample_kgs
    state = tmp_path / "state"
    before_a, before_b = kg_a.read_bytes(), kg_b.read_bytes()

    # Offline multi-KG search
    res_off = search_all_kgs("prompt caching token", kg_dir, state_root=state, top_kgs=2, no_llm=True)
    assert set(res_off["selected_kgs"]) == {"patterns.db", "code.db"}
    assert len(res_off["hits"]) >= 2
    assert res_off["answer"] is None

    # Mocked qwen35-router dispatch + lfm25-8b synthesis
    opener = _SeqOpener([
        _chat_bytes(json.dumps({"selected_kgs": ["patterns.db", "code.db"], "expanded_query": "prompt caching"})),
        _chat_bytes("Prompt caching reduces cost [1] via the Python helper [2]."),
    ])
    res_ai = search_all_kgs("caching", kg_dir, state_root=state, top_kgs=2, router=LocalModelRouter(opener=opener), no_llm=False)
    assert res_ai["dispatcher"] == "local:qwen35-router"
    assert res_ai["synthesizer"] == "local:lfm25-8b"
    assert "[1]" in (res_ai["answer"] or "")
    assert kg_a.read_bytes() == before_a and kg_b.read_bytes() == before_b


def test_workflow6_local_two_model_collab_and_workflow7_enrichment_and_distill(two_sample_kgs, tmp_path):
    kg_dir, kg_a, _ = two_sample_kgs
    state = tmp_path / "state"
    before = kg_a.read_bytes()

    # Workflow 7a: missing description enrichment (Sparse Node 'p4')
    enr = draft_missing_descriptions(kg_a, state_root=state, offline=True)
    assert enr["proposal_count"] == 1
    assert enr["proposals"][0]["node_id"] == "p4"
    assert "Prompt Caching" in enr["proposals"][0]["proposed_description"]
    assert Path(enr["proposal_path"]).is_file()

    # Workflow 7b: session log distillation -> isolated memory.db
    inter_db = state / "interactions-test.db"
    with closing(sqlite3.connect(inter_db)) as conn, conn:
        conn.execute("CREATE TABLE interaction_log (command_type TEXT, query_text TEXT, result_count INTEGER)")
        conn.execute("INSERT INTO interaction_log VALUES ('query', 'prompt caching', 3)")
    dist = distill_session_memory(state_root=state, offline=True, save=True)
    assert dist["events_inspected"] == 1
    assert dist["saved"] is True and len(dist["saved_ids"]) == 1

    # Workflow 6: local 2-model adversarial collab (lfm25-8b planner + gemma4-e4b critic)
    cfg = REPLConfig(
        db_path=str(kg_a),
        state_dir=str(state),
        error_db_path=str(state / "error.db"),
        history_file=str(state / "history.txt"),
    )
    repl = NodeAIREPL(config=cfg)
    try:
        opener = _SeqOpener([
            _chat_bytes("Local Plan v1: build offline benchmark."),
            _chat_bytes("Gemma4 Critic: add read-only verification."),
            _chat_bytes("Local Plan v2: added read-only verification."),
            _chat_bytes("Gemma4 Validation: approved with zero gaps."),
        ])
        repl.local_router = LocalModelRouter(repl.console, opener=opener)
        repl.do_collab('"design local KG benchmark" --local --rounds 2')
        assert len(opener.requests) == 4
        assert repl.db_conn is not None
    finally:
        repl.close()
    assert kg_a.read_bytes() == before


def test_cli_new_workflow_subcommands_and_rtx3060_digest(two_sample_kgs, tmp_path, monkeypatch, capsys):
    kg_dir, kg_a, kg_b = two_sample_kgs
    state = tmp_path / "cli_state"
    monkeypatch.setenv("NLKE_KG_ROOT", str(kg_dir))
    monkeypatch.setenv("NLKE_STATE_DIR", str(state))
    monkeypatch.setenv("NLKE_NODE_AI_DB", str(kg_a))

    # RTX 3060 llama-swap.yaml digest matches runtime_registry
    win_lane = next(lane for lane in runtime_registry.lanes() if lane.id == "windows-llama-swap")
    assert runtime_registry.source_state(win_lane)["digest_matches"] is True

    # CLI subcommands
    assert cli.run(["viz", "--prompt", "caching", "--mode", "svg", "--offline", "--db", str(kg_a), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True

    assert cli.run(["search-all", "caching", "--no-llm", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True

    assert cli.run(["bridge-kgs", str(kg_a), str(kg_b), "--offline", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True

    doc = tmp_path / "note.md"
    doc.write_text("# Test Note\n## Detail\n", encoding="utf-8")
    assert cli.run(["build-kg", str(doc), "--name", "cli_note", "--offline", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True
