"""Offline tests for Node-AI-V2 OS Harness, Productive Workflows, Dense Embeddings, Roster & StarCoder2 removal."""
from __future__ import annotations

from contextlib import closing
import io
import json
from pathlib import Path
import sqlite3
import urllib.response

import pytest

from node_ai import runtime_registry
from node_ai.os_harness import (
    OS_TOOL_SPECS,
    OSHarnessContext,
    OSHarnessSession,
    chat_tool_schemas,
    execute_os_tool,
    responses_tool_schemas,
    validate_safe_relative_file,
)
from node_ai.workflows.productivity import review_code_path, scaffold_project, summarize_target
from node_ai_runtime import PROJECT_ROOT
from repl.assistants.local_assistant import LOCAL_MODEL_ALIASES, LocalAssistant
from repl.assistants.local_router import LocalModelRouter, ROLE_MODEL_MAP
from repl.assistants.openai_assistant import OpenAIAssistant
from repl.graph_access import open_graph_connection
from repl.utils.kg_retriever import build_dense_embedding_index, retrieve_ranked_kg_hits


class _FakeHTTPResp(io.BytesIO):
    def __init__(self, payload: dict, status: int = 200):
        raw = json.dumps(payload).encode("utf-8")
        super().__init__(raw)
        self.status = status
        self.headers = {"Content-Type": "application/json", "Content-Length": str(len(raw))}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
        return False


class _SeqOpener:
    def __init__(self, responses: list[dict]):
        self._responses = list(responses)
        self.requests: list[tuple[str, dict]] = []

    def open(self, req, timeout=None):
        body = json.loads(req.data.decode("utf-8")) if getattr(req, "data", None) else {}
        self.requests.append((req.full_url, body))
        if not self._responses:
            raise AssertionError(f"Unexpected extra HTTP request to {req.full_url}")
        return _FakeHTTPResp(self._responses.pop(0))


