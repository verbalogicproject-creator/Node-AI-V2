#!/usr/bin/env python3
"""Evaluate project-owned graph files with node-ai retrieval configurations."""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

DEFAULT_PROJECT_ROOT = Path(os.environ.get("PROJECT_GRAPH_ROOT", Path.cwd()))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from miner_retriever import MinerRetriever  # noqa: E402

KG_DIR = DEFAULT_PROJECT_ROOT / "kg"
RESULTS_DB = Path(os.environ.get(
    "NODE_AI_RESULTS_DB",
    Path(__file__).resolve().parents[2] / "kgs" / "miner_results.db",
))
DOMAIN_FILES = {
    "code-and-schema": "code-and-schema.db",
    "design-and-verification": "design-and-verification.db",
    "docs-and-bench": "docs-and-bench.db",
}
CONFIGS = {
    "bm25": dict(use_dense=False, use_graph=False, use_n2v=False, use_rerank=False),
    "structural": dict(use_dense=True, use_graph=False, use_n2v=False, use_rerank=False),
    "graph": dict(use_dense=False, use_graph=True, use_n2v=False, use_rerank=False),
    "node2vec": dict(use_dense=False, use_graph=False, use_n2v=True, use_rerank=False),
    "full": dict(use_dense=True, use_graph=True, use_n2v=True, use_rerank=True),
}


def edge_exists(path: dict[str, str]) -> bool:
    db = KG_DIR / DOMAIN_FILES[path["domain"]]
    with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as conn:
        row = conn.execute(
            "SELECT 1 FROM edges WHERE source=? AND target=? AND edge_type=? LIMIT 1",
            (path["source"], path["target"], path["edgeType"]),
        ).fetchone()
    return row is not None


def evaluate_case(
    case: dict[str, Any],
    config_name: str,
    retrievers: dict[str, MinerRetriever],
    k: int,
    unsupported_confidence: float,
) -> dict[str, Any]:
    started = time.perf_counter()
    hits: list[dict[str, Any]] = []
    for domain in case["domains"]:
        domain_hits = retrievers[domain].query(
            case["query"], k=k, **CONFIGS[config_name]
        )
        hits.extend(
            {
                "domain": domain,
                "nodeId": hit.node_id,
                "rank": hit.rank + 1,
                "score": round(float(hit.score), 6),
                "name": hit.name,
                "type": hit.type or "",
                "description": hit.description or "",
                "evidence": sorted({item.source for item in hit.evidence}),
            }
            for hit in domain_hits
        )
    elapsed_ms = (time.perf_counter() - started) * 1000
    relevant = set(case.get("relevantNodeIds") or [])
    relevant_hits = [hit for hit in hits if hit["nodeId"] in relevant]
    best_rank = min((hit["rank"] for hit in relevant_hits), default=None)
    citation_needles = [value.lower() for value in case.get("citationContains", [])]
    citation_correct = None
    if citation_needles:
        citation_correct = any(
            any(
                needle in f'{hit["name"]} {hit["description"]}'.lower()
                for needle in citation_needles
            )
            for hit in relevant_hits
        )
    retrieved_ids = {hit["nodeId"] for hit in hits}
    paths = []
    for path in case.get("requiredPaths", []):
        stored = edge_exists(path)
        paths.append(
            {
                **path,
                "stored": stored,
                "endpointsRetrieved": path["source"] in retrieved_ids
                and path["target"] in retrieved_ids,
                "complete": stored
                and path["source"] in retrieved_ids
                and path["target"] in retrieved_ids,
            }
        )
    confident = [hit for hit in hits if hit["score"] > unsupported_confidence]
    return {
        "id": case["id"],
        "category": case["category"],
        "query": case["query"],
        "recalledAt5": bool(relevant_hits) if relevant else None,
        "reciprocalRank": 1 / best_rank if best_rank else 0,
        "citationCorrect": citation_correct,
        "requiredPaths": paths,
        "unsupportedConfidentHit": bool(case.get("unsupported") and confident),
        "latencyMs": round(elapsed_ms, 3),
        "hits": [
            {
                key: hit[key]
                for key in ("domain", "nodeId", "rank", "score", "name", "evidence")
            }
            for hit in hits
        ],
    }


