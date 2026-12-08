"""Offline tests for the miner_retrieval wrapper.

`retriever_factory=` replaces the real `tools.miner_retriever.MinerRetriever` entirely -- no
test here opens a real KG, needs `faiss`/`numpy`, or reaches the rerank endpoint. Every
degradation path (construction failure, query failure, missing fields) is exercised without any
of that running. This tests the wrapper's own bounding/normalization only -- it does not exercise
`tools/miner_retriever.py`'s internal fusion logic, which has no automated coverage of its own
(see `docs/providers/RESEARCH-LEDGER-CASCADE.md`'s miner-lookup section).
"""
from __future__ import annotations

from node_ai import miner_retrieval


class _FakeHit:
    def __init__(self, node_id, name, type_=None, score=1.0):
        self.node_id = node_id
        self.name = name
        self.type = type_
        self.score = score


class _FakeRetriever:
    def __init__(self, hits=(), *, query_raises=None):
        self._hits = hits
        self._query_raises = query_raises
        self.queries = []
        self.closed = False

    def query(self, text, k=8):
        self.queries.append((text, k))
        if self._query_raises is not None:
            raise self._query_raises
        return list(self._hits)

    def close(self):
        self.closed = True


def _factory(retriever):
    return lambda: retriever


def test_query_miner_normalizes_hits_and_closes_the_retriever():
    hit = _FakeHit("code:a.py", "a.py", "code_unit", 0.87)
    retriever = _FakeRetriever([hit])
    result = miner_retrieval.query_miner("prompt caching", retriever_factory=_factory(retriever))
    assert result == (miner_retrieval.MinerHit("code:a.py", "a.py", "code_unit", 0.87),)
    assert retriever.closed
    assert retriever.queries == [("prompt caching", 8)]


def test_query_miner_forwards_k():
    retriever = _FakeRetriever([])
    miner_retrieval.query_miner("term", k=3, retriever_factory=_factory(retriever))
    assert retriever.queries == [("term", 3)]


def test_query_miner_degrades_to_empty_on_blank_query():
    retriever = _FakeRetriever([_FakeHit("x", "x")])
    assert miner_retrieval.query_miner("   ", retriever_factory=_factory(retriever)) == ()
    assert not retriever.queries, "a blank query must never reach the retriever"


def test_query_miner_degrades_to_empty_when_construction_fails():
    def factory():
        raise RuntimeError("faiss not importable")

    assert miner_retrieval.query_miner("term", retriever_factory=factory) == ()


def test_query_miner_degrades_to_empty_when_query_raises_and_still_closes():
    retriever = _FakeRetriever([], query_raises=RuntimeError("boom"))
    assert miner_retrieval.query_miner("term", retriever_factory=_factory(retriever)) == ()
    assert retriever.closed


def test_query_miner_skips_hits_missing_required_fields():
    hits = [_FakeHit("code:a.py", None), _FakeHit(None, "no id"), _FakeHit("code:b.py", "b.py", score=0.5)]
    retriever = _FakeRetriever(hits)
    result = miner_retrieval.query_miner("term", retriever_factory=_factory(retriever))
    assert result == (miner_retrieval.MinerHit("code:b.py", "b.py", "", 0.5),)


def test_query_miner_truncates_an_oversized_query_rather_than_crashing():
    retriever = _FakeRetriever([])
    long_query = "x" * 10_000
    miner_retrieval.query_miner(long_query, retriever_factory=_factory(retriever))
    sent_text, _ = retriever.queries[0]
    assert len(sent_text) == miner_retrieval._MAX_QUERY_CHARS


def test_query_miner_defaults_to_a_real_retriever_bound_to_kg_path(monkeypatch):
    captured = {}

    class _Recorder(_FakeRetriever):
        pass

    def fake_default(kg_path):
        captured["kg_path"] = kg_path
        return _Recorder([])

    monkeypatch.setattr(miner_retrieval, "_default_retriever", fake_default)
    miner_retrieval.query_miner("term")
    assert captured["kg_path"] == miner_retrieval.KG_PATH
