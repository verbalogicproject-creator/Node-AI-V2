"""Tests for persistent user_settings store and interactive visual `/settings` menu."""
from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace

from prompt_toolkit.completion import CompleteEvent
from prompt_toolkit.document import Document
from rich.console import Console

from node_ai.user_settings import (
    DEFAULT_SETTINGS,
    apply_settings_to_runtime,
    load_settings,
    reset_settings,
    save_settings,
)
from node_ai.workflows.design_interview import parse_design_args
from repl.ui.settings_menu import render_settings_panel, run_interactive_settings_menu
from repl.ui.smart_completer import NodeAISmartCompleter


def test_user_settings_persistence_and_runtime_env_sync(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("NODE_AI_PROMPT_CACHE_RETENTION", raising=False)
    monkeypatch.delenv("NODE_AI_COMPACT_THRESHOLD", raising=False)
    monkeypatch.delenv("NODE_AI_RERANK_URL", raising=False)

    # 1. Defaults when absent
    s = load_settings(tmp_path)
    assert s["show_cache_telemetry"] is True
    assert s["prompt_cache_retention"] == "default"
    assert s["compact_threshold"] == 0
    assert s["design_background_mode"] is False
    assert s["design_cross_stage_cache"] is True

    # 2. Save custom settings & reload
    s["prompt_cache_retention"] = "24h"
    s["compact_threshold"] = 60000
    s["design_background_mode"] = True
    s["rerank_url"] = "http://127.0.0.1:8090"
    s["os_effort"] = "medium"
    save_settings(s, tmp_path)

    reloaded = load_settings(tmp_path)
    assert reloaded["prompt_cache_retention"] == "24h"
    assert reloaded["compact_threshold"] == 60000
    assert reloaded["design_background_mode"] is True

    # 3. Runtime sync populates env vars & REPL state
    fake_repl = SimpleNamespace(_os_effort="low", stream_responses=True, _os_session=None)
    apply_settings_to_runtime(reloaded, repl=fake_repl)
    assert os.environ["NODE_AI_PROMPT_CACHE_RETENTION"] == "24h"
    assert os.environ["NODE_AI_COMPACT_THRESHOLD"] == "60000"
    assert os.environ["NODE_AI_RERANK_URL"] == "http://127.0.0.1:8090"
    assert fake_repl._os_effort == "medium"

    # 4. /design honors saved defaults unless overridden by flags
    opts = parse_design_args("my web app", saved_settings=reloaded)
    assert opts["background_plan"] is True

    # 5. Reset clears env vars cleanly
    fresh = reset_settings(tmp_path)
    apply_settings_to_runtime(fresh, repl=fake_repl)
    assert fresh == DEFAULT_SETTINGS
    assert "NODE_AI_PROMPT_CACHE_RETENTION" not in os.environ
    assert "NODE_AI_COMPACT_THRESHOLD" not in os.environ
    assert "NODE_AI_RERANK_URL" not in os.environ


def test_settings_visual_panel_and_slash_completion(tmp_path: Path):
    console = Console(record=True, width=110)
    fake_repl = SimpleNamespace(console=console, _os_effort="low", stream_responses=True, _os_session=None)

    run_interactive_settings_menu(fake_repl, "show", state_root=tmp_path)
    out = console.export_text()
    assert "Node-AI V2 Settings" in out
    assert "Prompt Cache Telemetry" in out
    assert "Auto-Compaction Threshold" in out
    assert "/design Background Mode" in out
    assert "/design Cross-Stage KV Cache" in out

    comp = NodeAISmartCompleter(commands=["query"])
    hits = list(comp.get_completions(Document("/set", cursor_position=4), CompleteEvent(completion_requested=True)))
    assert any(c.text == "/settings" for c in hits)
    sub = list(comp.get_completions(Document("/settings sh", cursor_position=12), CompleteEvent(completion_requested=True)))
    assert any(c.text == "show" for c in sub)
