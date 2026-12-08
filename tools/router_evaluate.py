#!/usr/bin/env python3
"""Create frozen router profile locks and score captured outputs without execution."""
from __future__ import annotations

import argparse
from importlib.resources import files
import json
from pathlib import Path
import sys

from node_ai.contracts import ServiceError
from node_ai.inference_profiles import resolve_inference_settings
from node_ai.router_evaluation import generate_router_responses, make_profile_lock, score_response_set


DEFAULT_FIXTURE_PARTS = ("assets", "evaluations", "router-evaluation-v1.json")


def packaged_fixture():
    resource = files("node_ai")
    for part in DEFAULT_FIXTURE_PARTS:
        resource = resource.joinpath(part)
    return resource


def atomic_write(path: Path, value):
    path = path.expanduser().resolve()
    if path.suffix != ".json":
        raise ServiceError("ROUTER_EVALUATION_OUTPUT_INVALID", "Router evaluation output must be a JSON file.", 2)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name("." + path.name + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=True, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(path)


def parser():
    value = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    actions = value.add_subparsers(dest="action", required=True)
    lock = actions.add_parser("lock", help="Bind one owner-selected profile and exact model/backend identities")
    lock.add_argument("--fixture", help="Override the packaged router fixture with a JSON file")
    lock.add_argument("--profile", required=True)
    lock.add_argument("--temperature", required=True, type=float)
    lock.add_argument("--max-output-tokens", required=True, type=int)
    lock.add_argument("--timeout-seconds", required=True, type=float)
    lock.add_argument("--model-id", required=True)
    lock.add_argument("--model-sha256", required=True)
    lock.add_argument("--backend-id", required=True)
    lock.add_argument("--backend-sha256", required=True)
    lock.add_argument("--launcher-id", required=True)
    lock.add_argument("--launcher-sha256", required=True)
    lock.add_argument("--calibration-receipt-sha256")
    lock.add_argument("--output", required=True)
    collect = actions.add_parser("collect", help="Call a live local model once per fixture case in one split, capturing raw output")
    collect.add_argument("--fixture", help="Override the packaged router fixture with a JSON file")
    collect.add_argument("--split", required=True, choices=("calibration", "holdout"))
    collect.add_argument("--profile-lock", required=True, help="Path to a lock produced by the 'lock' action")
    collect.add_argument("--endpoint", required=True)
    collect.add_argument("--api-key-file", help="Omit for a keyless local endpoint (llama-swap, the RAG stack)")
    collect.add_argument("--model-id", required=True)
    collect.add_argument("--output", required=True)
    score = actions.add_parser("score", help="Score a complete calibration or locked holdout response set")
    score.add_argument("--fixture", help="Override the packaged router fixture with a JSON file")
    score.add_argument("--split", required=True, choices=("calibration", "holdout"))
    score.add_argument("--responses", required=True)
    score.add_argument("--profile-lock", required=True)
    score.add_argument("--output", required=True)
    return value


def run(args):
    fixture = Path(args.fixture).expanduser().resolve() if args.fixture else packaged_fixture()
    if args.action == "lock":
        settings = resolve_inference_settings(
            args.profile,
            temperature=args.temperature,
            max_output_tokens=args.max_output_tokens,
            timeout_seconds=args.timeout_seconds,
        )
        result = make_profile_lock(
            fixture,
            settings,
            model_id=args.model_id,
            model_sha256=args.model_sha256,
            backend_id=args.backend_id,
            backend_sha256=args.backend_sha256,
            launcher_id=args.launcher_id,
            launcher_sha256=args.launcher_sha256,
            calibration_receipt_sha256=args.calibration_receipt_sha256,
        )
    elif args.action == "collect":
        profile_lock = json.loads(Path(args.profile_lock).expanduser().resolve().read_text(encoding="utf-8"))
        result = generate_router_responses(
            fixture,
            args.split,
            profile_lock,
            endpoint=args.endpoint,
            model_id=args.model_id,
            api_key_file=args.api_key_file,
        )
    else:
        result = score_response_set(
            fixture,
            Path(args.responses).expanduser().resolve(),
            split=args.split,
            profile_lock_path=Path(args.profile_lock).expanduser().resolve(),
        )
    output = Path(args.output).expanduser().resolve()
    atomic_write(output, result)
    return {"ok": True, "action": args.action, "output": str(output), "passed": result.get("passed")}


def main(argv=None):
    try:
        result = run(parser().parse_args(argv))
        print(json.dumps(result, sort_keys=True))
        return 0 if result.get("passed") is not False else 1
    except ServiceError as exc:
        print(json.dumps({"ok": False, "error": {"code": exc.code, "message": str(exc)}}, sort_keys=True), file=sys.stderr)
        return exc.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
