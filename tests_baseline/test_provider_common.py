"""Offline tests for the shared remote-provider transport, secrets, and capability contract."""
from __future__ import annotations

import socket
import urllib.error

import pytest

from node_ai.contracts import ServiceError
from node_ai.providers import common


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


# ---------------------------------------------------------------------------
# assert_exact_origin
# ---------------------------------------------------------------------------

def test_exact_origin_accepts_matching_https_host_and_port():
    common.assert_exact_origin("https://api.example.com/v1/chat", "https://api.example.com")


@pytest.mark.parametrize("url", [
    "http://api.example.com/v1/chat",
    "https://evil.example.com/v1/chat",
    "https://api.example.com:8443/v1/chat",
    "https://user:pass@api.example.com/v1/chat",
])
def test_exact_origin_refuses_scheme_host_port_or_credential_mismatch(url):
    with pytest.raises(ServiceError) as caught:
        common.assert_exact_origin(url, "https://api.example.com")
    assert caught.value.code == "PROVIDER_ENDPOINT_REFUSED"
    assert "user" not in str(caught.value) and "pass" not in str(caught.value)


# ---------------------------------------------------------------------------
# read_env_secret
# ---------------------------------------------------------------------------

def test_read_env_secret_returns_first_configured_name(monkeypatch):
    monkeypatch.delenv("PRIMARY_KEY", raising=False)
    monkeypatch.setenv("FALLBACK_KEY", "sentinel-secret-value")
    assert common.read_env_secret("PRIMARY_KEY", "FALLBACK_KEY") == "sentinel-secret-value"


def test_read_env_secret_raises_not_configured_when_unset(monkeypatch):
    monkeypatch.delenv("MISSING_KEY", raising=False)
    with pytest.raises(ServiceError) as caught:
        common.read_env_secret("MISSING_KEY")
    assert caught.value.code == "PROVIDER_NOT_CONFIGURED"


def test_read_env_secret_raises_not_configured_when_empty(monkeypatch):
    monkeypatch.setenv("EMPTY_KEY", "")
    with pytest.raises(ServiceError) as caught:
        common.read_env_secret("EMPTY_KEY")
    assert caught.value.code == "PROVIDER_NOT_CONFIGURED"


@pytest.mark.parametrize("value", ["has space", "tab\tinside", "line\nbreak"])
def test_read_env_secret_rejects_whitespace(monkeypatch, value):
    monkeypatch.setenv("BAD_KEY", value)
    with pytest.raises(ServiceError) as caught:
        common.read_env_secret("BAD_KEY")
    assert caught.value.code == "PROVIDER_KEY_UNSAFE"


def test_read_env_secret_rejects_non_ascii(monkeypatch):
    monkeypatch.setenv("BAD_KEY", "sk-café")
    with pytest.raises(ServiceError) as caught:
        common.read_env_secret("BAD_KEY")
    assert caught.value.code == "PROVIDER_KEY_UNSAFE"


def test_configuration_functions_never_touch_the_network(monkeypatch):
    def _forbidden(*args, **kwargs):
        raise AssertionError("network touched during configuration inspection")

    monkeypatch.setattr(socket, "socket", _forbidden)
    monkeypatch.setenv("PROBE_KEY", "sentinel-secret-value")
    common.assert_exact_origin("https://api.example.com/v1", "https://api.example.com")
    assert common.read_env_secret("PROBE_KEY") == "sentinel-secret-value"


# ---------------------------------------------------------------------------
# execute_request
# ---------------------------------------------------------------------------

def test_execute_request_success_returns_raw_bytes_and_latency():
    opener = FakeOpener(FakeResponse(b'{"ok":true}'))
    result = common.execute_request(
        "https://api.example.com/v1/chat",
        headers={"Authorization": "Bearer sentinel-secret-value"},
        body=b"{}",
        timeout_seconds=5.0,
        opener=opener,
    )
    assert result.raw == b'{"ok":true}'
    assert result.latency_ms >= 0
    assert opener.request.full_url == "https://api.example.com/v1/chat"
    assert opener.timeout == 5.0