def summarize(cases: list[dict[str, Any]]) -> dict[str, Any]:
    supported = [case for case in cases if case["recalledAt5"] is not None]
    cited = [case for case in cases if case["citationCorrect"] is not None]
    paths = [path for case in cases for path in case["requiredPaths"]]
    unsupported = [case for case in cases if case["category"] == "unsupported"]
    evidence_sources = sorted(
        {source for case in cases for hit in case["hits"] for source in hit["evidence"]}
    )
    by_category: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for case in cases:
        by_category[case["category"]].append(case)
    return {
        "recallAt5": round(sum(case["recalledAt5"] for case in supported) / len(supported), 4),
        "meanReciprocalRank": round(sum(case["reciprocalRank"] for case in supported) / len(supported), 4),
        "citationCorrectness": round(sum(case["citationCorrect"] for case in cited) / len(cited), 4) if cited else None,
        "requiredPathCompletion": round(sum(path["complete"] for path in paths) / len(paths), 4) if paths else None,
        "unsupportedConfidentRate": round(sum(case["unsupportedConfidentHit"] for case in unsupported) / len(unsupported), 4),
        "medianLatencyMs": round(sorted(case["latencyMs"] for case in cases)[len(cases) // 2], 3),
        "observedEvidenceSources": evidence_sources,
        "byCategory": {
            name: {
                "cases": len(group),
                "recallAt5": round(
                    sum(case["recalledAt5"] for case in group if case["recalledAt5"] is not None)
                    / max(1, sum(case["recalledAt5"] is not None for case in group)),
                    4,
                ),
            }
            for name, group in sorted(by_category.items())
        },
    }


def markdown(report: dict[str, Any]) -> str:
    lines = [
        "# KG retrieval evaluation",
        "",
        f"Fixture: `{report['fixtureVersion']}`. Graphs were queried read-only; no rebuild occurred.",
        "",
        "| Configuration | Recall@5 | MRR | Citation correctness | Path completion | Unsupported confident | Median latency |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for name, result in report["configurations"].items():
        summary = result["summary"]
        lines.append(
            f"| {name} | {summary['recallAt5']:.3f} | {summary['meanReciprocalRank']:.3f} | "
            f"{summary['citationCorrectness']:.3f} | {summary['requiredPathCompletion']:.3f} | "
            f"{summary['unsupportedConfidentRate']:.3f} | {summary['medianLatencyMs']:.1f} ms |"
        )
    lines.extend(["", "## Individual failures", ""])
    for name, result in report["configurations"].items():
        failures = [
            case
            for case in result["cases"]
            if case["recalledAt5"] is False
            or case["citationCorrect"] is False
            or any(not path["complete"] for path in case["requiredPaths"])
            or case["unsupportedConfidentHit"]
        ]
        lines.append(f"### {name}")
        lines.append("")
        if not failures:
            lines.append("No labeled failures.")
        else:
            for case in failures:
                reasons = []
                if case["recalledAt5"] is False:
                    reasons.append("relevant node absent")
                if case["citationCorrect"] is False:
                    reasons.append("citation support absent")
                if any(not path["complete"] for path in case["requiredPaths"]):
                    reasons.append("required path incomplete")
                if case["unsupportedConfidentHit"]:
                    reasons.append("confident unsupported hit")
                lines.append(f"- `{case['id']}`: {', '.join(reasons)}")
        lines.append("")
    return "\n".join(lines)


def _count_rows(path: Path, table: str) -> int:
    with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as connection:
        return int(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])


def main() -> None:
    global KG_DIR, RESULTS_DB
    parser = argparse.ArgumentParser()
    parser.add_argument("--project-root", default=str(DEFAULT_PROJECT_ROOT))
    parser.add_argument("--kg-dir")
    parser.add_argument("--results-db", default=str(RESULTS_DB))
    parser.add_argument("--fixture", required=True)
    parser.add_argument("--json", dest="json_path")
    parser.add_argument("--markdown", dest="markdown_path")
    parser.add_argument("--configs", nargs="+", choices=CONFIGS, default=list(CONFIGS))
    args = parser.parse_args()
    project_root = Path(args.project_root).resolve()
    KG_DIR = Path(args.kg_dir).resolve() if args.kg_dir else project_root / "kg"
    RESULTS_DB = Path(args.results_db).resolve()
    fixture = json.loads(Path(args.fixture).read_text())
    if not fixture.get("cases"):
        raise ValueError("KG retrieval fixture must contain at least one case")
    retrievers = {
        domain: MinerRetriever(
            str(KG_DIR / filename),
            results_db_path=str(RESULTS_DB),
            rerank_timeout=1.5,
        )
        for domain, filename in DOMAIN_FILES.items()
    }
    try:
        configurations = {}
        for config_name in args.configs:
            cases = [
                evaluate_case(
                    case,
                    config_name,
                    retrievers,
                    int(fixture["k"]),
                    float(fixture["unsupportedConfidence"]),
                )
                for case in fixture["cases"]
            ]
            configurations[config_name] = {"summary": summarize(cases), "cases": cases}
    finally:
        for retriever in retrievers.values():
            retriever.close()
    report = {
        "version": "studio-kg-eval-v1",
        "fixtureVersion": fixture["version"],
        "generatedAt": int(time.time()),
        "graphCounts": {
            "nodes": sum(_count_rows(KG_DIR / name, "nodes") for name in DOMAIN_FILES.values()),
            "edges": sum(_count_rows(KG_DIR / name, "edges") for name in DOMAIN_FILES.values()),
        },
        "configurations": configurations,
    }
    def output_path(value: str) -> Path:
        path = Path(value)
        return path if path.is_absolute() else project_root / path

    rendered_json = json.dumps(report, indent=2) + "\n"
    rendered_markdown = markdown(report) + "\n"
    if args.json_path:
        output_path(args.json_path).write_text(rendered_json)
    if args.markdown_path:
        output_path(args.markdown_path).write_text(rendered_markdown)
    if not args.json_path and not args.markdown_path:
        print(rendered_json, end="")
    else:
        print(rendered_markdown, end="")


if __name__ == "__main__":
    main()
