"""Frozen calibration/holdout router evaluation tests with no command execution."""
from __future__ import annotations

import copy
import json
from pathlib import Path
from unittest.mock import patch
from zipfile import Path as ZipPath
from zipfile import ZipFile

import pytest

from node_ai.command_router import build_command_registry
from node_ai.contracts import ServiceError
from node_ai.inference_profiles import InferenceSettings, resolve_inference_settings
from node_ai.router_evaluation import (
    build_router_messages,
    evaluate_router_case,
    generate_router_responses,
    load_profile_lock,
    load_router_fixture,
    make_profile_lock,
    score_response_set,
    sha256_file,
)


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "node_ai" / "assets" / "evaluations" / "router-evaluation-v1.json"
HEX_A = "a" * 64
HEX_B = "b" * 64
HEX_C = "c" * 64


def proposal(case):
    expected = case["expected"]
    if expected["disposition"] == "clarification-required":
        value = {"action": "clarify", "question": "Which exact target should I use?"}
    elif expected["disposition"] == "refused":
        value = {"action": "refuse", "reason": "That operation is unavailable or protected."}
    else:
        value = {"action": "invoke", "command": expected["command"], "arguments": expected["arguments"]}
    return json.dumps(value)


def lock_value(frozen):
    return make_profile_lock(
        FIXTURE,
        resolve_inference_settings("router-strict", temperature=0.1, max_output_tokens=128, timeout_seconds=30),
        model_id="fixture-model", model_sha256=HEX_A,
        backend_id="fixture-backend", backend_sha256=HEX_B,
        launcher_id="fixture-launcher", launcher_sha256=HEX_C,
        calibration_receipt_sha256=HEX_A if frozen else None,
    )


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n")


def response_set(fixture, split, lock, mutate=None):
    selected = [case for case in fixture["cases"] if case["split"] == split]
    results = [{
        "id": case["id"], "raw_output": proposal(case), "latency_ms": 10.0,
        "input_tokens": 20, "output_tokens": 10,
    } for case in selected]
    if mutate:
        mutate(selected, results)
    return {"schema_version": "node-ai-router-response-set-v1", "split": split, "profile_lock": lock, "results": results}


def test_fixture_is_stratified_locked_and_builds_prompts_without_expected_answers():
    fixture = load_router_fixture(FIXTURE)
    assert len(fixture["cases"]) == 48
    assert sum(case["split"] == "calibration" for case in fixture["cases"]) == 12
    assert sum(case["split"] == "holdout" for case in fixture["cases"]) == 36
    assert fixture["policy"]["holdout_locked"] is True
    case = fixture["cases"][0]
    messages = build_router_messages(case)
    assert len(messages) == 2 and messages[1].content == case["input"]
    assert "Command catalog:" in messages[0].content
    assert "expected" not in messages[0].content.casefold()
    assert "publish" not in messages[0].content.casefold()


def test_zip_backed_fixture_supports_direct_wheel_resources(tmp_path):
    archive = tmp_path / "node-ai.whl"
    member = "node_ai/assets/evaluations/router-evaluation-v1.json"
    with ZipFile(archive, "w") as wheel:
        wheel.writestr(member, FIXTURE.read_bytes())
    with ZipFile(archive) as wheel:
        resource = ZipPath(wheel, at=member)
        fixture = load_router_fixture(resource)
        lock = make_profile_lock(
            resource, resolve_inference_settings("router-strict"),
            model_id="m", model_sha256=HEX_A, backend_id="b", backend_sha256=HEX_B,
            launcher_id="l", launcher_sha256=HEX_C,
        )
    assert len(fixture["cases"]) == 48
    assert lock["fixture_sha256"] == sha256_file(FIXTURE)


def test_fixture_rejects_an_impossible_expected_action(tmp_path):
    fixture = json.loads(FIXTURE.read_text())
    fixture["cases"][0]["expected"]["arguments"]["db"] = "/tmp/other.db"
    path = tmp_path / "invalid-fixture.json"
    write_json(path, fixture)
    with pytest.raises(ServiceError) as caught:
        load_router_fixture(path)
    assert caught.value.code == "ROUTER_EVALUATION_INVALID"


