"""Anthropic Messages API adapter (api.anthropic.com/v1/messages).

Confirmed against current first-party docs via the ``anthropicDocs`` MCP
server rather than assumed. Two wire-shape differences from the
OpenAI-compatible providers (NVIDIA) drive this adapter's mapping:

1. The system prompt is a top-level ``system`` string field, not a message
   in the ``messages`` array — unlike Gemini's ``systemInstruction`` (a
   ``Content`` object), Anthropic's ``system`` is plain text. All
   ``GenerationMessage`` entries with ``role == "system"`` are joined (in
   order, blank-line separated) into that one field.
2. Response text comes back as ``content``, an array of typed blocks
   (``{"type": "text", "text": ...}`` for plain replies; other types such as
   ``tool_use`` are possible but out of scope for this checkpoint's
   text-only contract). This adapter joins every ``text`` block and treats
   an empty join — e.g. a response that is only a non-text block — as a
   valid, non-error result, the same "empty is data, not an error"
   treatment already applied to NVIDIA's reasoning-budget quirk.

Auth is the ``x-api-key`` header plus a required, pinned ``anthropic-version``
header (dated version scheme, not a moving target) — no credentials in the
URL either way.

Anthropic's own ``usage`` object reports only ``input_tokens`` and
``output_tokens`` (no ``total_tokens``); this adapter derives
``total_tokens`` as their sum to satisfy the shared usage-accounting
contract, rather than leaving it unset when both halves are known.
"""
from __future__ import annotations

import json
from typing import Any

from ..contracts import GenerationMessage, GenerationRequest, ServiceError
from ..generation import GenerationResult
from . import common

ORIGIN = "https://api.anthropic.com"
MESSAGES_URL = ORIGIN + "/v1/messages"
ANTHROPIC_VERSION = "2023-06-01"

_API_KEY_ENV_VARS = ("ANTHROPIC_API_KEY",)

_STATUS_CODE_MAP = {
    400: ("PROVIDER_BAD_REQUEST", "Anthropic rejected the request."),
    401: ("PROVIDER_AUTH_FAILED", "Anthropic rejected authentication."),
    403: ("PROVIDER_AUTH_FAILED", "Anthropic rejected authentication."),
    404: ("PROVIDER_MODEL_NOT_FOUND", "Anthropic has no such model."),
    429: ("PROVIDER_RATE_LIMITED", "Anthropic rate-limited the request."),
}


def capabilities() -> common.ProviderCapabilities:
    """Declared adapter capabilities plus a non-network configuration check.

    ``authentication_configured`` mirrors the same presence check
    ``services.provider_status`` already performs for ANTHROPIC_API_KEY; it
    is not proof of a valid key, and is unrelated to the separate, existing
    Stage-1 Haiku SDK path this adapter does not touch.
    """
    import os

    return common.ProviderCapabilities(
        provider_id="anthropic",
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


def _map_messages(messages: tuple[GenerationMessage, ...]) -> tuple[list[str], list[dict[str, str]]]:
    system_parts: list[str] = []
    mapped: list[dict[str, str]] = []
    for message in messages:
        if message.role == "system":
            system_parts.append(message.content)
        else:
            mapped.append({"role": message.role, "content": message.content})
    return system_parts, mapped


def _decode_result(raw: bytes, requested_model: str, latency_ms: float) -> GenerationResult:
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise ServiceError("PROVIDER_MALFORMED_RESPONSE", "Anthropic returned an invalid generation response.") from None
    if not isinstance(data, dict):
        raise ServiceError("PROVIDER_MALFORMED_RESPONSE", "Anthropic returned an invalid generation response.")

    content = data.get("content")
    if not isinstance(content, list):
        raise ServiceError("PROVIDER_MALFORMED_RESPONSE", "Anthropic returned an invalid generation response.")
    text_segments = []
    for block in content:
        if isinstance(block, dict) and block.get("type") == "text" and isinstance(block.get("text"), str):
            text_segments.append(block["text"])
    text = "".join(text_segments)

    stop_reason = data.get("stop_reason")
    if stop_reason is not None and not isinstance(stop_reason, str):
        stop_reason = None

    model = data.get("model") if isinstance(data.get("model"), str) and data.get("model") else requested_model
    usage = data.get("usage") if isinstance(data.get("usage"), dict) else None

    def usage_value(name: str) -> int | None:
        value = usage.get(name) if usage else None
        return value if type(value) is int and value >= 0 else None

    input_tokens = usage_value("input_tokens")
    output_tokens = usage_value("output_tokens")
    normalized_usage = {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": (input_tokens + output_tokens) if input_tokens is not None and output_tokens is not None else None,
    }
    return GenerationResult("anthropic", model, text, stop_reason, normalized_usage, latency_ms, ORIGIN)


def generate(request: GenerationRequest, *, opener: Any | None = None) -> GenerationResult:
    """Execute one bounded, non-streaming Anthropic Messages API request."""
    request.validate()
    key = common.read_env_secret(*_API_KEY_ENV_VARS)
    common.assert_exact_origin(MESSAGES_URL, ORIGIN)

    system_parts, messages = _map_messages(request.messages)
    body_dict: dict[str, Any] = {
        "model": request.model,
        "max_tokens": request.max_output_tokens,
        "messages": messages,
        "temperature": request.temperature,
    }
    if system_parts:
        body_dict["system"] = "\n\n".join(system_parts)

    body = json.dumps(body_dict, ensure_ascii=True, separators=(",", ":")).encode("utf-8")
    result = common.execute_request(
        MESSAGES_URL,
        headers={
            "Accept": "application/json",
            "x-api-key": key,
            "anthropic-version": ANTHROPIC_VERSION,
            "Content-Type": "application/json",
        },
        body=body,
        timeout_seconds=request.timeout_seconds,
        status_code_map=_STATUS_CODE_MAP,
        opener=opener,
    )
    return _decode_result(result.raw, request.model, result.latency_ms)
