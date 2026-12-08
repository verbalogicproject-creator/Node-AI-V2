import hashlib

from tools import codex_db_performance_gate


def _report(latency):
    return {
        "database_digest": "a" * 64,
        "retrieval_recipes_observed": ["recipe-v1"],
        "quality_passed": True,
        "threshold_results": {"one": True},
        "metrics": {
            "recall_at_5": 1.0,
            "critical_recall_at_5": 1.0,
            "mrr": 0.8,
            "citation_validity": 1.0,
            "no_evidence_accuracy": 1.0,
            "latency_ms": latency,
        },
        "observations": [{
            "id": "q1", "returned_ids": ["n1"], "returned_source_ids": ["s1"],
            "first_relevant_rank": 1, "citations_valid": True,
        }],
        "no_evidence_observations": [{"id": "n1", "returned_ids": [], "passed": True}],
    }


def test_performance_gate_binds_candidate_and_preserves_results(tmp_path):
    candidate = tmp_path / "candidate.db"
    fixture = tmp_path / "fixture.json"
    candidate.write_bytes(b"candidate")
    fixture.write_bytes(b"fixture")
    contract = {
        "schema_version": codex_db_performance_gate.SCHEMA,
        "database_logical_digest": "a" * 64,
        "candidate_file_sha256": hashlib.sha256(b"candidate").hexdigest(),
        "fixture_sha256": hashlib.sha256(b"fixture").hexdigest(),
        "latency_ms": {"mean_max": 300, "p95_max": 400, "max_max": 500},
    }
    result = codex_db_performance_gate.evaluate_gate(
        _report({"mean": 400, "p95": 450, "max": 480}),
        _report({"mean": 40, "p95": 60, "max": 90}),
        contract, candidate, fixture,
    )
    assert result["passed"] is True
    assert all(result["checks"].values())
