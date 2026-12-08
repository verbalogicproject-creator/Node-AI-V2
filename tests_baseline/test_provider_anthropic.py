"""Offline tests for the Anthropic Messages API adapter."""
from __future__ import annotations

import json
import socket

import pytest

from node_ai.contracts import GenerationMessage, GenerationRequest, ServiceError
from node_ai.providers import anthropic


class FakeResponse:
    def __init__(self, payload: bytes, content_length: str | None = None):
        self.payload = payload
        self.headers = {} if content_length is None else {"Content-Length": content_length}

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


SENTINEL_KEY = "sentinel-secret-anthropic-token"


def request(**changes):
    values = {
        "messages": (GenerationMessage("system", "Be precise."), GenerationMessage("user", "Return OK.")),
        "model": "claude-sonnet-5",
        "max_output_tokens": 32,
        "temperature": 0.0,
        "timeout_seconds": 12.0,
    }
    values.update(changes)
    return GenerationRequest(**values)


def success_payload(text="OK", stop_reason="end_turn", model="claude-sonnet-5"):
    return json.dumps({
        "id": "msg_01",
        "type": "message",
        "role": "assistant",
        "model": model,
        "content": [{"type": "text", "text": text}],
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": 5, "output_tokens": 1},
    }).encode()


def test_generate_requires_configured_api_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(ServiceError) as caught:
        anthropic.generate(request(), opener=FakeOpener())
    assert caught.value.code == "PROVIDER_NOT_CONFIGURED"


