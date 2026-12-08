"""Deterministic structured evidence-answer contract tests."""
from __future__ import annotations

import json

import pytest

from node_ai.contracts import ServiceError
from node_ai.evidence_answers import EvidenceAnswer, parse_evidence_answer


def supported(**changes):
    value = {"status": "supported", "claims": [{"text": "Loopback HTTP is used.", "citations": [2, 1]}]}
    value.update(changes)
    return json.dumps(value)


def test_supported_answer_normalizes_citations_and_renders_them_deterministically():
    answer = parse_evidence_answer(supported(), [1, 2])
    assert isinstance(answer, EvidenceAnswer)
    assert answer.to_dict() == {
        "status": "supported",
        "claims": ({"text": "Loopback HTTP is used.", "citations": (1, 2)},),
        "schema_version": "node-ai-evidence-answer-v1",
    }
    assert answer.render() == "- Loopback HTTP is used. [1][2]"


def test_insufficient_answer_has_one_fixed_rendering():
    answer = parse_evidence_answer('{"status":"insufficient","claims":[]}', [])
    assert answer.render() == "INSUFFICIENT_EVIDENCE"


@pytest.mark.parametrize("raw,citations", [
    ("", [1]),
    ("```json\n{}\n```", [1]),
    ('{"status":"supported","claims":[],"extra":1}', [1]),
    ('{"status":"unknown","claims":[]}', [1]),
    ('{"status":"insufficient","claims":[{"text":"x","citations":[1]}]}', [1]),
    ('{"status":"supported","claims":[]}', [1]),
    ('{"status":"supported","claims":[{"text":"x","citations":[]}]}' , [1]),
    ('{"status":"supported","claims":[{"text":"x [1]","citations":[1]}]}', [1]),
    ('{"status":"supported","claims":[{"text":"x","citations":[2]}]}', [1]),
    ('{"status":"supported","claims":[{"text":"x","citations":[1,1]}]}', [1]),
    ('{"status":"supported","claims":[{"text":"x","citations":[true]}]}', [1]),
    ('{"status":"supported","claims":[{"text":"x","citations":[1],"extra":1}]}', [1]),
    ('{"status":"supported","claims":[{"text":"x","citations":[1]}]}', [1, 1]),
    ('{"status":"supported","claims":[{"text":"x","citations":[1]}]}', [True]),
])
def test_invalid_answers_and_evidence_identifiers_are_rejected(raw, citations):
    with pytest.raises(ServiceError) as caught:
        parse_evidence_answer(raw, citations)
    assert caught.value.code == "EVIDENCE_ANSWER_INVALID"


def test_all_claim_and_payload_bounds_are_enforced():
    cases = [
        supported(claims=[{"text": "x" * 1001, "citations": [1]}]),
        supported(claims=[{"text": "x", "citations": list(range(1, 10))}]),
        supported(claims=[{"text": "x", "citations": [1]}] * 17),
        " " + supported() + " " * 32768,
    ]
    for raw in cases:
        with pytest.raises(ServiceError):
            parse_evidence_answer(raw, range(1, 10))