def _make_sample_kg(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.executescript(
            """
            CREATE TABLE nodes (id TEXT PRIMARY KEY, name TEXT, type TEXT, description TEXT);
            CREATE TABLE edges (from_node TEXT, to_node TEXT, type TEXT);
            INSERT INTO nodes VALUES
                ('n1', 'Prompt Caching', 'feature', 'Reduces latency and token cost by reusing static prompt prefixes.'),
                ('n2', 'Extended Thinking', 'feature', 'Allocates reasoning tokens for multi-step problem solving.'),
                ('n3', 'Batch Processing', 'pattern', 'Async bulk processing for offline synthesis workloads.'),
                ('n4', 'Orphan Node', 'concept', '');
            INSERT INTO edges VALUES
                ('n1', 'n2', 'optimizes'),
                ('n1', 'n3', 'combines_with'),
                ('n2', 'n3', 'supports');
            """
        )
    return path


def test_os_tool_bus_has_20_tiered_tools_and_both_schema_formats():
    assert len(OS_TOOL_SPECS) == 20
    t1 = [s for s in OS_TOOL_SPECS if s["tier"] == 1]
    t2 = [s for s in OS_TOOL_SPECS if s["tier"] == 2]
    t3 = [s for s in OS_TOOL_SPECS if s["tier"] == 3]
    assert len(t1) == 13
    assert len(t2) == 5
    assert len(t3) == 2
    assert len(responses_tool_schemas()) == 20
    assert len(chat_tool_schemas()) == 20


def test_os_harness_openai_responses_multi_step_loop(tmp_path):
    kg_root = tmp_path / "kgs"
    db_path = _make_sample_kg(kg_root / "sample_kg.db")
    state_dir = tmp_path / "state"
    ws_dir = tmp_path / "ws"
    ws_dir.mkdir()

    opener = _SeqOpener([
        {
            "id": "resp_1",
            "output": [
                {
                    "type": "function_call",
                    "call_id": "c1",
                    "name": "search_all_kgs",
                    "arguments": json.dumps({"query": "caching", "top_kgs": 3, "limit": 5}),
                },
                {
                    "type": "function_call",
                    "call_id": "c2",
                    "name": "viz_generate",
                    "arguments": json.dumps({"format": "dashboard", "max_nodes": 20}),
                },
                {
                    "type": "function_call",
                    "call_id": "c3",
                    "name": "memory_record",
                    "arguments": json.dumps({"kind": "insight", "content": "Prompt Caching is the top hub."}),
                },
            ],
            "usage": {"input_tokens": 120, "output_tokens": 45},
        },
        {
            "id": "resp_2",
            "output": [
                {
                    "type": "message",
                    "content": [{"type": "output_text", "text": "Found Prompt Caching (n1), generated dashboard, and saved insight."}],
                }
            ],
            "usage": {"input_tokens": 220, "output_tokens": 30},
        },
    ])
    llm = OpenAIAssistant(opener=opener)
    llm.api_available = True
    llm._api_key = "sk-test-offline"
    llm._initialized = True

    ctx = OSHarnessContext(db_path=db_path, state_dir=state_dir, kg_root=kg_root, workspace_root=ws_dir)
    session = OSHarnessSession(llm, ctx)
    result = session.run_turn("Search all KGs for caching, build a dashboard, and record the top hub.")

    assert result.rounds == 2
    assert result.response_id == "resp_2"
    assert [t["tool"] for t in result.trace] == ["search_all_kgs", "viz_generate", "memory_record"]
    assert all(t["status"] == "ok" for t in result.trace)
    assert "Prompt Caching" in result.answer
    # Verify previous_response_id chained on round 2
    assert opener.requests[1][1].get("previous_response_id") == "resp_1"
    # Verify visualization and memory artifacts exist under state_dir only
    assert list((state_dir / "visualizations").glob("*.html"))
    assert (state_dir / "memory.db").is_file()


def test_os_harness_local_jinja_multi_step_loop(tmp_path):
    kg_root = tmp_path / "kgs"
    db_path = _make_sample_kg(kg_root / "sample_kg.db")
    state_dir = tmp_path / "state"
    ws_dir = tmp_path / "ws"
    ws_dir.mkdir()

    opener = _SeqOpener([
        {
            "choices": [{
                "message": {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {"id": "tc1", "type": "function", "function": {"name": "kg_query", "arguments": json.dumps({"term": "Caching"})}},
                        {"id": "tc2", "type": "function", "function": {"name": "cluster_kg", "arguments": json.dumps({"limit": 50})}},
                        {"id": "tc3", "type": "function", "function": {"name": "audit_kg", "arguments": json.dumps({"full": True})}},
                    ],
                }
            }],
            "usage": {"prompt_tokens": 80, "completion_tokens": 25},
        },
        {
            "choices": [{
                "message": {
                    "role": "assistant",
                    "content": "Local audit complete: 4 nodes, 1 orphan (n4), 1 community centered on Prompt Caching.",
                }
            }],
            "usage": {"prompt_tokens": 150, "completion_tokens": 20},
        },
    ])
    llm = LocalAssistant(model="llama31-8b-q4", opener=opener)
    llm._initialized = True
    llm.api_available = True

    ctx = OSHarnessContext(db_path=db_path, state_dir=state_dir, kg_root=kg_root, workspace_root=ws_dir)
    session = OSHarnessSession(llm, ctx)
    result = session.run_turn("Query Caching, cluster the graph, and audit it.")

    assert result.rounds == 2
    assert [t["tool"] for t in result.trace] == ["kg_query", "cluster_kg", "audit_kg"]
    assert all(t["status"] == "ok" for t in result.trace)
    assert "orphan" in result.answer.lower()


def test_tier3_approval_gate_blocks_denials_and_forbids_db_env(tmp_path):
    kg_root = tmp_path / "kgs"
    db_path = _make_sample_kg(kg_root / "sample_kg.db")
    state_dir = tmp_path / "state"
    out_dir = tmp_path / "out_app"

    # Denied callback fails closed for both Tier-3 tools
    ctx_deny = OSHarnessContext(
        db_path=db_path, state_dir=state_dir, kg_root=kg_root, workspace_root=tmp_path,
        approval_callback=lambda _n, _p, _a: False,
    )
    out_scaf, tr_scaf = execute_os_tool(
        "scaffold_write_files",
        {"output_dir": str(out_dir), "files": [{"path": "hello.py", "content": "print('hi')\n"}]},
        ctx_deny,
    )
    assert tr_scaf["status"] == "denied"
    assert not (out_dir / "hello.py").exists()

    out_sh, tr_sh = execute_os_tool("run_shell_command", {"command": "echo hi"}, ctx_deny)
    assert tr_sh["status"] == "denied"

    # Even when approved, .db and .env targets are strictly refused
    ctx_allow = OSHarnessContext(
        db_path=db_path, state_dir=state_dir, kg_root=kg_root, workspace_root=tmp_path,
        approval_callback=lambda _n, _p, _a: True,
    )
    for bad_path in (".env", ".env.local", "evil.db", "../escape.py"):
        with pytest.raises(ValueError):
            validate_safe_relative_file(out_dir, bad_path)

    _, tr_bad = execute_os_tool(
        "scaffold_write_files",
        {"output_dir": str(out_dir), "files": [{"path": ".env", "content": "SECRET=1"}]},
        ctx_allow,
    )
    assert tr_bad["status"] == "error"
    assert not (out_dir / ".env").exists()

    # Approved safe file write succeeds
    _, tr_ok = execute_os_tool(
        "scaffold_write_files",
        {"output_dir": str(out_dir), "files": [{"path": "app/main.py", "content": "print('ok')\n"}]},
        ctx_allow,
    )
    assert tr_ok["status"] == "ok"
    assert (out_dir / "app" / "main.py").read_text(encoding="utf-8") == "print('ok')\n"


