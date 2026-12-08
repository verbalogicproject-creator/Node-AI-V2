"""Offline unit tests for Waves 1-3: Windows hardening, hidden features, local/remote assistants, RAG & CLI."""
from __future__ import annotations

from contextlib import closing
import io
import json
from pathlib import Path
import sqlite3
from unittest.mock import patch

import pytest

from node_ai import cli, runtime_registry
from node_ai_repl import (
    GeminiAssistant,
    LocalAssistant,
    NodeAIREPL,
    REPLConfig,
    RemoteProviderAssistant,
)
from repl.utils.kg_retriever import retrieve_ranked_kg_hits


class _FakeHTTPResp:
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

    def __iter__(self):
        return iter(self._payload.splitlines(keepends=True))


class _FakeOpener:
    def __init__(self, payload: bytes):
        self.payload = payload
        self.requests = []

    def open(self, request, timeout=None):
        self.requests.append((request, timeout))
        return _FakeHTTPResp(self.payload)


@pytest.fixture
def sample_kg(tmp_path):
    db = tmp_path / "sample-kg.db"
    with closing(sqlite3.connect(db)) as conn:
        conn.executescript(
            """
            CREATE TABLE nodes (id TEXT PRIMARY KEY, name TEXT, type TEXT, description TEXT, source_kg TEXT);
            CREATE TABLE edges (from_node TEXT, to_node TEXT, type TEXT);
            INSERT INTO nodes VALUES
                ('n1', 'Prompt Caching', 'pattern', 'Caches repeated prompt prefixes to cut API cost and latency.', 'claude'),
                ('n2', 'Batch API', 'pattern', 'Processes asynchronous requests in bulk for 50% cost reduction.', 'claude'),
                ('n3', 'Cost Optimization', 'category', 'Strategies for minimizing LLM token spend across caching and batching.', 'claude'),
                ('n4', 'Orphan Concept', 'note', '', 'misc');
            INSERT INTO edges VALUES
                ('n1', 'n3', 'optimizes'),
                ('n2', 'n3', 'optimizes'),
                ('n1', 'n2', 'complements');
            """
        )
        conn.commit()
    return db


@pytest.fixture
def repl_instance(sample_kg, tmp_path):
    state_dir = tmp_path / "state"
    cfg = REPLConfig(
        db_path=str(sample_kg),
        state_dir=str(state_dir),
        error_db_path=str(state_dir / "error.db"),
        history_file=str(state_dir / "history.txt"),
    )
    repl = NodeAIREPL(config=cfg)
    yield repl
    if repl.db_conn:
        repl.db_conn.close()


def test_cluster_benchmark_audit_and_index_keep_source_kg_readonly(repl_instance, sample_kg):
    before = sample_kg.read_bytes()
    repl_instance.do_cluster("show --labels --top 5")
    repl_instance.do_benchmark("--rounds 2 --json")
    repl_instance.do_audit_kg("--offline --json")
    repl_instance.do_index_kg("--tfidf")
    repl_instance.do_rag("prompt caching --no-llm --k 3")
    repl_instance.do_visualize("--ascii n1 --depth 2")
    repl_instance.do_visualize("--2d --max 50")
    assert sample_kg.read_bytes() == before

    # Isolated TF-IDF index and offline AntV G6 2D HTML must exist inside state_dir
    state = Path(repl_instance.config.state_dir)
    assert list((state / "indexes").glob("tfidf-*.db"))
    assert list(state.glob("graph_2d_*.html"))


def test_tiered_kg_retriever_uses_isolated_tfidf_after_index_kg(repl_instance, sample_kg):
    repl_instance.do_index_kg("--tfidf")
    hits = retrieve_ranked_kg_hits(
        repl_instance.db_conn,
        sample_kg,
        repl_instance.config.state_dir,
        "prompt caching cost",
        limit=3,
    )
    assert hits
    assert hits[0]["retriever"] == "isolated-tfidf"
    assert hits[0]["id"] in {"n1", "n3"}


