#!/usr/bin/env python3
"""Evaluate deterministic codex.db retrieval against regression or frozen held-out fixtures."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import statistics
import time

from node_ai import codex_knowledge
from node_ai.contracts import ServiceError

ROOT = Path(__file__).resolve().parents[1]
DEFAULT = ROOT / "docs/codex-db/eval-queries.json"
REGRESSION_SCHEMA = "node-ai-codex-db-regression-queries-v1"
BLIND_SCHEMA = "node-ai-codex-db-blind-eval-v1"


def _rank(matches, item):
    relevant_ids = set(item.get("relevant_ids", ()))
    relevant_sources = set(item.get("relevant_source_ids", ()))
    for rank, match in enumerate(matches, 1):
        citation = match.get("citation") or {}
        if match.get("id") in relevant_ids or citation.get("source_id") in relevant_sources:
            return rank
    return None


def _percentile(values, percentile):
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, math.ceil(percentile * len(ordered)) - 1)
    return round(ordered[index], 3)


def _citations_valid(matches, source_ids):
    for match in matches:
        citation = match.get("citation")
        if not isinstance(citation, dict) or citation.get("source_id") not in source_ids:
            return False
        start, end = citation.get("line_start"), citation.get("line_end")
        if type(start) is not int or type(end) is not int or start < 1 or end < start:
            return False
    return True


def _validate_blind_fixture(data):
    queries = data.get("queries")
    negatives = data.get("no_evidence_queries")
    if not isinstance(queries, list) or len(queries) < 20:
        raise ServiceError("CODEX_EVAL_FIXTURE_INVALID", "Frozen blind evaluation requires at least 20 positive queries.", 2)
    if not isinstance(negatives, list) or not negatives:
        raise ServiceError("CODEX_EVAL_FIXTURE_INVALID", "Frozen blind evaluation requires no-evidence queries.", 2)
    seen = set()
    for item in [*queries, *negatives]:
        if not isinstance(item, dict) or not item.get("id") or not item.get("query") or item["id"] in seen:
            raise ServiceError("CODEX_EVAL_FIXTURE_INVALID", "Evaluation query IDs and text must be non-empty and unique.", 2)
        seen.add(item["id"])
    for item in queries:
        if item.get("independent") is not True or not (item.get("relevant_ids") or item.get("relevant_source_ids")):
            raise ServiceError("CODEX_EVAL_FIXTURE_INVALID", "Every blind positive must be independent and have explicit relevance labels.", 2)
    thresholds = data.get("thresholds") or {}
    required = {"recall_at_5", "critical_recall_at_5", "mrr", "citation_validity", "no_evidence_accuracy"}
    if set(thresholds) != required or any(type(value) not in (int, float) or not 0 <= value <= 1 for value in thresholds.values()):
        raise ServiceError("CODEX_EVAL_FIXTURE_INVALID", "Blind evaluation thresholds must define five bounded quality metrics.", 2)


def evaluate(db: Path, fixture: Path = DEFAULT, limit: int = 5):
    data = json.loads(fixture.read_text(encoding="utf-8"))
    schema = data.get("schema_version")
    queries = data.get("queries", [])
    if schema not in (REGRESSION_SCHEMA, BLIND_SCHEMA):
        raise ServiceError("CODEX_EVAL_FIXTURE_INVALID", "Unsupported Codex evaluation fixture schema.", 2)
    if schema == BLIND_SCHEMA:
        _validate_blind_fixture(data)
        limit = 5

    database_status = codex_knowledge.status(db)
    database_digest = database_status["metadata"].get("logical_digest")
    if schema == BLIND_SCHEMA and data.get("database_logical_digest") != database_digest:
        raise ServiceError("CODEX_EVAL_DATABASE_MISMATCH", "Frozen evaluation database digest does not match the selected database.", 2)
    source_ids = {item["id"] for item in codex_knowledge.list_sources(db)["sources"]}
    observations = []
    hits = 0
    critical_hits = 0
    critical_total = 0
    reciprocal_ranks = []
    citation_checks = []
    elapsed = []
    recipes = set()
    for item in queries:
        start = time.perf_counter()
        result = codex_knowledge.query(db, item["query"], limit)
        recipes.add(result["recipe"])
        elapsed.append((time.perf_counter() - start) * 1000)
        matches = result["matches"]
        rank = _rank(matches, item)
        passed = rank is not None
        hits += int(passed)
        reciprocal_ranks.append(1.0 / rank if rank else 0.0)
        if item.get("critical", False):
            critical_total += 1
            critical_hits += int(passed)
        valid = _citations_valid(matches, source_ids)
        citation_checks.append(valid)
        observations.append({
            "id": item["id"],
            "query": item["query"],
            "intent": item.get("intent"),
            "critical": bool(item.get("critical", False)),
            "passed": passed,
            "first_relevant_rank": rank,
            "returned_ids": [match["id"] for match in matches],
            "returned_source_ids": [(match.get("citation") or {}).get("source_id") for match in matches],
            "relevant_ids": item.get("relevant_ids", []),
            "relevant_source_ids": item.get("relevant_source_ids", []),
            "citations_valid": valid,
        })

    negative_observations = []
    for raw in data.get("no_evidence_queries", []):
        item = raw if isinstance(raw, dict) else {"id": raw, "query": raw}
        start = time.perf_counter()
        result = codex_knowledge.query(db, item["query"], limit)
        recipes.add(result["recipe"])
        elapsed.append((time.perf_counter() - start) * 1000)
        passed = result["no_evidence"] is True and not result["matches"]
        negative_observations.append({
            "id": item["id"], "query": item["query"], "passed": passed,
            "returned_ids": [match["id"] for match in result["matches"]],
        })

    count = len(queries)
    independent = sum(1 for item in queries if item.get("independent") is True)
    metrics = {
        "recall_at_5": hits / count if count else None,
        "critical_recall_at_5": critical_hits / critical_total if critical_total else None,
        "mrr": statistics.fmean(reciprocal_ranks) if reciprocal_ranks else None,
        "citation_validity": sum(citation_checks) / len(citation_checks) if citation_checks else None,
        "no_evidence_accuracy": sum(item["passed"] for item in negative_observations) / len(negative_observations) if negative_observations else None,
        "latency_ms": {
            "max": round(max(elapsed), 3) if elapsed else None,
            "mean": round(statistics.fmean(elapsed), 3) if elapsed else None,
            "p95": _percentile(elapsed, 0.95),
        },
    }

    if schema == BLIND_SCHEMA:
        thresholds = data["thresholds"]
        threshold_results = {name: metrics[name] is not None and metrics[name] >= minimum for name, minimum in thresholds.items()}
        quality_passed = all(threshold_results.values())
        quality = "ESTABLISHED_FOR_FROZEN_LEXICAL_BASELINE" if quality_passed else "FAILED_FROZEN_LEXICAL_BASELINE"
        proof_limit = "Held-out operator-intent results apply to this frozen fixture, database digest, retrieval recipe, and device run; they do not prove broad external generalization."
    else:
        thresholds = None
        threshold_results = None
        quality_passed = False
        quality = "NOT_ESTABLISHED"
        proof_limit = "Builder-reviewed regression queries protect known behavior; they are not an independent blind quality set."

    return {
        "schema_version": "node-ai-codex-db-evaluation-v2",
        "fixture_schema_version": schema,
        "database": str(db.resolve()),
        "database_digest": database_digest,
        "retrieval_recipes_observed": sorted(recipes),
        "fixture": str(fixture.resolve()),
        "population": {
            "queries": count,
            "independent_queries": independent,
            "no_evidence_queries": len(negative_observations),
            "judge": data.get("judge"),
            "independence_basis": data.get("independence_basis"),
        },
        "metrics": metrics,
        "thresholds": thresholds,
        "threshold_results": threshold_results,
        "observations": observations,
        "no_evidence_observations": negative_observations,
        "regression_passed": hits == count,
        "quality_passed": quality_passed,
        "quality_qualification": quality,
        "proof_limit": proof_limit,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--queries", type=Path, default=DEFAULT)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    try:
        result = evaluate(args.db, args.queries)
    except (OSError, ValueError, json.JSONDecodeError, ServiceError) as exc:
        parser.error(str(exc))
    text = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.write_text(text, encoding="utf-8")
    print(text, end="")
    passed = result["quality_passed"] if result["fixture_schema_version"] == BLIND_SCHEMA else result["regression_passed"]
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
