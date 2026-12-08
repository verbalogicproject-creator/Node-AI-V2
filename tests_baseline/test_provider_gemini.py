"""Offline tests for the Gemini REST API adapter."""
from __future__ import annotations

import json
import socket

import pytest

from node_ai.contracts import GenerationMessage, GenerationRequest, ServiceError
from node_ai.providers import gemini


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


SENTINEL_KEY = "sentinel-secret-gemini-token"


def request(**changes):
    values = {
        "messages": (GenerationMessage("system", "Be precise."), GenerationMessage("user", "Return OK.")),
        "model": "gemini-3.5-flash",
        "max_output_tokens": 32,
        "temperature": 0.0,
        "timeout_seconds": 12.0,
    }
    values.update(changes)
    return GenerationRequest(**values)


def success_payload(text="OK", finish_reason="STOP", model="gemini-3.5-flash"):
    return json.dumps({
        "candidates": [{"content": {"parts": [{"text": text}], "role": "model"}, "finishReason": finish_reason}],
        "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 1, "totalTokenCount": 6},
        "modelVersion": model,
    }).encode()


def test_generate_requires_configured_api_key(monkeypatch):
    for name in gemini._API_KEY_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(ServiceError) as caught:
        gemini.generate(request(), opener=FakeOpener())
    assert caught.value.code == "PROVIDER_NOT_CONFIGURED"


def test_generate_success_sends_correct_shape_and_normalizes_result(monkeypatch):
    for name in gemini._API_KEY_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", SENTINEL_KEY)
    opener = FakeOpener(FakeResponse(success_payload()))
    result = gemini.generate(request(), opener=opener)

    assert opener.request.full_url == "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash:generateContent"
    assert opener.request.get_header("X-goog-api-key") == SENTINEL_KEY
    assert opener.request.get_header("Authorization") is None
    payload = json.loads(opener.request.data)
    assert payload == {
        "contents": [{"role": "user", "parts": [{"text": "Return OK."}]}],
        "generationConfig": {"maxOutputTokens": 32, "temperature": 0.0},
        "systemInstruction": {"parts": [{"text": "Be precise."}]},
    }
    assert opener.timeout == 12.0

    data = result.to_dict()
    assert data["provider"] == "gemini"
    assert data["text"] == "OK"
    assert data["finish_reason"] == "STOP"
    assert data["endpoint"] == "https://generativelanguage.googleapis.com"
    assert data["usage"] == {"input_tokens": 5, "output_tokens": 1, "total_tokens": 6}
    assert SENTINEL_KEY not in json.dumps(data)


def test_generate_prefers_first_configured_key_in_documented_order(monkeypatch):
    monkeypatch.setenv("GEMINI_AI_KEY", SENTINEL_KEY)
    monkeypatch.setenv("GEMINI_API_KEY", "should-not-be-used")
    opener = FakeOpener(FakeResponse(success_payload()))
    gemini.generate(request(), opener=opener)
    assert opener.request.get_header("X-goog-api-key") == SENTINEL_KEY


