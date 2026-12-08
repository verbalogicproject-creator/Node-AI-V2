"""Versioned, JSON-compatible contracts shared by CLI and interactive adapters."""
from dataclasses import asdict, dataclass, field
import hashlib
import json
import math
from typing import Any


class ServiceError(Exception):
    """A stable public failure; messages must not contain credentials or traces."""

    def __init__(self, code: str, message: str, exit_code: int = 1):
        super().__init__(message)
        self.code = code
        self.exit_code = exit_code


_SCHEMA_TYPES = {"object", "string", "integer", "number", "boolean"}
_SCHEMA_KEYS = {
    "type", "properties", "required", "additionalProperties", "anyOf",
    "const", "enum", "minimum", "maximum", "minLength", "maxLength",
}
_SCHEMA_MAX_BYTES = 32768
_SCHEMA_MAX_DEPTH = 24
_SCHEMA_MAX_NODES = 2048


def _invalid_schema() -> ServiceError:
    return ServiceError(
        "INVALID_STRUCTURED_OUTPUT",
        "Structured output requires a bounded supported JSON Schema.",
        2,
    )


def _reject_json_constant(_value):
    raise ValueError("non-standard JSON constant")


def _schema_primitive(value: Any) -> bool:
    return value is None or isinstance(value, (str, bool)) or (
        type(value) in {int, float} and (type(value) is int or math.isfinite(value))
    )


def _validate_schema_node(value: Any, *, depth: int, budget: list[int]):
    if not isinstance(value, dict) or depth > _SCHEMA_MAX_DEPTH:
        raise _invalid_schema()
    budget[0] += 1
    if budget[0] > _SCHEMA_MAX_NODES or not set(value).issubset(_SCHEMA_KEYS):
        raise _invalid_schema()
    schema_type = value.get("type")
    if schema_type is not None and schema_type not in _SCHEMA_TYPES:
        raise _invalid_schema()
    properties = value.get("properties")
    if properties is not None:
        if schema_type != "object" or not isinstance(properties, dict) or len(properties) > 64:
            raise _invalid_schema()
        for name, child in properties.items():
            if not isinstance(name, str) or not name or len(name) > 128 or "\x00" in name:
                raise _invalid_schema()
            _validate_schema_node(child, depth=depth + 1, budget=budget)
    required = value.get("required")
    if required is not None:
        if (
            schema_type != "object"
            or not isinstance(required, list)
            or len(required) > 64
            or any(not isinstance(name, str) or name not in (properties or {}) for name in required)
            or len(required) != len(set(required))
        ):
            raise _invalid_schema()
    if "additionalProperties" in value and (schema_type != "object" or value["additionalProperties"] is not False):
        raise _invalid_schema()
    variants = value.get("anyOf")
    if variants is not None:
        if not isinstance(variants, list) or not 1 <= len(variants) <= 16:
            raise _invalid_schema()
        for child in variants:
            _validate_schema_node(child, depth=depth + 1, budget=budget)
    if "const" in value and (not _schema_primitive(value["const"]) or "enum" in value):
        raise _invalid_schema()
    if "enum" in value:
        options = value["enum"]
        if not isinstance(options, list) or not 1 <= len(options) <= 64 or any(not _schema_primitive(item) for item in options):
            raise _invalid_schema()
        encoded = [json.dumps(item, allow_nan=False, sort_keys=True) for item in options]
        if len(encoded) != len(set(encoded)):
            raise _invalid_schema()
    for key in ("minimum", "maximum"):
        if key in value and (
            schema_type not in {"integer", "number"}
            or type(value[key]) not in {int, float}
            or (type(value[key]) is float and not math.isfinite(value[key]))
        ):
            raise _invalid_schema()
    if "minimum" in value and "maximum" in value and value["minimum"] > value["maximum"]:
        raise _invalid_schema()
    for key in ("minLength", "maxLength"):
        if key in value and (schema_type != "string" or type(value[key]) is not int or not 0 <= value[key] <= 16384):
            raise _invalid_schema()
    if "minLength" in value and "maxLength" in value and value["minLength"] > value["maxLength"]:
        raise _invalid_schema()


def _canonical_schema(schema: Any) -> str:
    if not isinstance(schema, dict) or schema.get("type") != "object":
        raise _invalid_schema()
    _validate_schema_node(schema, depth=0, budget=[0])
    try:
        encoded = json.dumps(schema, ensure_ascii=True, allow_nan=False, sort_keys=True, separators=(",", ":"))
    except (TypeError, ValueError, RecursionError):
        raise _invalid_schema() from None
    if len(encoded.encode("utf-8")) > _SCHEMA_MAX_BYTES:
        raise _invalid_schema()
    return encoded


