"""NVIDIA-hosted NIM API adapter (build.nvidia.com free/paid endpoints).

Scope note: this targets the hosted NVIDIA API
(``https://integrate.api.nvidia.com``) only. A locally deployed NIM container
or a self-hosted GGUF model (e.g. Nemotron via llama.cpp on Termux) is a
distinct configuration class and is not this adapter's concern — it is
already reachable through the existing loopback path in
``node_ai.generation.generate_local``.

The endpoint is OpenAI-compatible Chat Completions, which is why this mapping
is close to ``generate_local``'s. Two real, previously-verified quirks (see
``/root/multi-app/providers/nvidia.js`` and ``effort.js`` for the original,
live-tested reference — not imported, ported as documented behavior only):

1. Reasoning-capable free models emit ``reasoning_content`` before
   ``content``, so a tight ``max_output_tokens`` can let reasoning consume the
   whole completion budget and leave ``text`` empty. This adapter does not
   invent a bigger budget on the caller's behalf (the shared
   ``GenerationRequest`` has no effort/thinking control yet); it decodes
   whatever the provider returns, including an empty string, as a valid,
   non-error result rather than silently retrying or padding tokens.
2. There is no schema-constrained decoding on these free models; structured
   output is declared ``unsupported`` by this adapter rather than attempted.
"""
from __future__ import annotations

import json
from typing import Any

from ..contracts import GenerationRequest, ServiceError
from ..generation import GenerationResult
from . import common

ORIGIN = "https://integrate.api.nvidia.com"
CHAT_COMPLETIONS_URL = ORIGIN + "/v1/chat/completions"

_API_KEY_ENV_VARS = ("NVIDIA_API_KEY",)

_STATUS_CODE_MAP = {
    400: ("PROVIDER_BAD_REQUEST", "NVIDIA rejected the request."),
    401: ("PROVIDER_AUTH_FAILED", "NVIDIA rejected authentication."),
    403: ("PROVIDER_AUTH_FAILED", "NVIDIA rejected authentication."),
    404: ("PROVIDER_MODEL_NOT_FOUND", "NVIDIA has no such model on the free endpoint."),
    429: ("PROVIDER_RATE_LIMITED", "NVIDIA rate-limited the request."),
}


def capabilities() -> common.ProviderCapabilities:
    """Declared adapter capabilities plus a non-network configuration check.

    ``authentication_configured`` mirrors the same presence check
    ``services.provider_status`` already performs for NVIDIA_API_KEY; it is
    not proof of a valid key.
    """
    import os

    return common.ProviderCapabilities(
        provider_id="nvidia",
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
        raise ServiceError("PROVIDER_MALFORMED_RESPONSE", "NVIDIA returned an invalid generation response.") from None
    if text is None:
        text = ""
    if not isinstance(text, str):
        raise ServiceError("PROVIDER_MALFORMED_RESPONSE", "NVIDIA returned non-text content.")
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
    return GenerationResult("nvidia", model, text, finish_reason, normalized_usage, latency_ms, ORIGIN)


def generate(request: GenerationRequest, *, opener: Any | None = None) -> GenerationResult:
    """Execute one bounded, non-streaming NVIDIA NIM chat-completion request."""
    request.validate()
    key = common.read_env_secret(*_API_KEY_ENV_VARS)
    common.assert_exact_origin(CHAT_COMPLETIONS_URL, ORIGIN)
    body = json.dumps({
        "model": request.model,
        "messages": [{"role": message.role, "content": message.content} for message in request.messages],
        "max_tokens": request.max_output_tokens,
        "temperature": request.temperature,
        "stream": False,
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
