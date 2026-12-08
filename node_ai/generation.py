"""Provider-neutral generation contract with a hardened local OpenAI adapter."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
import os
from pathlib import Path
import socket
import stat
import time
from typing import Any
import urllib.error
import urllib.parse
import urllib.request

from .contracts import GenerationRequest, ServiceError


MAX_RESPONSE_BYTES = 1_048_576


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Keep bearer credentials on the explicitly selected loopback endpoint."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


@dataclass(frozen=True)
class GenerationResult:
    provider: str
    model: str
    text: str
    finish_reason: str | None
    usage: dict[str, int | None]
    latency_ms: float
    endpoint: str
    schema_version: str = field(default="node-ai-generation-result-v1", init=False)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _validated_endpoint(endpoint: str) -> tuple[str, str]:
    if not isinstance(endpoint, str) or not endpoint.strip():
        raise ServiceError("PROVIDER_NOT_CONFIGURED", "A local provider endpoint is required.", 2)
    try:
        parsed = urllib.parse.urlsplit(endpoint.strip())
        port = parsed.port
    except ValueError:
        raise ServiceError("PROVIDER_ENDPOINT_INVALID", "The local provider endpoint is invalid.", 2) from None
    if (
        parsed.scheme != "http"
        or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
    ):
        raise ServiceError(
            "PROVIDER_ENDPOINT_REFUSED",
            "Local generation accepts only credential-free loopback HTTP endpoints.",
            2,
        )
    if port is not None and not 1 <= port <= 65535:
        raise ServiceError("PROVIDER_ENDPOINT_INVALID", "The local provider endpoint port is invalid.", 2)
    origin = urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, "", "", ""))
    base_path = parsed.path.rstrip("/")
    if base_path.endswith("/v1"):
        url = origin + base_path + "/chat/completions"
    elif base_path.endswith("/v1/chat/completions"):
        url = origin + base_path
    else:
        url = origin + base_path + "/v1/chat/completions"
    return url, origin


def _read_api_key(path: str | os.PathLike[str]) -> str:
    key_path = Path(path).expanduser()
    try:
        lstat_info = key_path.lstat()
        if stat.S_ISLNK(lstat_info.st_mode):
            raise ServiceError("PROVIDER_KEY_UNSAFE", "The provider key file must not be a symbolic link.", 2)
        if os.name == "nt":
            file_attrs = getattr(lstat_info, "st_file_attributes", 0)
            if file_attrs & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400):
                raise ServiceError("PROVIDER_KEY_UNSAFE", "The provider key file must not be a symbolic link.", 2)
        flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(key_path, flags)
        try:
            info = os.fstat(descriptor)
            if not stat.S_ISREG(info.st_mode):
                raise ServiceError("PROVIDER_KEY_UNSAFE", "The provider key file must be a private regular file (mode 0600).", 2)
            if os.name != "nt" and stat.S_IMODE(info.st_mode) != 0o600:
                raise ServiceError("PROVIDER_KEY_UNSAFE", "The provider key file must be a private regular file (mode 0600).", 2)
            raw = os.read(descriptor, 513)
            if os.read(descriptor, 1):
                raise ServiceError("PROVIDER_KEY_UNSAFE", "The provider key file is too large.", 2)
        finally:
            os.close(descriptor)
    except ServiceError:
        raise
    except OSError:
        raise ServiceError("PROVIDER_KEY_UNAVAILABLE", "The provider key file is missing or unreadable.", 2) from None
    try:
        key = raw.decode("ascii").strip()
    except UnicodeDecodeError:
        raise ServiceError("PROVIDER_KEY_UNSAFE", "The provider key file must contain an ASCII bearer token.", 2) from None
    if not 16 <= len(key) <= 512 or any(character.isspace() or not character.isprintable() for character in key):
        raise ServiceError("PROVIDER_KEY_UNSAFE", "The provider key file does not contain one valid bearer token.", 2)
    return key


def inspect_local_configuration(endpoint: str | None, api_key_file: str | None, model: str | None) -> dict[str, Any]:
    """Validate local configuration without contacting the provider or exposing secrets.

    `api_key_file` is not required for `configured` -- see `generate_local`'s docstring for why
    keyless is a legitimate, explicit local configuration rather than an incomplete one.
    """
    configured = bool(endpoint and model)
    if not configured:
        return {"configured": False, "valid": False, "error_code": None}
    try:
        _, origin = _validated_endpoint(endpoint)
        if api_key_file is not None:
            _read_api_key(api_key_file)
        GenerationRequest.from_prompt("configuration check", model=model).validate()
    except ServiceError as exc:
        return {"configured": True, "valid": False, "error_code": exc.code}
    return {"configured": True, "valid": True, "error_code": None, "endpoint": origin, "model": model}


def _usage_value(usage: Any, name: str) -> int | None:
    if not isinstance(usage, dict):
        return None
    value = usage.get(name)
    return value if type(value) is int and value >= 0 else None


def _decode_result(raw: bytes, requested_model: str, origin: str, latency_ms: float) -> GenerationResult:
    try:
        data = json.loads(raw.decode("utf-8"))
        choices = data["choices"]
        choice = choices[0]
        text = choice["message"]["content"]
    except (UnicodeDecodeError, ValueError, KeyError, IndexError, TypeError):
        raise ServiceError("PROVIDER_MALFORMED_RESPONSE", "The local provider returned an invalid generation response.") from None
    if not isinstance(text, str):
        raise ServiceError("PROVIDER_MALFORMED_RESPONSE", "The local provider returned non-text content.")
    model = data.get("model") if isinstance(data.get("model"), str) and data.get("model") else requested_model
    finish_reason = choice.get("finish_reason")
    if finish_reason is not None and not isinstance(finish_reason, str):
        finish_reason = None
    usage = data.get("usage")
    normalized_usage = {
        "input_tokens": _usage_value(usage, "prompt_tokens"),
        "output_tokens": _usage_value(usage, "completion_tokens"),
        "total_tokens": _usage_value(usage, "total_tokens"),
    }
    return GenerationResult("local-openai", model, text, finish_reason, normalized_usage, round(latency_ms, 3), origin)


def generate_local(
    request: GenerationRequest,
    *,
    endpoint: str,
    api_key_file: str | os.PathLike[str] | None = None,
    opener: Any | None = None,
) -> GenerationResult:
    """Execute one bounded, non-streaming request against a loopback endpoint.

    `api_key_file` is optional. llama-swap and the RAG stack (docs/providers/LOCAL-SERVING-LANES.md)
    are served with no authentication at all -- verified directly: the reranker answered a live
    request on 2026-09-15 with no Authorization header present, and none of `~/models/*.sh`
    issues a bearer token. Omitting the file is an explicit keyless request, not a silent
    default: the safety boundary here is `_validated_endpoint`'s loopback-only check below, which
    a caller cannot route around by omitting a key -- a remote provider fails that check
    regardless of what credential argument is or isn't supplied.
    """
    request.validate()
    url, origin = _validated_endpoint(endpoint)
    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    if api_key_file is not None:
        headers["Authorization"] = "Bearer " + _read_api_key(api_key_file)
    payload = {
        "model": request.model,
        "messages": [asdict(message) for message in request.messages],
        "max_tokens": request.max_output_tokens,
        "temperature": request.temperature,
        "stream": False,
    }
    if request.structured_output is not None:
        payload["response_format"] = {
            "type": "json_schema",
            "json_schema": {"schema": request.structured_output.schema()},
        }
    body = json.dumps(payload, ensure_ascii=True, separators=(",", ":")).encode("utf-8")
    http_request = urllib.request.Request(url, data=body, method="POST", headers=headers)
    client = opener or urllib.request.build_opener(_NoRedirect())
    started = time.monotonic()
    try:
        with client.open(http_request, timeout=request.timeout_seconds) as response:
            content_length = response.headers.get("Content-Length")
            if content_length:
                try:
                    if int(content_length) > MAX_RESPONSE_BYTES:
                        raise ServiceError("PROVIDER_RESPONSE_TOO_LARGE", "The local provider response exceeded the byte limit.")
                except ValueError:
                    pass
            raw = response.read(MAX_RESPONSE_BYTES + 1)
            if len(raw) > MAX_RESPONSE_BYTES:
                raise ServiceError("PROVIDER_RESPONSE_TOO_LARGE", "The local provider response exceeded the byte limit.")
    except ServiceError:
        raise
    except urllib.error.HTTPError as exc:
        codes = {
            400: ("PROVIDER_BAD_REQUEST", "The local provider rejected the request."),
            401: ("PROVIDER_AUTH_FAILED", "The local provider rejected authentication."),
            403: ("PROVIDER_AUTH_FAILED", "The local provider rejected authentication."),
            429: ("PROVIDER_RATE_LIMITED", "The local provider rate-limited the request."),
        }
        code, message = codes.get(exc.code, ("PROVIDER_HTTP_ERROR", "The local provider request failed."))
        raise ServiceError(code, message) from None
    except (TimeoutError, socket.timeout):
        raise ServiceError("PROVIDER_TIMEOUT", "The local provider request timed out.") from None
    except (urllib.error.URLError, ConnectionError, OSError):
        raise ServiceError("PROVIDER_UNAVAILABLE", "The local provider is unavailable.") from None
    return _decode_result(raw, request.model, origin, (time.monotonic() - started) * 1000)
