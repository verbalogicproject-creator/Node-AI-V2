"""Expert-card registry for the cascade: what each participant declares about itself.

Card shape follows `micro-moe` doc `14-SWARM-MOE-OF-MICRO-MODELS.md`'s "expert card" — id,
class, capabilities, accepts/emits, and an honest declaration of when it abstains — so the
cascade's router reads metadata instead of hardcoding per-expert knowledge. `class` follows the
same document's heterogeneous expert taxonomy (D/F/E/L/V), narrowed to the two classes Phase 2
actually populates.

Reuses `providers.common.ProviderCapabilities`' tri-state honesty discipline in spirit: a card
declares what is *configured* (always, for these in-process experts) separately from anything
that would need a live check, and this module performs no I/O and opens no network socket.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

SCHEMA_VERSION = "node-ai-expert-card-v1"

_CLASSES = frozenset({"deterministic", "feature", "embedding", "micro-llm", "verifier"})


@dataclass(frozen=True)
class ExpertCard:
    id: str
    expert_class: str
    capabilities: tuple[str, ...]
    accepts: tuple[str, ...]
    emits: tuple[str, ...]
    tenant: str
    abstains_when: tuple[str, ...]
    verifier: str | None
    proof_limit: str
    memory_mb: float = 0.0
    latency_profile_ms: dict[str, float] = field(default_factory=dict)
    endpoint: str | None = None  # fixed loopback URL, for experts bound to one known service

    def __post_init__(self):
        if self.expert_class not in _CLASSES:
            raise ValueError(f"Unknown expert class {self.expert_class!r} for {self.id!r}.")

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["class"] = data.pop("expert_class")
        data["schema_version"] = SCHEMA_VERSION
        return data


# Phase 2 population: the three baselines `SPLIT-MANIFEST.json` names
# (`baseline_comparisons: [exact, lexical, evidence_link_expansion]`), plus the deterministic
# verdict step that turns candidates into one of the eval's three expected statuses. All four
# are pure Python over an in-memory ledger — `tenant: local-process`, no endpoint, no serving
# contract, because nothing here is an HTTP service.
_CARDS = (
    ExpertCard(
        "ledger-exact", "deterministic",
        capabilities=("exact-identifier-match",),
        accepts=("query_tokens", "research_ledger"),
        emits=("candidates",),
        tenant="local-process",
        abstains_when=("no entry's full token set is a subset of the query",),
        verifier=None,
        proof_limit="High precision, low recall by design: the weak baseline the other two "
                     "stages are compared against, not the primary retrieval mechanism.",
    ),
    ExpertCard(
        "ledger-lexical", "deterministic",
        capabilities=("bm25-retrieval",),
        accepts=("query_tokens", "research_ledger"),
        emits=("candidates",),
        tenant="local-process",
        abstains_when=("every candidate scores zero",),
        verifier=None,
        proof_limit="Corrected relative to naive substring/name-only matching (stopword-filtered, "
                     "scored over title/statement/section, not identifiers alone), not relative to "
                     "a semantic embedding baseline -- none exists yet.",
    ),
    ExpertCard(
        "ledger-evidence-link", "deterministic",
        capabilities=("one-hop-supports-contradicts-expansion",),
        accepts=("candidates", "research_ledger"),
        emits=("candidates",),
        tenant="local-process",
        abstains_when=("no seed candidate has any supports/contradicts edge",),
        verifier=None,
        proof_limit="One hop only. A claim's `cite:N` references are a separate, unresolved "
                     "citation namespace this stage does not follow.",
    ),
    ExpertCard(
        "ledger-verdict", "verifier",
        capabilities=("sufficiency-classification",),
        accepts=("candidates",),
        emits=("verdict", "citations"),
        tenant="local-process",
        abstains_when=("candidate set is empty after all three retrieval stages",),
        verifier="ledger-verdict",
        proof_limit="Classifies answerable/contradictory/knowledge_incomplete from candidate "
                     "shape alone. It does not verify the underlying claim is true -- only that "
                     "the ledger's own contradicts[] field is non-empty for a returned candidate.",
    ),
    # Phase 3: a genuinely different corpus type (typed graph nodes via subprocess, not ledger
    # source/claim records), sharing this exact card and runner across two domain packs
    # (`kg-lookup-full-original-system`, `kg-lookup-eco-corpus-kg`) -- see
    # `node_ai/kg_domain_pack.py` and `cascade.py`'s runner dispatch table. Proves the
    # expert-card/cascade/CLI plumbing is corpus-neutral by construction: only which pack a
    # cascade id is bound to differs, never this card or the code that reads it.
    ExpertCard(
        "kg-find", "deterministic",
        capabilities=("subprocess-graph-query",),
        accepts=("query_text", "domain_pack"),
        emits=("graph_hits",),
        tenant="external-process",
        abstains_when=("the bound domain pack's subprocess is unreachable, times out, or returns no items",),
        verifier=None,
        proof_limit="Delegates matching entirely to the bound external tool (query_factory's "
                     "typed graph adapter, or eco-query.py's NLKE structural match). Node AI "
                     "does not re-rank, re-score, or verify what the subprocess returns, and "
                     "reports only answerable/knowledge_incomplete -- graph-node lookup has no "
                     "contradicts[] edge, so this class of cascade never reports contradictory.",
    ),
    # Phase 4's E-expert (embedding class, per the roadmap's "E-experts: embedding/retrieval"
    # grouping). A real cross-encoder relevance signal over the whole candidate pool, replacing
    # the incommensurable per-stage scores _merge_candidates otherwise has to compare (the exact
    # bug found and fixed in Phase 3). Reached over loopback HTTP, not a subprocess -- tenant
    # "local-http" distinguishes this failure mode (connection refused/timeout) from kg-find's
    # (process not found). Gated by local_endpoint.check_reachable(); never attempted against an
    # endpoint that hasn't answered a liveness probe. `ledger-embed` (semantic candidate
    # generation) is deliberately NOT registered yet -- see local_endpoint.embed()'s own
    # docstring for why: its document-side prompt-prefix convention is unverified on this device.
    ExpertCard(
        "ledger-rerank", "embedding",
        capabilities=("cross-encoder-relevance",),
        accepts=("candidates", "query_text"),
        emits=("reranked-candidates",),
        tenant="local-http",
        endpoint="http://127.0.0.1:8144",
        abstains_when=("the bound endpoint fails its reachability probe", "the candidate pool is empty"),
        verifier=None,
        proof_limit="Applies the bound reranker's own relevance scoring; does not independently "
                     "verify a candidate's content against the query. No model has been "
                     "qualified through this path -- see docs/providers/LOCAL-ENDPOINT.md for "
                     "what is and isn't measured.",
        memory_mb=497.0,  # measured live 2026-09-15 (pid 24033 RSS), docs/providers/LOCAL-SERVING-LANES.md
    ),
    # Alignment-review addendum (2026-09-17): a second, genuinely different F-expert (feature
    # class per the micro-moe taxonomy) -- tools/miner_retriever.py's weighted-RRF fusion over up
    # to 5 signals (BM25, structural embedding, node2vec, graph metrics, optional live rerank),
    # bound to one real project KG rather than the synthetic research-evidence ledger. See
    # node_ai/miner_retrieval.py for the wrapper and its recorded KG-divergence finding.
    ExpertCard(
        "miner-retrieve", "feature",
        capabilities=("hybrid-multi-signal-retrieval",),
        accepts=("query_text",),
        emits=("graph_hits",),
        tenant="local-process",
        abstains_when=("the bound KG file is unavailable", "the fused candidate pool is empty"),
        verifier=None,
        proof_limit="Delegates entirely to tools/miner_retriever.py's own fusion and its own "
                     "internal reachability/missing-data handling for each of its 5 signal legs; "
                     "this card does not independently verify a hit's relevance. Bound to one "
                     "fixed KG (extra/kgs/unified-kg.db, the tool's own documented default) that "
                     "has a byte-divergent same-named copy elsewhere on this device with a "
                     "different edge count -- see node_ai/miner_retrieval.py's module docstring. "
                     "No frozen answer key exists to grade this cascade's accuracy, matching the "
                     "kg-find kg-lookup cascades. Memory footprint (in-process FTS5 + node index, "
                     "plus dense/n2v vectors loaded from miner_results.db) has not been measured.",
    ),
)


def expert_cards() -> tuple[ExpertCard, ...]:
    return _CARDS


def get_expert_card(expert_id: str) -> ExpertCard | None:
    return next((item for item in _CARDS if item.id == expert_id), None)
