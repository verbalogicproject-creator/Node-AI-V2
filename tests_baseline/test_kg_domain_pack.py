"""Offline tests for the two external graph-lookup domain packs.

`runner=` replaces `subprocess.run` entirely -- no test here spawns the real external tool
(`query-full-original-system.py` on `/storage/emulated/0`, or `eco-query.py` in the sibling
eco-system repo). Every degradation path (timeout, non-zero exit, oversized output, malformed
JSON, unknown pack) is exercised without any process actually running.
"""
from __future__ import annotations

import json
import subprocess

import pytest

from node_ai import kg_domain_pack


class _FakeCompleted:
    def __init__(self, returncode=0, stdout=""):
        self.returncode = returncode
        self.stdout = stdout


def _fake_runner(payload=None, *, returncode=0, stdout=None, raises=None):
    calls = []

    def runner(argv, **kwargs):
        calls.append((argv, kwargs))
        if raises is not None:
            raise raises
        text = stdout if stdout is not None else (json.dumps(payload) if payload is not None else "")
        return _FakeCompleted(returncode, text)

    runner.calls = calls
    return runner


def test_domain_packs_declares_both_packs_with_distinct_output_contracts():
    packs = {item.id: item for item in kg_domain_pack.domain_packs()}
    assert set(packs) == {"full_original_system", "eco_corpus_kg"}
    assert packs["full_original_system"].output_contract == "query-result-v1"
    assert packs["eco_corpus_kg"].output_contract == "bare-node-array"


def test_query_pack_normalizes_query_result_v1():
    payload = {
        "schema_version": "query-result/v1",
        "items": [{"id": "subsystem:nlke-app", "label": "NLKE-app", "kind": "subsystem", "score": 3.0}],
    }
    runner = _fake_runner(payload)
    hits = kg_domain_pack.query_pack("full_original_system", "NLKE", runner=runner)
    assert hits == (kg_domain_pack.GraphHit("subsystem:nlke-app", "NLKE-app", "subsystem", 3.0, "full_original_system"),)


def test_query_pack_normalizes_bare_node_array():
    payload = [{"node_id": "code:doc_embeddings.py", "name": "doc_embeddings.py", "node_type": "code_unit", "score": 0.6}]
    runner = _fake_runner(payload)
    hits = kg_domain_pack.query_pack("eco_corpus_kg", "embed", runner=runner)
    assert hits == (kg_domain_pack.GraphHit("code:doc_embeddings.py", "doc_embeddings.py", "code_unit", 0.6, "eco_corpus_kg"),)


def test_query_pack_passes_the_term_as_one_argv_element_not_through_a_shell():
    runner = _fake_runner([])
    kg_domain_pack.query_pack("eco_corpus_kg", "text with spaces; rm -rf /", runner=runner)
    argv, kwargs = runner.calls[0]
    assert "text with spaces; rm -rf /" in argv
    assert argv.count("text with spaces; rm -rf /") == 1
    assert "shell" not in kwargs or kwargs["shell"] is False


def test_query_pack_degrades_to_empty_on_unknown_pack():
    assert kg_domain_pack.query_pack("no-such-pack", "term") == ()


def test_query_pack_degrades_to_empty_on_blank_term():
    runner = _fake_runner([{"node_id": "x", "name": "x"}])
    assert kg_domain_pack.query_pack("eco_corpus_kg", "   ", runner=runner) == ()
    assert not runner.calls, "a blank term must never reach the subprocess"


def test_query_pack_degrades_to_empty_on_nonzero_exit():
    runner = _fake_runner(returncode=1, stdout=json.dumps([{"node_id": "x", "name": "x"}]))
    assert kg_domain_pack.query_pack("eco_corpus_kg", "term", runner=runner) == ()


def test_query_pack_degrades_to_empty_on_malformed_json():
    runner = _fake_runner(stdout="not json{{{")
    assert kg_domain_pack.query_pack("eco_corpus_kg", "term", runner=runner) == ()


def test_query_pack_degrades_to_empty_on_oversized_output():
    runner = _fake_runner(stdout=json.dumps([{"node_id": "x", "name": "x"}] * 200_000))
    assert kg_domain_pack.query_pack("eco_corpus_kg", "term", runner=runner) == ()


@pytest.mark.parametrize("raises", [
    subprocess.TimeoutExpired(cmd="eco-query.py", timeout=15),
    FileNotFoundError("python3 not found"),
    subprocess.SubprocessError("boom"),
])
def test_query_pack_degrades_to_empty_on_every_subprocess_failure_mode(raises):
    runner = _fake_runner(raises=raises)
    assert kg_domain_pack.query_pack("eco_corpus_kg", "term", runner=runner) == ()


def test_query_pack_skips_entries_missing_required_fields():
    # A malformed item (no node_id, or non-string label) must not crash normalization.
    payload = [{"node_id": "code:a.py"}, {"name": "no id"}, {"node_id": "code:b.py", "name": "b.py"}]
    runner = _fake_runner(payload)
    hits = kg_domain_pack.query_pack("eco_corpus_kg", "term", runner=runner)
    assert len(hits) == 1 and hits[0].node_id == "code:b.py"


def test_query_pack_coerces_a_non_numeric_score_to_none_rather_than_crashing():
    payload = {"items": [{"id": "x", "label": "x", "kind": "subsystem", "score": "not-a-number"}]}
    runner = _fake_runner(payload)
    hits = kg_domain_pack.query_pack("full_original_system", "term", runner=runner)
    assert hits[0].score is None