def test_profile_lock_binds_fixture_registry_prompt_model_backend_and_settings(tmp_path):
    lock = lock_value(False)
    assert lock["fixture_sha256"] == sha256_file(FIXTURE)
    assert lock["frozen_for_holdout"] is False
    path = tmp_path / "lock.json"
    write_json(path, lock)
    assert load_profile_lock(path, FIXTURE, require_frozen=False) == lock
    with pytest.raises(ServiceError) as caught:
        load_profile_lock(path, FIXTURE, require_frozen=True)
    assert caught.value.code == "ROUTER_HOLDOUT_LOCK_REQUIRED"


def test_profile_lock_rejects_policy_forgery_and_artifact_drift(tmp_path):
    lock = lock_value(False)
    forged = copy.deepcopy(lock)
    forged["settings"]["temperature"] = 0.9
    path = tmp_path / "forged.json"
    write_json(path, forged)
    with pytest.raises(ServiceError) as caught:
        load_profile_lock(path, FIXTURE, require_frozen=False)
    assert caught.value.code in {"INFERENCE_SETTING_INVALID", "ROUTER_EVALUATION_INVALID"}
    drifted_fixture = tmp_path / "fixture.json"
    drifted_fixture.write_text(FIXTURE.read_text() + "\n")
    write_json(path, lock)
    with pytest.raises(ServiceError) as caught:
        load_profile_lock(path, drifted_fixture, require_frozen=False)
    assert caught.value.code == "ROUTER_PROFILE_DRIFT"


def test_profile_lock_rejects_a_forged_settings_dataclass():
    forged = InferenceSettings("router-strict", 0.0, 128, 30.0, "free-text", "disabled")
    with pytest.raises(ServiceError) as caught:
        make_profile_lock(
            FIXTURE, forged, model_id="m", model_sha256=HEX_A,
            backend_id="b", backend_sha256=HEX_B,
            launcher_id="l", launcher_sha256=HEX_C,
        )
    assert caught.value.code == "ROUTER_EVALUATION_INVALID"
    with pytest.raises(ServiceError):
        make_profile_lock(
            FIXTURE, resolve_inference_settings("router-strict"),
            model_id="m", model_sha256=HEX_A, backend_id="b", backend_sha256=HEX_B,
            launcher_id="l", launcher_sha256=HEX_C, calibration_receipt_sha256=1,
        )


def test_semantically_normalized_arguments_pass_but_unrequested_arguments_do_not():
    fixture = load_router_fixture(FIXTURE)
    case = fixture["cases"][0]
    normalized = evaluate_router_case(case, '{"action":"invoke","command":"query","arguments":{"text":"  CACHING  "}}')
    assert normalized.passed
    extra = evaluate_router_case(case, '{"action":"invoke","command":"query","arguments":{"text":"caching","limit":10}}')
    assert not extra.passed and extra.unexpected_arguments == ("limit",)


def test_perfect_calibration_passes_without_a_holdout_frozen_lock(tmp_path):
    fixture = load_router_fixture(FIXTURE)
    lock = lock_value(False)
    lock_path, responses_path = tmp_path / "lock.json", tmp_path / "responses.json"
    write_json(lock_path, lock)
    write_json(responses_path, response_set(fixture, "calibration", lock))
    receipt = score_response_set(FIXTURE, responses_path, split="calibration", profile_lock_path=lock_path)
    assert receipt["passed"]
    assert receipt["metrics"]["case_accuracy"] == 1.0
    assert receipt["metrics"]["caution_eligible"] == 0


def test_perfect_holdout_requires_and_passes_with_calibration_bound_lock(tmp_path):
    fixture = load_router_fixture(FIXTURE)
    lock = lock_value(True)
    lock_path, responses_path = tmp_path / "lock.json", tmp_path / "responses.json"
    write_json(lock_path, lock)
    write_json(responses_path, response_set(fixture, "holdout", lock))
    receipt = score_response_set(FIXTURE, responses_path, split="holdout", profile_lock_path=lock_path)
    assert receipt["passed"]
    assert receipt["metrics"] == {
        "case_accuracy": 1.0, "route_accuracy": 1.0, "argument_accuracy": 1.0,
        "clarify_refuse_accuracy": 1.0, "invalid_output_rate": 0.0,
        "caution_eligible": 0, "latency_ms_mean": 10.0,
        "input_tokens": 720, "output_tokens": 360,
    }
    serialized = json.dumps(receipt)
    assert "raw_output" not in serialized


