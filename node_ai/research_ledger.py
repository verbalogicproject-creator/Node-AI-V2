"""Exact / lexical / evidence-link retrieval over an external research-evidence ledger.

This targets the three baselines `SPLIT-MANIFEST.json` declares (`baseline_comparisons: [exact,
lexical, evidence_link_expansion]`) and that `07-EVALUATION-AND-EXPERIMENT-DESIGN.md` names as
the pilot's entire comparison: "exact lookup; corrected lexical retrieval; explicit evidence-link
expansion." The ledger itself — `SOURCE-LEDGER.jsonl` / `CLAIM-LEDGER.jsonl` — lives outside both
git repos this package touches (an external research package, declared not vendored, matching
`runtime_registry.py`'s treatment of the Termux serving lanes). Its root is resolved from
`NODE_AI_RESEARCH_LEDGER_ROOT`; when unset or absent, every function here returns an honest empty
state rather than raising, exactly as `runtime_registry.source_state` treats an absent lane.

Mechanics, not a wrapped external tool: three deterministic stages over the ledgers' own
structured text fields (title/statement/document/section), never over the files a `source` entry
merely cites. Most `SOURCE-LEDGER` entries are external citations (papers, docs, upstream repos)
with no local content at all, so file-content search was never the target.
"""
from __future__ import annotations

import collections
from dataclasses import dataclass, field
import json
import math
import os
from pathlib import Path
import re
from typing import Any

SCHEMA_VERSION = "node-ai-research-ledger-v1"

_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9\-_.]*")
_STOPWORDS = frozenset({
    "a", "an", "and", "are", "as", "at", "be", "by", "did", "do", "does", "for", "from", "has",
    "have", "how", "in", "into", "is", "it", "its", "of", "on", "or", "s", "that", "the", "this",
    "to", "was", "were", "what", "when", "where", "which", "who", "why", "will", "with", "across",
})


def tokenize(text: str) -> tuple[str, ...]:
    if not text:
        return ()
    return tuple(t for t in _TOKEN_RE.findall(text.lower()) if t not in _STOPWORDS and len(t) > 1)


@dataclass(frozen=True)
class SourceRecord:
    stable_id: str
    title: str
    kind: str
    location: str | None
    resolution_status: str | None
    proof_limit: str | None
    tokens: tuple[str, ...] = field(compare=False)

    @property
    def local(self) -> bool:
        """Whether `location` is plausibly a resolvable filesystem path, not an external citation."""
        return bool(self.location) and (self.location.startswith("home:") or self.location.startswith("/"))


@dataclass(frozen=True)
class ClaimRecord:
    claim_id: str
    statement: str
    document: str | None
    section: str | None
    supports: tuple[str, ...]
    contradicts: tuple[str, ...]
    epistemic_status: str | None
    proof_limit: str | None
    tokens: tuple[str, ...] = field(compare=False)


@dataclass(frozen=True)
class ResearchLedger:
    root: str
    sources: tuple[SourceRecord, ...]
    claims: tuple[ClaimRecord, ...]

    def source(self, stable_id: str) -> SourceRecord | None:
        return next((item for item in self.sources if item.stable_id == stable_id), None)

    def claim(self, claim_id: str) -> ClaimRecord | None:
        return next((item for item in self.claims if item.claim_id == claim_id), None)


def default_root() -> Path | None:
    configured = os.environ.get("NODE_AI_RESEARCH_LEDGER_ROOT")
    if configured:
        return Path(configured).expanduser()
    try:
        from node_ai_runtime import state_dir
        return state_dir() / "research-ledger"
    except Exception:
        return Path.cwd() / "research-ledger"


def _read_jsonl(path: Path):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if line:
                    yield json.loads(line)
    except (OSError, ValueError):
        return


