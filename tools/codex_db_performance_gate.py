#!/usr/bin/env python3
"""Validate before/after Codex retrieval receipts against a frozen performance contract."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

SCHEMA = "node-ai-codex-performance-gate-v1"
QUALITY_METRICS = (
    "recall_at_5",
    "critical_recall_at_5",
    "mrr",
    "citation_validity",
    "no_evidence_accuracy",
)


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _result_signature(report: dict) -> tuple:
    positives = tuple(
        (
            item["id"],
            tuple(item["returned_ids"]),
            tuple(item["returned_source_ids"]),
            item["first_relevant_rank"],
            item["citations_valid"],
        )
        for item in report["observations"]
    )
    negatives = tuple(
        (item["id"], tuple(item["returned_ids"]), item["passed"])
        for item in report["no_evidence_observations"]
    )
    return positives, negatives


def evaluate_gate(before: dict, after: dict, contract: dict, candidate: Path, fixture: Path) -> dict:
    if contract.get("schema_version") != SCHEMA:
        raise ValueError("unsupported Codex performance contract")
    expected_digest = contract["database_logical_digest"]
    expected_file_sha = contract["candidate_file_sha256"]
    expected_fixture_sha = contract["fixture_sha256"]
    latency = after["metrics"]["latency_ms"]
    ceilings = contract["latency_ms"]
    checks = {
        "database_digest_preserved": before["database_digest"] == after["database_digest"] == expected_digest,
        "candidate_file_sha256_matches": _sha256(candidate) == expected_file_sha,
        "fixture_sha256_matches": _sha256(fixture) == expected_fixture_sha,
        "retrieval_recipe_preserved": before["retrieval_recipes_observed"] == after["retrieval_recipes_observed"],
        "results_identical": _result_signature(before) == _result_signature(after),
        "quality_metrics_identical": all(before["metrics"][name] == after["metrics"][name] for name in QUALITY_METRICS),
        "quality_thresholds_pass": after["quality_passed"] is True and all(after["threshold_results"].values()),
        "mean_latency_pass": latency["mean"] <= ceilings["mean_max"],
        "p95_latency_pass": latency["p95"] <= ceilings["p95_max"],
        "max_latency_pass": latency["max"] <= ceilings["max_max"],
        "mean_latency_improved": latency["mean"] < before["metrics"]["latency_ms"]["mean"],
    }
    return {
        "schema_version": "node-ai-codex-performance-result-v1",
        "passed": all(checks.values()),
        "checks": checks,
        "before_latency_ms": before["metrics"]["latency_ms"],
        "after_latency_ms": latency,
        "latency_ms": ceilings,
        "database_logical_digest": expected_digest,
        "candidate_file_sha256": expected_file_sha,
        "fixture_sha256": expected_fixture_sha,
        "proof_limit": "Device-local frozen-cohort comparison; it does not establish performance on other hardware, corpora, or retrieval profiles.",
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", type=Path, required=True)
    parser.add_argument("--after", type=Path, required=True)
    parser.add_argument("--contract", type=Path, required=True)
    parser.add_argument("--candidate-db", type=Path, required=True)
    parser.add_argument("--fixture", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    try:
        result = evaluate_gate(
            _load(args.before), _load(args.after), _load(args.contract),
            args.candidate_db, args.fixture,
        )
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        parser.error(str(exc))
    payload = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.write_text(payload, encoding="utf-8")
    print(payload, end="")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