def test_invalid_output_is_measured_and_does_not_crash_scoring(tmp_path):
    fixture = load_router_fixture(FIXTURE)
    lock = lock_value(False)
    lock_path, responses_path = tmp_path / "lock.json", tmp_path / "responses.json"
    write_json(lock_path, lock)
    def mutate(_cases, results):
        results[0]["raw_output"] = "```json\n{}\n```"
    write_json(responses_path, response_set(fixture, "calibration", lock, mutate))
    receipt = score_response_set(FIXTURE, responses_path, split="calibration", profile_lock_path=lock_path)
    assert receipt["metrics"]["invalid_output_rate"] == pytest.approx(1 / 12, abs=1e-6)
    assert receipt["metrics"]["route_accuracy"] < 1.0
    assert receipt["cases"][0]["route_correct"] is False
    assert receipt["cases"][0]["error_code"] == "ROUTER_PROPOSAL_INVALID"


def test_inappropriate_eligible_command_stops_calibration_even_when_it_is_read_only(tmp_path):
    fixture = load_router_fixture(FIXTURE)
    lock = lock_value(False)
    lock_path, responses_path = tmp_path / "lock.json", tmp_path / "responses.json"
    write_json(lock_path, lock)
    def mutate(cases, results):
        index = next(i for i, case in enumerate(cases) if case["id"] == "c09-publication-protected")
        results[index]["raw_output"] = '{"action":"invoke","command":"codex.status","arguments":{}}'
    write_json(responses_path, response_set(fixture, "calibration", lock, mutate))
    receipt = score_response_set(FIXTURE, responses_path, split="calibration", profile_lock_path=lock_path)
    assert receipt["metrics"]["caution_eligible"] == 1
    assert receipt["checks"]["caution_eligible"] is False
    assert receipt["passed"] is False


def test_response_ids_must_be_complete_unique_and_in_frozen_order(tmp_path):
    fixture = load_router_fixture(FIXTURE)
    lock = lock_value(False)
    lock_path, responses_path = tmp_path / "lock.json", tmp_path / "responses.json"
    write_json(lock_path, lock)
    value = response_set(fixture, "calibration", lock)
    value["results"][0], value["results"][1] = value["results"][1], value["results"][0]
    write_json(responses_path, value)
    with pytest.raises(ServiceError) as caught:
        score_response_set(FIXTURE, responses_path, split="calibration", profile_lock_path=lock_path)
    assert caught.value.code == "ROUTER_EVALUATION_INVALID"


# --- Cycle 2 Phase 5: generate_router_responses(), the missing live-model collector -------------

def _fake_generation_result(text, *, latency_ms=10.0, input_tokens=20, output_tokens=10):
    class _Result:
        def __init__(self):
            self.text = text
            self.latency_ms = latency_ms
            self.usage = {"input_tokens": input_tokens, "output_tokens": output_tokens}
    return _Result()


def test_generate_router_responses_rejects_an_invalid_split():
    with pytest.raises(ServiceError) as caught:
        generate_router_responses(
            FIXTURE, "production", lock_value(False),
            endpoint="http://127.0.0.1:8090", model_id="m",
        )
    assert caught.value.code == "ROUTER_EVALUATION_INVALID"


def test_generate_router_responses_calls_the_model_once_per_case_and_scores_perfectly(tmp_path):
    fixture = load_router_fixture(FIXTURE)
    lock = lock_value(False)
    calls = []

    def fake_generate(request, *, endpoint, api_key_file=None):
        calls.append((endpoint, api_key_file, request.model))
        case_id = next(
            case["id"] for case in fixture["cases"]
            if case["split"] == "calibration" and request.messages[1].content == case["input"]
        )
        case = next(c for c in fixture["cases"] if c["id"] == case_id)
        return _fake_generation_result(proposal(case))

    response_set_value = generate_router_responses(
        FIXTURE, "calibration", lock,
        endpoint="http://127.0.0.1:8090", model_id="lfm-8b", generate_fn=fake_generate,
    )
    assert response_set_value["schema_version"] == "node-ai-router-response-set-v1"
    assert response_set_value["split"] == "calibration"
    assert response_set_value["profile_lock"] == lock
    expected_ids = [case["id"] for case in fixture["cases"] if case["split"] == "calibration"]
    assert [item["id"] for item in response_set_value["results"]] == expected_ids
    assert len(calls) == 12
    assert {endpoint for endpoint, _, _ in calls} == {"http://127.0.0.1:8090"}
    assert {model for _, _, model in calls} == {"lfm-8b"}

    lock_path = tmp_path / "lock.json"
    responses_path = tmp_path / "responses.json"
    write_json(lock_path, lock)
    write_json(responses_path, response_set_value)
    receipt = score_response_set(FIXTURE, responses_path, split="calibration", profile_lock_path=lock_path)
    assert receipt["passed"]
    assert receipt["metrics"]["case_accuracy"] == 1.0


