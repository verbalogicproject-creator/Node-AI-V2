import json

import pytest

from node_ai.contracts import ServiceError
from tools import codex_db_evaluate


def _fixture(path, positives=20):
    data = {
        "schema_version": codex_db_evaluate.BLIND_SCHEMA,
        "judge": "fixture",
        "independence_basis": "frozen before run",
        "database_logical_digest": "a" * 64,
        "thresholds": {
            "recall_at_5": 1.0,
            "critical_recall_at_5": 1.0,
            "mrr": 1.0,
            "citation_validity": 1.0,
            "no_evidence_accuracy": 1.0,
        },
        "queries": [
            {"id": f"q{index}", "query": f"question {index}", "relevant_source_ids": ["source:good"],
             "critical": index == 0, "independent": True}
            for index in range(positives)
        ],
        "no_evidence_queries": [{"id": "n1", "query": "unknown"}],
    }
    path.write_text(json.dumps(data))
    return path


def _patch_retrieval(monkeypatch):
    monkeypatch.setattr(codex_db_evaluate.codex_knowledge, "list_sources", lambda db: {"sources": [{"id": "source:good"}]})
    monkeypatch.setattr(codex_db_evaluate.codex_knowledge, "status", lambda db: {"metadata": {"logical_digest": "a" * 64}})

    def query(db, text, limit):
        if text == "unknown":
            return {"matches": [], "no_evidence": True, "recipe": "fixture-recipe"}
        return {"matches": [{"id": "record", "citation": {"source_id": "source:good", "line_start": 1, "line_end": 2}}], "no_evidence": False, "recipe": "fixture-recipe"}

    monkeypatch.setattr(codex_db_evaluate.codex_knowledge, "query", query)


def test_blind_evaluation_measures_thresholds_and_abstention(tmp_path, monkeypatch):
    _patch_retrieval(monkeypatch)
    fixture = _fixture(tmp_path / "blind.json")
    report = codex_db_evaluate.evaluate(tmp_path / "codex.db", fixture)
    assert report["quality_passed"] is True
    assert report["quality_qualification"] == "ESTABLISHED_FOR_FROZEN_LEXICAL_BASELINE"
    assert report["population"]["independent_queries"] == 20
    assert report["metrics"]["mrr"] == 1.0
    assert report["metrics"]["citation_validity"] == 1.0
    assert report["metrics"]["no_evidence_accuracy"] == 1.0
    assert report["retrieval_recipes_observed"] == ["fixture-recipe"]
    assert all(report["threshold_results"].values())


def test_blind_fixture_refuses_too_few_or_unlabeled_queries(tmp_path, monkeypatch):
    _patch_retrieval(monkeypatch)
    fixture = _fixture(tmp_path / "small.json", positives=19)
    with pytest.raises(ServiceError, match="at least 20"):
        codex_db_evaluate.evaluate(tmp_path / "codex.db", fixture)

    fixture = _fixture(tmp_path / "unlabeled.json")
    data = json.loads(fixture.read_text())
    data["queries"][0]["independent"] = False
    fixture.write_text(json.dumps(data))
    with pytest.raises(ServiceError, match="independent"):
        codex_db_evaluate.evaluate(tmp_path / "codex.db", fixture)