def test_gemini_assistant_uses_stdlib_rest_without_google_sdk(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key-1234567890")
    payload = json.dumps({
        "modelVersion": "gemini-2.5-flash",
        "candidates": [{"content": {"parts": [{"text": "Gemini stdlib reply"}]}, "finishReason": "STOP"}],
        "usageMetadata": {"promptTokenCount": 12, "candidatesTokenCount": 5, "totalTokenCount": 17},
    }).encode("utf-8")
    opener = _FakeOpener(payload)
    gem = GeminiAssistant(opener=opener)
    reply = gem.chat("Review this plan", kg_context="[node:n1] Prompt Caching", mode="review")
    assert reply == "Gemini stdlib reply"
    assert gem.total_input_tokens == 12
    assert gem.total_output_tokens == 5
    assert gem.live_verified is True


def test_local_assistant_chat_and_sse_stream_and_loopback_guard():
    with pytest.raises(ValueError):
        LocalAssistant(endpoint="https://evil.example.com")

    payload = json.dumps({
        "model": "lfm25-8b",
        "choices": [{"message": {"content": "Local GGUF answer"}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 4, "total_tokens": 14},
    }).encode("utf-8")
    local = LocalAssistant(model="lfm25-8b", opener=_FakeOpener(payload))
    assert local.chat("Hello local") == "Local GGUF answer"
    assert local.total_input_tokens == 10 and local.total_output_tokens == 4

    sse = (
        b'data: {"choices":[{"delta":{"content":"Hello "}}]}\n\n'
        b'data: {"choices":[{"delta":{"content":"world"}}]}\n\n'
        b"data: [DONE]\n\n"
    )
    local_stream = LocalAssistant(model="qwen25-1m", opener=_FakeOpener(sse))
    chunks = list(local_stream.chat_stream("Stream test"))
    assert "".join(chunks) == "Hello world"


def test_remote_provider_assistant_nvidia(monkeypatch):
    monkeypatch.setenv("NVIDIA_API_KEY", "nvapi-test-key-1234567890")
    payload = json.dumps({
        "model": "meta/llama-3.1-70b-instruct",
        "choices": [{"message": {"content": "NVIDIA NIM reply"}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 8, "completion_tokens": 3, "total_tokens": 11},
    }).encode("utf-8")
    nv = RemoteProviderAssistant("nvidia", opener=_FakeOpener(payload))
    assert nv.chat("Explain centrality") == "NVIDIA NIM reply"
    assert nv.total_output_tokens == 3


def test_model_switcher_supports_local_nvidia_openrouter_api_and_stream(repl_instance):
    repl_instance.do_model("local lfm25-8b")
    assert repl_instance.llm is repl_instance.local_llm
    assert repl_instance.local_llm.MODEL == "lfm25-8b"

    repl_instance.do_model("nvidia meta/llama-3.1-70b-instruct")
    assert repl_instance.llm is repl_instance.nvidia

    repl_instance.do_model("openrouter openai/gpt-4o-mini")
    assert repl_instance.llm is repl_instance.openrouter

    repl_instance.do_model("openai luna")
    assert repl_instance.llm is repl_instance.openai

    repl_instance.do_model("stream off")
    assert repl_instance.stream_responses is False
    repl_instance.do_model("stream on")
    assert repl_instance.stream_responses is True


def test_cli_new_subcommands_and_windows_llama_swap_lane(capsys):
    for argv in (
        ["profiles", "list", "--json"],
        ["profiles", "show", "--id", "router-strict", "--json"],
        ["miners", "list", "--json"],
        ["tools", "categories", "--json"],
        ["tools", "list", "--category", "analyzers", "--json"],
    ):
        rc = cli.run(argv)
        assert rc == 0
        out = json.loads(capsys.readouterr().out)
        assert out["ok"] is True

    lane_ids = {lane.id for lane in runtime_registry.lanes()}
    assert "windows-llama-swap" in lane_ids
    win_lane = next(lane for lane in runtime_registry.lanes() if lane.id == "windows-llama-swap")
    state = runtime_registry.source_state(win_lane)
    assert state["source_present"] is True
    assert state["digest_matches"] is True


def test_doctor_offline_makes_zero_network_calls_and_live_is_opt_in():
    import node_ai_runtime

    with patch.object(node_ai_runtime, "_run_live_probes", side_effect=AssertionError("offline doctor must not probe")):
        report = node_ai_runtime.doctor_report(live=False)
    assert "live_probes" not in report
    assert "openai" in report["providers"] and "gemini" in report["providers"]

    fake_probes = {
        "openai": {"reachable": True, "http_status": 200, "auth_ok": True, "latency_ms": 42.0},
        "gemini": {"configured": False, "skipped": True},
        "nvidia": {"configured": False, "skipped": True},
        "local_llama_swap": {"reachable": False, "error": "URLError", "latency_ms": 2.0},
    }
    with patch.object(node_ai_runtime, "_run_live_probes", return_value=fake_probes):
        live_report = node_ai_runtime.doctor_report(live=True)
    assert live_report["live_probes"]["openai"]["auth_ok"] is True
    assert live_report["providers"]["openai"]["live_request_succeeded"] is True
