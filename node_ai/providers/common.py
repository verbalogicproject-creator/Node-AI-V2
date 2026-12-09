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
import http.client
import os
import socket
import ssl
import threading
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


class _PooledHTTPResponse:
    """Context-managed wrapper around `http.client.HTTPResponse` that returns the socket to the pool."""

    def __init__(self, pool: "KeepAliveOpener", key: tuple[str, str, int], conn: http.client.HTTPConnection, resp: http.client.HTTPResponse):
        self._pool = pool
        self._key = key
        self._conn = conn
        self._resp = resp
        self.status = resp.status
        self.headers = resp.headers

    def read(self, amt: int | None = None) -> bytes:
        return self._resp.read(amt)

    def readline(self) -> bytes:
        return self._resp.readline()

    def __iter__(self):
        while True:
            line = self._resp.readline()
            if not line:
                break
            yield line

    def close(self) -> None:
        reusable = not self._resp.will_close and self._resp.isclosed()
        if reusable:
            self._pool._release(self._key, self._conn)
        else:
            try:
                self._conn.close()
            except Exception:
                pass

    def __enter__(self) -> "_PooledHTTPResponse":
        return self

    def __exit__(self, *args) -> bool:
        self.close()
        return False


class KeepAliveOpener:
    """Thread-safe persistent HTTP/HTTPS keep-alive opener (zero redirects, reuses warm TLS sockets)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._idle: dict[tuple[str, str, int], list[http.client.HTTPConnection]] = {}
        self._ssl_ctx = ssl.create_default_context()
        self.handlers = [NoRedirect()]

    def _acquire(self, key: tuple[str, str, int], timeout: float) -> http.client.HTTPConnection:
        with self._lock:
            bucket = self._idle.get(key)
            if bucket:
                conn = bucket.pop()
                conn.timeout = timeout
                return conn
        scheme, host, port = key
        if scheme == "https":
            return http.client.HTTPSConnection(host, port, timeout=timeout, context=self._ssl_ctx)
        return http.client.HTTPConnection(host, port, timeout=timeout)

    def _release(self, key: tuple[str, str, int], conn: http.client.HTTPConnection) -> None:
        with self._lock:
            bucket = self._idle.setdefault(key, [])
            if len(bucket) < 4:
                bucket.append(conn)
                return
        try:
            conn.close()
        except Exception:
            pass

    def open(self, request: urllib.request.Request, timeout: float = 45.0) -> _PooledHTTPResponse:
        parsed = urllib.parse.urlsplit(request.full_url)
        scheme = parsed.scheme.lower()
        host = parsed.hostname or ""
        port = parsed.port or (443 if scheme == "https" else 80)
        path = parsed.path or "/"
        if parsed.query:
            path = f"{path}?{parsed.query}"
        key = (scheme, host, port)
        method = request.get_method()
        headers = dict(request.header_items())
        headers.setdefault("Connection", "keep-alive")
        body = request.data

        last_exc: Exception | None = None
        for attempt in range(2):
            conn = self._acquire(key, timeout)
            try:
                conn.request(method, path, body=body, headers=headers)
                resp = conn.getresponse()
                if 300 <= resp.status < 400:
                    resp.read()
                    conn.close()
                    raise urllib.error.HTTPError(request.full_url, resp.status, resp.reason, resp.headers, None)
                if resp.status >= 400:
                    resp.read(4096)
                    reusable = not resp.will_close and resp.isclosed()
                    if reusable:
                        self._release(key, conn)
                    else:
                        conn.close()
                    raise urllib.error.HTTPError(request.full_url, resp.status, resp.reason, resp.headers, None)
                return _PooledHTTPResponse(self, key, conn, resp)
            except (http.client.RemoteDisconnected, http.client.CannotSendRequest, BrokenPipeError, ConnectionResetError) as exc:
                last_exc = exc
                try:
                    conn.close()
                except Exception:
                    pass
                if attempt == 0:
                    continue
                raise urllib.error.URLError(exc) from None
            except urllib.error.HTTPError:
                raise
            except (TimeoutError, socket.timeout):
                try:
                    conn.close()
                except Exception:
                    pass
                raise
            except Exception as exc:
                try:
                    conn.close()
                except Exception:
                    pass
                raise urllib.error.URLError(exc) from None
        raise urllib.error.URLError(last_exc or "connection failed")


_KEEPALIVE_OPENER = KeepAliveOpener()


def default_opener() -> KeepAliveOpener:
    return _KEEPALIVE_OPENER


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