def test_generate_success_sends_correct_shape_and_normalizes_result(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", SENTINEL_KEY)
    opener = FakeOpener(FakeResponse(success_payload()))
    result = anthropic.generate(request(), opener=opener)

    assert opener.request.full_url == "https://api.anthropic.com/v1/messages"
    assert opener.request.get_header("X-api-key") == SENTINEL_KEY
    assert opener.request.get_header("Anthropic-version") == "2023-06-01"
    assert opener.request.get_header("Authorization") is None
    payload = json.loads(opener.request.data)
    assert payload == {
        "model": "claude-sonnet-5",
        "max_tokens": 32,
        "messages": [{"role": "user", "content": "Return OK."}],
        "temperature": 0.0,
        "system": "Be precise.",
    }
    assert opener.timeout == 12.0

    data = result.to_dict()
    assert data["provider"] == "anthropic"
    assert data["text"] == "OK"
    assert data["finish_reason"] == "end_turn"
    assert data["endpoint"] == "https://api.anthropic.com"
    assert data["usage"] == {"input_tokens": 5, "output_tokens": 1, "total_tokens": 6}
    assert SENTINEL_KEY not in json.dumps(data)


def test_generate_joins_multiple_system_messages_and_keeps_assistant_role(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", SENTINEL_KEY)
    opener = FakeOpener(FakeResponse(success_payload()))
    req = request(messages=(
        GenerationMessage("system", "First rule."),
        GenerationMessage("system", "Second rule."),
        GenerationMessage("user", "Hi"),
        GenerationMessage("assistant", "Hello"),
        GenerationMessage("user", "Continue"),
    ))
    anthropic.generate(req, opener=opener)
    payload = json.loads(opener.request.data)
    assert payload["system"] == "First rule.\n\nSecond rule."
    assert payload["messages"] == [
        {"role": "user", "content": "Hi"},
        {"role": "assistant", "content": "Hello"},
        {"role": "user", "content": "Continue"},
    ]


def test_generate_omits_system_field_when_no_system_messages(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", SENTINEL_KEY)
    opener = FakeOpener(FakeResponse(success_payload()))
    anthropic.generate(request(messages=(GenerationMessage("user", "Hi"),)), opener=opener)
    payload = json.loads(opener.request.data)
    assert "system" not in payload


def test_generate_derives_total_tokens_from_input_plus_output(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", SENTINEL_KEY)
    payload = json.dumps({
        "model": "claude-sonnet-5",
        "content": [{"type": "text", "text": "hi"}],
        "stop_reason": "end_turn",
        "usage": {"input_tokens": 10, "output_tokens": 20},
    }).encode()
    opener = FakeOpener(FakeResponse(payload))
    result = anthropic.generate(request(), opener=opener)
    assert result.usage == {"input_tokens": 10, "output_tokens": 20, "total_tokens": 30}


def test_generate_treats_non_text_only_content_as_a_valid_empty_result(monkeypatch):
    """A response made only of non-text blocks (e.g. tool_use) is data, not
    an error — the same principle already applied to NVIDIA's empty-content
    quirk and Gemini's blocked-prompt case."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", SENTINEL_KEY)
    payload = json.dumps({
        "model": "claude-sonnet-5",
        "content": [{"type": "tool_use", "id": "toolu_01", "name": "lookup", "input": {}}],
        "stop_reason": "tool_use",
        "usage": {"input_tokens": 5, "output_tokens": 3},
    }).encode()
    opener = FakeOpener(FakeResponse(payload))
    result = anthropic.generate(request(), opener=opener)
    assert result.text == ""
    assert result.finish_reason == "tool_use"


@pytest.mark.parametrize("status,expected_code", [
    (400, "PROVIDER_BAD_REQUEST"),
    (401, "PROVIDER_AUTH_FAILED"),
    (403, "PROVIDER_AUTH_FAILED"),
    (404, "PROVIDER_MODEL_NOT_FOUND"),
    (429, "PROVIDER_RATE_LIMITED"),
    (529, "PROVIDER_HTTP_ERROR"),
])
def test_generate_maps_http_status_codes(monkeypatch, status, expected_code):
    import urllib.error
    monkeypatch.setenv("ANTHROPIC_API_KEY", SENTINEL_KEY)
    error = urllib.error.HTTPError("https://api.anthropic.com/v1/messages", status, "err", {}, None)
    opener = FakeOpener(error=error)
    with pytest.raises(ServiceError) as caught:
        anthropic.generate(request(), opener=opener)
    assert caught.value.code == expected_code


def test_generate_maps_timeout(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", SENTINEL_KEY)
    opener = FakeOpener(error=socket.timeout())
    with pytest.raises(ServiceError) as caught:
        anthropic.generate(request(), opener=opener)
    assert caught.value.code == "PROVIDER_TIMEOUT"


def test_generate_rejects_malformed_response_missing_content_key(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", SENTINEL_KEY)
    opener = FakeOpener(FakeResponse(b'{"no_content_here": true}'))
    with pytest.raises(ServiceError) as caught:
        anthropic.generate(request(), opener=opener)
    assert caught.value.code == "PROVIDER_MALFORMED_RESPONSE"


def test_generate_rejects_content_that_is_not_a_list(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", SENTINEL_KEY)
    payload = json.dumps({"content": "not a list"}).encode()
    opener = FakeOpener(FakeResponse(payload))
    with pytest.raises(ServiceError) as caught:
        anthropic.generate(request(), opener=opener)
    assert caught.value.code == "PROVIDER_MALFORMED_RESPONSE"


def test_generate_never_leaks_secret_in_error(monkeypatch):
    import urllib.error
    monkeypatch.setenv("ANTHROPIC_API_KEY", SENTINEL_KEY)
    error = urllib.error.HTTPError("https://api.anthropic.com/v1/messages", 401, "unauthorized", {}, None)
    opener = FakeOpener(error=error)
    with pytest.raises(ServiceError) as caught:
        anthropic.generate(request(), opener=opener)
    assert SENTINEL_KEY not in str(caught.value)


def test_capabilities_declares_no_streaming_tools_or_structured_output(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", SENTINEL_KEY)
    caps = anthropic.capabilities().to_dict()
    assert caps["provider_id"] == "anthropic"
    assert caps["streaming_supported"] == "unsupported"
    assert caps["structured_output_supported"] == "unsupported"
    assert caps["tool_calling_supported"] == "unsupported"
    assert caps["authentication_configured"] is True
    assert caps["authentication_verified"] is False
    assert caps["live_request_succeeded"] is None


def test_capabilities_reports_not_configured_without_touching_network(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    def _forbidden(*args, **kwargs):
        raise AssertionError("network touched during capability inspection")

    monkeypatch.setattr(socket, "socket", _forbidden)
    caps = anthropic.capabilities().to_dict()
    assert caps["authentication_configured"] is False
