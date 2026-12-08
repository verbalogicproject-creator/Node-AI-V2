"""Gemini API adapter (generativelanguage.googleapis.com, REST v1beta).

Endpoint pattern: ``POST /v1beta/models/{model}:generateContent`` — the model
is part of the URL path, not the request body. Two wire-shape differences
from the OpenAI-compatible providers (NVIDIA, and eventually OpenAI) drive
this adapter's mapping, both confirmed against current first-party docs via
the ``gemini-api-docs-mcp`` server rather than assumed:

1. Authentication is the ``x-goog-api-key`` HEADER, not a URL query
   parameter — this satisfies the handoff's "no credentials in URLs"
   requirement without any extra handling; there is no key to strip from a
   logged URL in the first place.
2. Gemini has no system-role message slot in ``contents[]``. All
   ``GenerationMessage`` entries with ``role == "system"`` are joined (in
   order, blank-line separated) into one top-level ``systemInstruction``
   field; ``assistant`` messages map to Gemini's ``model`` content role,
   ``user`` stays ``user``.

Per Gemini's own documented contract for ``GenerateContentResponse``: "Returns
no candidates at all only if there was something wrong with the prompt
(check promptFeedback)". That is a real, expected outcome (e.g. a
safety-blocked prompt), not a malformed response — this adapter decodes it as
a valid, non-error result with empty ``text`` and the block reason carried in
``finish_reason``, the same "empty is data, not an error" treatment already
applied to NVIDIA's reasoning-budget quirk in ``nvidia.py``.
"""
from __future__ import annotations

import json
from typing import Any
import urllib.parse

from ..contracts import GenerationMessage, GenerationRequest, ServiceError
from ..generation import GenerationResult
from . import common

ORIGIN = "https://generativelanguage.googleapis.com"

_API_KEY_ENV_VARS = ("GEMINI_AI_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY")

_STATUS_CODE_MAP = {
    400: ("PROVIDER_BAD_REQUEST", "Gemini rejected the request."),
    403: ("PROVIDER_AUTH_FAILED", "Gemini rejected authentication."),
    404: ("PROVIDER_MODEL_NOT_FOUND", "Gemini has no such model."),
    429: ("PROVIDER_RATE_LIMITED", "Gemini rate-limited the request."),
}


def capabilities() -> common.ProviderCapabilities:
    """Declared adapter capabilities plus a non-network configuration check.

    ``authentication_configured`` mirrors the same presence check
    ``services.provider_status`` already performs for the google/Gemini key
    names; it is not proof of a valid key.
    """
    import os

    return common.ProviderCapabilities(
        provider_id="gemini",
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


def _map_contents(messages: tuple[GenerationMessage, ...]) -> tuple[list[str], list[dict[str, Any]]]:
    system_parts: list[str] = []
    contents: list[dict[str, Any]] = []
    for message in messages:
        if message.role == "system":
            system_parts.append(message.content)
        else:
            contents.append({
                "role": "model" if message.role == "assistant" else "user",
                "parts": [{"text": message.content}],
            })
    return system_parts, contents


def _decode_result(raw: bytes, requested_model: str, latency_ms: float) -> GenerationResult:
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise ServiceError("PROVIDER_MALFORMED_RESPONSE", "Gemini returned an invalid generation response.") from None
    if not isinstance(data, dict):
        raise ServiceError("PROVIDER_MALFORMED_RESPONSE", "Gemini returned an invalid generation response.")

    usage_metadata = data.get("usageMetadata") if isinstance(data.get("usageMetadata"), dict) else None

    def usage_value(name: str) -> int | None:
        value = usage_metadata.get(name) if usage_metadata else None
        return value if type(value) is int and value >= 0 else None

    normalized_usage = {
        "input_tokens": usage_value("promptTokenCount"),
        "output_tokens": usage_value("candidatesTokenCount"),
        "total_tokens": usage_value("totalTokenCount"),
    }
    model = data.get("modelVersion") if isinstance(data.get("modelVersion"), str) and data.get("modelVersion") else requested_model

    candidates = data.get("candidates")
    if candidates is None:
        # Gemini's own contract: no candidates means something was wrong with
        # the prompt (see promptFeedback), not a malformed response.
        block_reason = None
        prompt_feedback = data.get("promptFeedback")
        if isinstance(prompt_feedback, dict) and isinstance(prompt_feedback.get("blockReason"), str):
            block_reason = prompt_feedback["blockReason"]
        return GenerationResult("gemini", model, "", block_reason, normalized_usage, latency_ms, ORIGIN)

    try:
        candidate = candidates[0]
        if not isinstance(candidate, dict):
            raise TypeError
    except (IndexError, TypeError):
        raise ServiceError("PROVIDER_MALFORMED_RESPONSE", "Gemini returned an invalid generation response.") from None

    content = candidate.get("content")
    if content is not None and not isinstance(content, dict):
        raise ServiceError("PROVIDER_MALFORMED_RESPONSE", "Gemini returned an invalid generation response.")
    parts = content.get("parts") if isinstance(content, dict) else None
    if parts is not None and not isinstance(parts, list):
        raise ServiceError("PROVIDER_MALFORMED_RESPONSE", "Gemini returned non-text content.")
    # A tight max_output_tokens can let thinking consume the whole budget,
    # leaving `content` present but with no `parts` key at all (verified
    # live: {"content": {}, "finishReason": "MAX_TOKENS"}) — the same
    # "empty is data, not an error" quirk already documented for NVIDIA.
    text_segments = []
    if isinstance(parts, list):
        for part in parts:
            if isinstance(part, dict) and isinstance(part.get("text"), str):
                text_segments.append(part["text"])
    text = "".join(text_segments)

    finish_reason = candidate.get("finishReason")
    if finish_reason is not None and not isinstance(finish_reason, str):
        finish_reason = None

    return GenerationResult("gemini", model, text, finish_reason, normalized_usage, latency_ms, ORIGIN)


def generate(request: GenerationRequest, *, opener: Any | None = None) -> GenerationResult:
    """Execute one bounded, non-streaming Gemini generateContent request."""
    request.validate()
    key = common.read_env_secret(*_API_KEY_ENV_VARS)
    endpoint = ORIGIN + "/v1beta/models/" + urllib.parse.quote(request.model, safe="") + ":generateContent"
    common.assert_exact_origin(endpoint, ORIGIN)

    system_parts, contents = _map_contents(request.messages)
    body_dict: dict[str, Any] = {
        "contents": contents,
        "generationConfig": {
            "maxOutputTokens": request.max_output_tokens,
            "temperature": request.temperature,
        },
    }
    if system_parts:
        body_dict["systemInstruction"] = {"parts": [{"text": "\n\n".join(system_parts)}]}

    body = json.dumps(body_dict, ensure_ascii=True, separators=(",", ":")).encode("utf-8")
    result = common.execute_request(
        endpoint,
        headers={
            "Accept": "application/json",
            "x-goog-api-key": key,
            "Content-Type": "application/json",
        },
        body=body,
        timeout_seconds=request.timeout_seconds,
        status_code_map=_STATUS_CODE_MAP,
        opener=opener,
    )
    return _decode_result(result.raw, request.model, result.latency_ms)
