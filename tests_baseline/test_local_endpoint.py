"""Offline tests for the keyless local embed/rerank clients and the reachability smoke gate.

`rerank()`'s wire shape is verified against `tools/miner_retriever.py::_rerank`, the one proven
caller of this exact endpoint in this repository. `embed()`'s shape is the standard
OpenAI-compatible convention llama-server implements; see its own docstring for the proof limit
this carries (no first-party reference call to verify against, and a document-side prompt-prefix
question this module deliberately does not answer).
"""
from __future__ import annotations

import json
import socket
import urllib.error

import pytest

from node_ai import local_endpoint
from node_ai.contracts import ServiceError


class FakeResponse:
    def __init__(self, payload: bytes, content_length: str | None = None, status: int = 200):
        self.payload = payload
        self.headers = {} if content_length is None else {"Content-Length": content_length}
        self.status = status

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


def rerank_payload(results):
    return json.dumps({"results": results}).encode()


def embed_payload(rows):
    return json.dumps({"data": rows}).encode()


# --- rerank() --------------------------------------------------------------------------------

def test_rerank_matches_the_proven_miner_retriever_wire_shape():
    opener = FakeOpener(FakeResponse(rerank_payload([{"index": 1, "relevance_score": 3.2}, {"index": 0, "relevance_score": -1.0}])))
    result = local_endpoint.rerank(
        "http://127.0.0.1:8144", query="widget parser", documents=("doc a", "doc b"),
        model="bge-reranker-v2-m3", opener=opener,
    )
    assert opener.request.full_url == "http://127.0.0.1:8144/v1/rerank"
    payload = json.loads(opener.request.data)
    assert payload == {"query": "widget parser", "documents": ["doc a", "doc b"], "top_n": 2}
    assert result.hits == (
        local_endpoint.RerankHit(1, 3.2),
        local_endpoint.RerankHit(0, -1.0),
    )
    assert result.endpoint == "http://127.0.0.1:8144"


def test_rerank_sorts_by_relevance_score_descending_regardless_of_response_order():
    opener = FakeOpener(FakeResponse(rerank_payload([
        {"index": 0, "relevance_score": -2.0}, {"index": 1, "relevance_score": 5.0}, {"index": 2, "relevance_score": 0.1},
    ])))
    result = local_endpoint.rerank(
        "http://127.0.0.1:8144", query="q", documents=("a", "b", "c"), model="m", opener=opener,
    )
    assert [hit.index for hit in result.hits] == [1, 2, 0]


def test_rerank_skips_malformed_result_rows_without_raising():
    opener = FakeOpener(FakeResponse(rerank_payload([
        {"index": 0, "relevance_score": 1.0},          # valid
        {"index": 99, "relevance_score": 1.0},          # out of range
        {"index": 0, "relevance_score": 2.0},           # duplicate index
        {"index": "1", "relevance_score": 1.0},         # non-int index
        {"index": 1, "relevance_score": "not-a-number"},  # unparseable score
        {"index": 1, "relevance_score": float("nan")},  # non-finite
        "not-a-dict",
    ])))
    result = local_endpoint.rerank(
        "http://127.0.0.1:8144", query="q", documents=("a", "b"), model="m", opener=opener,
    )
    assert result.hits == (local_endpoint.RerankHit(0, 1.0),)


def test_rerank_treats_a_malformed_results_array_as_zero_hits_not_an_error():
    opener = FakeOpener(FakeResponse(json.dumps({"results": "not-a-list"}).encode()))
    result = local_endpoint.rerank("http://127.0.0.1:8144", query="q", documents=("a",), model="m", opener=opener)
    assert result.hits == ()


def test_rerank_requires_a_nonempty_query_and_at_least_one_document():
    with pytest.raises(ServiceError) as caught:
        local_endpoint.rerank("http://127.0.0.1:8144", query="  ", documents=("a",), model="m")
    assert caught.value.code == "INVALID_ARGUMENT"
    with pytest.raises(ServiceError) as caught:
        local_endpoint.rerank("http://127.0.0.1:8144", query="q", documents=(), model="m")
    assert caught.value.code == "INVALID_ARGUMENT"


@pytest.mark.parametrize("endpoint", [
    "https://127.0.0.1:8144", "http://example.com:8144", "http://user:pass@localhost:8144",
])
def test_rerank_refuses_non_loopback_endpoints(endpoint):
    with pytest.raises(ServiceError) as caught:
        local_endpoint.rerank(endpoint, query="q", documents=("a",), model="m", opener=FakeOpener())
    assert caught.value.code == "PROVIDER_ENDPOINT_REFUSED"


