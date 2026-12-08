"""Offline tests for the NVIDIA-hosted NIM API adapter."""
from __future__ import annotations

import json
import socket

import pytest

from node_ai.contracts import GenerationMessage, GenerationRequest, ServiceError
from node_ai.providers import nvidia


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


SENTINEL_KEY = "sentinel-secret-nvidia-token"


def request(**changes):
    values = {
        "messages": (GenerationMessage("system", "Be precise."), GenerationMessage("user", "Return OK.")),
        "model": "meta/llama-3.2-11b-vision-instruct",
        "max_output_tokens": 32,
        "temperature": 0.0,
        "timeout_seconds": 12.0,
    }
    values.update(changes)
    return GenerationRequest(**values)


def success_payload(text="OK", model="meta/llama-3.2-11b-vision-instruct", finish_reason="stop"):
    return json.dumps({
        "model": model,
        "choices": [{"message": {"content": text}, "finish_reason": finish_reason}],
        "usage": {"prompt_tokens": 5, "completion_tokens": 1, "total_tokens": 6},
    }).encode()


def test_generate_requires_configured_api_key(monkeypatch):
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    with pytest.raises(ServiceError) as caught:
        nvidia.generate(request(), opener=FakeOpener())
    assert caught.value.code == "PROVIDER_NOT_CONFIGURED"


def test_generate_success_sends_openai_compatible_body_and_normalizes_result(monkeypatch):
    monkeypatch.setenv("NVIDIA_API_KEY", SENTINEL_KEY)
    opener = FakeOpener(FakeResponse(success_payload()))
    result = nvidia.generate(request(), opener=opener)

    assert opener.request.full_url == "https://integrate.api.nvidia.com/v1/chat/completions"
    assert opener.request.get_header("Authorization") == "Bearer " + SENTINEL_KEY
    payload = json.loads(opener.request.data)
    assert payload == {
        "model": "meta/llama-3.2-11b-vision-instruct",
        "messages": [{"role": "system", "content": "Be precise."}, {"role": "user", "content": "Return OK."}],
        "max_tokens": 32,
        "temperature": 0.0,
        "stream": False,
    }
    assert opener.timeout == 12.0

    data = result.to_dict()
    assert data["provider"] == "nvidia"
    assert data["text"] == "OK"
    assert data["endpoint"] == "https://integrate.api.nvidia.com"
    assert data["usage"] == {"input_tokens": 5, "output_tokens": 1, "total_tokens": 6}
    assert SENTINEL_KEY not in json.dumps(data)


def test_generate_treats_empty_reasoning_exhausted_content_as_a_valid_result(monkeypatch):
    """Documented NVIDIA quirk: a tight max_output_tokens can let reasoning
    consume the whole budget, leaving content empty. That is data, not an error."""
    monkeypatch.setenv("NVIDIA_API_KEY", SENTINEL_KEY)
    opener = FakeOpener(FakeResponse(success_payload(text="", finish_reason="length")))
    result = nvidia.generate(request(model="moonshotai/kimi-k3", max_output_tokens=16), opener=opener)
    assert result.text == ""
    assert result.finish_reason == "length"


@pytest.mark.parametrize("status,expected_code", [
    (400, "PROVIDER_BAD_REQUEST"),
    (401, "PROVIDER_AUTH_FAILED"),
    (403, "PROVIDER_AUTH_FAILED"),
    (404, "PROVIDER_MODEL_NOT_FOUND"),
    (429, "PROVIDER_RATE_LIMITED"),
    (500, "PROVIDER_HTTP_ERROR"),
])
def test_generate_maps_http_status_codes(monkeypatch, status, expected_code):
    import urllib.error
    monkeypatch.setenv("NVIDIA_API_KEY", SENTINEL_KEY)
    error = urllib.error.HTTPError("https://integrate.api.nvidia.com/v1/chat/completions", status, "err", {}, None)
    opener = FakeOpener(error=error)
    with pytest.raises(ServiceError) as caught:
        nvidia.generate(request(), opener=opener)
    assert caught.value.code == expected_code


def test_generate_maps_timeout(monkeypatch):
    monkeypatch.setenv("NVIDIA_API_KEY", SENTINEL_KEY)
    opener = FakeOpener(error=socket.timeout())
    with pytest.raises(ServiceError) as caught:
        nvidia.generate(request(), opener=opener)
    assert caught.value.code == "PROVIDER_TIMEOUT"


def test_generate_rejects_malformed_response_missing_choices(monkeypatch):
    monkeypatch.setenv("NVIDIA_API_KEY", SENTINEL_KEY)
    opener = FakeOpener(FakeResponse(b'{"no_choices_here": true}'))
    with pytest.raises(ServiceError) as caught:
        nvidia.generate(request(), opener=opener)
    assert caught.value.code == "PROVIDER_MALFORMED_RESPONSE"


def test_generate_rejects_non_text_content(monkeypatch):
    monkeypatch.setenv("NVIDIA_API_KEY", SENTINEL_KEY)
    payload = json.dumps({"choices": [{"message": {"content": 12345}, "finish_reason": "stop"}]}).encode()
    opener = FakeOpener(FakeResponse(payload))
    with pytest.raises(ServiceError) as caught:
        nvidia.generate(request(), opener=opener)
    assert caught.value.code == "PROVIDER_MALFORMED_RESPONSE"


def test_generate_never_leaks_secret_in_error(monkeypatch):
    import urllib.error
    monkeypatch.setenv("NVIDIA_API_KEY", SENTINEL_KEY)
    error = urllib.error.HTTPError("https://integrate.api.nvidia.com/v1/chat/completions", 401, "unauthorized", {}, None)
    opener = FakeOpener(error=error)
    with pytest.raises(ServiceError) as caught:
        nvidia.generate(request(), opener=opener)
    assert SENTINEL_KEY not in str(caught.value)


def test_capabilities_declares_no_streaming_tools_or_structured_output(monkeypatch):
    monkeypatch.setenv("NVIDIA_API_KEY", SENTINEL_KEY)
    caps = nvidia.capabilities().to_dict()
    assert caps["provider_id"] == "nvidia"
    assert caps["streaming_supported"] == "unsupported"
    assert caps["structured_output_supported"] == "unsupported"
    assert caps["tool_calling_supported"] == "unsupported"
    assert caps["authentication_configured"] is True
    assert caps["authentication_verified"] is False
    assert caps["live_request_succeeded"] is None


def test_capabilities_reports_not_configured_without_touching_network(monkeypatch):
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)

    def _forbidden(*args, **kwargs):
        raise AssertionError("network touched during capability inspection")

    monkeypatch.setattr(socket, "socket", _forbidden)
    caps = nvidia.capabilities().to_dict()
    assert caps["authentication_configured"] is False