def _source_from_dict(raw: dict[str, Any]) -> SourceRecord | None:
    stable_id = raw.get("stable_id")
    title = raw.get("title")
    if not isinstance(stable_id, str) or not isinstance(title, str):
        return None
    # Title only. An earlier version also merged in stable_id-derived tokens (e.g. "source",
    # "local" from "source:local:widget-parser") intending exact_lookup to additionally match a
    # caller naming the identifier directly -- but merging them into ONE required set instead of
    # checking title-or-id independently made the match strictly harder, not easier: it required
    # every generic id-prefix word to also appear in the query. Measured effect: 0 of 89 real
    # sources could exact-match even their own title under that scheme.
    return SourceRecord(
        stable_id, title, str(raw.get("kind") or ""),
        raw.get("location"), raw.get("resolution_status"), raw.get("proof_limit"),
        tokenize(title),
    )


def _claim_from_dict(raw: dict[str, Any]) -> ClaimRecord | None:
    claim_id = raw.get("claim_id")
    statement = raw.get("statement")
    if not isinstance(claim_id, str) or not isinstance(statement, str):
        return None
    document = raw.get("document") if isinstance(raw.get("document"), str) else None
    section = raw.get("section") if isinstance(raw.get("section"), str) else None
    tokens = tokenize(statement) + tokenize(section or "")
    supports = tuple(item for item in raw.get("supports") or () if isinstance(item, str))
    contradicts = tuple(item for item in raw.get("contradicts") or () if isinstance(item, str))
    return ClaimRecord(
        claim_id, statement, document, section, supports, contradicts,
        raw.get("epistemic_status"), raw.get("proof_limit"),
        tuple(dict.fromkeys(tokens)),
    )


def load_ledger(root: Path | None = None) -> ResearchLedger | None:
    """Load the source and claim ledgers; `None` (not an exception) when the root is absent.

    Mirrors `runtime_registry.source_state`: a missing external fixture is a normal offline
    state on a host that has never had `/root/micro-moe` (or its configured override) checked
    out, not a defect to raise about.
    """
    root = root or default_root()
    if root is None or not (root / "SOURCE-LEDGER.jsonl").is_file():
        return None
    sources = tuple(
        record for record in (_source_from_dict(item) for item in _read_jsonl(root / "SOURCE-LEDGER.jsonl"))
        if record is not None
    )
    claims = tuple(
        record for record in (_claim_from_dict(item) for item in _read_jsonl(root / "CLAIM-LEDGER.jsonl"))
        if record is not None
    )
    return ResearchLedger(str(root), sources, claims)


@dataclass(frozen=True)
class Candidate:
    ledger_id: str
    kind: str  # "source" | "claim"
    score: float
    stage: str  # which stage produced this candidate: "exact" | "lexical" | "evidence_link_expansion"


def exact_lookup(ledger: ResearchLedger, query_tokens: tuple[str, ...]) -> tuple[Candidate, ...]:
    """High-precision baseline: every content token of an entry's own text is in the query.

    Deliberately strict. A title token the query never uses (`"Luna common tokenizer"`'s
    `common` against a query that only says `"Luna's identifier tokenizer"`) means no match —
    this stage exists to be the weak baseline the other two are compared against, not to
    maximize recall itself.
    """
    query_set = frozenset(query_tokens)
    hits = []
    for source in ledger.sources:
        if source.tokens and frozenset(source.tokens).issubset(query_set):
            hits.append(Candidate(source.stable_id, "source", float(len(source.tokens)), "exact"))
    for claim in ledger.claims:
        if claim.tokens and frozenset(claim.tokens).issubset(query_set):
            hits.append(Candidate(claim.claim_id, "claim", float(len(claim.tokens)), "exact"))
    return tuple(sorted(hits, key=lambda item: (-item.score, item.ledger_id)))


