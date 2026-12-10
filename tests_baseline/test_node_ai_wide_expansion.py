"""Tests for Node-AI-V2 wide expansion: model persistence, always-visible model badge,
categorized /settings + CLI setters, NVIDIA/OpenRouter 22-tool OS Harness loop,
live auto-compaction, and universal /plan workflow on any active KG.
"""
from __future__ import annotations

import io
import json
import os
from pathlib import Path
import sqlite3
from types import SimpleNamespace
from unittest.mock import MagicMock

from rich.console import Console

from node_ai.model_resolver import apply_model_selection, resolve_model_spec
from node_ai.os_harness import OSHarnessContext, OSHarnessSession
from node_ai.user_settings import (
    apply_settings_to_runtime,
    load_settings,
    parse_setting_value,
    save_settings,
)
from node_ai.workflows.design_interview import DesignInterviewConfig
from node_ai.workflows.plan_workflow import GeneralPlanRunner
from repl.assistants.openai_assistant import OpenAIAssistant
from repl.assistants.remote_assistant import RemoteProviderAssistant
from repl.ui.settings_menu import render_settings_panel, run_interactive_settings_menu
from repl.ui.theme import build_bottom_toolbar, build_prompt_fragments, build_rprompt_fragments


def _make_sample_kg(path: Path) -> Path:
    conn = sqlite3.connect(str(path))
    conn.execute("CREATE TABLE nodes (id TEXT PRIMARY KEY, name TEXT, type TEXT, description TEXT)")
    conn.execute("CREATE TABLE edges (source TEXT, target TEXT, relationship TEXT)")
    conn.execute("INSERT INTO nodes VALUES ('rag:fts5', 'SQLite FTS5 BM25', 'retriever', 'Fast lexical BM25 index.')")
    conn.execute("INSERT INTO nodes VALUES ('rag:rerank', 'BGE Reranker v2', 'reranker', 'Cross-encoder reranker.')")
    conn.execute("INSERT INTO edges VALUES ('rag:fts5', 'rag:rerank', 'feeds_into')")
    conn.commit()
    conn.close()
    return path


class _FakeHTTPResp:
    def __init__(self, payload: dict):
        self._data = json.dumps(payload).encode("utf-8")

    def read(self, _n: int = -1) -> bytes:
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_model_resolver_handles_all_shorthands_and_explicit_specs():
    assert resolve_model_spec("luna") == ("openai", "gpt-6-luna")
    assert resolve_model_spec("terra") == ("openai", "gpt-6.1-terra")
    assert resolve_model_spec("kimi") == ("nvidia", "moonshotai/kimi-k3.1-pro")
    assert resolve_model_spec("nemotron-super") == ("nvidia", "nvidia/nemotron-3.5-super-vl-120b-a12b")
    assert resolve_model_spec("minicpm5-15b") == ("local", "minicpm5-15b")
    assert resolve_model_spec("nvidia:minimax") == ("nvidia", "minimaxai/minimax-m3.1-flash")
    assert resolve_model_spec("openai:astra") == ("openai", "gpt-6-astra")
    assert resolve_model_spec("nonexistent_xyz") is None


