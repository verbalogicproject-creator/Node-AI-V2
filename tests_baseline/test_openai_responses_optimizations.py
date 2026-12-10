"""Offline tests for OpenAI Responses API optimizations: cached_tokens, /compact, Background Mode & env knobs."""
from __future__ import annotations

import io
import json
from pathlib import Path

from prompt_toolkit.completion import CompleteEvent
from prompt_toolkit.document import Document

from node_ai.os_harness import OSHarnessContext, OSHarnessSession
from node_ai.workflows.design_interview import parse_design_args
from repl.assistants.openai_assistant import OpenAIAssistant
from repl.ui.smart_completer import NodeAISmartCompleter


class _FakeResp:
    status = 200
    headers: dict = {}

    def __init__(self, body: dict):
        self._buf = io.BytesIO(json.dumps(body).encode("utf-8"))

    def read(self, n=-1):
        return self._buf.read(n)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class _SeqOpener:
    def __init__(self, responses):
        self._responses = list(responses)
        self.requests = []

    def open(self, req, timeout=60):
        self.requests.append(req)
        return _FakeResp(self._responses.pop(0))


def test_cached_tokens_telemetry_and_optional_env_knobs(monkeypatch):
    monkeypatch.setenv("NODE_AI_PROMPT_CACHE_RETENTION", "24h")
    monkeypatch.setenv("NODE_AI_COMPACT_THRESHOLD", "60000")

    llm = OpenAIAssistant(model="gpt-6-luna", reasoning_effort="medium")
    payload = json.loads(
        llm._build_responses_payload("hello", prompt_cache_key="k1").decode("utf-8")
    )
    assert payload["prompt_cache_key"] == "k1"
    assert payload["prompt_cache_retention"] == "24h"
    assert payload["context_management"] == [{"type": "compaction", "compact_threshold": 60000}]

    llm._record_responses_usage({
        "usage": {
            "input_tokens": 1000,
            "output_tokens": 200,
            "input_tokens_details": {"cached_tokens": 800},
            "output_tokens_details": {"reasoning_tokens": 50},
        }
    })
    stats = llm.get_usage_stats()
    assert stats["cached_tokens"] == 800
    assert stats["cache_hit_rate"] == 0.8
    assert llm.last_cached_tokens == 800
    assert llm.last_input_tokens == 1000


def test_server_side_compaction_updates_response_id(tmp_path: Path):
    opener = _SeqOpener([
        {"id": "resp_compacted_99", "usage": {"input_tokens": 120, "output_tokens": 40}},
    ])
    llm = OpenAIAssistant(model="gpt-6-luna", reasoning_effort="low", opener=opener)
    llm.api_available = True
    llm._api_key = "sk-test-offline"
    llm._initialized = True
    llm.last_response_id = "resp_old_1"

    ctx = OSHarnessContext(
        db_path=tmp_path / "none.db",
        state_dir=tmp_path / "state",
        kg_root=tmp_path,
        workspace_root=tmp_path,
    )
    session = OSHarnessSession(llm, ctx)
    session.last_response_id = "resp_old_1"

    res = session.compact()
    assert res["ok"] is True
    assert res["response_id"] == "resp_compacted_99"
    assert session.last_response_id == "resp_compacted_99"
    assert opener.requests[0].full_url == "https://api.openai.com/v1/responses/compact"
    body = json.loads(opener.requests[0].data.decode("utf-8"))
    assert body["previous_response_id"] == "resp_old_1"


def test_background_mode_submits_and_polls_until_completed():
    opener = _SeqOpener([
        {"id": "resp_bg_7", "status": "queued"},
        {"id": "resp_bg_7", "status": "in_progress"},
        {
            "id": "resp_bg_7",
            "status": "completed",
            "output": [{"type": "message", "content": [{"type": "output_text", "text": "# Full Terra Plan"}]}],
            "usage": {"input_tokens": 500, "output_tokens": 300, "input_tokens_details": {"cached_tokens": 400}},
        },
    ])
    llm = OpenAIAssistant(model="gpt-6.1-terra", reasoning_effort="high", opener=opener)
    llm.api_available = True
    llm._api_key = "sk-test-offline"
    llm._initialized = True

    statuses = []
    out = llm.chat_responses_background(
        "Write plan",
        instructions="Terra planner",
        prompt_cache_key="node-ai-v2-design-planner-v1",
        poll_interval=0.0,
        on_status=lambda s, _e: statuses.append(s),
    )
    assert out == "# Full Terra Plan"
    assert statuses == ["queued", "in_progress", "completed"]
    assert llm.last_response_id == "resp_bg_7"
    assert llm.total_cached_tokens == 400

    submit_payload = json.loads(opener.requests[0].data.decode("utf-8"))
    assert submit_payload["background"] is True
    assert submit_payload["store"] is True
    assert opener.requests[1].get_method() == "GET"
    assert opener.requests[1].full_url == "https://api.openai.com/v1/responses/resp_bg_7"


def test_design_background_flag_and_compact_slash_completion():
    opts = parse_design_args("--background --planner terra my app")
    assert opts["background_plan"] is True
    assert opts["planner_model"] == "gpt-6.1-terra"

    comp = NodeAISmartCompleter(commands=["query"])
    hits = list(comp.get_completions(Document("/comp", cursor_position=5), CompleteEvent(completion_requested=True)))
    assert any(c.text == "/compact" for c in hits)
    bg_hits = list(comp.get_completions(Document("/design --back", cursor_position=14), CompleteEvent(completion_requested=True)))
    assert any(c.text == "--background" for c in bg_hits)
