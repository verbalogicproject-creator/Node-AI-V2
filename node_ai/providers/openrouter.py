"""OpenRouter adapter (openrouter.ai/api/v1/chat/completions).

OpenRouter has no reference implementation anywhere in this estate (verified:
no hits in `/root/multi-app` or this worktree) and no MCP documentation
server, so every fact below was confirmed by fetching OpenRouter's own live
API reference (the embedded OpenAPI schema on
``openrouter.ai/docs/api-reference/chat-completion``, plus
``openrouter.ai/docs/api-reference/errors``) rather than assumed from the
other three adapters' shapes.

The wire shape is the OpenAI-compatible Chat Completions surface — closest to
``nvidia.py``, and notably *not* like `openai.py`'s current conventions:

1. The request field is ``max_tokens`` (OpenRouter's own schema, not
   ``max_completion_tokens``), and the leading instruction message keeps
   OpenAI's original ``"role": "system"`` — OpenRouter's own request example
   uses ``"role": "system"`` directly (it fans out to many different
   underlying model providers, so it does not follow any one vendor's
   newest role convention). ``GenerationMessage`` roles pass through
   unchanged: no remapping needed here, unlike Gemini/Anthropic/OpenAI.
2. Auth is a bearer token in the ``Authorization`` header (confirmed via
   OpenRouter's own declared security scheme: "API key as bearer token in
   Authorization header") — no URL credentials. OpenRouter also supports
   optional ``HTTP-Referer``/``X-Title`` attribution headers for its
   leaderboard; this adapter does not send them, since the shared
   ``GenerationRequest`` contract has no app-name/URL field to source them
   from honestly, and they are documented as optional.
3. OpenRouter documents a materially larger status-code surface on this
   specific endpoint than the other three providers (400/401/402/403/404/
   408/413/422/429/500/502/503/524/529). 408 and 524 are both genuinely
   documented as timeouts (a live request timeout, and an edge-network
   timeout on a provider's response) and are mapped to the existing
   ``PROVIDER_TIMEOUT`` code — reusing shared vocabulary for a newly
   HTTP-documented meaning, not inventing a new one. 402 (insufficient
   credits), 500, 502, 503, and 529 (temporary provider overload) are left
   unmapped and fall through to the generic ``PROVIDER_HTTP_ERROR``, the
   same treatment Anthropic's 402/409/413/500/504/529 already receive.
"""
from __future__ import annotations

import json
from typing import Any

from ..contracts import GenerationRequest, ServiceError
from ..generation import GenerationResult
from . import common

ORIGIN = "https://openrouter.ai"
CHAT_COMPLETIONS_URL = ORIGIN + "/api/v1/chat/completions"

_API_KEY_ENV_VARS = ("OPENROUTER_API_KEY",)

_STATUS_CODE_MAP = {
    400: ("PROVIDER_BAD_REQUEST", "OpenRouter rejected the request."),
    401: ("PROVIDER_AUTH_FAILED", "OpenRouter rejected authentication."),
    403: ("PROVIDER_AUTH_FAILED", "OpenRouter rejected authentication."),
    404: ("PROVIDER_MODEL_NOT_FOUND", "OpenRouter has no such model or route."),
    408: ("PROVIDER_TIMEOUT", "OpenRouter's request timed out."),
    413: ("PROVIDER_BAD_REQUEST", "OpenRouter rejected an oversized request."),
    422: ("PROVIDER_BAD_REQUEST", "OpenRouter rejected a semantically invalid request."),
    429: ("PROVIDER_RATE_LIMITED", "OpenRouter rate-limited the request."),
    524: ("PROVIDER_TIMEOUT", "OpenRouter's upstream provider request timed out."),
}


def capabilities() -> common.ProviderCapabilities:
    """Declared adapter capabilities plus a non-network configuration check.

    ``authentication_configured`` mirrors the same presence check
    ``services.provider_status`` already performs for OPENROUTER_API_KEY; it
    is not proof of a valid key.
    """
    import os

    return common.ProviderCapabilities(
        provider_id="openrouter",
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


def _decode_result(raw: bytes, requested_model: str, latency_ms: float) -> GenerationResult:
    try:
        data = json.loads(raw.decode("utf-8"))
        choice = data["choices"][0]
        text = choice["message"]["content"]
    except (UnicodeDecodeError, ValueError, KeyError, IndexError, TypeError):
        raise ServiceError("PROVIDER_MALFORMED_RESPONSE", "OpenRouter returned an invalid generation response.") from None
    if text is None:
        text = ""
    if not isinstance(text, str):
        raise ServiceError("PROVIDER_MALFORMED_RESPONSE", "OpenRouter returned non-text content.")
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
    return GenerationResult("openrouter", model, text, finish_reason, normalized_usage, latency_ms, ORIGIN)


def generate(request: GenerationRequest, *, opener: Any | None = None) -> GenerationResult:
    """Execute one bounded, non-streaming OpenRouter chat-completion request."""
    request.validate()
    key = common.read_env_secret(*_API_KEY_ENV_VARS)
    common.assert_exact_origin(CHAT_COMPLETIONS_URL, ORIGIN)
    body = json.dumps({
        "model": request.model,
        "messages": [{"role": message.role, "content": message.content} for message in request.messages],
        "max_tokens": request.max_output_tokens,
        "temperature": request.temperature,
    }, ensure_ascii=True, separators=(",", ":")).encode("utf-8")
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