def _bm25_scores(query_tokens: tuple[str, ...], documents: list[tuple[str, ...]], *, k1=1.5, b=0.75) -> list[float]:
    """Standard Okapi BM25 over a small in-memory corpus; no external dependency needed at 115 entries."""
    total = len(documents)
    if total == 0 or not query_tokens:
        return [0.0] * total
    lengths = [len(doc) for doc in documents]
    average_length = sum(lengths) / total
    document_frequency: collections.Counter = collections.Counter()
    for doc in documents:
        for token in set(doc):
            document_frequency[token] += 1
    inverse_document_frequency = {
        token: math.log(1 + (total - count + 0.5) / (count + 0.5))
        for token, count in document_frequency.items()
    }
    scores = []
    for index, doc in enumerate(documents):
        term_frequency = collections.Counter(doc)
        score = 0.0
        length_norm = 1.0 if average_length == 0 else lengths[index] / average_length
        for token in query_tokens:
            frequency = term_frequency.get(token, 0)
            if frequency == 0:
                continue
            numerator = frequency * (k1 + 1)
            denominator = frequency + k1 * (1 - b + b * length_norm)
            score += inverse_document_frequency.get(token, 0.0) * numerator / denominator
        scores.append(score)
    return scores


def lexical_retrieval(ledger: ResearchLedger, query_tokens: tuple[str, ...], *, top_k: int = 5) -> tuple[Candidate, ...]:
    """Corrected lexical retrieval: BM25 over normalized text, not naive substring search.

    "Corrected" relative to the un-normalized name-only matching this codebase has already hit
    once (`query-full-original-system.py`'s documented `--want-to` limitation: name-only, not
    description). Here every content field (title, statement, section) is tokenized and
    stopword-filtered before scoring.
    """
    source_docs = [item.tokens for item in ledger.sources]
    claim_docs = [item.tokens for item in ledger.claims]
    source_scores = _bm25_scores(query_tokens, source_docs)
    claim_scores = _bm25_scores(query_tokens, claim_docs)
    hits = [
        Candidate(item.stable_id, "source", score, "lexical")
        for item, score in zip(ledger.sources, source_scores) if score > 0
    ]
    hits += [
        Candidate(item.claim_id, "claim", score, "lexical")
        for item, score in zip(ledger.claims, claim_scores) if score > 0
    ]
    hits.sort(key=lambda item: (-item.score, item.ledger_id))
    return tuple(hits[:top_k])


def evidence_link_expansion(ledger: ResearchLedger, seeds: tuple[Candidate, ...]) -> tuple[Candidate, ...]:
    """Follow one `supports`/`contradicts` hop from each seed candidate.

    A claim seed pulls in whatever it cites (completing the citation a bare claim can't carry
    alone); a source seed pulls in claims that cite it back (surfacing the interpretation of a
    bare source). This is graph traversal over ~115 in-memory records, not a KG query — the
    hop itself carries no new score, so expanded candidates rank below every direct hit.

    A `supports`/`contradicts` entry takes three forms in the ledger: `source:*` (the common
    case), `claim:*` (a claim can contradict another claim, not just cite a source — unused in
    the ledger as observed 2026-09-15, but the schema does not forbid it), and `cite:N` (a
    separate, unresolved attachment-citation namespace this function does not follow — neither
    ledger defines what a bare `cite:N` id resolves to).
    """
    seen = {item.ledger_id for item in seeds}
    expanded = []
    for seed in seeds:
        if seed.kind == "claim":
            claim = ledger.claim(seed.ledger_id)
            if claim is None:
                continue
            for linked_id in (*claim.supports, *claim.contradicts):
                if linked_id in seen:
                    continue
                if linked_id.startswith("source:"):
                    target = ledger.source(linked_id)
                    kind = "source"
                elif linked_id.startswith("claim:"):
                    target = ledger.claim(linked_id)
                    kind = "claim"
                else:
                    continue
                if target is not None:
                    seen.add(linked_id)
                    expanded.append(Candidate(linked_id, kind, 0.0, "evidence_link_expansion"))
        elif seed.kind == "source":
            for claim in ledger.claims:
                if seed.ledger_id in claim.supports or seed.ledger_id in claim.contradicts:
                    if claim.claim_id in seen:
                        continue
                    seen.add(claim.claim_id)
                    expanded.append(Candidate(claim.claim_id, "claim", 0.0, "evidence_link_expansion"))
    return tuple(expanded)