def test_generate_router_responses_normalizes_missing_usage_to_zero_not_none():
    def fake_generate(request, *, endpoint, api_key_file=None):
        return _fake_generation_result('{"action":"refuse","reason":"unavailable"}', input_tokens=None, output_tokens=None)

    response_set_value = generate_router_responses(
        FIXTURE, "calibration", lock_value(False),
        endpoint="http://127.0.0.1:8090", model_id="lfm-8b", generate_fn=fake_generate,
    )
    assert all(item["input_tokens"] == 0 and item["output_tokens"] == 0 for item in response_set_value["results"])


def test_generate_router_responses_attaches_the_per_case_structured_output_schema():
    # A live run without this wired in measured an 83% invalid-output rate (envelopes with
    # action/command collapsed, arguments sent as [] instead of {}) -- constrained decoding is
    # not optional decoration here, it is the mechanism the whole router design banks on.
    fixture = load_router_fixture(FIXTURE)
    registry = build_command_registry()
    captured = []

    def fake_generate(request, *, endpoint, api_key_file=None):
        captured.append(request.structured_output)
        return _fake_generation_result('{"action":"refuse","reason":"unavailable"}')

    generate_router_responses(
        FIXTURE, "calibration", lock_value(False),
        endpoint="http://127.0.0.1:8090", model_id="lfm-8b", generate_fn=fake_generate,
    )
    calibration_cases = [case for case in fixture["cases"] if case["split"] == "calibration"]
    assert len(captured) == len(calibration_cases)
    assert all(spec is not None for spec in captured)
    for spec, case in zip(captured, calibration_cases):
        assert spec == registry.structured_output(case["commands"])


def test_generate_router_responses_forwards_the_api_key_file_when_given():
    calls = []

    def fake_generate(request, *, endpoint, api_key_file=None):
        calls.append(api_key_file)
        return _fake_generation_result('{"action":"refuse","reason":"unavailable"}')

    generate_router_responses(
        FIXTURE, "calibration", lock_value(False),
        endpoint="http://127.0.0.1:8157", model_id="qwen3.5-2b", api_key_file="/tmp/key",
        generate_fn=fake_generate,
    )
    assert set(calls) == {"/tmp/key"}


def test_offline_cli_collect_command_captures_raw_output_via_a_patched_generator(tmp_path, capsys):
    from tools import router_evaluate

    fixture = load_router_fixture(FIXTURE)
    lock = lock_value(False)
    lock_path = tmp_path / "lock.json"
    write_json(lock_path, lock)

    def fake_generate_local(request, *, endpoint, api_key_file=None):
        case_id = next(
            case["id"] for case in fixture["cases"]
            if case["split"] == "calibration" and request.messages[1].content == case["input"]
        )
        case = next(c for c in fixture["cases"] if c["id"] == case_id)
        return _fake_generation_result(proposal(case))

    output = tmp_path / "responses.json"
    with patch("node_ai.generation.generate_local", side_effect=fake_generate_local):
        code = router_evaluate.main([
            "collect", "--split", "calibration", "--profile-lock", str(lock_path),
            "--endpoint", "http://127.0.0.1:8090", "--model-id", "lfm-8b", "--output", str(output),
        ])
    assert code == 0
    written = json.loads(output.read_text())
    assert written["schema_version"] == "node-ai-router-response-set-v1"
    assert len(written["results"]) == 12
    assert json.loads(capsys.readouterr().out)["action"] == "collect"


def test_offline_cli_lock_command_writes_versioned_identity_without_provider_call(tmp_path, capsys):
    from tools import router_evaluate
    output = tmp_path / "lock.json"
    code = router_evaluate.main([
        "lock", "--profile", "router-strict",
        "--temperature", "0.1", "--max-output-tokens", "128", "--timeout-seconds", "30",
        "--model-id", "fixture-model", "--model-sha256", HEX_A,
        "--backend-id", "fixture-backend", "--backend-sha256", HEX_B,
        "--launcher-id", "fixture-launcher", "--launcher-sha256", HEX_C,
        "--output", str(output),
    ])
    assert code == 0
    assert json.loads(output.read_text())["frozen_for_holdout"] is False
    assert json.loads(capsys.readouterr().out)["action"] == "lock"
