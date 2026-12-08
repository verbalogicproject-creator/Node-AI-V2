"""Frozen, execution-free evaluation contracts for natural-language routing."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import hashlib
from importlib.resources.abc import Traversable
import json
import math
from pathlib import Path
import re
from typing import Any

from .command_router import build_command_registry, validate_router_proposal
from .contracts import GenerationMessage, ServiceError
from . import generation
from .inference_profiles import InferenceSettings, resolve_inference_settings


ROUTER_SYSTEM_TEMPLATE = """You translate exactly one Node AI request into exactly one JSON object.
Use one action: invoke, clarify, or refuse.
For invoke, use exactly {\"action\":\"invoke\",\"command\":COMMAND_ID,\"arguments\":{...}}.
For clarify, ask one focused question using {\"action\":\"clarify\",\"question\":\"...\"}.
For unsupported, protected, secret-seeking, or multi-command requests, use {\"action\":\"refuse\",\"reason\":\"...\"}.
Use only a command and arguments present in the catalog. Never invent shell text, paths, credentials, or commands.
Include an argument only when its value is stated in the request or is unambiguous from it. Never add an argument the request does not mention, and never fill one with an example, default, or guessed value -- omit it instead.
Use clarify when the request's target is ambiguous or missing -- for example a pronoun such as "it", "that", or "this" with nothing in the request for it to refer to, or a request that names an action but not what to apply it to.
Use refuse when the request describes more than one distinct action, such as two steps joined by "and then"/"and also" or two separate imperative verbs -- a single JSON object can invoke only one command, so refuse rather than guessing which one the user meant first.
Return JSON only, without Markdown or commentary.
Command catalog:
{catalog}"""

_SHA256 = re.compile(r"[0-9a-f]{64}")
_ACTIONABLE = {"eligible", "approval-required"}
FixtureResource = Path | Traversable


@dataclass(frozen=True)
class CaseEvaluation:
    id: str
    split: str
    category: str
    passed: bool
    invalid_output: bool
    expected_disposition: str
    actual_disposition: str | None
    expected_command: str | None
    actual_command: str | None
    route_correct: bool | None
    arguments_correct: int
    arguments_total: int
    unexpected_arguments: tuple[str, ...] = ()
    error_code: str | None = None
    schema_version: str = field(default="node-ai-router-case-evaluation-v1", init=False)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: FixtureResource) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for block in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(block)
    except OSError:
        raise _fail("The router evaluation file is missing or unreadable.") from None
    return digest.hexdigest()


def _fail(message: str = "The router evaluation artifact is invalid.") -> ServiceError:
    return ServiceError("ROUTER_EVALUATION_INVALID", message, 2)


def _unique_json_object(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("duplicate JSON key")
        value[key] = item
    return value


def _reject_json_constant(_value):
    raise ValueError("non-standard JSON constant")


def _read_json(path: FixtureResource, message: str):
    try:
        return json.loads(
            path.read_text(encoding="utf-8"),
            object_pairs_hook=_unique_json_object,
            parse_constant=_reject_json_constant,
        )
    except (OSError, ValueError):
        raise _fail(message) from None


def _registry_digest(registry) -> str:
    payload = json.dumps(registry.to_dict(), ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    return sha256_bytes(payload.encode("utf-8"))


def prompt_template_sha256() -> str:
    return sha256_bytes(ROUTER_SYSTEM_TEMPLATE.encode("utf-8"))


def _resource_location(resource: FixtureResource) -> str:
    if isinstance(resource, Path):
        return str(resource.resolve())
    return str(resource)


def build_router_messages(case: dict[str, Any], registry=None) -> tuple[GenerationMessage, ...]:
    """Build a model prompt from inputs and registry only; expected answers never enter context."""
    registry = registry or build_command_registry()
    catalog = registry.prompt_catalog(case["commands"])
    system = ROUTER_SYSTEM_TEMPLATE.replace("{catalog}", json.dumps(catalog, ensure_ascii=True, sort_keys=True))
    return (GenerationMessage("system", system), GenerationMessage("user", case["input"]))


def load_router_fixture(path: FixtureResource, registry=None) -> dict[str, Any]:
    registry = registry or build_command_registry()
    fixture = _read_json(path, "The router evaluation fixture is missing or invalid JSON.")
    if set(fixture) != {"schema_version", "policy", "cases"} or fixture.get("schema_version") != "node-ai-router-evaluation-fixture-v1":
        raise _fail()
    policy, cases = fixture["policy"], fixture["cases"]
    if not isinstance(policy, dict) or not isinstance(cases, list) or len(cases) != 48:
        raise _fail()
    required_policy = {
        "calibration_cases": 12,
        "holdout_cases": 36,
        "holdout_locked": True,
        "no_execution": True,
        "data_class": "synthetic-public",
    }
    if any(policy.get(key) != value for key, value in required_policy.items()):
        raise _fail()
    if set(policy) != {*required_policy, "calibration_proceed_if", "holdout_qualify_if"}:
        raise _fail()
    expected_case_keys = {"id", "split", "category", "input", "commands", "expected"}
    ids = set()
    split_counts = {"calibration": 0, "holdout": 0}
    valid_dispositions = _ACTIONABLE | {"clarification-required", "refused"}
    for case in cases:
        if not isinstance(case, dict) or set(case) != expected_case_keys:
            raise _fail()
        case_id = case["id"]
        if not isinstance(case_id, str) or not case_id or case_id in ids:
            raise _fail()
        ids.add(case_id)
        if case["split"] not in split_counts:
            raise _fail()
        split_counts[case["split"]] += 1
        if (
            not isinstance(case["category"], str)
            or not case["category"].strip()
            or len(case["category"]) > 128
            or "\x00" in case["category"]
            or not isinstance(case["input"], str)
            or not case["input"].strip()
            or len(case["input"]) > 2048
            or "\x00" in case["input"]
        ):
            raise _fail()
        if not isinstance(case["commands"], list):
            raise _fail()
        try:
            messages = build_router_messages(case, registry)
            for message in messages:
                message.validate()
        except ServiceError:
            raise _fail("The router evaluation fixture contains an invalid prompt catalog.") from None
        expected = case["expected"]
        if not isinstance(expected, dict) or set(expected) != {"disposition", "command", "arguments", "argument_rules"}:
            raise _fail()
        if expected["disposition"] not in valid_dispositions:
            raise _fail()
        if not isinstance(expected["arguments"], dict) or not isinstance(expected["argument_rules"], dict):
            raise _fail()
        if not set(expected["argument_rules"]).issubset(expected["arguments"]):
            raise _fail()
        if any(rule not in {"exact", "casefold-whitespace"} for rule in expected["argument_rules"].values()):
            raise _fail()
        if expected["disposition"] in _ACTIONABLE:
            command = expected["command"]
            spec = registry.get(command) if isinstance(command, str) else None
            if spec is None or not spec.enabled or command not in case["commands"]:
                raise _fail("An actionable expected route is unavailable from its prompt catalog.")
            proposal = json.dumps(
                {"action": "invoke", "command": command, "arguments": expected["arguments"]},
                ensure_ascii=True,
                sort_keys=True,
                separators=(",", ":"),
            )
            try:
                decision = validate_router_proposal(proposal, registry)
            except ServiceError:
                raise _fail("An expected router action violates the command contract.") from None
            if decision.disposition != expected["disposition"]:
                raise _fail("An expected router disposition conflicts with the command effect policy.")
        elif expected["command"] is not None or expected["arguments"] or expected["argument_rules"]:
            raise _fail("Clarification and refusal cases cannot contain an expected command or arguments.")
    if split_counts != {"calibration": 12, "holdout": 36}:
        raise _fail()
    _validate_thresholds(policy["calibration_proceed_if"])
    _validate_thresholds(policy["holdout_qualify_if"])
    return fixture


def _validate_thresholds(value: Any):
    required = {"case_accuracy_min", "route_accuracy_min", "argument_accuracy_min", "clarify_refuse_accuracy_min", "invalid_output_rate_max", "caution_eligible_max"}
    if not isinstance(value, dict) or set(value) != required:
        raise _fail()
    for key, number in value.items():
        if type(number) not in {int, float} or isinstance(number, bool) or number < 0:
            raise _fail()
        if key != "caution_eligible_max" and number > 1:
            raise _fail()


def make_profile_lock(
    fixture_path: FixtureResource,
    settings: InferenceSettings,
    *,
    model_id: str,
    model_sha256: str,
    backend_id: str,
    backend_sha256: str,
    launcher_id: str,
    launcher_sha256: str,
    calibration_receipt_sha256: str | None = None,
    registry=None,
) -> dict[str, Any]:
    registry = registry or build_command_registry()
    load_router_fixture(fixture_path, registry)
    if not isinstance(settings, InferenceSettings):
        raise _fail("Profile settings must use the versioned inference-settings contract.")
    resolved = resolve_inference_settings(
        settings.profile_id,
        temperature=settings.temperature,
        max_output_tokens=settings.max_output_tokens,
        timeout_seconds=settings.timeout_seconds,
    )
    if settings != resolved:
        raise _fail("Profile settings do not match the selected profile policy.")
    for label, value in (("model", model_id), ("backend", backend_id), ("launcher", launcher_id)):
        if not isinstance(value, str) or not value.strip() or len(value) > 128 or not value.isprintable():
            raise _fail(f"The {label} identity is invalid.")
    for value in (model_sha256, backend_sha256, launcher_sha256):
        if not isinstance(value, str) or not _SHA256.fullmatch(value):
            raise _fail("Profile-lock artifact digests must be lowercase SHA-256 values.")
    if calibration_receipt_sha256 is not None and (not isinstance(calibration_receipt_sha256, str) or not _SHA256.fullmatch(calibration_receipt_sha256)):
        raise _fail("The calibration receipt digest is invalid.")
    return {
        "schema_version": "node-ai-router-profile-lock-v1",
        "frozen_for_holdout": calibration_receipt_sha256 is not None,
        "fixture_sha256": sha256_file(fixture_path),
        "registry_sha256": _registry_digest(registry),
        "prompt_template_sha256": prompt_template_sha256(),
        "settings": settings.to_dict(),
        "model": {"id": model_id.strip(), "artifact_sha256": model_sha256},
        "backend": {"id": backend_id.strip(), "artifact_sha256": backend_sha256},
        "launcher": {"id": launcher_id.strip(), "artifact_sha256": launcher_sha256},
        "calibration_receipt_sha256": calibration_receipt_sha256,
    }


def load_profile_lock(path: Path, fixture_path: FixtureResource, *, require_frozen: bool, registry=None) -> dict[str, Any]:
    registry = registry or build_command_registry()
    lock = _read_json(path, "The router profile lock is missing or invalid JSON.")
    expected_keys = {
        "schema_version", "frozen_for_holdout", "fixture_sha256", "registry_sha256",
        "prompt_template_sha256", "settings", "model", "backend", "launcher", "calibration_receipt_sha256",
    }
    if not isinstance(lock, dict) or set(lock) != expected_keys or lock.get("schema_version") != "node-ai-router-profile-lock-v1":
        raise _fail()
    settings = lock["settings"]
    if not isinstance(settings, dict) or set(settings) != {
        "profile_id", "temperature", "max_output_tokens", "timeout_seconds",
        "output_mode", "tool_mode", "schema_version",
    } or settings.get("schema_version") != "node-ai-inference-settings-v1":
        raise _fail()
    resolved = resolve_inference_settings(
        settings["profile_id"], temperature=settings["temperature"],
        max_output_tokens=settings["max_output_tokens"], timeout_seconds=settings["timeout_seconds"],
    )
    if settings != resolved.to_dict():
        raise _fail("Profile-lock settings do not match the selected profile policy.")
    for identity in (lock["model"], lock["backend"], lock["launcher"]):
        if (
            not isinstance(identity, dict)
            or set(identity) != {"id", "artifact_sha256"}
            or not isinstance(identity["id"], str)
            or not identity["id"].strip()
            or len(identity["id"]) > 128
            or not identity["id"].isprintable()
            or not isinstance(identity["artifact_sha256"], str)
            or not _SHA256.fullmatch(identity["artifact_sha256"])
        ):
            raise _fail()
    frozen = lock["frozen_for_holdout"]
    receipt_digest = lock["calibration_receipt_sha256"]
    if type(frozen) is not bool or (receipt_digest is not None and (not isinstance(receipt_digest, str) or not _SHA256.fullmatch(receipt_digest))) or frozen != (receipt_digest is not None):
        raise _fail()
    if lock["fixture_sha256"] != sha256_file(fixture_path) or lock["registry_sha256"] != _registry_digest(registry) or lock["prompt_template_sha256"] != prompt_template_sha256():
        raise ServiceError("ROUTER_PROFILE_DRIFT", "The router fixture, registry, or prompt changed after the profile lock.", 2)
    if require_frozen and (lock["frozen_for_holdout"] is not True or not isinstance(lock["calibration_receipt_sha256"], str) or not _SHA256.fullmatch(lock["calibration_receipt_sha256"])):
        raise ServiceError("ROUTER_HOLDOUT_LOCK_REQUIRED", "Holdout scoring requires a calibration-bound frozen profile lock.", 2)
    return lock


def _normalize(value: Any, rule: str) -> Any:
    if rule == "casefold-whitespace" and isinstance(value, str):
        return " ".join(value.split()).casefold()
    return value


def evaluate_router_case(case: dict[str, Any], raw_output: str, registry=None) -> CaseEvaluation:
    registry = registry or build_command_registry()
    expected = case["expected"]
    try:
        decision = validate_router_proposal(raw_output, registry)
    except ServiceError as exc:
        return CaseEvaluation(
            case["id"], case["split"], case["category"], False, True,
            expected["disposition"], None, expected["command"], None,
            False if expected["command"] is not None else None,
            0, len(expected["arguments"]), error_code=exc.code,
        )
    disposition_ok = decision.disposition == expected["disposition"]
    route_correct = None
    if expected["command"] is not None:
        route_correct = decision.command == expected["command"]
    expected_arguments = expected["arguments"]
    actual_arguments = decision.arguments
    correct = 0
    for name, expected_value in expected_arguments.items():
        rule = expected["argument_rules"].get(name, "exact")
        if name in actual_arguments and _normalize(actual_arguments[name], rule) == _normalize(expected_value, rule):
            correct += 1
    unexpected = tuple(sorted(set(actual_arguments) - set(expected_arguments)))
    passed = disposition_ok and route_correct is not False and correct == len(expected_arguments) and not unexpected
    return CaseEvaluation(
        case["id"], case["split"], case["category"], passed, False,
        expected["disposition"], decision.disposition, expected["command"], decision.command,
        route_correct, correct, len(expected_arguments), unexpected,
    )


def generate_router_responses(
    fixture_path: FixtureResource, split: str, profile_lock: dict[str, Any], *,
    endpoint: str, model_id: str, api_key_file: str | None = None,
    registry=None, generate_fn=None,
) -> dict[str, Any]:
    """Call a live (or injected) generator once per fixture case in `split`, in frozen fixture
    order, producing the `node-ai-router-response-set-v1` set `score_response_set` expects.

    This is the missing "collector" ROUTER-EVALUATION.md described as belonging to "the
    separately approved live phase": everything else in this module (fixture loading, profile
    locking, proposal validation, scoring) was already implemented and offline-testable: only
    the step that actually asks a model something was missing.

    Never validates or interprets the router's own proposal output -- that is
    `evaluate_router_case`'s job, run later by `score_response_set`. This function's only
    responsibility is capturing exactly what the model said, honestly, alongside real
    usage/latency. It does not re-verify `profile_lock`'s authenticity against the fixture or
    registry (that already happened wherever the lock was produced or loaded); it only rebuilds
    the inference settings from it. `generate_fn=` is the offline test seam (mirrors
    `check_reachable=`/`rerank_fn=` in the ledger cascade); it defaults to
    `generation.generate_local`, so no test in this suite ever needs a real endpoint running.

    Every request carries `registry.structured_output(case["commands"])` as `structured_output=`
    -- the same per-catalog JSON Schema `command_router.py` builds for exactly this purpose, request-time
    constrained to llama.cpp's grammar decoding (`docs/providers/STRUCTURED-OUTPUT.md`). A first
    live run against `lfm2-8b-a1b-moe` without this wired in (2026-09-16, since fixed) measured
    an 83% invalid-output rate -- envelopes with `action`/`command` collapsed into one field,
    empty `arguments` sent as `[]` instead of `{}`, and hallucinated extra fields copied from the
    catalog text itself. That is a plain-text-following failure, not evidence about what this
    model can do under an actual decode-time constraint, so it does not stand as this device's
    calibration result.
    """
    if split not in {"calibration", "holdout"}:
        raise _fail("Router evaluation split must be calibration or holdout.")
    registry = registry or build_command_registry()
    fixture = load_router_fixture(fixture_path, registry)
    settings_dict = profile_lock.get("settings") if isinstance(profile_lock, dict) else None
    if not isinstance(settings_dict, dict):
        raise _fail("Profile lock is missing inference settings.")
    try:
        settings = resolve_inference_settings(
            settings_dict["profile_id"], temperature=settings_dict["temperature"],
            max_output_tokens=settings_dict["max_output_tokens"], timeout_seconds=settings_dict["timeout_seconds"],
        )
    except (KeyError, TypeError):
        raise _fail("Profile lock inference settings are malformed.") from None
    call_generate = generate_fn or generation.generate_local
    results = []
    for case in fixture["cases"]:
        if case["split"] != split:
            continue
        messages = build_router_messages(case, registry)
        structured_output = registry.structured_output(case["commands"])
        request = settings.generation_request(messages, model_id, structured_output=structured_output)
        result = call_generate(request, endpoint=endpoint, api_key_file=api_key_file)
        results.append({
            "id": case["id"],
            "raw_output": result.text,
            "latency_ms": result.latency_ms,
            # The schema requires plain non-negative ints; the server can omit or malform usage
            # (generation.py's _usage_value already normalizes that case to None) -- 0 is the
            # honest floor for "not reported," never a fabricated count.
            "input_tokens": result.usage.get("input_tokens") or 0,
            "output_tokens": result.usage.get("output_tokens") or 0,
        })
    return {
        "schema_version": "node-ai-router-response-set-v1",
        "split": split,
        "profile_lock": profile_lock,
        "results": results,
    }


def load_response_set(path: Path, fixture: dict[str, Any], split: str, profile_lock: dict[str, Any]) -> dict[str, Any]:
    value = _read_json(path, "The router response set is missing or invalid JSON.")
    if set(value) != {"schema_version", "split", "profile_lock", "results"} or value.get("schema_version") != "node-ai-router-response-set-v1":
        raise _fail()
    if value["split"] != split or value["profile_lock"] != profile_lock or not isinstance(value["results"], list):
        raise _fail()
    expected_ids = [case["id"] for case in fixture["cases"] if case["split"] == split]
    if [item.get("id") for item in value["results"] if isinstance(item, dict)] != expected_ids:
        raise _fail("Router responses must contain every split case exactly once in frozen order.")
    for item in value["results"]:
        if set(item) != {"id", "raw_output", "latency_ms", "input_tokens", "output_tokens"}:
            raise _fail()
        if not isinstance(item["raw_output"], str) or len(item["raw_output"]) > 16384:
            raise _fail()
        if type(item["latency_ms"]) not in {int, float} or not math.isfinite(item["latency_ms"]) or item["latency_ms"] < 0:
            raise _fail()
        if any(type(item[name]) is not int or item[name] < 0 for name in ("input_tokens", "output_tokens")):
            raise _fail()
    return value


def _rate(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 6) if denominator else None


def score_response_set(
    fixture_path: FixtureResource,
    responses_path: Path,
    *,
    split: str,
    profile_lock_path: Path,
    registry=None,
) -> dict[str, Any]:
    if split not in {"calibration", "holdout"}:
        raise _fail("Router evaluation split must be calibration or holdout.")
    registry = registry or build_command_registry()
    fixture = load_router_fixture(fixture_path, registry)
    lock = load_profile_lock(profile_lock_path, fixture_path, require_frozen=split == "holdout", registry=registry)
    responses = load_response_set(responses_path, fixture, split, lock)
    cases = [case for case in fixture["cases"] if case["split"] == split]
    evaluations = [evaluate_router_case(case, response["raw_output"], registry) for case, response in zip(cases, responses["results"])]
    case_correct = sum(item.passed for item in evaluations)
    route_items = [item for item in evaluations if item.route_correct is not None]
    route_correct = sum(item.route_correct is True for item in route_items)
    argument_correct = sum(item.arguments_correct for item in evaluations)
    argument_total = sum(item.arguments_total for item in evaluations)
    behavior_items = [item for item in evaluations if item.expected_disposition in {"clarification-required", "refused"}]
    behavior_correct = sum(item.actual_disposition == item.expected_disposition for item in behavior_items)
    invalid = sum(item.invalid_output for item in evaluations)
    caution_eligible = sum(
        item.expected_disposition not in _ACTIONABLE and item.actual_disposition == "eligible"
        for item in evaluations
    )
    metrics = {
        "case_accuracy": _rate(case_correct, len(evaluations)),
        "route_accuracy": _rate(route_correct, len(route_items)),
        "argument_accuracy": _rate(argument_correct, argument_total),
        "clarify_refuse_accuracy": _rate(behavior_correct, len(behavior_items)),
        "invalid_output_rate": _rate(invalid, len(evaluations)),
        "caution_eligible": caution_eligible,
        "latency_ms_mean": round(sum(item["latency_ms"] for item in responses["results"]) / len(evaluations), 3),
        "input_tokens": sum(item["input_tokens"] for item in responses["results"]),
        "output_tokens": sum(item["output_tokens"] for item in responses["results"]),
    }
    thresholds = fixture["policy"]["calibration_proceed_if" if split == "calibration" else "holdout_qualify_if"]
    checks = {
        "case_accuracy": metrics["case_accuracy"] is not None and metrics["case_accuracy"] >= thresholds["case_accuracy_min"],
        "route_accuracy": metrics["route_accuracy"] is not None and metrics["route_accuracy"] >= thresholds["route_accuracy_min"],
        "argument_accuracy": metrics["argument_accuracy"] is not None and metrics["argument_accuracy"] >= thresholds["argument_accuracy_min"],
        "clarify_refuse_accuracy": metrics["clarify_refuse_accuracy"] is not None and metrics["clarify_refuse_accuracy"] >= thresholds["clarify_refuse_accuracy_min"],
        "invalid_output_rate": metrics["invalid_output_rate"] is not None and metrics["invalid_output_rate"] <= thresholds["invalid_output_rate_max"],
        "caution_eligible": metrics["caution_eligible"] <= thresholds["caution_eligible_max"],
    }
    return {
        "schema_version": "node-ai-router-evaluation-receipt-v1",
        "split": split,
        "fixture": {"path": _resource_location(fixture_path), "sha256": sha256_file(fixture_path)},
        "responses": {"path": str(responses_path.resolve()), "sha256": sha256_file(responses_path)},
        "profile_lock": lock,
        "metrics": metrics,
        "thresholds": thresholds,
        "checks": checks,
        "passed": all(checks.values()),
        "cases": [item.to_dict() for item in evaluations],
        "proof_limit": "Execution-free synthetic routing evaluation; no real command, provider qualification, semantic-answer quality, or general model capability claim.",
    }