def test_execute_request_maps_http_error_via_status_code_map():
    error = urllib.error.HTTPError("https://api.example.com/v1", 429, "rate limited", {}, None)
    opener = FakeOpener(error=error)
    with pytest.raises(ServiceError) as caught:
        common.execute_request(
            "https://api.example.com/v1",
            headers={}, body=b"{}", timeout_seconds=5.0, opener=opener,
            status_code_map={429: ("PROVIDER_RATE_LIMITED", "Rate limited.")},
        )
    assert caught.value.code == "PROVIDER_RATE_LIMITED"


def test_execute_request_falls_back_to_generic_http_error_for_unmapped_status():
    error = urllib.error.HTTPError("https://api.example.com/v1", 418, "teapot", {}, None)
    opener = FakeOpener(error=error)
    with pytest.raises(ServiceError) as caught:
        common.execute_request(
            "https://api.example.com/v1",
            headers={}, body=b"{}", timeout_seconds=5.0, opener=opener,
            status_code_map={429: ("PROVIDER_RATE_LIMITED", "Rate limited.")},
        )
    assert caught.value.code == "PROVIDER_HTTP_ERROR"


def test_execute_request_maps_timeout():
    opener = FakeOpener(error=socket.timeout())
    with pytest.raises(ServiceError) as caught:
        common.execute_request("https://api.example.com/v1", headers={}, body=b"{}", timeout_seconds=5.0, opener=opener)
    assert caught.value.code == "PROVIDER_TIMEOUT"


def test_execute_request_maps_connection_failure_to_unavailable():
    opener = FakeOpener(error=urllib.error.URLError("connection refused"))
    with pytest.raises(ServiceError) as caught:
        common.execute_request("https://api.example.com/v1", headers={}, body=b"{}", timeout_seconds=5.0, opener=opener)
    assert caught.value.code == "PROVIDER_UNAVAILABLE"


def test_execute_request_refuses_oversized_response_by_content_length():
    opener = FakeOpener(FakeResponse(b"x" * 10, content_length=str(common.MAX_RESPONSE_BYTES + 1)))
    with pytest.raises(ServiceError) as caught:
        common.execute_request("https://api.example.com/v1", headers={}, body=b"{}", timeout_seconds=5.0, opener=opener)
    assert caught.value.code == "PROVIDER_RESPONSE_TOO_LARGE"


def test_execute_request_refuses_oversized_response_by_actual_length():
    opener = FakeOpener(FakeResponse(b"x" * (common.MAX_RESPONSE_BYTES + 1)))
    with pytest.raises(ServiceError) as caught:
        common.execute_request("https://api.example.com/v1", headers={}, body=b"{}", timeout_seconds=5.0, opener=opener)
    assert caught.value.code == "PROVIDER_RESPONSE_TOO_LARGE"


def test_execute_request_never_leaks_secret_in_error_message():
    error = urllib.error.HTTPError("https://api.example.com/v1", 401, "unauthorized", {}, None)
    opener = FakeOpener(error=error)
    with pytest.raises(ServiceError) as caught:
        common.execute_request(
            "https://api.example.com/v1",
            headers={"Authorization": "Bearer sentinel-secret-value"},
            body=b"{}", timeout_seconds=5.0, opener=opener,
            status_code_map={401: ("PROVIDER_AUTH_FAILED", "Auth failed.")},
        )
    assert "sentinel-secret-value" not in str(caught.value)


def test_execute_request_does_not_follow_redirects_by_default():
    opener = common.default_opener()
    assert any(isinstance(handler, common.NoRedirect) for handler in opener.handlers)


# ---------------------------------------------------------------------------
# ProviderCapabilities
# ---------------------------------------------------------------------------

def test_provider_capabilities_round_trips_to_dict():
    capabilities = common.ProviderCapabilities(
        provider_id="example",
        transport="https-api",
        request_mode="chat",
        streaming_supported="unsupported",
        structured_output_supported="unknown",
        tool_calling_supported="unsupported",
        cancellation_supported="unsupported",
        usage_accounting_fields=("input_tokens", "output_tokens"),
        declared_context_limit=128_000,
        declared_output_limit=4096,
        authentication_configured=True,
        authentication_verified=False,
        live_request_attempted=False,
        live_request_succeeded=None,
        model_provenance="caller-specified",
        model_qualified_by_node_ai=False,
    )
    data = capabilities.to_dict()
    assert data["provider_id"] == "example"
    assert data["schema_version"] == "node-ai-provider-capabilities-v1"
    assert data["authentication_verified"] is False
    assert data["live_request_succeeded"] is None