def test_productive_workflows_summarize_scaffold_review(tmp_path):
    kg_root = tmp_path / "kgs"
    db_path = _make_sample_kg(kg_root / "sample_kg.db")
    state_dir = tmp_path / "state"

    # 1. Summarize KG & folder offline
    kg_sum = summarize_target("kg", db_path=db_path, kg_root=kg_root, workspace_root=tmp_path, state_root=state_dir, offline=True)
    assert kg_sum["kind"] == "kg"
    assert "Prompt Caching" in kg_sum["summary"]

    sample_dir = tmp_path / "src_pkg"
    sample_dir.mkdir()
    bad_py = sample_dir / "buggy.py"
    bad_py.write_text(
        "from pathlib import Path\n"
        "def f(x):\n"
        "    try:\n"
        "        return eval(x)\n"
        "    except:\n"
        "        return Path('a.txt').read_text()\n",
        encoding="utf-8",
    )
    dir_sum = summarize_target(str(sample_dir), db_path=db_path, kg_root=kg_root, workspace_root=tmp_path, state_root=state_dir, offline=True)
    assert "buggy.py" in dir_sum["summary"]

    # 2. Scaffold preview vs approved write
    out_dir = tmp_path / "scaffolded"
    prev = scaffold_project("caching cli tool", out_dir, db_path=db_path, workspace_root=tmp_path, offline=True, approved=False)
    assert prev["status"] == "preview"
    assert not out_dir.exists()

    written = scaffold_project("caching cli tool", out_dir, db_path=db_path, workspace_root=tmp_path, offline=True, approved=True)
    assert written["status"] == "written"
    assert (out_dir / "README.md").is_file()

    # 3. Review AST catches eval, bare except, and missing utf-8 encoding
    rev = review_code_path(bad_py, db_path=db_path, workspace_root=tmp_path, offline=True)
    rules = {f["rule"] for f in rev["findings"]}
    assert {"bare-except", "dynamic-exec", "missing-utf8-encoding"}.issubset(rules)


def test_dense_embedding_index_and_cosine_retrieval(tmp_path):
    db_path = _make_sample_kg(tmp_path / "sample_kg.db")
    state_dir = tmp_path / "state"

    # Mock /v1/embeddings for 4 nodes (1 batch) + 1 query call
    opener = _SeqOpener([
        {
            "data": [
                {"index": 0, "embedding": [1.0, 0.0, 0.0]},
                {"index": 1, "embedding": [0.0, 1.0, 0.0]},
                {"index": 2, "embedding": [0.0, 0.0, 1.0]},
                {"index": 3, "embedding": [0.1, 0.1, 0.1]},
            ]
        },
        {
            "data": [
                {"index": 0, "embedding": [0.99, 0.05, 0.0]},
            ]
        },
    ])
    with closing(open_graph_connection(db_path)) as conn:
        stats = build_dense_embedding_index(
            conn, db_path, state_dir, endpoint="http://127.0.0.1:8090", model="qwen3-embed", opener=opener
        )
        assert stats["docs"] == 4
        assert stats["dim"] == 3
        assert Path(stats["index_path"]).is_file()

        hits = retrieve_ranked_kg_hits(
            conn, db_path, state_dir, "static prefix reuse", limit=3,
            embed_endpoint="http://127.0.0.1:8090", embed_opener=opener,
        )
        assert hits
        assert hits[0]["id"] == "n1"
        assert "dense" in hits[0]["retriever"]


def test_zero_starcoder2_active_references():
    offenders = []
    for root_py in PROJECT_ROOT.glob("*.py"):
        if "starcoder" in root_py.read_text(encoding="utf-8", errors="replace").lower():
            offenders.append(root_py.name)
    for repl_py in (PROJECT_ROOT / "repl").rglob("*.py"):
        if "starcoder" in repl_py.read_text(encoding="utf-8", errors="replace").lower():
            offenders.append(str(repl_py.relative_to(PROJECT_ROOT)))
    assert offenders == [], f"Active StarCoder2 references still remain in: {offenders}"


