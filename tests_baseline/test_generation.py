"""Offline contract and security tests for local provider generation."""
from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import socket
from types import SimpleNamespace
import urllib.error
from unittest.mock import patch

import pytest

from node_ai import cli, generation, services
from node_ai.contracts import GenerationMessage, GenerationRequest, ServiceError, StructuredOutputSpec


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


@pytest.fixture
def key_file(tmp_path):
    path = tmp_path / "key"
    path.write_text("test-secret-token-1234567890\n", encoding="ascii")
    path.chmod(0o600)
    return path


def request(**changes):
    values = {
        "messages": (GenerationMessage("system", "Be precise."), GenerationMessage("user", "Return OK.")),
        "model": "fixture-model",
        "max_output_tokens": 32,
        "temperature": 0.0,
        "timeout_seconds": 12.0,
    }
    values.update(changes)
    return GenerationRequest(**values)


def success_payload(text="OK"):
    return json.dumps({
        "model": "fixture-model",
        "choices": [{"message": {"content": text}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 5, "completion_tokens": 1, "total_tokens": 6},
    }).encode()


def router_output():
    return StructuredOutputSpec.from_json_schema({
        "type": "object",
        "properties": {
            "action": {"type": "string", "const": "refuse"},
            "reason": {"type": "string", "minLength": 1, "maxLength": 512},
        },
        "required": ["action", "reason"],
        "additionalProperties": False,
    })


def test_structured_output_is_canonical_immutable_and_digest_bound():
    source = {
        "required": ["value"],
        "properties": {"value": {"maxLength": 8, "type": "string"}},
        "additionalProperties": False,
        "type": "object",
    }
    spec = StructuredOutputSpec.from_json_schema(source)
    source["properties"]["value"]["maxLength"] = 99
    assert spec.schema()["properties"]["value"]["maxLength"] == 8
    assert spec.schema_json.startswith('{"additionalProperties":false')
    spec.validate()
    with pytest.raises(ServiceError) as caught:
        StructuredOutputSpec("json_schema", spec.schema_json, "0" * 64).validate()
    assert caught.value.code == "INVALID_STRUCTURED_OUTPUT"


@pytest.mark.parametrize("schema", [
    {"type": "array"},
    {"type": "object", "$ref": "https://example.invalid/schema"},
    {"type": "object", "description": "unsupported"},
    {"type": "object", "additionalProperties": True},
    {"type": "object", "anyOf": []},
    {"type": "object", "properties": {"x": {"type": "number", "minimum": float("nan")}}},
])
def test_structured_output_rejects_unsupported_or_unbounded_schemas(schema):
    with pytest.raises(ServiceError) as caught:
        StructuredOutputSpec.from_json_schema(schema)
    assert caught.value.code == "INVALID_STRUCTURED_OUTPUT"


def test_local_structured_output_uses_llama_cpp_response_format(key_file):
    opener = FakeOpener(FakeResponse(success_payload('{"action":"refuse","reason":"unsupported"}')))
    spec = router_output()
    generation.generate_local(
        request(structured_output=spec),
        endpoint="http://127.0.0.1:8157/v1",
        api_key_file=key_file,
        opener=opener,
    )
    payload = json.loads(opener.request.data)
    assert payload["response_format"] == {
        "type": "json_schema",
        "json_schema": {"schema": spec.schema()},
    }


def test_local_success_normalizes_result_and_sends_bounded_payload(key_file):
    opener = FakeOpener(FakeResponse(success_payload()))
    result = generation.generate_local(request(), endpoint="http://127.0.0.1:8157/v1", api_key_file=key_file, opener=opener)
    payload = json.loads(opener.request.data)
    assert opener.request.full_url == "http://127.0.0.1:8157/v1/chat/completions"
    assert opener.request.get_header("Authorization") == "Bearer test-secret-token-1234567890"
    assert payload == {
        "model": "fixture-model",
        "messages": [{"role": "system", "content": "Be precise."}, {"role": "user", "content": "Return OK."}],
        "max_tokens": 32,
        "temperature": 0.0,
        "stream": False,
    }
    assert opener.timeout == 12.0
    data = result.to_dict()
    assert data["text"] == "OK" and data["endpoint"] == "http://127.0.0.1:8157"
    assert data["usage"] == {"input_tokens": 5, "output_tokens": 1, "total_tokens": 6}
    assert "secret" not in json.dumps(data)


@pytest.mark.parametrize("endpoint", [
    "https://127.0.0.1:8157", "http://example.com:8157", "http://user:pass@localhost:8157",
    "http://127.0.0.1:8157?next=evil", "http://127.0.0.1:8157#fragment",
])
def test_endpoint_refuses_non_loopback_or_credential_bearing_urls(key_file, endpoint):
    with pytest.raises(ServiceError) as caught:
        generation.generate_local(request(), endpoint=endpoint, api_key_file=key_file, opener=FakeOpener())
    assert caught.value.code == "PROVIDER_ENDPOINT_REFUSED"
    assert "user" not in str(caught.value) and "pass" not in str(caught.value)


# --- Cycle 2 Phase 4: keyless loopback relaxation -------------------------------------------
# llama-swap and the RAG stack issue no bearer token at all (verified live 2026-09-15, the BGE
# reranker answered with no Authorization header present). api_key_file is now optional; the
# loopback-only endpoint check above is what actually keeps this from ever reaching a remote
# provider, not the key's presence or absence.

def test_local_generation_succeeds_keyless_and_sends_no_authorization_header():
    opener = FakeOpener(FakeResponse(success_payload()))
    result = generation.generate_local(request(), endpoint="http://127.0.0.1:8090/v1", opener=opener)
    assert opener.request.get_header("Authorization") is None
    assert result.to_dict()["text"] == "OK"


def test_local_generation_still_sends_authorization_when_a_key_file_is_given(key_file):
    opener = FakeOpener(FakeResponse(success_payload()))
    generation.generate_local(request(), endpoint="http://127.0.0.1:8090/v1", api_key_file=key_file, opener=opener)
    assert opener.request.get_header("Authorization") == "Bearer test-secret-token-1234567890"


@pytest.mark.parametrize("endpoint", [
    "https://127.0.0.1:8157", "http://example.com:8157", "http://user:pass@localhost:8157",
])
def test_keyless_local_generation_still_refuses_non_loopback_endpoints(endpoint):
    # The exact scenario the relaxation must never enable: a remote-shaped endpoint with no key
    # is refused for being non-loopback, not silently accepted for lacking credentials to check.
    with pytest.raises(ServiceError) as caught:
        generation.generate_local(request(), endpoint=endpoint, opener=FakeOpener())
    assert caught.value.code == "PROVIDER_ENDPOINT_REFUSED"


def test_inspect_local_configuration_reports_configured_without_a_key_file():
    result = generation.inspect_local_configuration("http://127.0.0.1:8090", None, "fixture-model")
    assert result == {
        "configured": True, "valid": True, "error_code": None,
        "endpoint": "http://127.0.0.1:8090", "model": "fixture-model",
    }


def test_services_generate_text_no_longer_requires_a_key_file(monkeypatch):
    observed = {}

    def fake_generate_local(req, *, endpoint, api_key_file=None, opener=None):
        observed["endpoint"] = endpoint
        observed["api_key_file"] = api_key_file
        return SimpleNamespace(to_dict=lambda: {"text": "OK"})

    monkeypatch.setattr(generation, "generate_local", fake_generate_local)
    result = services.generate_text(request(), endpoint="http://127.0.0.1:8090")
    assert result == {"text": "OK"}
    assert observed["api_key_file"] is None


def test_services_generate_text_still_requires_an_endpoint(monkeypatch):
    monkeypatch.delenv("NODE_AI_LOCAL_URL", raising=False)
    with pytest.raises(ServiceError) as caught:
        services.generate_text(request())
    assert caught.value.code == "PROVIDER_NOT_CONFIGURED"


def test_key_file_must_be_private_regular_and_not_symlink(tmp_path):
    public = tmp_path / "public"
    public.write_text("test-secret-token-1234567890")
    candidates = [tmp_path]  # Directory is never a valid regular key file on any OS
    if os.name != "nt":
        public.chmod(0o644)
        candidates.append(public)
    link = tmp_path / "link"
    try:
        link.symlink_to(public)
        candidates.append(link)
    except OSError:
        if os.name != "nt":
            raise
    for path in candidates:
        with pytest.raises(ServiceError) as caught:
            generation.generate_local(request(), endpoint="http://127.0.0.1:8157", api_key_file=path, opener=FakeOpener())
        assert caught.value.code in {"PROVIDER_KEY_UNSAFE", "PROVIDER_KEY_UNAVAILABLE"}
        assert "secret" not in str(caught.value)


@pytest.mark.parametrize("status,code", [
    (400, "PROVIDER_BAD_REQUEST"), (401, "PROVIDER_AUTH_FAILED"), (403, "PROVIDER_AUTH_FAILED"),
    (429, "PROVIDER_RATE_LIMITED"), (500, "PROVIDER_HTTP_ERROR"),
])
def test_http_errors_have_stable_secret_free_taxonomy(key_file, status, code):
    error = urllib.error.HTTPError("http://127.0.0.1:8157", status, "server detail", {}, io.BytesIO(b"secret echo"))
    with pytest.raises(ServiceError) as caught:
        generation.generate_local(request(), endpoint="http://127.0.0.1:8157", api_key_file=key_file, opener=FakeOpener(error=error))
    assert caught.value.code == code and "secret" not in str(caught.value) and "server detail" not in str(caught.value)


@pytest.mark.parametrize("error,code", [
    (socket.timeout(), "PROVIDER_TIMEOUT"),
    (urllib.error.URLError("private upstream detail"), "PROVIDER_UNAVAILABLE"),
])
def test_transport_errors_are_redacted(key_file, error, code):
    with pytest.raises(ServiceError) as caught:
        generation.generate_local(request(), endpoint="http://127.0.0.1:8157", api_key_file=key_file, opener=FakeOpener(error=error))
    assert caught.value.code == code and "private" not in str(caught.value)


def test_malformed_and_oversized_responses_are_refused(key_file):
    with pytest.raises(ServiceError) as malformed:
        generation.generate_local(request(), endpoint="http://127.0.0.1:8157", api_key_file=key_file,
                                  opener=FakeOpener(FakeResponse(b"not-json")))
    assert malformed.value.code == "PROVIDER_MALFORMED_RESPONSE"
    with pytest.raises(ServiceError) as oversized:
        generation.generate_local(request(), endpoint="http://127.0.0.1:8157", api_key_file=key_file,
                                  opener=FakeOpener(FakeResponse(b"x", str(generation.MAX_RESPONSE_BYTES + 1))))
    assert oversized.value.code == "PROVIDER_RESPONSE_TOO_LARGE"


@pytest.mark.parametrize("changes", [
    {"messages": ()}, {"messages": (GenerationMessage("tool", "x"),)},
    {"messages": (GenerationMessage("user", "x" * 32769),)}, {"model": ""},
    {"max_output_tokens": 0}, {"max_output_tokens": 2049}, {"temperature": -0.1},
    {"temperature": True}, {"timeout_seconds": 0}, {"timeout_seconds": 121},
])
def test_generation_request_bounds(changes):
    with pytest.raises(ServiceError) as caught:
        request(**changes).validate()
    assert caught.value.code == "INVALID_GENERATION_REQUEST"


def test_status_validates_configuration_without_live_request(monkeypatch, key_file):
    monkeypatch.setenv("NODE_AI_LOCAL_URL", "http://127.0.0.1:8157")
    monkeypatch.setenv("NODE_AI_LOCAL_API_KEY_FILE", str(key_file))
    monkeypatch.setenv("NODE_AI_LOCAL_MODEL", "fixture-model")
    with patch("socket.socket.connect", side_effect=AssertionError("network forbidden")):
        status = services.provider_status()
    local = next(item for item in status["providers"] if item["id"] == "local-openai")
    assert local["configured"] and local["valid"] and local["stage2_execution_available"]
    assert local["authentication_verified"] is False and local["live_request_succeeded"] is None
    assert status["network_requests"] == 0 and "secret" not in json.dumps(status)


def test_cli_generate_reads_stdin_and_never_places_prompt_in_dispatch_arguments(monkeypatch, key_file):
    monkeypatch.setenv("PATH", os.environ.get("PATH", ""))
    monkeypatch.setattr("sys.stdin", io.StringIO("synthetic prompt"))
    observed = {}

    def fake_generate(generation_request, **kwargs):
        observed["request"] = generation_request
        observed.update(kwargs)
        return {"schema_version": "node-ai-generation-result-v1", "text": "OK"}

    out, err = io.StringIO(), io.StringIO()
    with patch("node_ai.services.generate_text", side_effect=fake_generate), redirect_stdout(out), redirect_stderr(err):
        code = cli.run(["providers", "generate", "--model", "fixture-model", "--endpoint", "http://127.0.0.1:8157",
                        "--api-key-file", str(key_file), "--max-output-tokens", "32", "--json"])
    assert code == 0 and not err.getvalue() and json.loads(out.getvalue())["ok"]
    assert observed["request"].messages[-1].content == "synthetic prompt"
    assert observed["request"].max_output_tokens == 32


def test_status_rejects_generation_only_options_without_reading_input(monkeypatch):
    out = io.StringIO()
    with redirect_stdout(out):
        code = cli.run(["providers", "status", "--input", "private-file", "--json"])
    result = json.loads(out.getvalue())
    assert code == 2 and result["error"]["code"] == "INVALID_ARGUMENT"
    assert "private-file" not in out.getvalue()


def _schema_file(tmp_path, text):
    path = tmp_path / "schema.json"
    path.write_text(text, encoding="utf-8")
    return str(path)


def test_cli_response_schema_binds_a_spec_onto_the_local_request(monkeypatch, tmp_path, key_file):
    """The --response-schema flag builds the versioned contract and leaves stdin for the prompt."""
    monkeypatch.setattr("sys.stdin", io.StringIO("synthetic prompt"))
    schema = _schema_file(tmp_path, json.dumps({
        "type": "object",
        "properties": {"action": {"type": "string", "maxLength": 32}},
        "required": ["action"],
        "additionalProperties": False,
    }))
    observed = {}

    def fake_generate(generation_request, **kwargs):
        observed["request"] = generation_request
        return {"schema_version": "node-ai-generation-result-v1", "text": "OK"}

    out, err = io.StringIO(), io.StringIO()
    with patch("node_ai.services.generate_text", side_effect=fake_generate), redirect_stdout(out), redirect_stderr(err):
        code = cli.run(["providers", "generate", "--model", "fixture-model", "--endpoint", "http://127.0.0.1:8157",
                        "--api-key-file", str(key_file), "--response-schema", schema, "--json"])
    assert code == 0 and not err.getvalue() and json.loads(out.getvalue())["ok"]
    spec = observed["request"].structured_output
    assert isinstance(spec, StructuredOutputSpec)
    assert spec.schema()["properties"]["action"]["maxLength"] == 32
    assert observed["request"].messages[-1].content == "synthetic prompt"


def test_cli_generate_without_response_schema_still_carries_no_spec(monkeypatch, key_file):
    monkeypatch.setattr("sys.stdin", io.StringIO("synthetic prompt"))
    observed = {}

    def fake_generate(generation_request, **kwargs):
        observed["request"] = generation_request
        return {"schema_version": "node-ai-generation-result-v1", "text": "OK"}

    with patch("node_ai.services.generate_text", side_effect=fake_generate), redirect_stdout(io.StringIO()):
        code = cli.run(["providers", "generate", "--model", "fixture-model", "--endpoint", "http://127.0.0.1:8157",
                        "--api-key-file", str(key_file), "--json"])
    assert code == 0 and observed["request"].structured_output is None


@pytest.mark.parametrize("raw", [
    '{"type":"object","type":"object","properties":{},"required":[],"additionalProperties":false}',
    '{"type":"array"}',
    '["not","an","object"]',
    '{"type":"object","properties":{"x":{"type":"number","minimum":NaN}},"required":["x"],"additionalProperties":false}',
    'not json at all',
    '',
])
def test_cli_response_schema_refuses_malformed_or_unsupported_schema_files(monkeypatch, tmp_path, raw, key_file):
    """A bad schema is refused before the prompt is read, so stdin is never consumed."""
    class Forbidden(io.StringIO):
        def read(self, *args):
            raise AssertionError("prompt read before the schema was validated")

    monkeypatch.setattr("sys.stdin", Forbidden())
    out = io.StringIO()
    with patch("socket.socket.connect", side_effect=AssertionError("network forbidden")), redirect_stdout(out):
        code = cli.run(["providers", "generate", "--model", "fixture-model", "--endpoint", "http://127.0.0.1:8157",
                        "--api-key-file", str(key_file), "--response-schema", _schema_file(tmp_path, raw), "--json"])
    assert code == 2 and json.loads(out.getvalue())["error"]["code"] == "INVALID_STRUCTURED_OUTPUT"


def test_cli_response_schema_refuses_stdin_because_the_prompt_owns_it(key_file):
    out = io.StringIO()
    with redirect_stdout(out):
        code = cli.run(["providers", "generate", "--model", "fixture-model", "--endpoint", "http://127.0.0.1:8157",
                        "--api-key-file", str(key_file), "--response-schema", "-", "--json"])
    assert code == 2 and json.loads(out.getvalue())["error"]["code"] == "INVALID_STRUCTURED_OUTPUT"


def test_cli_refuses_response_schema_for_a_remote_provider_without_reading_input(tmp_path):
    """Refused on the argument combination alone, before the schema file or the prompt is read."""
    out = io.StringIO()
    with patch("socket.socket.connect", side_effect=AssertionError("network forbidden")), redirect_stdout(out):
        code = cli.run(["providers", "generate", "--provider", "gemini", "--model", "fixture-model",
                        "--response-schema", str(tmp_path / "never-read.json"), "--json"])
    result = json.loads(out.getvalue())
    assert code == 2 and result["error"]["code"] == "INVALID_ARGUMENT"
    assert "never-read.json" not in out.getvalue()


def test_status_rejects_response_schema_without_reading_the_file():
    out = io.StringIO()
    with redirect_stdout(out):
        code = cli.run(["providers", "status", "--response-schema", "private-schema-path", "--json"])
    assert code == 2 and json.loads(out.getvalue())["error"]["code"] == "INVALID_ARGUMENT"
    assert "private-schema-path" not in out.getvalue()


@pytest.mark.parametrize("provider_id", ["nvidia", "gemini", "anthropic", "openai", "openrouter"])
def test_remote_adapters_refuse_structured_output_instead_of_silently_dropping_it(provider_id):
    """No remote adapter maps structured_output onto its provider's native schema
    format, so generate_remote must refuse rather than return unconstrained text
    that the caller would believe was schema-enforced."""
    spec = router_output()
    with patch("socket.socket.connect", side_effect=AssertionError("network forbidden")):
        with pytest.raises(ServiceError) as caught:
            services.generate_remote(provider_id, request(structured_output=spec))
    assert caught.value.code == "INVALID_ARGUMENT"
    assert provider_id in str(caught.value)


def test_openrouter_is_configured_and_has_a_remote_adapter_but_no_stage2_claim(monkeypatch, key_file):
    """OpenRouter now has a real adapter (node_ai.providers.openrouter), so
    remote_adapter_available is True; it is still not wired into
    generate_text's stage2 execution path, so that claim stays False."""
    monkeypatch.setenv("OPENROUTER_API_KEY", "openrouter-private-sentinel")
    with patch("socket.socket.connect", side_effect=AssertionError("network forbidden")):
        status = services.provider_status()
    provider = next(item for item in status["providers"] if item["id"] == "openrouter")
    assert provider == {
        "id": "openrouter", "transport": "api", "configured": True,
        "remote_adapter_available": True,
        "authentication_verified": False, "live_request_succeeded": None,
        "stage2_execution_available": False,
    }
    assert "openrouter-private-sentinel" not in json.dumps(status)
