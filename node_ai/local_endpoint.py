"""Keyless loopback clients for the local embed/rerank services declared in
`runtime_registry.py`'s `rag-stack` lane, plus the reachability smoke gate that decides whether
a cascade expert should even attempt them.

Every function here is keyless by design, not by omission: `runtime_registry.py`'s `rag-stack`
lane (`~/models/*.sh`) issues no bearer token at all, verified directly -- the BGE reranker
answered a live request on 2026-09-15 with no Authorization header present. The safety boundary
is `_validated_loopback_url` below (loopback-only, http-only, no credentials in the URL), which
mirrors `generation._validated_endpoint`'s invariants; a remote provider cannot pass this check
regardless of what a caller does or doesn't supply, so "keyless" can never leak past loopback.

Wire contract for `rerank()` is taken from `tools/miner_retriever.py::_rerank`, the one proven,
already-working caller of this exact endpoint in this repository -- not invented here. `embed()`
follows the standard OpenAI-compatible `/v1/embeddings` shape llama-server implements, which has
no first-party reference call in this repo to verify against; see its own docstring for what
that does and doesn't cover.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
import math
import socket
import time
from typing import Any
import urllib.error
import urllib.parse
import urllib.request

from .contracts import ServiceError

MAX_RESPONSE_BYTES = 4_194_304  # embeddings/rerank batches run larger than one chat completion
_REACHABILITY_TIMEOUT_SECONDS = 2.0


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _validated_loopback_url(endpoint: str, suffix: str) -> tuple[str, str]:
    """Loopback-only origin validation, mirroring `generation._validated_endpoint`'s invariants
    exactly, generalized to an arbitrary path suffix (`/v1/embeddings`, `/v1/rerank`, `/v1/models`)
    instead of the chat-completions path that function hardcodes. Duplicated rather than
    refactored out of generation.py: that keeps this addition from touching the already-tested
    chat-completion path at all.
    """
    if not isinstance(endpoint, str) or not endpoint.strip():
        raise ServiceError("PROVIDER_NOT_CONFIGURED", "A local endpoint is required.", 2)
    try:
        parsed = urllib.parse.urlsplit(endpoint.strip())
        port = parsed.port
    except ValueError:
        raise ServiceError("PROVIDER_ENDPOINT_INVALID", "The local endpoint is invalid.", 2) from None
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
        raise ServiceError("PROVIDER_ENDPOINT_INVALID", "The local endpoint port is invalid.", 2)
    origin = urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, "", "", ""))
    base_path = parsed.path.rstrip("/")
    if base_path.endswith(suffix):
        url = origin + base_path
    else:
        url = origin + base_path + suffix
    return url, origin


def check_reachable(endpoint: str, *, timeout_seconds: float = _REACHABILITY_TIMEOUT_SECONDS, opener: Any | None = None) -> bool:
    """A minimal, side-effect-free liveness probe: GET {origin}/v1/models.

    Every llama-server-backed service in `runtime_registry.py`'s lanes implements this endpoint
    -- the loader's own launch output names it as the test command
    ("Test with: curl -s http://127.0.0.1:PORT/v1/models"), and it was verified reachable live
    on 2026-09-15. Never raises: any failure (unreachable, timeout, non-200, malformed endpoint)
    returns False. This is the gate an expert checks before attempting embed/rerank -- an
    unreachable endpoint means the expert abstains, never that it silently degrades output.
    """
    try:
        url, _ = _validated_loopback_url(endpoint, "/v1/models")
    except ServiceError:
        return False
    request = urllib.request.Request(url, method="GET", headers={"Accept": "application/json"})
    client = opener or urllib.request.build_opener(_NoRedirect())
    try:
        with client.open(request, timeout=timeout_seconds) as response:
            return 200 <= getattr(response, "status", 200) < 300
    except (urllib.error.URLError, ConnectionError, OSError, TimeoutError, socket.timeout):
        return False


def _post_json(url: str, payload: dict, *, timeout_seconds: float, opener: Any | None) -> dict:
    """Shared bounded POST + JSON decode, used by both embed() and rerank(). Raises ServiceError
    on every failure mode; callers that want graceful degradation (like the cascade experts)
    catch ServiceError at their own boundary, matching how `research_ledger`/`kg_domain_pack`
    degrade to an empty result rather than crash the cascade.
    """
    body = json.dumps(payload, ensure_ascii=True, separators=(",", ":")).encode("utf-8")
    request = urllib.request.Request(
        url, data=body, method="POST",
        headers={"Accept": "application/json", "Content-Type": "application/json"},
    )
    client = opener or urllib.request.build_opener(_NoRedirect())
    try:
        with client.open(request, timeout=timeout_seconds) as response:
            content_length = response.headers.get("Content-Length")
            if content_length:
                try:
                    if int(content_length) > MAX_RESPONSE_BYTES:
                        raise ServiceError("PROVIDER_RESPONSE_TOO_LARGE", "The local endpoint response exceeded the byte limit.")
                except ValueError:
                    pass
            raw = response.read(MAX_RESPONSE_BYTES + 1)
            if len(raw) > MAX_RESPONSE_BYTES:
                raise ServiceError("PROVIDER_RESPONSE_TOO_LARGE", "The local endpoint response exceeded the byte limit.")
    except ServiceError:
        raise
    except urllib.error.HTTPError as exc:
        codes = {
            400: ("PROVIDER_BAD_REQUEST", "The local endpoint rejected the request."),
            429: ("PROVIDER_RATE_LIMITED", "The local endpoint rate-limited the request."),
        }
        code, message = codes.get(exc.code, ("PROVIDER_HTTP_ERROR", "The local endpoint request failed."))
        raise ServiceError(code, message) from None
    except (TimeoutError, socket.timeout):
        raise ServiceError("PROVIDER_TIMEOUT", "The local endpoint request timed out.") from None
    except (urllib.error.URLError, ConnectionError, OSError):
        raise ServiceError("PROVIDER_UNAVAILABLE", "The local endpoint is unavailable.") from None
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise ServiceError("PROVIDER_RESPONSE_INVALID", "The local endpoint returned malformed JSON.") from None


@dataclass(frozen=True)
class RerankHit:
    index: int
    relevance_score: float  # raw logit, as BGE returns it -- callers apply their own calibration


@dataclass(frozen=True)
class RerankResult:
    model: str
    endpoint: str
    hits: tuple[RerankHit, ...]  # sorted by relevance_score desc, matching miner_retriever.py's convention
    schema_version: str = field(default="node-ai-rerank-result-v1", init=False)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def rerank(
    endpoint: str, *, query: str, documents: tuple[str, ...], model: str,
    top_n: int | None = None, timeout_seconds: float = 45.0, opener: Any | None = None,
) -> RerankResult:
    """POST to {endpoint}/v1/rerank. Wire shape verified against tools/miner_retriever.py's
    working caller: request {"query", "documents", "top_n"}, response {"results": [{"index",
    "relevance_score"}, ...]}. Malformed result entries (bad index, non-finite score, duplicate
    index) are skipped rather than raising -- mirrors miner_retriever.py's own resilience, since
    a reranker that returns one bad row alongside otherwise-good ones is a real, observed failure
    mode, not a hypothetical one.
    """
    if not isinstance(query, str) or not query.strip():
        raise ServiceError("INVALID_ARGUMENT", "rerank query must be non-empty text.", 2)
    if not documents:
        raise ServiceError("INVALID_ARGUMENT", "rerank requires at least one document.", 2)
    url, origin = _validated_loopback_url(endpoint, "/v1/rerank")
    payload = {"query": query, "documents": list(documents), "top_n": min(top_n or len(documents), len(documents))}
    data = _post_json(url, payload, timeout_seconds=timeout_seconds, opener=opener)
    results = data.get("results")
    hits = []
    seen_indexes = set()
    if isinstance(results, list):
        for item in results:
            if not isinstance(item, dict):
                continue
            index = item.get("index")
            if type(index) is not int or index < 0 or index >= len(documents) or index in seen_indexes:
                continue
            try:
                score = float(item.get("relevance_score", 0.0))
            except (TypeError, ValueError):
                continue
            if not math.isfinite(score):
                continue
            seen_indexes.add(index)
            hits.append(RerankHit(index, score))
    hits.sort(key=lambda item: -item.relevance_score)
    return RerankResult(model, origin, tuple(hits))


@dataclass(frozen=True)
class EmbedResult:
    model: str
    endpoint: str
    vectors: tuple[tuple[float, ...], ...]  # index-aligned with the input texts
    schema_version: str = field(default="node-ai-embed-result-v1", init=False)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def embed(
    endpoint: str, *, texts: tuple[str, ...], model: str,
    timeout_seconds: float = 45.0, opener: Any | None = None,
) -> EmbedResult:
    """POST to {endpoint}/v1/embeddings using the standard OpenAI-compatible shape llama-server
    implements: request {"model", "input"}, response {"data": [{"embedding", "index"}, ...]}.

    Proof limit, stated plainly rather than assumed away: this repo has no existing first-party
    caller of this endpoint to verify the wire shape against (rerank() above does; this doesn't).
    More importantly, EmbeddingGemma -- the model `runtime_registry.py` declares on this
    endpoint -- requires task-specific prompt prefixes the server cannot inject
    (`client_prefix_required=True` there). Only the query-side prefix is documented anywhere on
    this device ("task: search result | query: ", per `~/models/CLAUDE.md`); no first-party
    source here states the document-side prefix. This function does not add any prefix -- `texts`
    is sent exactly as given -- so getting embedding quality right is the caller's
    responsibility, not something this transport layer silently gets right or wrong on its own.
    Not yet wired into any cascade for exactly this reason; see docs/providers/LOCAL-ENDPOINT.md.
    """
    if not texts:
        raise ServiceError("INVALID_ARGUMENT", "embed requires at least one text.", 2)
    url, origin = _validated_loopback_url(endpoint, "/v1/embeddings")
    payload = {"model": model, "input": list(texts)}
    data = _post_json(url, payload, timeout_seconds=timeout_seconds, opener=opener)
    rows = data.get("data")
    if not isinstance(rows, list):
        raise ServiceError("PROVIDER_RESPONSE_INVALID", "The embedding endpoint returned no data array.")
    by_index: dict[int, tuple[float, ...]] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        index = row.get("index")
        vector = row.get("embedding")
        if type(index) is not int or not isinstance(vector, list):
            continue
        try:
            coerced = tuple(float(value) for value in vector)
        except (TypeError, ValueError):
            continue
        if all(math.isfinite(value) for value in coerced):
            by_index[index] = coerced
    if len(by_index) != len(texts) or set(by_index) != set(range(len(texts))):
        raise ServiceError("PROVIDER_RESPONSE_INVALID", "The embedding endpoint returned an incomplete or misindexed batch.")
    return EmbedResult(model, origin, tuple(by_index[index] for index in range(len(texts))))