def test_rerank_degrades_every_transport_failure_to_a_service_error_not_a_crash():
    for error in (
        urllib.error.URLError("refused"),
        TimeoutError(),
        socket.timeout(),
        ConnectionError(),
    ):
        with pytest.raises(ServiceError):
            local_endpoint.rerank(
                "http://127.0.0.1:8144", query="q", documents=("a",), model="m",
                opener=FakeOpener(error=error),
            )


# --- embed() -----------------------------------------------------------------------------------

def test_embed_sends_the_openai_compatible_shape_and_returns_index_aligned_vectors():
    opener = FakeOpener(FakeResponse(embed_payload([
        {"index": 1, "embedding": [0.5, 0.6]}, {"index": 0, "embedding": [0.1, 0.2]},
    ])))
    result = local_endpoint.embed(
        "http://127.0.0.1:8145", texts=("first", "second"), model="embeddinggemma-300m-q8", opener=opener,
    )
    assert opener.request.full_url == "http://127.0.0.1:8145/v1/embeddings"
    payload = json.loads(opener.request.data)
    assert payload == {"model": "embeddinggemma-300m-q8", "input": ["first", "second"]}
    assert result.vectors == ((0.1, 0.2), (0.5, 0.6))  # index-aligned, not response-order


def test_embed_refuses_an_incomplete_batch_rather_than_returning_a_short_result():
    opener = FakeOpener(FakeResponse(embed_payload([{"index": 0, "embedding": [0.1]}])))
    with pytest.raises(ServiceError) as caught:
        local_endpoint.embed("http://127.0.0.1:8145", texts=("a", "b"), model="m", opener=opener)
    assert caught.value.code == "PROVIDER_RESPONSE_INVALID"


def test_embed_refuses_a_non_finite_vector():
    opener = FakeOpener(FakeResponse(embed_payload([{"index": 0, "embedding": [float("inf"), 0.1]}])))
    with pytest.raises(ServiceError):
        local_endpoint.embed("http://127.0.0.1:8145", texts=("a",), model="m", opener=opener)


def test_embed_requires_at_least_one_text():
    with pytest.raises(ServiceError) as caught:
        local_endpoint.embed("http://127.0.0.1:8145", texts=(), model="m")
    assert caught.value.code == "INVALID_ARGUMENT"


def test_embed_does_not_inject_any_prompt_prefix():
    # Documented proof limit: this transport layer sends `texts` verbatim. Getting
    # EmbeddingGemma's task-prefix convention right is the caller's responsibility.
    opener = FakeOpener(FakeResponse(embed_payload([{"index": 0, "embedding": [0.0]}])))
    local_endpoint.embed("http://127.0.0.1:8145", texts=("raw query text",), model="m", opener=opener)
    payload = json.loads(opener.request.data)
    assert payload["input"] == ["raw query text"]


# --- check_reachable() --------------------------------------------------------------------------

def test_check_reachable_true_on_a_200_response():
    opener = FakeOpener(FakeResponse(b'{"data":[]}'))
    assert local_endpoint.check_reachable("http://127.0.0.1:8144", opener=opener) is True
    assert opener.request.full_url == "http://127.0.0.1:8144/v1/models"
    assert opener.request.get_method() == "GET"


@pytest.mark.parametrize("error", [
    urllib.error.URLError("connection refused"), TimeoutError(), socket.timeout(), ConnectionError(), OSError(),
])
def test_check_reachable_false_never_raises_on_every_failure_mode(error):
    assert local_endpoint.check_reachable("http://127.0.0.1:8144", opener=FakeOpener(error=error)) is False


def test_check_reachable_false_for_a_malformed_endpoint_rather_than_raising():
    assert local_endpoint.check_reachable("https://127.0.0.1:8144", opener=FakeOpener()) is False
    assert local_endpoint.check_reachable("not a url at all", opener=FakeOpener()) is False


def test_check_reachable_is_a_get_with_a_short_default_timeout():
    opener = FakeOpener(FakeResponse(b'{}'))
    local_endpoint.check_reachable("http://127.0.0.1:8144", opener=opener)
    assert opener.timeout == local_endpoint._REACHABILITY_TIMEOUT_SECONDS
    assert opener.timeout <= 5.0  # a liveness probe must never itself be slow to fail
