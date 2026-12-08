"""Strict structured evidence-answer validation and deterministic rendering."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
import re
from typing import Any, Iterable

from .contracts import ServiceError


MAX_RAW_CHARACTERS = 32768
MAX_CLAIMS = 16
MAX_CLAIM_CHARACTERS = 1000
MAX_TOTAL_CLAIM_CHARACTERS = 8192
MAX_CITATIONS_PER_CLAIM = 8
_CITATION_MARKER = re.compile(r"\[\d+\]")


@dataclass(frozen=True)
class EvidenceClaim:
    text: str
    citations: tuple[int, ...]


@dataclass(frozen=True)
class EvidenceAnswer:
    status: str
    claims: tuple[EvidenceClaim, ...]
    schema_version: str = field(default="node-ai-evidence-answer-v1", init=False)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def render(self) -> str:
        if self.status == "insufficient":
            return "INSUFFICIENT_EVIDENCE"
        lines = []
        for claim in self.claims:
            markers = "".join(f"[{citation}]" for citation in claim.citations)
            lines.append(f"- {claim.text} {markers}")
        return "\n".join(lines)


def _error(message: str) -> ServiceError:
    return ServiceError("EVIDENCE_ANSWER_INVALID", message)


def _citation_universe(values: Iterable[int]) -> frozenset[int]:
    try:
        citations = tuple(values)
    except TypeError:
        raise _error("Available evidence citations must be an iterable of positive integers.") from None
    if any(type(value) is not int or value < 1 for value in citations):
        raise _error("Available evidence citations must be positive integers.")
    if len(set(citations)) != len(citations):
        raise _error("Available evidence citations must be unique.")
    return frozenset(citations)


def parse_evidence_answer(raw: str, available_citations: Iterable[int]) -> EvidenceAnswer:
    """Parse one exact JSON value and validate all claim-to-evidence references."""
    if not isinstance(raw, str) or not raw.strip() or len(raw) > MAX_RAW_CHARACTERS or "\x00" in raw:
        raise _error("Evidence answer must be bounded non-empty JSON text without NUL.")
    universe = _citation_universe(available_citations)
    try:
        value = json.loads(raw)
    except ValueError:
        raise _error("Evidence answer must be exactly one JSON object without Markdown.") from None
    if not isinstance(value, dict) or set(value) != {"status", "claims"}:
        raise _error("Evidence answer must contain exactly status and claims.")
    status = value["status"]
    claims_value = value["claims"]
    if status not in {"supported", "insufficient"} or not isinstance(claims_value, list):
        raise _error("Evidence answer status or claims type is invalid.")
    if len(claims_value) > MAX_CLAIMS:
        raise _error("Evidence answer contains too many claims.")
    if status == "insufficient":
        if claims_value:
            raise _error("An insufficient answer must not contain claims.")
        return EvidenceAnswer(status, ())
    if not claims_value:
        raise _error("A supported answer must contain at least one claim.")

    claims = []
    total_characters = 0
    for item in claims_value:
        if not isinstance(item, dict) or set(item) != {"text", "citations"}:
            raise _error("Each claim must contain exactly text and citations.")
        text = item["text"]
        citation_values = item["citations"]
        if (
            not isinstance(text, str)
            or not text.strip()
            or len(text) > MAX_CLAIM_CHARACTERS
            or "\x00" in text
            or _CITATION_MARKER.search(text)
        ):
            raise _error("Claim text is empty, oversized, unsafe, or contains model-rendered citation markers.")
        if not isinstance(citation_values, list) or not 1 <= len(citation_values) <= MAX_CITATIONS_PER_CLAIM:
            raise _error("Every supported claim must cite between one and eight evidence items.")
        if any(type(citation) is not int or citation < 1 for citation in citation_values):
            raise _error("Claim citations must be positive integers.")
        if len(set(citation_values)) != len(citation_values):
            raise _error("Claim citations must not contain duplicates.")
        if not set(citation_values).issubset(universe):
            raise _error("A claim cites evidence that is not present in the supplied pack.")
        normalized_text = text.strip()
        total_characters += len(normalized_text)
        if total_characters > MAX_TOTAL_CLAIM_CHARACTERS:
            raise _error("Combined claim text exceeds the answer limit.")
        claims.append(EvidenceClaim(normalized_text, tuple(sorted(citation_values))))
    return EvidenceAnswer(status, tuple(claims))