def test_generate_maps_assistant_role_to_model_and_joins_multiple_system_messages(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", SENTINEL_KEY)
    opener = FakeOpener(FakeResponse(success_payload()))
    req = request(messages=(
        GenerationMessage("system", "First rule."),
        GenerationMessage("system", "Second rule."),
        GenerationMessage("user", "Hi"),
        GenerationMessage("assistant", "Hello"),
        GenerationMessage("user", "Continue"),
    ))
    gemini.generate(req, opener=opener)
    payload = json.loads(opener.request.data)
    assert payload["systemInstruction"] == {"parts": [{"text": "First rule.\n\nSecond rule."}]}
    assert payload["contents"] == [
        {"role": "user", "parts": [{"text": "Hi"}]},
        {"role": "model", "parts": [{"text": "Hello"}]},
        {"role": "user", "parts": [{"text": "Continue"}]},
    ]


def test_generate_url_encodes_model_into_the_path(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", SENTINEL_KEY)
    opener = FakeOpener(FakeResponse(success_payload()))
    gemini.generate(request(model="models/weird name"), opener=opener)
    assert opener.request.full_url == (
        "https://generativelanguage.googleapis.com/v1beta/models/models%2Fweird%20name:generateContent"
    )


def test_generate_treats_blocked_prompt_with_no_candidates_as_a_valid_result(monkeypatch):
    """Gemini's own contract: no candidates means something was wrong with the
    prompt (see promptFeedback), not a malformed response. That is data, not
    an error — the same principle already applied to NVIDIA's empty-content
    quirk."""
    monkeypatch.setenv("GEMINI_API_KEY", SENTINEL_KEY)
    payload = json.dumps({"promptFeedback": {"blockReason": "SAFETY"}}).encode()
    opener = FakeOpener(FakeResponse(payload))
    result = gemini.generate(request(), opener=opener)
    assert result.text == ""
    assert result.finish_reason == "SAFETY"


def test_generate_treats_content_with_no_parts_key_as_a_valid_empty_result(monkeypatch):
    """Verified live (2026-09-13, gemini-3.5-flash, max_output_tokens=16): a
    tight budget can let thinking consume the whole budget, leaving a
    candidate with `"content": {}` — present, but with no `parts` key at
    all — and `finishReason: "MAX_TOKENS"`. That is data, not an error, the
    same as NVIDIA's reasoning-budget quirk."""
    monkeypatch.setenv("GEMINI_API_KEY", SENTINEL_KEY)
    payload = json.dumps({
        "candidates": [{"content": {}, "finishReason": "MAX_TOKENS", "index": 0}],
        "usageMetadata": {"promptTokenCount": 6, "totalTokenCount": 19, "thoughtsTokenCount": 13},
        "modelVersion": "gemini-3.5-flash",
    }).encode()
    opener = FakeOpener(FakeResponse(payload))
    result = gemini.generate(request(), opener=opener)
    assert result.text == ""
    assert result.finish_reason == "MAX_TOKENS"
    assert result.usage == {"input_tokens": 6, "output_tokens": None, "total_tokens": 19}


@pytest.mark.parametrize("status,expected_code", [
    (400, "PROVIDER_BAD_REQUEST"),
    (403, "PROVIDER_AUTH_FAILED"),
    (404, "PROVIDER_MODEL_NOT_FOUND"),
    (429, "PROVIDER_RATE_LIMITED"),
    (500, "PROVIDER_HTTP_ERROR"),
])
def test_generate_maps_http_status_codes(monkeypatch, status, expected_code):
    import urllib.error
    monkeypatch.setenv("GEMINI_API_KEY", SENTINEL_KEY)
    endpoint = "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash:generateContent"
    error = urllib.error.HTTPError(endpoint, status, "err", {}, None)
    opener = FakeOpener(error=error)
    with pytest.raises(ServiceError) as caught:
        gemini.generate(request(), opener=opener)
    assert caught.value.code == expected_code


def test_generate_maps_timeout(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", SENTINEL_KEY)
    opener = FakeOpener(error=socket.timeout())
    with pytest.raises(ServiceError) as caught:
        gemini.generate(request(), opener=opener)
    assert caught.value.code == "PROVIDER_TIMEOUT"


def test_generate_rejects_malformed_response_missing_candidates_key_entirely(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", SENTINEL_KEY)
    opener = FakeOpener(FakeResponse(b"[]"))
    with pytest.raises(ServiceError) as caught:
        gemini.generate(request(), opener=opener)
    assert caught.value.code == "PROVIDER_MALFORMED_RESPONSE"


def test_generate_rejects_empty_candidates_list(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", SENTINEL_KEY)
    opener = FakeOpener(FakeResponse(json.dumps({"candidates": []}).encode()))
    with pytest.raises(ServiceError) as caught:
        gemini.generate(request(), opener=opener)
    assert caught.value.code == "PROVIDER_MALFORMED_RESPONSE"


def test_generate_rejects_non_text_content(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", SENTINEL_KEY)
    payload = json.dumps({"candidates": [{"content": {"parts": [{"inlineData": {}}]}, "finishReason": "STOP"}]}).encode()
    opener = FakeOpener(FakeResponse(payload))
    result = gemini.generate(request(), opener=opener)
    assert result.text == ""


def test_generate_never_leaks_secret_in_error(monkeypatch):
    import urllib.error
    monkeypatch.setenv("GEMINI_API_KEY", SENTINEL_KEY)
    endpoint = "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash:generateContent"
    error = urllib.error.HTTPError(endpoint, 403, "forbidden", {}, None)
    opener = FakeOpener(error=error)
    with pytest.raises(ServiceError) as caught:
        gemini.generate(request(), opener=opener)
    assert SENTINEL_KEY not in str(caught.value)


def test_capabilities_declares_no_streaming_tools_or_structured_output(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", SENTINEL_KEY)
    caps = gemini.capabilities().to_dict()
    assert caps["provider_id"] == "gemini"
    assert caps["streaming_supported"] == "unsupported"
    assert caps["structured_output_supported"] == "unsupported"
    assert caps["tool_calling_supported"] == "unsupported"
    assert caps["authentication_configured"] is True
    assert caps["authentication_verified"] is False
    assert caps["live_request_succeeded"] is None


def test_capabilities_reports_not_configured_without_touching_network(monkeypatch):
    for name in gemini._API_KEY_ENV_VARS:
        monkeypatch.delenv(name, raising=False)

    def _forbidden(*args, **kwargs):
        raise AssertionError("network touched during capability inspection")

    monkeypatch.setattr(socket, "socket", _forbidden)
    caps = gemini.capabilities().to_dict()
    assert caps["authentication_configured"] is False
