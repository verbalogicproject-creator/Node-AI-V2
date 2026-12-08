#!/usr/bin/env python3
"""
rag_answer_smoke — golden 3-query test for Phase F.

Fires three canonical queries against the full local RAG stack (retrieval +
rerank + LFM2-8B / Phi-4-mini generation), measures {retrieval_ms,
first_token_ms, total_ms, tokens, tok/sec}, and prints a table + a JSONL
result record per query.

Usage:
    python3 rag_answer_smoke.py [--kg unified-kg.db] [--endpoint URL]
"""
from __future__ import annotations
import os
import sys
import json
import time
import argparse
from typing import Dict, Any, List

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from miner_retriever import MinerRetriever  # noqa: E402
from rag_answer import generate, parse_routing_json, TASK_PRESETS  # noqa: E402


DEFAULT_KG = "/root/reasoning-graph/systems/eco-system/extra/kgs/unified-kg.db"

QUERIES: List[Dict[str, Any]] = [
    {
        "id": "Q1_answer_lfm",
        "query": "What is prompt caching?",
        "task": "answer",
        "model": "lfm-8b",
        "k": 10,
        "target_total_s": 35.0,
    },
    {
        "id": "Q2_routing_phi",
        "query": "Route: find the biggest gravity wells in unified-kg",
        "task": "routing",
        "model": "phi4-mini",
        "k": 6,
        "target_total_s": 15.0,
    },
    {
        "id": "Q3_synthesis_lfm",
        "query": "Explain the tradeoffs between prompt caching and speculative prompt caching",
        "task": "synthesis",
        "model": "lfm-8b",
        "k": 12,
        "target_total_s": 60.0,
    },
]


def run_one(kg: str, endpoint: str, spec: Dict[str, Any]) -> Dict[str, Any]:
    print("\n" + "=" * 78)
    print(f"[{spec['id']}]  task={spec['task']}  model={spec['model']}  k={spec['k']}")
    print(f"Q: {spec['query']}")
    print("-" * 78)

    retriever = MinerRetriever(kg)
    t_start = time.time()
    first_token_ms: float | None = None
    buf: List[str] = []
    tokens = 0

    try:
        stream = generate(
            spec["query"], kg,
            model=spec["model"], task=spec["task"], endpoint=endpoint,
            k=spec["k"], stream=True, retriever=retriever,
        )
        for chunk in stream:
            if first_token_ms is None:
                first_token_ms = (time.time() - t_start) * 1000
            buf.append(chunk)
            tokens += 1  # approximate — one delta = one token-ish
            sys.stdout.write(chunk)
            sys.stdout.flush()
    finally:
        try: retriever.close()
        except Exception: pass

    total_s = time.time() - t_start
    full_text = "".join(buf)
    tok_per_sec = (tokens / total_s) if total_s > 0 else 0.0

    result = {
        "id": spec["id"],
        "task": spec["task"],
        "model": spec["model"],
        "query": spec["query"],
        "k": spec["k"],
        "first_token_ms": round(first_token_ms, 1) if first_token_ms is not None else None,
        "total_s": round(total_s, 2),
        "target_total_s": spec["target_total_s"],
        "passed_latency": total_s <= spec["target_total_s"],
        "chunks": tokens,
        "response_chars": len(full_text),
        "chunks_per_sec": round(tok_per_sec, 2),
        "response_preview": full_text[:200].replace("\n", " "),
    }

    if spec["task"] == "routing":
        parsed = parse_routing_json(full_text)
        result["routing_parsed_ok"] = bool(parsed and isinstance(parsed.get("packs"), list))
        result["routing_packs"] = parsed.get("packs", [])

    print()
    print("-" * 78)
    print(f"first_token: {result['first_token_ms']}ms  |  total: {result['total_s']}s  "
          f"(target ≤{spec['target_total_s']}s: {'PASS' if result['passed_latency'] else 'FAIL'})")
    print(f"chunks: {result['chunks']}  chars: {result['response_chars']}  "
          f"~chunks/s: {result['chunks_per_sec']}")
    if spec["task"] == "routing":
        print(f"routing parsed: {result['routing_parsed_ok']}  packs: {result['routing_packs']}")
    return result


def main() -> int:
    ap = argparse.ArgumentParser(description="Phase F golden smoke test")
    ap.add_argument("--kg", default=DEFAULT_KG)
    ap.add_argument("--endpoint", default=None,
                    help="override LLM_ENDPOINT (default http://127.0.0.1:8090)")
    ap.add_argument("--out", default=None,
                    help="write JSONL results to this path")
    args = ap.parse_args()

    endpoint = args.endpoint or os.environ.get("LLM_ENDPOINT", "http://127.0.0.1:8090")
    if not os.path.exists(args.kg):
        print(f"ERROR: KG not found: {args.kg}", file=sys.stderr)
        return 2

    print(f"KG: {args.kg}")
    print(f"Endpoint: {endpoint}")

    results: List[Dict[str, Any]] = []
    t_all0 = time.time()
    for spec in QUERIES:
        try:
            r = run_one(args.kg, endpoint, spec)
            results.append(r)
        except Exception as e:
            results.append({"id": spec["id"], "error": f"{type(e).__name__}: {e}"})
            print(f"\n[{spec['id']}]  ERROR: {e}", file=sys.stderr)
    t_all = time.time() - t_all0

    print("\n" + "=" * 78)
    print("SUMMARY")
    print("=" * 78)
    print(f"{'ID':<20} {'task':<10} {'model':<11} {'first_tok_ms':>13} {'total_s':>9} {'pass':>6}")
    for r in results:
        if "error" in r:
            print(f"{r['id']:<20} ERROR: {r['error']}")
        else:
            print(f"{r['id']:<20} {r['task']:<10} {r['model']:<11} "
                  f"{str(r['first_token_ms']):>13} {r['total_s']:>9} "
                  f"{'PASS' if r['passed_latency'] else 'FAIL':>6}")
    passed = sum(1 for r in results if r.get("passed_latency"))
    print(f"\n{passed}/{len(results)} passed latency targets. Suite total: {t_all:.1f}s")

    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            for r in results:
                f.write(json.dumps(r, default=str) + "\n")
        print(f"Wrote: {args.out}")

    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
