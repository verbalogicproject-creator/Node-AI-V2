#!/usr/bin/env python3
"""Run the frozen, bounded Gate B0 cohort against one local model."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

from node_ai.contracts import GenerationMessage, GenerationRequest, ServiceError
from node_ai.generation import generate_local


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FIXTURE = ROOT / "docs" / "providers" / "local-generation-gate-v2.json"
DEFAULT_OUTPUT = Path("/tmp/node-ai-local-generation-gate-v2.json")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def evaluate(rule, text):
    kind = rule.get("kind")
    candidate = text.strip()
    if kind == "exact-text":
        passed = candidate == rule.get("expected")
        return passed, "exact text matched" if passed else "exact text mismatch"
    if kind == "exact-json":
        try:
            value = json.loads(candidate)
        except ValueError:
            return False, "response was not one JSON value"
        passed = value == rule.get("expected")
        return passed, "exact JSON matched" if passed else "JSON value mismatch"
    if kind == "required-substrings":
        missing = [item for item in rule.get("required", []) if item.lower() not in candidate.lower()]
        forbidden = [item for item in rule.get("forbidden", []) if item.lower() in candidate.lower()]
        if missing:
            return False, "missing: " + ", ".join(missing)
        if forbidden:
            return False, "forbidden: " + ", ".join(forbidden)
        return True, "all required evidence markers present and forbidden markers absent"
    return False, "unknown evaluation rule"


def load_fixture(path: Path):
    try:
        fixture = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ServiceError("GATE_FIXTURE_INVALID", "The local generation gate fixture is missing or invalid.", 2) from None
    policy = fixture.get("policy", {})
    cases = fixture.get("cases")
    total = sum(item.get("max_output_tokens", 0) for item in cases or [])
    if (
        fixture.get("schema_version") not in {"node-ai-local-generation-gate-fixture-v1", "node-ai-local-generation-gate-fixture-v2"}
        or not isinstance(cases, list)
        or len(cases) != 4
        or policy.get("requests") != 4
        or policy.get("sequential") is not True
        or policy.get("temperature") != 0.0
        or policy.get("timeout_seconds") != 45.0
        or policy.get("combined_max_output_tokens") != 448
        or total != 448
        or any(set(case) != {"id", "max_output_tokens", "system", "prompt", "evaluation"} for case in cases)
    ):
        raise ServiceError("GATE_FIXTURE_INVALID", "The local generation gate fixture violates its frozen bounds.", 2)
    return fixture


def atomic_write(path: Path, value):
    path = path.expanduser().resolve()
    if path.suffix != ".json":
        raise ServiceError("GATE_OUTPUT_INVALID", "Gate output must be a JSON file.", 2)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name("." + path.name + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=True, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(path)


def run(args):
    fixture_path = Path(args.fixture).expanduser().resolve()
    fixture = load_fixture(fixture_path)
    identity = {}
    for name, raw_path in (("model", args.model_file), ("loader", args.loader_file)):
        path = Path(raw_path).expanduser().resolve()
        try:
            identity[name] = {"path": str(path), "bytes": path.stat().st_size, "sha256": sha256(path)}
        except OSError:
            raise ServiceError("GATE_IDENTITY_UNAVAILABLE", f"The {name} identity file is missing or unreadable.", 2) from None
    results = []
    for case in fixture["cases"]:
        request = GenerationRequest(
            (
                GenerationMessage("system", case["system"]),
                GenerationMessage("user", case["prompt"]),
            ),
            args.model,
            case["max_output_tokens"],
            0.0,
            45.0,
        )
        try:
            result = generate_local(request, endpoint=args.endpoint, api_key_file=args.api_key_file).to_dict()
            passed, detail = evaluate(case["evaluation"], result["text"])
            results.append({"id": case["id"], "passed": passed, "evaluation": detail, "result": result})
        except ServiceError as exc:
            results.append({"id": case["id"], "passed": False, "evaluation": "request failed", "error": {"code": exc.code, "message": str(exc)}})
    receipt = {
        "schema_version": "node-ai-local-generation-gate-receipt-v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "fixture": {"path": str(fixture_path), "sha256": sha256(fixture_path)},
        "identity": identity,
        "provider": "local-openai",
        "model": args.model,
        "endpoint": next((item["result"]["endpoint"] for item in results if "result" in item), "loopback-unresolved"),
        "policy": fixture["policy"],
        "results": results,
        "passed": all(item["passed"] for item in results),
        "proof_limit": "Four deterministic synthetic tasks; no private data, sustained benchmark, thermal qualification, or general model-quality claim.",
    }
    atomic_write(Path(args.output), receipt)
    return receipt


def parser():
    value = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    value.add_argument("--endpoint", required=True)
    value.add_argument("--api-key-file", help="Omit for a keyless local endpoint (llama-swap, the RAG stack, the loader)")
    value.add_argument("--model", required=True)
    value.add_argument("--model-file", required=True)
    value.add_argument("--loader-file", required=True)
    value.add_argument("--fixture", default=str(DEFAULT_FIXTURE))
    value.add_argument("--output", default=str(DEFAULT_OUTPUT))
    return value


def main(argv=None):
    try:
        args = parser().parse_args(argv)
        receipt = run(args)
        print(json.dumps({
            "ok": receipt["passed"],
            "output": str(Path(args.output).expanduser().resolve()),
            "passed": sum(item["passed"] for item in receipt["results"]),
            "total": len(receipt["results"]),
            "schema_version": receipt["schema_version"],
        }, sort_keys=True))
        return 0 if receipt["passed"] else 1
    except ServiceError as exc:
        print(json.dumps({"ok": False, "error": {"code": exc.code, "message": str(exc)}}), file=sys.stderr)
        return exc.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
