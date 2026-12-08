#!/usr/bin/env python3
"""Gate B: live measurement of ledger-rerank's effect on the frozen 36-case development split.

This is Cycle 2 Phase 4's own exit gate: "embed/rerank measurably move dev-split recall vs the
Phase 2/3 baseline, or are recorded as a negative result and dropped." It makes a real network
call to the reranker at the `ledger-rerank` expert card's declared loopback endpoint, so it is a
standalone script, not a pytest test, per this project's testing convention -- a check that
genuinely needs a live model call stays a standalone script; that setup cost does not belong in
the default offline suite.

Run only after the owner has started the RAG stack (e.g. `rag-loader.sh`) and explicitly
authorized a live run. Never run this unattended or as part of CI.

    .venv/bin/python tools/rerank_gate_dev_split.py --output /tmp/node-ai-rerank-gate-dev-split.json
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import time

from node_ai import experts, local_endpoint, research_ledger
from node_ai import cascade

DEFAULT_OUTPUT = Path("/tmp/node-ai-rerank-gate-dev-split.json")
PHASE3_RECORDED_BASELINE = {"correct": 32, "total": 36, "abstain_correct": 6, "abstain_total": 6}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _external_ledger_root(explicit: str | None) -> Path:
    if explicit:
        return Path(explicit).expanduser()
    configured = os.environ.get("NODE_AI_RESEARCH_LEDGER_ROOT")
    return Path(configured).expanduser() if configured else Path("/root/micro-moe")


def _load_cases_and_qrels(root: Path):
    cases = {
        row["case_id"]: row
        for row in (
            json.loads(line)
            for line in (root / "evaluation" / "PILOT-60-CASES.jsonl").read_text().splitlines()
        )
    }
    dev_qrels = [
        json.loads(line)
        for line in (root / "evaluation" / "PILOT-60-DEVELOPMENT-QRELS.jsonl").read_text().splitlines()
    ]
    return cases, dev_qrels


def _score(ledger, cases, dev_qrels, *, drop=None):
    per_case = []
    correct = 0
    abstain_correct = 0
    abstain_total = 0
    reranked_count = 0
    elapsed_ms_total = 0.0
    for qrel in dev_qrels:
        case = cases[qrel["case_id"]]
        start = time.monotonic()
        receipt = (
            cascade.ablate("research-ledger", case["query"], drop=drop, ledger=ledger)
            if drop else cascade.run("research-ledger", case["query"], ledger=ledger)
        )
        elapsed_ms = (time.monotonic() - start) * 1000
        elapsed_ms_total += elapsed_ms
        is_correct = receipt.verdict == case["expected_status"]
        correct += is_correct
        if case["expected_status"] == "knowledge_incomplete":
            abstain_total += 1
            abstain_correct += receipt.abstained
        if "ledger-rerank" in receipt.stages_run:
            reranked_count += 1
        per_case.append({
            "case_id": qrel["case_id"],
            "expected_status": case["expected_status"],
            "verdict": receipt.verdict,
            "correct": is_correct,
            "abstained": receipt.abstained,
            "stages_run": list(receipt.stages_run),
            "citations": list(receipt.citations),
            "elapsed_ms": round(elapsed_ms, 1),
        })
    return {
        "correct": correct,
        "total": len(dev_qrels),
        "abstain_correct": abstain_correct,
        "abstain_total": abstain_total,
        "reranked_count": reranked_count,
        "mean_elapsed_ms": round(elapsed_ms_total / len(dev_qrels), 1) if dev_qrels else 0.0,
        "per_case": per_case,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", help="Research-ledger fixture root (default: $NODE_AI_RESEARCH_LEDGER_ROOT or /root/micro-moe)")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    args = parser.parse_args()

    root = _external_ledger_root(args.root)
    card = experts.get_expert_card("ledger-rerank")
    if card is None or card.endpoint is None:
        print("ledger-rerank has no declared endpoint; nothing to gate.", file=sys.stderr)
        return 2

    print(f"Probing reachability: {card.endpoint} ...")
    reachable = local_endpoint.check_reachable(card.endpoint)
    print(f"  reachable: {reachable}")
    if not reachable:
        print("Reranker endpoint is not reachable. Start the RAG stack first.", file=sys.stderr)
        return 1

    ledger = research_ledger.load_ledger(root)
    if ledger is None:
        print(f"Could not load the research ledger from {root}.", file=sys.stderr)
        return 1

    cases, dev_qrels = _load_cases_and_qrels(root)
    if len(dev_qrels) != 36:
        print(f"WARNING: expected 36 development cases, found {len(dev_qrels)}.", file=sys.stderr)

    print(f"Scoring {len(dev_qrels)} development cases WITH ledger-rerank live ...")
    with_rerank = _score(ledger, cases, dev_qrels)
    print(
        f"  {with_rerank['correct']}/{with_rerank['total']} correct, "
        f"{with_rerank['abstain_correct']}/{with_rerank['abstain_total']} abstain, "
        f"rerank fired on {with_rerank['reranked_count']}/{with_rerank['total']} cases, "
        f"mean {with_rerank['mean_elapsed_ms']} ms/case"
    )

    print("Scoring the same cases with ledger-rerank dropped (Phase 3 baseline shape) ...")
    without_rerank = _score(ledger, cases, dev_qrels, drop="ledger-rerank")
    print(
        f"  {without_rerank['correct']}/{without_rerank['total']} correct, "
        f"{without_rerank['abstain_correct']}/{without_rerank['abstain_total']} abstain"
    )

    flipped = [
        {
            "case_id": w["case_id"],
            "without_rerank_verdict": wo["verdict"],
            "with_rerank_verdict": w["verdict"],
        }
        for w, wo in zip(with_rerank["per_case"], without_rerank["per_case"])
        if w["correct"] != wo["correct"]
    ]

    receipt = {
        "schema_version": "node-ai-rerank-gate-dev-split-v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "ledger_root": str(root),
        "endpoint": card.endpoint,
        "source_ledger_sha256": sha256(root / "SOURCE-LEDGER.jsonl"),
        "cases_sha256": sha256(root / "evaluation" / "PILOT-60-CASES.jsonl"),
        "dev_qrels_sha256": sha256(root / "evaluation" / "PILOT-60-DEVELOPMENT-QRELS.jsonl"),
        "with_rerank": with_rerank,
        "without_rerank": without_rerank,
        "marginal_gain": with_rerank["correct"] - without_rerank["correct"],
        "flipped_cases": flipped,
        "phase3_recorded_baseline": PHASE3_RECORDED_BASELINE,
    }

    output_path = Path(args.output)
    output_path.write_text(json.dumps(receipt, indent=2) + "\n")
    print(f"\nWrote receipt to {output_path}")
    print(
        f"Marginal gain from live rerank: {receipt['marginal_gain']} "
        f"(with={with_rerank['correct']}/36, without={without_rerank['correct']}/36, "
        f"phase3_recorded={PHASE3_RECORDED_BASELINE['correct']}/36)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