def test_model_selection_persists_and_shows_always_visible_badge(tmp_path):
    repl = SimpleNamespace(
        config=SimpleNamespace(db_path=str(tmp_path / "unified-kg.db"), state_dir=str(tmp_path)),
        openai=OpenAIAssistant(Console(file=io.StringIO())),
        nvidia=RemoteProviderAssistant("nvidia", Console(file=io.StringIO()), silent=True),
        local_llm=MagicMock(),
        openrouter=RemoteProviderAssistant("openrouter", Console(file=io.StringIO()), silent=True),
        haiku=MagicMock(),
        llm=None,
        _os_effort="high",
        _os_session=None,
        _user_settings={},
        current_mode="nai",
        agent_mode=True,
    )
    repl._active_llm = lambda: repl.llm or repl.openai
    repl._llm_label = lambda llm=None: getattr(llm or repl._active_llm(), "display_name", "LLM")

    switched = apply_model_selection(repl, "kimi", persist=True)
    assert switched == ("nvidia", "moonshotai/kimi-k3.1-pro")
    assert repl.llm is repl.nvidia

    # Persisted to state_dir/settings.json
    reloaded = load_settings(tmp_path)
    assert reloaded["default_model"] == "nvidia:moonshotai/kimi-k3.1-pro"

    # Always visible in left prompt, right prompt, and bottom toolbar (never truncated to just "NVIDIA")
    left_txt = "".join(t for _, t in build_prompt_fragments(repl))
    right_txt = "".join(t for _, t in build_rprompt_fragments(repl))
    bar_txt = "".join(t for _, t in build_bottom_toolbar(repl))
    assert "nvidia:kimi-k3.1-pro" in left_txt
    assert "(high)" in left_txt
    assert "nvidia:kimi-k3.1-pro" in right_txt
    assert "nvidia:kimi-k3.1-pro" in bar_txt


def test_settings_cli_set_and_legacy_migration(tmp_path):
    # Legacy settings.json keys migrate cleanly
    legacy = tmp_path / "settings.json"
    legacy.write_text(
        json.dumps({"design_background_mode": True, "design_cross_stage_cache": False}),
        encoding="utf-8",
    )
    loaded = load_settings(tmp_path)
    assert loaded["background_mode"] is True
    assert loaded["cross_stage_cache"] is False

    assert parse_setting_value("os_max_rounds", "12") == 12
    assert parse_setting_value("show_thinking", "on") is True
    assert parse_setting_value("tier3_policy", "dry_run") == "dry_run"

    buf = io.StringIO()
    repl = SimpleNamespace(
        console=Console(file=buf, width=120, force_terminal=False),
        config=SimpleNamespace(state_dir=str(tmp_path)),
        openai=OpenAIAssistant(Console(file=io.StringIO())),
        nvidia=RemoteProviderAssistant("nvidia", Console(file=io.StringIO()), silent=True),
        llm=None,
        stream_responses=True,
        _os_effort="low",
        _os_session=None,
        _user_settings={},
    )
    run_interactive_settings_menu(repl, "set default_model terra", state_root=tmp_path)
    assert load_settings(tmp_path)["default_model"] == "openai:gpt-6.1-terra"
    assert repl.openai.MODEL == "gpt-6.1-terra"

    render_settings_panel(repl.console, load_settings(tmp_path), state_root=tmp_path)
    rendered = buf.getvalue()
    assert "Core Agent & Session" in rendered
    assert "Responses API & Context" in rendered
    assert "Retrieval & Local GPU" in rendered
    assert "Workflows (/plan & /design)" in rendered


def test_os_harness_nvidia_nim_runs_full_22_tool_loop(tmp_path, monkeypatch):
    kg = _make_sample_kg(tmp_path / "sample.db")
    monkeypatch.setenv("NVIDIA_API_KEY", "nvapi-test-key")

    call_payloads = []
    responses = [
        # Round 1: NVIDIA model calls kg_stats
        {
            "choices": [{
                "message": {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [{
                        "id": "call_nv_1",
                        "type": "function",
                        "function": {"name": "kg_stats", "arguments": "{}"},
                    }],
                }
            }],
            "usage": {"prompt_tokens": 300, "completion_tokens": 20},
        },
        # Round 2: NVIDIA model returns grounded final answer
        {
            "choices": [{
                "message": {
                    "role": "assistant",
                    "reasoning_content": "Checked stats.",
                    "content": "The KG has 2 nodes and 1 edge.",
                }
            }],
            "usage": {"prompt_tokens": 420, "completion_tokens": 18},
        },
    ]

    class _MockOpener:
        def open(self, req, timeout=None):
            call_payloads.append(json.loads(req.data.decode("utf-8")))
            return _FakeHTTPResp(responses.pop(0))

    nv = RemoteProviderAssistant("nvidia", Console(file=io.StringIO()), silent=True, model="kimi", opener=_MockOpener())
    ctx = OSHarnessContext(db_path=kg, state_dir=tmp_path, kg_root=tmp_path, workspace_root=tmp_path)
    session = OSHarnessSession(nv, ctx, tool_reasoning_effort="medium")

    res = session.run_turn("How many nodes are in this KG?")
    assert res.rounds == 2
    assert len(res.trace) == 1
    assert res.trace[0]["tool"] == "kg_stats"
    assert "2 nodes" in res.answer
    assert len(call_payloads[0]["tools"]) == 22
    assert call_payloads[0]["reasoning_effort"] == "medium"


