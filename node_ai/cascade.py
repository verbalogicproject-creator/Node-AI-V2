"""The expert cascade: plan a run without executing it, or execute one and emit a receipt.

Two cascade families, dispatched by id through `_RUNNERS`:

- `research-ledger` — four experts (`experts.py`) over the external research-evidence ledger
  (`research_ledger.py`). All deterministic, in-process, free of network or model cost, so —
  unlike a cascade that will later include a micro-LLM synthesizer paying a real swap cost —
  every retrieval stage runs unconditionally rather than early-exiting on the first sufficient
  result. The eval this cascade is scored against (`SPLIT-MANIFEST.json`'s three
  `baseline_comparisons`) specifically measures each stage's individual contribution, so skipping
  one on a heuristic would make that measurement meaningless. Early exit becomes a real, needed
  mechanism once a costed expert (Phase 4+) joins the pipeline; nothing here should be read as
  that mechanism already existing.
- `kg-lookup-full-original-system` / `kg-lookup-eco-corpus-kg` — one shared expert (`kg-find`,
  `kg_domain_pack.py`) bound to two structurally different external systems (one emits
  `query-result/v1`, the other a bare node array). Same card, same runner, same CLI surface;
  only which pack a cascade id is bound to differs. This is Phase 3's corpus-neutrality proof:
  the shared plumbing (`CascadeDefinition`/`CascadePlan`/`CascadeReceipt`/the CLI) hosts a
  genuinely different corpus family with zero changes to that plumbing itself.
- `miner-lookup-unified-kg` — one expert (`miner-retrieve`, `miner_retrieval.py`) wrapping
  `tools/miner_retriever.py`'s pre-existing 5-signal hybrid fusion (BM25, structural embedding,
  node2vec, graph metrics, optional live rerank) over a real project KG, added post-Phase-5 per
  an owner-directed project alignment review (2026-09-17). A fourth demonstration that the same
  plumbing hosts an arbitrary corpus family; like the kg-lookup cascades, it has no frozen answer
  key to grade accuracy against.

`ablate()` runs a cascade with exactly one non-terminal stage's contribution removed, for
per-expert marginal-gain measurement -- the mechanism `docs/providers/RESEARCH-LEDGER-CASCADE.md`
promised as "the instrument used throughout," now actually built rather than only described.

`CascadeReceipt` is a sibling schema to `GenerationResult`, not a widening of it —
`router_evaluation.load_profile_lock`'s `expected_keys` check is exact set equality, so adding a
field to an existing versioned contract breaks it instead of extending it.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import re
from typing import Any

from .contracts import ServiceError
from . import experts as experts_module
from . import kg_domain_pack
from . import local_endpoint
from . import miner_retrieval
from . import research_ledger

SCHEMA_VERSION_PLAN = "node-ai-cascade-plan-v1"
SCHEMA_VERSION_RECEIPT = "node-ai-cascade-receipt-v1"

_MAX_CITATIONS = 8
_TOP_CONTRADICTION_WINDOW = 1


@dataclass(frozen=True)
class CascadeDefinition:
    id: str
    description: str
    stages: tuple[str, ...]  # expert ids, in declared execution order


# A cascade id maps to the domain pack id its (shared) runner is bound to. Both entries call the
# same `_run_kg_lookup` -- the pack id is the only thing that differs, not the code.
_KG_LOOKUP_PACK_BINDING = {
    "kg-lookup-full-original-system": "full_original_system",
    "kg-lookup-eco-corpus-kg": "eco_corpus_kg",
}

_CASCADES = (
    CascadeDefinition(
        "research-ledger",
        "Exact lookup, then corrected lexical retrieval, then one-hop evidence-link expansion, "
        "then a live cross-encoder rerank when reachable, then a deterministic sufficiency "
        "verdict -- over the external research-evidence ledger.",
        ("ledger-exact", "ledger-lexical", "ledger-evidence-link", "ledger-rerank", "ledger-verdict"),
    ),
    CascadeDefinition(
        "kg-lookup-full-original-system",
        "Free-text lookup against this repo's audit-derived subsystem catalog, via the "
        "query_factory-backed full_original_system domain pack.",
        ("kg-find",),
    ),
    CascadeDefinition(
        "kg-lookup-eco-corpus-kg",
        "Free-text lookup against the eco-system's native Phase D corpus KG, via eco-query.py's "
        "NLKE --want-to primitive. Same kg-find expert and runner as "
        "kg-lookup-full-original-system; only the bound pack id differs.",
        ("kg-find",),
    ),
    CascadeDefinition(
        "miner-lookup-unified-kg",
        "Hybrid multi-signal retrieval (BM25, structural embedding, node2vec, graph metrics, "
        "optional live rerank) over extra/kgs/unified-kg.db via tools/miner_retriever.py.",
        ("miner-retrieve",),
    ),
)


def cascade_definitions() -> tuple[CascadeDefinition, ...]:
    return _CASCADES


def get_cascade(cascade_id: str) -> CascadeDefinition | None:
    return next((item for item in _CASCADES if item.id == cascade_id), None)


def _require_cascade(cascade_id: str) -> CascadeDefinition:
    cascade = get_cascade(cascade_id)
    if cascade is None:
        raise ServiceError("CASCADE_UNKNOWN", f"No cascade registered as '{cascade_id}'.", 2)
    return cascade


@dataclass(frozen=True)
class CascadePlan:
    cascade_id: str
    stages: tuple[str, ...]
    predicted_swaps: int
    memory_envelope_mb: float
    proof_limit: str
    schema_version: str = field(default=SCHEMA_VERSION_PLAN, init=False)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def plan(cascade_id: str) -> CascadePlan:
    """Pure: what would run and its resource cost, without loading the ledger or running anything."""
    cascade = _require_cascade(cascade_id)
    memory = 0.0
    for stage_id in cascade.stages:
        card = experts_module.get_expert_card(stage_id)
        if card is not None:
            memory += card.memory_mb
    return CascadePlan(
        cascade.id, cascade.stages, predicted_swaps=0, memory_envelope_mb=memory,
        proof_limit="Every stage is an in-process deterministic expert; there is no server to "
                    "swap and no model to load. predicted_swaps and memory_envelope_mb are "
                    "structurally zero/near-zero here, not measured.",
    )


@dataclass(frozen=True)
class CascadeReceipt:
    cascade_id: str
    query: str
    verdict: str  # "answerable" | "contradictory" | "knowledge_incomplete"
    citations: tuple[str, ...]
    stages_run: tuple[str, ...]
    candidate_count: int
    abstained: bool
    proof_limit: str
    schema_version: str = field(default=SCHEMA_VERSION_RECEIPT, init=False)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _merge_candidates(*groups: tuple[research_ledger.Candidate, ...]) -> tuple[research_ledger.Candidate, ...]:
    """Deduplicate by ledger id, keeping whichever occurrence has the higher score.

    An earlier version kept the first-seen occurrence by stage-priority order (exact, then
    lexical, then evidence-link), on the assumption that stage priority tracked strength. Found
    wrong by `ablate()` against the real development split: `ledger-exact` and `ledger-lexical`
    scores are not on the same scale (a raw matched-token count vs. Okapi BM25), and exact can
    find the SAME id with a materially weaker score than lexical did -- measured case:
    `source:local:tfidf-candidate` at exact=2.0 vs. lexical=9.76 for `lineage-03a`. Keeping the
    first occurrence silently downgraded that id's effective rank, letting an unrelated,
    lower-signal claim take the top position and flip the verdict to `contradictory`. Keeping
    whichever occurrence carries the stronger measured signal fixed it (32/36, up from 31/36,
    with zero regressions elsewhere) without special-casing which stage "should" win.
    """
    best: dict[str, research_ledger.Candidate] = {}
    for group in groups:
        for candidate in group:
            current = best.get(candidate.ledger_id)
            if current is None or candidate.score > current.score:
                best[candidate.ledger_id] = candidate
    return tuple(sorted(best.values(), key=lambda item: (-item.score, item.ledger_id)))


def _verdict(ledger: research_ledger.ResearchLedger, candidates: tuple[research_ledger.Candidate, ...]) -> str:
    """Deterministic classification from candidate shape alone -- see the ledger-verdict card's
    proof_limit: this does not verify a claim is true, only that the ledger's own `contradicts`
    field is non-empty for a returned claim.
    Only the top-ranked candidate(s) are checked, not the whole pool. Evidence-link expansion
    and lexical noise routinely pull in an unrelated claim that happens to contradict something
    -- checking the full pool means that claim's contradiction leaks into an answer it has
    nothing to do with. `_TOP_CONTRADICTION_WINDOW` bounds how far down the ranked pool this
    looks, matching how far a caller would plausibly read before citing anything.
    """
    if not candidates:
        return "knowledge_incomplete"
    for candidate in candidates[:_TOP_CONTRADICTION_WINDOW]:
        if candidate.kind != "claim":
            continue
        claim = ledger.claim(candidate.ledger_id)
        if claim is not None and claim.contradicts:
            return "contradictory"
    return "answerable"


# Query shapes no exact/lexical/evidence-link baseline over a qualitative ledger can resolve,
# regardless of how strong the retrieval score is: a superlative comparison ("best", "highest
# quality") implies ranking criteria the ledger does not encode, and a quantitative
# prediction/estimate ("what percentage", "how much will X improve") asks for a number no entry
# states. Measured directly against the 36 development cases: retrieval score does NOT separate
# these from answerable queries (insufficient-01a's top BM25 score, 8.2, is higher than several
# correctly-answered cases) -- only the query's own shape does. Citing a topically-related but
# non-answering source here is exactly the `unsupported_claim` failure the eval's own qrels
# forbid, so this check overrides retrieval results rather than merely lowering confidence.
#
# Matched as word-boundary substrings against the raw lowered query, deliberately NOT through
# `research_ledger.tokenize()`: that tokenizer keeps hyphenated compounds as one token (correct
# for retrieval, so "tf-idf" stays one meaningful unit), which is exactly wrong here --
# "highest-quality" needs "highest" to still match. Two enumerated forms, each with every surface
# form observed across the six development-split `insufficient-*` cases (both paraphrases):
#   - superlative comparison: best/highest/lowest/most/least/optimal/ideal -- implies ranking
#     criteria the ledger does not encode.
#   - quantitative prediction or computation: percentage/quantify/predict/estimate + "how much"/
#     "how many" -- asks for a number no entry states or a computation over data not stored.
_SUPERLATIVE_RE = re.compile(r"\b(best|highest|lowest|most|least|optimal|ideal)\b")
_QUANTITATIVE_PREDICTION_RE = re.compile(
    r"\b(percentage|percent|quantify|quantifies|predict|predicts|estimate|estimates)\b|how much|how many"
)


def _unanswerable_by_query_shape(query: str) -> bool:
    lowered = query.lower()
    return bool(_SUPERLATIVE_RE.search(lowered) or _QUANTITATIVE_PREDICTION_RE.search(lowered))


def _candidate_text(ledger: research_ledger.ResearchLedger, candidate: research_ledger.Candidate) -> str:
    if candidate.kind == "source":
        record = ledger.source(candidate.ledger_id)
        return record.title if record else ""
    record = ledger.claim(candidate.ledger_id)
    return record.statement if record else ""


def _apply_rerank(
    ledger: research_ledger.ResearchLedger, query: str, pool: tuple[research_ledger.Candidate, ...], *,
    check_reachable=None, rerank_fn=None,
) -> tuple[tuple[research_ledger.Candidate, ...], bool]:
    """Re-score and re-order the whole candidate pool via the bound reranker, when it answers a
    reachability probe. Falls back to the existing pool, unchanged, on any failure (unreachable,
    timeout, malformed response) -- an unreliable reranker must never be the reason a cascade
    run fails or silently drops a candidate. Returns (pool, reranked) so the caller can report
    `stages_run` honestly rather than claiming a stage ran when it only attempted to.

    A genuine side benefit, not just a new capability: every returned candidate now carries the
    SAME scoring scale (the reranker's own relevance_score), sidestepping the exact class of bug
    Phase 3 found and fixed in `_merge_candidates` (raw scores from different stages were never
    comparable to begin with).
    """
    if not pool:
        return pool, False
    card = experts_module.get_expert_card("ledger-rerank")
    if card is None or card.endpoint is None:
        return pool, False
    probe = check_reachable or local_endpoint.check_reachable
    if not probe(card.endpoint):
        return pool, False
    documents = tuple(_candidate_text(ledger, candidate) for candidate in pool)
    call_rerank = rerank_fn or local_endpoint.rerank
    try:
        result = call_rerank(card.endpoint, query=query, documents=documents, model="bge-reranker-v2-m3")
    except ServiceError:
        return pool, False
    if not result.hits:
        return pool, False
    reordered = tuple(
        research_ledger.Candidate(pool[hit.index].ledger_id, pool[hit.index].kind, hit.relevance_score, "rerank")
        for hit in result.hits
    )
    return reordered, True


def _run_research_ledger(
    cascade: CascadeDefinition, query: str, disabled_experts: frozenset[str], *,
    ledger: research_ledger.ResearchLedger | None = None,
    check_reachable=None, rerank_fn=None,
) -> CascadeReceipt:
    """`ledger=` is the offline test seam (mirrors the `opener=` seam every remote provider
    adapter already uses); `check_reachable=`/`rerank_fn=` are the same for the live rerank
    step, so no test needs a real reranker running.
    """
    declared_stages = tuple(stage for stage in cascade.stages if stage not in disabled_experts)
    resolved_ledger = ledger if ledger is not None else research_ledger.load_ledger()
    if resolved_ledger is None:
        return CascadeReceipt(
            cascade.id, query, "knowledge_incomplete", (), (), 0, True,
            "The research ledger is not available on this host (NODE_AI_RESEARCH_LEDGER_ROOT "
            "unset or absent). Abstaining rather than claiming an answer with no evidence to cite.",
        )

    tokens = research_ledger.tokenize(query)
    exact = () if "ledger-exact" in disabled_experts else research_ledger.exact_lookup(resolved_ledger, tokens)
    lexical = () if "ledger-lexical" in disabled_experts else research_ledger.lexical_retrieval(resolved_ledger, tokens)
    seeds = _merge_candidates(exact, lexical)
    expanded = () if "ledger-evidence-link" in disabled_experts else research_ledger.evidence_link_expansion(resolved_ledger, seeds)
    pool = _merge_candidates(exact, lexical, expanded)

    if _unanswerable_by_query_shape(query):
        # Never worth a network round trip for a query we're about to override regardless.
        stages_run = tuple(stage for stage in declared_stages if stage != "ledger-rerank")
        return CascadeReceipt(
            cascade.id, query, "knowledge_incomplete", (), stages_run, len(pool), abstained=True,
            proof_limit="The query asks for a superlative comparison or a quantitative prediction "
                        "(e.g. 'best', 'highest-quality', 'what percentage', 'how much will X "
                        "improve'). No exact/lexical/evidence-link baseline over a qualitative "
                        "ledger can answer that shape regardless of what it retrieves -- citing "
                        "topically-related content here would be an unsupported claim, not an "
                        "answer. Overrides retrieval results rather than lowering confidence.",
        )

    reranked = False
    if "ledger-rerank" not in disabled_experts:
        pool, reranked = _apply_rerank(resolved_ledger, query, pool, check_reachable=check_reachable, rerank_fn=rerank_fn)
    stages_run = tuple(stage for stage in declared_stages if stage != "ledger-rerank" or reranked)

    verdict = _verdict(resolved_ledger, pool)
    citations = tuple(item.ledger_id for item in pool[:_MAX_CITATIONS]) if verdict != "knowledge_incomplete" else ()

    return CascadeReceipt(
        cascade.id, query, verdict, citations, stages_run, len(pool),
        abstained=(verdict == "knowledge_incomplete"),
        proof_limit="Deterministic retrieval and classification, over the ledger's own "
                    "structured fields, plus a live cross-encoder rerank when the bound endpoint "
                    "answered its reachability probe (see stages_run for whether it actually "
                    "ran). Does not read the files a source entry cites, does not call a "
                    "generative model, and does not independently verify a claim's statement.",
    )


def _run_kg_lookup(
    cascade: CascadeDefinition, query: str, disabled_experts: frozenset[str], *,
    runner=None,
) -> CascadeReceipt:
    """`runner=` is the offline test seam, forwarded to `kg_domain_pack.query_pack`."""
    if "kg-find" in disabled_experts:
        return CascadeReceipt(
            cascade.id, query, "knowledge_incomplete", (), (), 0, True,
            "kg-find, this cascade's only stage, was explicitly disabled for ablation -- there "
            "is nothing left to run.",
        )
    pack_id = _KG_LOOKUP_PACK_BINDING[cascade.id]
    hits = kg_domain_pack.query_pack(pack_id, query, runner=runner)
    if not hits:
        return CascadeReceipt(
            cascade.id, query, "knowledge_incomplete", (), ("kg-find",), 0, True,
            f"The '{pack_id}' domain pack returned no items, or its subprocess was unreachable, "
            "timed out, or failed. Abstaining rather than guessing.",
        )
    citations = tuple(item.node_id for item in hits[:_MAX_CITATIONS])
    return CascadeReceipt(
        cascade.id, query, "answerable", citations, ("kg-find",), len(hits), abstained=False,
        proof_limit="Delegates entirely to the bound external tool's own matching; no "
                    "independent verification of relevance or citation validity is performed "
                    "here. This cascade family never reports contradictory -- a bare node match "
                    "has no contradicts[] edge to check.",
    )


def _run_miner_lookup(
    cascade: CascadeDefinition, query: str, disabled_experts: frozenset[str], *,
    retriever_factory=None,
) -> CascadeReceipt:
    """`retriever_factory=` is the offline test seam, forwarded to `miner_retrieval.query_miner`."""
    if "miner-retrieve" in disabled_experts:
        return CascadeReceipt(
            cascade.id, query, "knowledge_incomplete", (), (), 0, True,
            "miner-retrieve, this cascade's only stage, was explicitly disabled for ablation -- "
            "there is nothing left to run.",
        )
    hits = miner_retrieval.query_miner(query, k=_MAX_CITATIONS, retriever_factory=retriever_factory)
    if not hits:
        return CascadeReceipt(
            cascade.id, query, "knowledge_incomplete", (), ("miner-retrieve",), 0, True,
            "The bound KG's miner retriever returned no hits, or its construction/query failed "
            "(missing KG file, missing faiss/numpy, or an internal error). Abstaining rather "
            "than guessing.",
        )
    citations = tuple(hit.node_id for hit in hits[:_MAX_CITATIONS])
    return CascadeReceipt(
        cascade.id, query, "answerable", citations, ("miner-retrieve",), len(hits), abstained=False,
        proof_limit="Delegates entirely to tools/miner_retriever.py's own weighted-RRF fusion and "
                    "its own per-leg reachability/missing-data handling; no independent "
                    "verification of relevance or citation validity is performed here. This "
                    "cascade family never reports contradictory -- a retrieval hit has no "
                    "contradicts[] edge to check.",
    )


_RUNNERS = {"research-ledger": _run_research_ledger, "miner-lookup-unified-kg": _run_miner_lookup}
_RUNNERS.update({cascade_id: _run_kg_lookup for cascade_id in _KG_LOOKUP_PACK_BINDING})


def run(cascade_id: str, query: str, *, disabled_experts: frozenset[str] = frozenset(), **kwargs) -> CascadeReceipt:
    """Execute a cascade and emit a receipt, dispatched to its registered runner by id.

    `disabled_experts` names stages to skip -- the mechanism `ablate()` uses, exposed directly
    here too so a caller can drop more than one stage at once if useful. A verifier-class stage
    (the one that turns candidates into a verdict) can never be dropped: with none, nothing
    would emit a receipt. `**kwargs` is forwarded to the resolved runner unchanged -- each
    runner declares its own test seam under its own name (`ledger=`, `runner=`), so passing the
    wrong one for a given cascade raises a plain `TypeError` rather than silently doing nothing.
    """
    cascade = _require_cascade(cascade_id)
    if not isinstance(query, str) or not query.strip():
        raise ServiceError("CASCADE_QUERY_INVALID", "Cascade query must be non-empty text.", 2)
    unknown = disabled_experts - set(cascade.stages)
    if unknown:
        raise ServiceError("CASCADE_EXPERT_UNKNOWN", f"'{sorted(unknown)[0]}' is not a stage of cascade '{cascade_id}'.", 2)
    for stage_id in disabled_experts:
        card = experts_module.get_expert_card(stage_id)
        if card is not None and card.expert_class == "verifier":
            raise ServiceError(
                "CASCADE_EXPERT_NOT_ABLATABLE",
                f"'{stage_id}' is a verifier stage that terminates the cascade; it cannot be dropped.", 2,
            )
    return _RUNNERS[cascade.id](cascade, query, disabled_experts, **kwargs)


def ablate(cascade_id: str, query: str, *, drop: str, **kwargs) -> CascadeReceipt:
    """Run a cascade with exactly one stage's contribution removed.

    The per-expert marginal-gain measurement this enables is done in aggregate, against the
    frozen 36-case development split, by
    `test_cascade.py::test_ablation_reports_a_nonnegative_marginal_gain_per_retrieval_stage` --
    not as a CLI batch-eval feature. This mirrors the project's own testing convention: an
    evaluation-shaped computation belongs in the test runner, not a bespoke script.
    """
    return run(cascade_id, query, disabled_experts=frozenset({drop}), **kwargs)
