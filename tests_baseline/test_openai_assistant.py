"""Offline unit and REPL integration tests for OpenAIAssistant (GPT-6-Luna, medium effort)."""
from __future__ import annotations

from contextlib import closing
import io
import json
import os
from pathlib import Path
import socket
import sqlite3
import tempfile
import urllib.error
from unittest.mock import patch
import warnings

import pytest
from rich.console import Console

import node_ai_repl as app
from repl.assistants.openai_assistant import OpenAIAssistant

SENTINEL_KEY = "sk-test-sentinel-openai-luna-key"


class FakeResponse:
    def __init__(self, payload: bytes):
        self.payload = payload
        self.headers = {}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, size=-1):
        return self.payload if size < 0 else self.payload[:size]


class FakeOpener:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.request = None
        self.timeout = None

    def open(self, request, timeout):
        self.request = request
        self.timeout = timeout
        if self.error:
            raise self.error
        return self.response


def luna_payload(text="Luna answer", reasoning_tokens=42, model="gpt-6-luna"):
    return json.dumps({
        "id": "chatcmpl-luna-1",
        "object": "chat.completion",
        "model": model,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": text},
                "finish_reason": "stop",
            }
        ],
        "usage": {
            "prompt_tokens": 18,
            "completion_tokens": 60,
            "total_tokens": 78,
            "completion_tokens_details": {"reasoning_tokens": reasoning_tokens},
        },
    }).encode("utf-8")


def test_defaults_to_gpt6_luna_medium_effort(monkeypatch):
    monkeypatch.delenv("NODE_AI_OPENAI_MODEL", raising=False)
    monkeypatch.delenv("NODE_AI_REASONING_EFFORT", raising=False)
    assistant = OpenAIAssistant()
    assert assistant.MODEL == "gpt-6-luna"
    assert assistant.reasoning_effort == "medium"
    assert assistant.display_name == "gpt-6-luna (medium)"


def test_env_key_precedence_and_retryable_missing_credentials(monkeypatch, tmp_path):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    assistant = OpenAIAssistant()
    assert assistant._ensure_initialized() is False
    assert assistant.last_error == "missing_credentials"

    key_file = tmp_path / ".node_ai" / "openai_api_key"
    key_file.parent.mkdir(parents=True)
    key_file.write_text("sk-file-fallback", encoding="utf-8")

    monkeypatch.setenv("OPENAI_API_KEY", SENTINEL_KEY)
    assert assistant._ensure_initialized() is True
    assert assistant._api_key == SENTINEL_KEY
    assert assistant.live_verified is False


