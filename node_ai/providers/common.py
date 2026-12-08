"""Shared, injectable HTTP transport and capability contract for remote adapters.

This generalizes the pattern already proven in ``node_ai.generation.generate_local``
(bounded urllib request, no redirects, response-size cap, stable ``ServiceError``
codes) so each remote provider adapter is a thin, provider-specific mapping
around one shared, testable transport. No adapter built on this module may
contact the network at import time, construction time, or during configuration
inspection — only when a caller explicitly executes a request.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import os
import socket
import time
from typing import Any
import urllib.error
import urllib.parse
import urllib.request

from ..contracts import ServiceError


MAX_RESPONSE_BYTES = 1_048_576


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse redirects so a bearer credential never leaves the validated origin."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def default_opener() -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(NoRedirect())


def assert_exact_origin(url: str, expected_origin: str) -> None:
    """Refuse anything but an exact HTTPS origin match: no cross-origin retries,
    credentials-in-URL, or fragments/queries smuggled past the intended host."""
    parsed = urllib.parse.urlsplit(url)
    expected = urllib.parse.urlsplit(expected_origin)
    if (
        parsed.scheme != "https"
        or expected.scheme != "https"
        or parsed.hostname != expected.hostname
        or (parsed.port or 443) != (expected.port or 443)
        or parsed.username is not None
        or parsed.password is not None
    ):
        raise ServiceError(
            "PROVIDER_ENDPOINT_REFUSED",
            "Remote generation accepts only the exact validated HTTPS provider origin.",
            2,
        )


def read_env_secret(*names: str) -> str:
    """Read the first configured secret from the given env-var names, at call
    time only. These are the same names ``services.provider_status`` already
    presence-checks; this function is the separate, non-status-inspection path
    the handoff requires for actually loading a value."""
    for name in names:
        value = os.environ.get(name)
        if value:
            break
    else:
        raise ServiceError(
            "PROVIDER_NOT_CONFIGURED",
            "No configured API key was found for this provider.",
            2,
        )
    stripped = value.strip()
    if not stripped:
        raise ServiceError("PROVIDER_NOT_CONFIGURED", "The configured API key is empty.", 2)
    try:
        stripped.encode("ascii")
    except UnicodeEncodeError:
        raise ServiceError("PROVIDER_KEY_UNSAFE", "The configured API key must be ASCII.", 2) from None
    if any(character.isspace() for character in stripped):
        raise ServiceError("PROVIDER_KEY_UNSAFE", "The configured API key must not contain whitespace.", 2)
    return stripped


@dataclass(frozen=True)
class TransportResult:
    raw: bytes
    latency_ms: float


def execute_request(
    url: str,
    *,
    method: str = "POST",
    headers: dict[str, str],
    body: bytes,
    timeout_seconds: float,
    status_code_map: dict[int, tuple[str, str]] | None = None,
    opener: Any | None = None,
    max_response_bytes: int = MAX_RESPONSE_BYTES,
) -> TransportResult:
    """Execute one bounded, non-streaming, non-redirecting HTTP request.

    ``status_code_map`` lets each adapter supply its own HTTP-status meaning
    (providers disagree on which codes mean overloaded vs. rate-limited vs.
    bad request); unmapped codes fall back to a generic HTTP-error code.
    """
    request = urllib.request.Request(url, data=body, method=method, headers=headers)
    client = opener or default_opener()
    started = time.monotonic()
    try:
        with client.open(request, timeout=timeout_seconds) as response:
            content_length = response.headers.get("Content-Length")
            if content_length:
                try:
                    if int(content_length) > max_response_bytes:
                        raise ServiceError("PROVIDER_RESPONSE_TOO_LARGE", "The provider response exceeded the byte limit.")
                except ValueError:
                    pass
            raw = response.read(max_response_bytes + 1)
            if len(raw) > max_response_bytes:
                raise ServiceError("PROVIDER_RESPONSE_TOO_LARGE", "The provider response exceeded the byte limit.")
    except ServiceError:
        raise
    except urllib.error.HTTPError as exc:
        table = dict(status_code_map or {})
        code, message = table.get(exc.code, ("PROVIDER_HTTP_ERROR", "The provider request failed."))
        raise ServiceError(code, message) from None
    except (TimeoutError, socket.timeout):
        raise ServiceError("PROVIDER_TIMEOUT", "The provider request timed out.") from None
    except (urllib.error.URLError, ConnectionError, OSError):
        raise ServiceError("PROVIDER_UNAVAILABLE", "The provider is unavailable.") from None
    return TransportResult(raw, round((time.monotonic() - started) * 1000, 3))


@dataclass(frozen=True)
class ProviderCapabilities:
    """Machine-readable capability declaration. Declared/configured/verified
    are distinct states — never collapse "documented" into "observed"."""

    provider_id: str
    transport: str
    request_mode: str
    streaming_supported: str
    structured_output_supported: str
    tool_calling_supported: str
    cancellation_supported: str
    usage_accounting_fields: tuple[str, ...]
    declared_context_limit: int | None
    declared_output_limit: int | None
    authentication_configured: bool
    authentication_verified: bool
    live_request_attempted: bool
    live_request_succeeded: bool | None
    model_provenance: str
    model_qualified_by_node_ai: bool
    schema_version: str = field(default="node-ai-provider-capabilities-v1", init=False)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
