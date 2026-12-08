"""Capability-specific inference profile tests."""
from __future__ import annotations

import pytest

from node_ai.contracts import GenerationMessage, ServiceError, StructuredOutputSpec
from node_ai.inference_profiles import inference_profiles, resolve_inference_settings


def test_profiles_separate_structured_grounded_reasoning_and_free_text_modes():
    profiles = {item.id: item for item in inference_profiles()}
    assert set(profiles) == {
        "router-strict", "extract-structured", "answer-grounded", "plan", "creative", "chat"
    }
    assert profiles["router-strict"].tool_mode == "proposal-only"
    assert profiles["creative"].default_temperature > profiles["router-strict"].maximum_temperature
    assert profiles["answer-grounded"].output_mode == "evidence-claims"
    assert profiles["chat"].output_mode == "free-text"


def test_owner_selected_settings_build_the_existing_generation_contract():
    settings = resolve_inference_settings(
        "router-strict", temperature=0.1, max_output_tokens=128, timeout_seconds=30,
    )
    request = settings.generation_request((GenerationMessage("user", "find caching"),), "fixture-model")
    assert request.temperature == 0.1
    assert request.max_output_tokens == 128
    assert request.timeout_seconds == 30.0


def test_profile_passes_structured_output_without_changing_profile_policy():
    spec = StructuredOutputSpec.from_json_schema({
        "type": "object",
        "properties": {"value": {"type": "boolean"}},
        "required": ["value"],
        "additionalProperties": False,
    })
    settings = resolve_inference_settings("router-strict")
    request = settings.generation_request(
        (GenerationMessage("user", "classify"),),
        "fixture-model",
        structured_output=spec,
    )
    assert request.structured_output is spec
    assert request.temperature == 0.0


def test_profile_defaults_are_resolved_without_global_temperature_policy():
    router = resolve_inference_settings("router-strict")
    creative = resolve_inference_settings("creative")
    assert router.temperature == 0.0 and creative.temperature == 0.8
    assert router.output_mode == "strict-json" and creative.output_mode == "free-text"
    assert resolve_inference_settings("creative", temperature=0.0).temperature == 0.0
    assert resolve_inference_settings("creative", temperature=2.0).temperature == 2.0


def test_unknown_profiles_and_out_of_policy_overrides_fail_closed():
    cases = [
        ("missing", {}),
        ("router-strict", {"temperature": 0.3}),
        ("router-strict", {"temperature": True}),
        ("router-strict", {"max_output_tokens": 257}),
        ("answer-grounded", {"temperature": 0.8}),
        ("chat", {"timeout_seconds": 121}),
    ]
    for profile, kwargs in cases:
        with pytest.raises(ServiceError) as caught:
            resolve_inference_settings(profile, **kwargs)
        assert caught.value.code in {"INFERENCE_PROFILE_UNKNOWN", "INFERENCE_SETTING_INVALID"}
