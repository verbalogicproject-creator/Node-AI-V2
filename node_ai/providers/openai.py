"""OpenAI Chat Completions adapter (api.openai.com/v1/chat/completions).

Chat Completions, not Responses — the newer Responses API is out of scope
for this checkpoint's text-only contract (per the approved plan); Chat
Completions is OpenAI's own recommended stable surface for this shape of
request and is what NVIDIA's NIM endpoint already mimics in ``nvidia.py``.

Two wire-shape facts confirmed against the live OpenAPI spec and reference
docs via the ``openaiDeveloperDocs`` MCP server (not assumed, and not what
an older NVIDIA-style OpenAI-compatible body would suggest):

1. ``max_tokens`` is deprecated and documented as "not compatible with
   o-series [reasoning] models" — the current field is
   ``max_completion_tokens`` (covers both visible output and reasoning
   tokens). This adapter always sends the current field name.
2. The current default request example in OpenAI's own docs uses
   ``"role": "developer"`` for the leading instruction message, not
   ``"system"`` — ``system`` is a legacy alias kept for backward
   compatibility. ``GenerationMessage`` role ``"system"`` is mapped to
   ``"developer"`` on the wire; ``user``/``assistant`` pass through
   unchanged.

A response whose ``message.content`` is ``null`` (e.g. a tool-call-only
turn) decodes as a valid, non-error result with empty text — the same
"empty is data, not an error" treatment already applied to NVIDIA's
reasoning-budget quirk, Gemini's blocked-prompt case, and Anthropic's
non-text-only content.
"""
from __future__ import annotations

import json
from typing import Any

from ..contracts import GenerationMessage, GenerationRequest, ServiceError
from ..generation import GenerationResult
from . import common

ORIGIN = "https://api.openai.com"
CHAT_COMPLETIONS_URL = ORIGIN + "/v1/chat/completions"

_API_KEY_ENV_VARS = ("OPENAI_API_KEY",)

_STATUS_CODE_MAP = {
    400: ("PROVIDER_BAD_REQUEST", "OpenAI rejected the request."),
    401: ("PROVIDER_AUTH_FAILED", "OpenAI rejected authentication."),
    403: ("PROVIDER_AUTH_FAILED", "OpenAI rejected authentication."),
    404: ("PROVIDER_MODEL_NOT_FOUND", "OpenAI has no such model."),
    429: ("PROVIDER_RATE_LIMITED", "OpenAI rate-limited the request."),
}


def capabilities() -> common.ProviderCapabilities:
    """Declared adapter capabilities plus a non-network configuration check.

    ``authentication_configured`` mirrors the same presence check
    ``services.provider_status`` already performs for OPENAI_API_KEY; it is
    not proof of a valid key.
    """
    import os

    return common.ProviderCapabilities(
        provider_id="openai",
        transport="https-api",
        request_mode="chat",
        streaming_supported="unsupported",
        structured_output_supported="unsupported",
        tool_calling_supported="unsupported",
        cancellation_supported="unsupported",
        usage_accounting_fields=("input_tokens", "output_tokens", "total_tokens"),
        declared_context_limit=None,
        declared_output_limit=None,
        authentication_configured=any(bool(os.environ.get(name)) for name in _API_KEY_ENV_VARS),
        authentication_verified=False,
        live_request_attempted=False,
        live_request_succeeded=None,
        model_provenance="caller-specified",
        model_qualified_by_node_ai=False,
    )


def _map_messages(messages: tuple[GenerationMessage, ...]) -> list[dict[str, str]]:
    return [
        {"role": "developer" if message.role == "system" else message.role, "content": message.content}
        for message in messages
    ]


def _decode_result(raw: bytes, requested_model: str, latency_ms: float) -> GenerationResult:
    try:
        data = json.loads(raw.decode("utf-8"))
        choice = data["choices"][0]
        message = choice["message"]
        text = message.get("content")
    except (UnicodeDecodeError, ValueError, KeyError, IndexError, TypeError):
        raise ServiceError("PROVIDER_MALFORMED_RESPONSE", "OpenAI returned an invalid generation response.") from None
    if text is None:
        text = ""
    if not isinstance(text, str):
        raise ServiceError("PROVIDER_MALFORMED_RESPONSE", "OpenAI returned non-text content.")
    model = data.get("model") if isinstance(data.get("model"), str) and data.get("model") else requested_model
    finish_reason = choice.get("finish_reason")
    if finish_reason is not None and not isinstance(finish_reason, str):
        finish_reason = None
    usage = data.get("usage") if isinstance(data.get("usage"), dict) else None

    def usage_value(name: str) -> int | None:
        value = usage.get(name) if usage else None
        return value if type(value) is int and value >= 0 else None

    normalized_usage = {
        "input_tokens": usage_value("prompt_tokens"),
        "output_tokens": usage_value("completion_tokens"),
        "total_tokens": usage_value("total_tokens"),
    }
    return GenerationResult("openai", model, text, finish_reason, normalized_usage, latency_ms, ORIGIN)


def generate(request: GenerationRequest, *, opener: Any | None = None) -> GenerationResult:
    """Execute one bounded, non-streaming OpenAI chat-completion request."""
    request.validate()
    key = common.read_env_secret(*_API_KEY_ENV_VARS)
    common.assert_exact_origin(CHAT_COMPLETIONS_URL, ORIGIN)
    payload: dict[str, Any] = {
        "model": request.model,
        "messages": _map_messages(request.messages),
        "max_completion_tokens": request.max_output_tokens,
    }
    if request.reasoning_effort is not None:
        payload["reasoning_effort"] = request.reasoning_effort
        if request.reasoning_effort == "none":
            payload["temperature"] = request.temperature
    else:
        payload["temperature"] = request.temperature
    body = json.dumps(payload, ensure_ascii=True, separators=(",", ":")).encode("utf-8")
    result = common.execute_request(
        CHAT_COMPLETIONS_URL,
        headers={
            "Accept": "application/json",
            "Authorization": "Bearer " + key,
            "Content-Type": "application/json",
        },
        body=body,
        timeout_seconds=request.timeout_seconds,
        status_code_map=_STATUS_CODE_MAP,
        opener=opener,
    )
    return _decode_result(result.raw, request.model, result.latency_ms)