def test_expanded_rtx3060_roster_and_llama_swap_sha256():
    expected_new = {"minicpm5-15b", "llama31-8b-q4", "qwen35-4b-q8", "gemma4-e2b", "qwen3-embed", "bge-m3-embed"}
    assert expected_new.issubset(set(LOCAL_MODEL_ALIASES.keys()))
    assert ROLE_MODEL_MAP["embedder"] == "qwen3-embed"
    assert ROLE_MODEL_MAP["coder_local"] == "llama31-8b-q4"
    assert ROLE_MODEL_MAP["moe_heavy"] == "minicpm5-15b"

    router = LocalModelRouter()
    assert router.for_role("coder_local").MODEL == "llama31-8b-q4"
    assert router.for_role("moe_heavy").MODEL == "minicpm5-15b"

    win_lane = next(l for l in runtime_registry.lanes() if l.id == "windows-llama-swap")
    state = runtime_registry.source_state(win_lane)
    assert state["source_present"] is True
    assert state["digest_matches"] is True


class _FakeSSEResp(io.BytesIO):
    def __init__(self, events: list[dict]):
        lines = "".join(f"data: {json.dumps(ev)}\n\n" for ev in events) + "data: [DONE]\n\n"
        super().__init__(lines.encode("utf-8"))
        self.status = 200
        self.headers = {"Content-Type": "text/event-stream"}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
        return False


class _SSESeqOpener:
    def __init__(self, batches: list[list[dict]]):
        self._batches = list(batches)
        self.requests: list[tuple[str, dict]] = []

    def open(self, req, timeout=None):
        body = json.loads(req.data.decode("utf-8")) if getattr(req, "data", None) else {}
        self.requests.append((req.full_url, body))
        return _FakeSSEResp(self._batches.pop(0))


def test_os_harness_openai_sse_streaming_effort_and_cache_key(tmp_path):
    from node_ai.os_harness import PROMPT_CACHE_KEY
    from node_ai.providers import common as provider_common

    assert isinstance(provider_common.default_opener(), provider_common.KeepAliveOpener)

    kg_root = tmp_path / "kgs"
    db_path = _make_sample_kg(kg_root / "sample_kg.db")
    state_dir = tmp_path / "state"
    ws_dir = tmp_path / "ws"
    ws_dir.mkdir()

    opener = _SSESeqOpener([
        [
            {
                "type": "response.output_item.done",
                "item": {
                    "type": "function_call",
                    "call_id": "s1",
                    "name": "kg_stats",
                    "arguments": "{}",
                },
            },
            {
                "type": "response.output_item.done",
                "item": {
                    "type": "function_call",
                    "call_id": "s2",
                    "name": "cluster_kg",
                    "arguments": json.dumps({"limit": 50}),
                },
            },
            {
                "type": "response.completed",
                "response": {"id": "resp_sse_1", "output": [], "usage": {"input_tokens": 90, "output_tokens": 20}},
            },
        ],
        [
            {"type": "response.output_text.delta", "delta": "Fast "},
            {"type": "response.output_text.delta", "delta": "streamed answer!"},
            {
                "type": "response.completed",
                "response": {"id": "resp_sse_2", "output": [], "usage": {"input_tokens": 110, "output_tokens": 10}},
            },
        ],
    ])
    llm = OpenAIAssistant(opener=opener)
    llm.api_available = True
    llm._api_key = "sk-test-offline"
    llm._initialized = True

    ctx = OSHarnessContext(db_path=db_path, state_dir=state_dir, kg_root=kg_root, workspace_root=ws_dir)
    session = OSHarnessSession(llm, ctx, tool_reasoning_effort="low")
    streamed_chunks: list[str] = []
    res = session.run_turn("Give me stats and clusters fast.", on_token=streamed_chunks.append)

    assert res.rounds == 2
    assert res.answer == "Fast streamed answer!"
    assert streamed_chunks == ["Fast ", "streamed answer!"]
    assert [t["tool"] for t in res.trace] == ["kg_stats", "cluster_kg"]
    req0 = opener.requests[0][1]
    assert req0["stream"] is True
    assert req0["prompt_cache_key"] == PROMPT_CACHE_KEY
    assert req0["reasoning"] == {"effort": "low"}
    assert opener.requests[1][1]["previous_response_id"] == "resp_sse_1"