def test_chat_sends_gpt6_luna_medium_effort_without_temperature(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", SENTINEL_KEY)
    opener = FakeOpener(FakeResponse(luna_payload("Caching saves 90% [node:a1].", reasoning_tokens=35)))
    assistant = OpenAIAssistant(opener=opener)

    reply = assistant.chat("How does caching work?", kg_context="[node:a1] Prompt Caching")
    assert reply == "Caching saves 90% [node:a1]."
    assert assistant.live_verified is True
    assert assistant.last_error is None

    assert opener.request.full_url == "https://api.openai.com/v1/chat/completions"
    assert opener.request.get_header("Authorization") == "Bearer " + SENTINEL_KEY

    body = json.loads(opener.request.data.decode("utf-8"))
    assert body["model"] == "gpt-6-luna"
    assert body["reasoning_effort"] == "medium"
    assert body["max_completion_tokens"] == 8192
    assert "temperature" not in body
    assert "max_tokens" not in body
    assert body["messages"][0]["role"] == "developer"
    assert body["messages"][1]["role"] == "user"
    assert "[node:a1]" in body["messages"][1]["content"]

    stats = assistant.get_usage_stats()
    assert stats["provider"] == "openai"
    assert stats["model"] == "gpt-6-luna"
    assert stats["reasoning_effort"] == "medium"
    assert stats["input_tokens"] == 18
    assert stats["output_tokens"] == 60
    assert stats["reasoning_tokens"] == 35
    assert stats["turns"] == 1


@pytest.mark.parametrize(
    "error,expected",
    [
        (urllib.error.HTTPError("https://api.openai.com/v1/chat/completions", 401, "unauth", {}, None), "authentication_failed"),
        (urllib.error.HTTPError("https://api.openai.com/v1/chat/completions", 404, "missing", {}, None), "model_not_found"),
        (urllib.error.HTTPError("https://api.openai.com/v1/chat/completions", 429, "limit", {}, None), "rate_limited"),
        (socket.timeout(), "network_failed"),
    ],
)
def test_errors_are_redacted_and_pop_failed_user_turn(monkeypatch, error, expected):
    monkeypatch.setenv("OPENAI_API_KEY", SENTINEL_KEY)
    assistant = OpenAIAssistant(opener=FakeOpener(error=error))
    reply = assistant.chat("private prompt text")
    assert assistant.last_error == expected
    assert SENTINEL_KEY not in reply
    assert "private prompt text" not in reply
    assert assistant.conversation_history == []
    assert assistant.live_verified is False


def test_set_model_and_effort_validation():
    assistant = OpenAIAssistant()
    assert assistant.set_model("astra") == "gpt-6-astra"
    assert assistant.set_model("luna") == "gpt-6-luna"
    assert assistant.set_reasoning_effort("high") == "high"
    assert assistant.set_reasoning_effort("medium") == "medium"
    with pytest.raises(ValueError):
        assistant.set_reasoning_effort("turbo-invalid")


def test_repl_defaults_to_openai_gpt6_luna_and_model_commands(monkeypatch, tmp_path):
    graph = tmp_path / "a.db"
    with closing(sqlite3.connect(graph)) as conn, conn:
        conn.executescript(
            "CREATE TABLE nodes(id TEXT,name TEXT,type TEXT,description TEXT);"
            "CREATE TABLE edges(from_node TEXT,to_node TEXT,type TEXT);"
            "INSERT INTO nodes VALUES('a1','Prompt Caching','pattern','Cache context for lower latency.');"
        )
    state = tmp_path / "state"
    opener = FakeOpener(FakeResponse(luna_payload("Answer from GPT-6-Luna.")))

    monkeypatch.setenv("NLKE_KG_ROOT", str(tmp_path))
    monkeypatch.setenv("NLKE_STATE_DIR", str(state))
    monkeypatch.setenv("OPENAI_API_KEY", SENTINEL_KEY)

    with (
        warnings.catch_warnings(),
        patch.object(app, "PromptSession"),
        patch.object(app, "DocumentationSearcher"),
        patch.object(app, "AnthropicOAuth"),
        patch.object(app, "GoogleOAuth"),
        patch("socket.socket.connect", side_effect=AssertionError("Network prohibited")),
    ):
        warnings.simplefilter("ignore")
        repl = app.NodeAIREPL(app.REPLConfig(db_path=str(graph), state_dir=str(state)))

    try:
        output = io.StringIO()
        repl.console = Console(file=output, force_terminal=False, width=120)
        repl.openai._opener = opener

        assert repl.llm is repl.openai
        assert repl.openai.MODEL == "gpt-6-luna"
        assert repl.openai.reasoning_effort == "medium"

        repl.do_ask("caching")
        rendered = output.getvalue()
        assert "Answer from GPT-6-Luna." in rendered
        assert "gpt-6-luna (medium)" in rendered

        repl.do_model("")
        assert "gpt-6-luna" in output.getvalue()
        assert "reasoning_effort=medium" in output.getvalue()

        repl.do_model("effort high")
        assert repl.openai.reasoning_effort == "high"

        repl.do_ai_stats("")
        assert "Reasoning Tokens" in output.getvalue()

        repl.do_auth("status")
        assert "OpenAI (Primary - GPT-6-Luna)" in output.getvalue()
        assert SENTINEL_KEY not in output.getvalue()

        repl.do_auth("logout openai")
        assert repl.openai.api_available is False
        assert repl.openai._api_key is None
    finally:
        repl.close()