@dataclass(frozen=True)
class StructuredOutputSpec:
    """Immutable provider-neutral structured-output request."""

    format: str
    schema_json: str
    schema_sha256: str
    schema_version: str = field(default="node-ai-structured-output-v1", init=False)

    @classmethod
    def from_json_schema(cls, schema: dict[str, Any]):
        canonical = _canonical_schema(schema)
        return cls("json_schema", canonical, hashlib.sha256(canonical.encode("utf-8")).hexdigest())

    def validate(self):
        if self.format != "json_schema" or not isinstance(self.schema_json, str):
            raise _invalid_schema()
        try:
            schema = json.loads(self.schema_json, parse_constant=_reject_json_constant)
        except (TypeError, ValueError, RecursionError):
            raise _invalid_schema() from None
        canonical = _canonical_schema(schema)
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        if canonical != self.schema_json or digest != self.schema_sha256:
            raise _invalid_schema()

    def schema(self) -> dict[str, Any]:
        self.validate()
        return json.loads(self.schema_json)


@dataclass(frozen=True)
class GenerationMessage:
    role: str
    content: str

    def validate(self):
        if self.role not in {"system", "user", "assistant"}:
            raise ServiceError("INVALID_GENERATION_REQUEST", "Generation message roles must be system, user, or assistant.", 2)
        if not isinstance(self.content, str) or not self.content.strip() or "\x00" in self.content:
            raise ServiceError("INVALID_GENERATION_REQUEST", "Generation messages must contain non-empty text without NUL.", 2)


_VALID_REASONING_EFFORTS = frozenset({"none", "minimal", "low", "medium", "high", "xhigh", "max"})


@dataclass(frozen=True)
class GenerationRequest:
    messages: tuple[GenerationMessage, ...]
    model: str
    max_output_tokens: int = 256
    temperature: float = 0.0
    timeout_seconds: float = 45.0
    structured_output: StructuredOutputSpec | None = None
    reasoning_effort: str | None = None

    @classmethod
    def from_prompt(cls, prompt: str, **kwargs):
        return cls((GenerationMessage("user", prompt),), **kwargs)

    def validate(self):
        if not isinstance(self.messages, tuple) or not 1 <= len(self.messages) <= 32:
            raise ServiceError("INVALID_GENERATION_REQUEST", "Generation requires between 1 and 32 messages.", 2)
        for message in self.messages:
            if not isinstance(message, GenerationMessage):
                raise ServiceError("INVALID_GENERATION_REQUEST", "Generation messages must use the versioned message contract.", 2)
            message.validate()
        if sum(len(message.content) for message in self.messages) > 32768:
            raise ServiceError("INVALID_GENERATION_REQUEST", "Generation input exceeds the 32768-character limit.", 2)
        if not isinstance(self.model, str) or not self.model.strip() or len(self.model) > 128 or "\x00" in self.model:
            raise ServiceError("INVALID_GENERATION_REQUEST", "Generation model must be 1–128 characters without NUL.", 2)
        if type(self.max_output_tokens) is not int or not 1 <= self.max_output_tokens <= 2048:
            raise ServiceError("INVALID_GENERATION_REQUEST", "Maximum output tokens must be between 1 and 2048.", 2)
        if type(self.temperature) not in {int, float} or isinstance(self.temperature, bool) or not 0 <= self.temperature <= 2:
            raise ServiceError("INVALID_GENERATION_REQUEST", "Temperature must be between 0 and 2.", 2)
        if type(self.timeout_seconds) not in {int, float} or isinstance(self.timeout_seconds, bool) or not 1 <= self.timeout_seconds <= 120:
            raise ServiceError("INVALID_GENERATION_REQUEST", "Timeout must be between 1 and 120 seconds.", 2)
        if self.structured_output is not None:
            if not isinstance(self.structured_output, StructuredOutputSpec):
                raise ServiceError("INVALID_GENERATION_REQUEST", "Generation structured output must use the versioned contract.", 2)
            self.structured_output.validate()
        if self.reasoning_effort is not None:
            if not isinstance(self.reasoning_effort, str) or self.reasoning_effort not in _VALID_REASONING_EFFORTS:
                raise ServiceError(
                    "INVALID_GENERATION_REQUEST",
                    "Reasoning effort must be one of: none, minimal, low, medium, high, xhigh, max.",
                    2,
                )


@dataclass(frozen=True)
class QueryRequest:
    text: str
    limit: int = 10

    def validate(self):
        if not isinstance(self.text, str) or not self.text.strip():
            raise ServiceError("INVALID_QUERY", "Query must contain non-whitespace text.", 2)
        if len(self.text) > 512 or "\x00" in self.text:
            raise ServiceError("INVALID_QUERY", "Query must be at most 512 characters without NUL.", 2)
        if type(self.limit) is not int or not 1 <= self.limit <= 100:
            raise ServiceError("INVALID_LIMIT", "Limit must be an integer between 1 and 100.", 2)


@dataclass(frozen=True)
class Response:
    command: str
    data: Any = None
    warnings: tuple[str, ...] = ()
    error: dict[str, str] | None = None
    schema_version: str = field(default="node-ai-response-v1", init=False)

    def to_dict(self):
        return {**asdict(self), "ok": self.error is None}


@dataclass(frozen=True)
class Capability:
    name: str
    available_actions: tuple[str, ...]
    planned_actions: tuple[str, ...]
    proof_limit: str

    def to_dict(self):
        return asdict(self)
