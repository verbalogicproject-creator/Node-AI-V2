"""Owner/policy-selected inference profiles for distinct Node AI capabilities."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from .contracts import GenerationMessage, GenerationRequest, ServiceError, StructuredOutputSpec


@dataclass(frozen=True)
class InferenceProfile:
    id: str
    purpose: str
    output_mode: str
    tool_mode: str
    default_temperature: float
    minimum_temperature: float
    maximum_temperature: float
    default_max_output_tokens: int
    maximum_output_tokens: int
    default_timeout_seconds: float = 45.0
    maximum_timeout_seconds: float = 120.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class InferenceSettings:
    profile_id: str
    temperature: float
    max_output_tokens: int
    timeout_seconds: float
    output_mode: str
    tool_mode: str
    schema_version: str = field(default="node-ai-inference-settings-v1", init=False)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def generation_request(
        self,
        messages: tuple[GenerationMessage, ...],
        model: str,
        *,
        structured_output: StructuredOutputSpec | None = None,
    ) -> GenerationRequest:
        request = GenerationRequest(
            messages=messages,
            model=model,
            max_output_tokens=self.max_output_tokens,
            temperature=self.temperature,
            timeout_seconds=self.timeout_seconds,
            structured_output=structured_output,
        )
        request.validate()
        return request


_PROFILES = (
    InferenceProfile(
        "router-strict", "Translate one natural-language request into a typed command proposal.",
        "strict-json", "proposal-only", 0.0, 0.0, 0.2, 192, 256,
    ),
    InferenceProfile(
        "extract-structured", "Extract or classify bounded source text with an explicit schema.",
        "strict-json", "disabled", 0.0, 0.0, 0.3, 384, 512,
    ),
    InferenceProfile(
        "answer-grounded", "Write source-grounded answers with deterministic citation structure.",
        "evidence-claims", "disabled", 0.1, 0.0, 0.7, 768, 1024,
    ),
    InferenceProfile(
        "plan", "Develop alternative plans while keeping every effect as a proposal.",
        "free-text", "proposal-only", 0.4, 0.0, 1.2, 1536, 2048,
    ),
    InferenceProfile(
        "creative", "Generate varied exploratory or creative text without automatic tools.",
        "free-text", "disabled", 0.8, 0.0, 2.0, 1024, 2048,
    ),
    InferenceProfile(
        "chat", "Hold a configurable conversation with tool authority controlled separately.",
        "free-text", "disabled", 0.4, 0.0, 2.0, 1024, 2048,
    ),
)


def inference_profiles() -> tuple[InferenceProfile, ...]:
    return _PROFILES


def get_inference_profile(profile_id: str) -> InferenceProfile:
    profile = next((item for item in _PROFILES if item.id == profile_id), None)
    if profile is None:
        raise ServiceError("INFERENCE_PROFILE_UNKNOWN", "The requested inference profile is not registered.", 2)
    return profile


def resolve_inference_settings(
    profile_id: str,
    *,
    temperature: float | None = None,
    max_output_tokens: int | None = None,
    timeout_seconds: float | None = None,
) -> InferenceSettings:
    """Resolve owner/policy settings; models never select their own profile or sampling bounds."""
    profile = get_inference_profile(profile_id)
    temperature = profile.default_temperature if temperature is None else temperature
    max_output_tokens = profile.default_max_output_tokens if max_output_tokens is None else max_output_tokens
    timeout_seconds = profile.default_timeout_seconds if timeout_seconds is None else timeout_seconds
    if (
        type(temperature) not in {int, float}
        or isinstance(temperature, bool)
        or not profile.minimum_temperature <= temperature <= profile.maximum_temperature
    ):
        raise ServiceError("INFERENCE_SETTING_INVALID", "Temperature is outside the selected profile's policy range.", 2)
    if type(max_output_tokens) is not int or not 1 <= max_output_tokens <= profile.maximum_output_tokens:
        raise ServiceError("INFERENCE_SETTING_INVALID", "Maximum output tokens are outside the selected profile's policy range.", 2)
    if (
        type(timeout_seconds) not in {int, float}
        or isinstance(timeout_seconds, bool)
        or not 1 <= timeout_seconds <= profile.maximum_timeout_seconds
    ):
        raise ServiceError("INFERENCE_SETTING_INVALID", "Timeout is outside the selected profile's policy range.", 2)
    return InferenceSettings(
        profile.id,
        float(temperature),
        max_output_tokens,
        float(timeout_seconds),
        profile.output_mode,
        profile.tool_mode,
    )