def test_os_harness_auto_compacts_when_threshold_exceeded(tmp_path, monkeypatch):
    kg = _make_sample_kg(tmp_path / "sample.db")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setenv("NODE_AI_COMPACT_THRESHOLD", "50000")

    llm = OpenAIAssistant(Console(file=io.StringIO()))
    llm._ensure_initialized = lambda: True
    llm._api_key = "sk-test"
    llm.last_input_tokens = 62000
    llm.last_cached_tokens = 31000
    llm.compact_response = MagicMock(return_value={"ok": True, "response_id": "resp_compacted_auto"})

    ctx = OSHarnessContext(db_path=kg, state_dir=tmp_path, kg_root=tmp_path, workspace_root=tmp_path)
    session = OSHarnessSession(llm, ctx)

    monkeypatch.setattr(
        "node_ai.providers.common.execute_request",
        lambda *a, **kw: SimpleNamespace(
            raw=json.dumps({
                "id": "resp_turn_1",
                "output_text": "Done.",
                "output": [],
                "usage": {"input_tokens": 62000, "output_tokens": 100, "input_tokens_details": {"cached_tokens": 31000}},
            }).encode("utf-8")
        ),
    )

    res = session.run_turn("Summarize the KG")
    assert res.auto_compacted is True
    assert res.response_id == "resp_compacted_auto"
    assert session.last_response_id == "resp_compacted_auto"
    llm.compact_response.assert_called_once_with("resp_turn_1")


def test_universal_plan_workflow_grounds_in_any_active_kg(tmp_path):
    kg = _make_sample_kg(tmp_path / "custom_rag.db")
    cfg = DesignInterviewConfig(
        idea="Build a benchmark CLI comparing FTS5 vs cross-encoder reranking",
        kg_path=kg,
        state_dir=tmp_path,
        workspace_root=tmp_path,
    )
    runner = GeneralPlanRunner(cfg)
    brief = runner.load_kg_brief()
    assert brief["kg_name"] == "custom_rag.db"
    assert len(brief["kg_hits"]) >= 1

    # Mock LLM calls for Stage 1 -> Stage 2
    batch_json = json.dumps({
        "directions": ["Use SQLite FTS5 + BGE reranker"],
        "locked_summary": "",
        "ready_for_plan": False,
        "questions": [
            {"id": 1, "topic": "Core", "question": "Metric?", "options": {"A": "MRR", "B": "NDCG", "C": "Both", "D": "Custom"}},
            {"id": 2, "topic": "Data", "question": "Dataset?", "options": {"A": "Local", "B": "Synthetic", "C": "Both", "D": "Custom"}},
            {"id": 3, "topic": "CLI", "question": "Output?", "options": {"A": "Rich table", "B": "JSON", "C": "Both", "D": "Custom"}},
            {"id": 4, "topic": "Tests", "question": "CI?", "options": {"A": "Pytest", "B": "Script", "C": "Both", "D": "Custom"}},
        ],
    })
    runner._interview_llm = SimpleNamespace(chat=lambda *a, **kw: batch_json)
    runner._planner_llm = SimpleNamespace(chat=lambda *a, **kw: "# Plan\n\n## Step 1\nUse `rag:fts5` and `rag:rerank`.")
    q_reply = runner.start_interview()
    assert "SQLite FTS5" in q_reply

    plan_res = runner.generate_plan()
    assert plan_res["ok"] is True
    assert Path(plan_res["plan_path"]).is_file()
    assert "rag:fts5" in plan_res["plan_markdown"]
