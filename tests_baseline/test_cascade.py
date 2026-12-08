"""Offline tests for the research-ledger cascade: plan/run over synthetic fixtures, plus one
integration check against the real 36-case development split (`NODE_AI_RESEARCH_LEDGER_ROOT`,
default `/root/micro-moe`), skipped cleanly when that external fixture is absent.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from node_ai import cascade, experts, local_endpoint, miner_retrieval, research_ledger
from node_ai.contracts import ServiceError


@pytest.fixture(autouse=True)
def _no_reranker_reachable_by_default(monkeypatch):
    """Cycle 2 Phase 4's `research-ledger` cascade probes a real reranker endpoint
    (local_endpoint.check_reachable) when a caller doesn't inject `check_reachable=` explicitly.
    Every test in this module that doesn't test rerank specifically must stay offline -- this
    keeps the module-level default a guaranteed False rather than a real (if fast, since
    "connection refused" on a closed local port returns near-instantly) network attempt.
    A test that passes `check_reachable=` directly to `cascade.run`/`cascade.ablate` overrides
    this at the call site: that value is a plain function argument to `_run_research_ledger`,
    never routed through the patched module attribute at all.
    """
    monkeypatch.setattr(local_endpoint, "check_reachable", lambda endpoint, **kwargs: False)


@pytest.fixture(autouse=True)
def _no_real_miner_retriever_by_default(monkeypatch):
    """Same discipline as the reranker fixture above, for `miner-lookup-unified-kg`: a test that
    doesn't pass `retriever_factory=` explicitly must never construct a real MinerRetriever
    (which opens a real KG file and, without faiss/numpy, degrades rather than erroring -- either
    way, not something the offline suite should ever actually do).
    """
    def _refuse(kg_path):
        raise AssertionError("a test invoked the real MinerRetriever default without retriever_factory=")

    monkeypatch.setattr(miner_retrieval, "_default_retriever", _refuse)


def _ledger(claims=(), sources=()):
    return research_ledger.ResearchLedger("synthetic", tuple(sources), tuple(claims))


def _source(stable_id, title, kind="local-source", location="home:x"):
    return research_ledger.SourceRecord(
        stable_id, title, kind, location, "resolved-local", None, research_ledger.tokenize(title),
    )


def _claim(claim_id, statement, *, supports=(), contradicts=()):
    return research_ledger.ClaimRecord(
        claim_id, statement, "doc.md", "section", tuple(supports), tuple(contradicts),
        "observed", None, research_ledger.tokenize(statement),
    )


def test_plan_declares_the_five_stages_in_order_with_zero_swaps():
    result = cascade.plan("research-ledger")
    assert result.schema_version == "node-ai-cascade-plan-v1"
    assert result.stages == (
        "ledger-exact", "ledger-lexical", "ledger-evidence-link", "ledger-rerank", "ledger-verdict",
    )
    assert result.predicted_swaps == 0
    # ledger-rerank's card declares a real measured memory figure (497 MB, Phase 1's live
    # probe) rather than the free in-process default -- plan() sums exactly this.
    assert result.memory_envelope_mb == 497.0


def test_plan_rejects_an_unregistered_cascade_id():
    with pytest.raises(ServiceError) as excinfo:
        cascade.plan("no-such-cascade")
    assert excinfo.value.code == "CASCADE_UNKNOWN"


def test_run_rejects_an_unregistered_cascade_id():
    with pytest.raises(ServiceError):
        cascade.run("no-such-cascade", "a query", ledger=_ledger())


def test_run_rejects_empty_query():
    with pytest.raises(ServiceError) as excinfo:
        cascade.run("research-ledger", "   ", ledger=_ledger())
    assert excinfo.value.code == "CASCADE_QUERY_INVALID"


def test_run_abstains_honestly_when_the_ledger_is_unavailable(monkeypatch):
    monkeypatch.setattr(research_ledger, "load_ledger", lambda root=None: None)
    receipt = cascade.run("research-ledger", "any query at all")
    assert receipt.verdict == "knowledge_incomplete"
    assert receipt.abstained is True
    assert receipt.citations == ()
    assert "not available" in receipt.proof_limit


def test_run_answers_from_an_exact_title_match():
    ledger = _ledger(sources=[_source("source:local:widget-parser", "Widget parser")])
    receipt = cascade.run("research-ledger", "Where is the widget parser implemented?", ledger=ledger)
    assert receipt.verdict == "answerable"
    assert not receipt.abstained
    assert "source:local:widget-parser" in receipt.citations
    assert receipt.stages_run == ("ledger-exact", "ledger-lexical", "ledger-evidence-link", "ledger-verdict")


def test_run_flags_contradictory_when_the_top_candidate_claim_has_a_contradicts_edge():
    ledger = _ledger(claims=[
        _claim("claim:widget:002", "The parser does not handle nested braces despite claims otherwise",
               contradicts=["claim:widget:001"]),
    ])
    receipt = cascade.run("research-ledger", "does the parser handle nested braces", ledger=ledger)
    assert receipt.verdict == "contradictory"


def test_run_does_not_let_a_noisy_lower_ranked_claim_flip_the_verdict():
    # The correct top match has no contradiction; an unrelated, weakly-matching claim two ranks
    # down does. The whole-pool bug this guards against: a single noisy candidate anywhere in
    # the pool must not override what the best-ranked evidence actually says.
    ledger = _ledger(claims=[
        _claim("claim:identity:002", "same name local files are not proven original attachments"),
        _claim("claim:lexical:002", "the local candidate tokenizer contradicts a historical description",
               contradicts=["cite:96"]),
    ])
    receipt = cascade.run(
        "research-ledger", "are same-name local files proven to be the original attachments", ledger=ledger,
    )
    assert receipt.verdict == "answerable"


def test_run_abstains_on_a_superlative_comparison_query_even_with_strong_matches():
    ledger = _ledger(sources=[_source("source:local:gemma-models", "Gemma model roster")])
    receipt = cascade.run("research-ledger", "Which observed local model is best for synthesis?", ledger=ledger)
    assert receipt.verdict == "knowledge_incomplete"
    assert receipt.abstained is True
    assert receipt.citations == ()


def test_run_abstains_on_a_hyphenated_superlative():
    ledger = _ledger(sources=[_source("source:local:gemma-4b", "Gemma 4B generator")])
    receipt = cascade.run(
        "research-ledger", "Select the highest-quality generator from file size alone.", ledger=ledger,
    )
    assert receipt.abstained is True


@pytest.mark.parametrize("query", [
    "What percentage of sampled negatives are unknown positives?",
    "Quantify false-negative contamination in the ranker data.",
    "How much recall will BM25S improve on this corpus?",
    "Predict the exact local recall gain from adopting BM25S.",
])
def test_run_abstains_on_quantitative_prediction_queries(query):
    ledger = _ledger(claims=[_claim("claim:graph:001", "Atlas ranker training collapses typed edges")])
    receipt = cascade.run("research-ledger", query, ledger=ledger)
    assert receipt.abstained is True


def test_run_abstains_when_nothing_matches_and_the_query_shape_is_ordinary():
    ledger = _ledger(sources=[_source("source:local:widget-parser", "Widget parser")])
    receipt = cascade.run("research-ledger", "completely unrelated vocabulary here", ledger=ledger)
    assert receipt.verdict == "knowledge_incomplete"
    assert receipt.candidate_count == 0


def test_every_stage_in_every_cascade_definition_has_a_registered_expert_card():
    for definition in cascade.cascade_definitions():
        for stage_id in definition.stages:
            assert experts.get_expert_card(stage_id) is not None, f"{stage_id} has no expert card"


def test_merge_candidates_keeps_the_higher_scored_occurrence_not_the_first_seen_one():
    # The real bug this guards against: exact_lookup can find the same id lexical did with a
    # materially weaker score. "First occurrence wins" silently downgraded that id's effective
    # rank; keeping the max score does not.
    weak = research_ledger.Candidate("source:local:x", "source", 2.0, "exact")
    strong = research_ledger.Candidate("source:local:x", "source", 9.76, "lexical")
    merged = cascade._merge_candidates((weak,), (strong,))
    assert merged == (strong,)
    # Order of the groups must not matter -- the higher score wins either way.
    merged_reversed = cascade._merge_candidates((strong,), (weak,))
    assert merged_reversed == (strong,)


# --- Cycle 2 Phase 4: ledger-rerank, the first live E-expert -----------------------------------

def _fake_rerank_hit(index, score):
    class _Hit:
        def __init__(self, index, relevance_score):
            self.index, self.relevance_score = index, relevance_score
    return _Hit(index, score)


def _fake_rerank_result(hits):
    class _Result:
        def __init__(self, hits):
            self.hits = hits
    return _Result(hits)


def test_rerank_is_skipped_and_absent_from_stages_run_when_unreachable():
    ledger = _ledger(sources=[_source("source:local:widget-parser", "Widget parser")])
    receipt = cascade.run(
        "research-ledger", "Where is the widget parser implemented?", ledger=ledger,
        check_reachable=lambda endpoint: False,
    )
    assert "ledger-rerank" not in receipt.stages_run
    assert receipt.verdict == "answerable"  # falls back to the existing pool, unaffected


def test_rerank_reorders_the_pool_and_appears_in_stages_run_when_reachable():
    ledger = _ledger(sources=[
        _source("source:local:widget-parser", "Widget parser implementation guide"),
        _source("source:local:widget-other", "Widget parser related utility"),
    ])
    baseline = cascade.run(
        "research-ledger", "Where is the widget parser?", ledger=ledger, check_reachable=lambda endpoint: False,
    )
    # Whatever the pre-rerank pool order actually is (a lexical BM25 tie-break, not asserted
    # here), the reranker flips it: force the LAST document in the pool to win, regardless of
    # which source that happens to be.
    receipt = cascade.run(
        "research-ledger", "Where is the widget parser?", ledger=ledger,
        check_reachable=lambda endpoint: True,
        rerank_fn=lambda endpoint, *, documents, **kw: _fake_rerank_result(
            [_fake_rerank_hit(len(documents) - 1, 9.0), _fake_rerank_hit(0, 1.0)],
        ),
    )
    assert "ledger-rerank" in receipt.stages_run
    assert receipt.citations[0] != baseline.citations[0]  # rerank genuinely changed the winner
    assert set(receipt.citations) == set(baseline.citations)  # same candidates, different order


def test_rerank_falls_back_unchanged_when_the_call_raises():
    ledger = _ledger(sources=[_source("source:local:widget-parser", "Widget parser")])

    def broken_rerank(endpoint, **kw):
        raise ServiceError("PROVIDER_TIMEOUT", "boom")

    receipt = cascade.run(
        "research-ledger", "Where is the widget parser implemented?", ledger=ledger,
        check_reachable=lambda endpoint: True, rerank_fn=broken_rerank,
    )
    assert "ledger-rerank" not in receipt.stages_run
    assert receipt.verdict == "answerable"


def test_rerank_falls_back_unchanged_when_the_result_has_no_hits():
    ledger = _ledger(sources=[_source("source:local:widget-parser", "Widget parser")])
    receipt = cascade.run(
        "research-ledger", "Where is the widget parser implemented?", ledger=ledger,
        check_reachable=lambda endpoint: True,
        rerank_fn=lambda endpoint, **kw: _fake_rerank_result([]),
    )
    assert "ledger-rerank" not in receipt.stages_run
    assert receipt.verdict == "answerable"


def test_rerank_is_never_attempted_for_an_empty_candidate_pool():
    calls = []
    ledger = _ledger()  # nothing to find
    cascade.run(
        "research-ledger", "completely unrelated vocabulary here", ledger=ledger,
        check_reachable=lambda endpoint: calls.append(endpoint) or True,
    )
    assert calls == []  # never even probed -- nothing to rerank


def test_rerank_is_never_attempted_for_a_superlative_query_overridden_before_retrieval_matters():
    calls = []
    ledger = _ledger(sources=[_source("source:local:gemma-models", "Gemma model roster")])
    cascade.run(
        "research-ledger", "Which observed local model is best for synthesis?", ledger=ledger,
        check_reachable=lambda endpoint: calls.append(endpoint) or True,
    )
    assert calls == []  # a query-shape override must never pay for a network round trip first


def test_rerank_output_is_on_one_comparable_scale_not_mixed_stage_scores():
    # The scoring-incommensurability class of bug Phase 3 found in _merge_candidates cannot
    # recur through rerank: every returned candidate's score is the reranker's own
    # relevance_score, never a raw exact/lexical score smuggled through.
    ledger = _ledger(sources=[
        _source("source:local:a", "Widget parser alpha"),
        _source("source:local:b", "Widget parser beta"),
    ])
    receipt = cascade.run(
        "research-ledger", "widget parser", ledger=ledger,
        check_reachable=lambda endpoint: True,
        rerank_fn=lambda endpoint, **kw: _fake_rerank_result([_fake_rerank_hit(0, 7.0), _fake_rerank_hit(1, 2.0)]),
    )
    assert receipt.citations == ("source:local:a", "source:local:b")


# --- ablate() and the runner dispatcher ----------------------------------------------------------

def test_ablate_drops_exactly_one_stage_and_reports_it_in_stages_run():
    ledger = _ledger(sources=[_source("source:local:widget-parser", "Widget parser")])
    receipt = cascade.ablate(
        "research-ledger", "Where is the widget parser implemented?", drop="ledger-lexical", ledger=ledger,
    )
    assert "ledger-lexical" not in receipt.stages_run
    assert receipt.stages_run == ("ledger-exact", "ledger-evidence-link", "ledger-verdict")


def test_ablate_can_flip_a_verdict_when_the_dropped_stage_was_load_bearing():
    # ledger-exact requires every one of an entry's own tokens to be a literal subset of the
    # query -- so it can never fire on a query that omits any of the title's words, while
    # ledger-lexical scores on partial overlap regardless. A title with words the query omits
    # isolates lexical as the sole finder, matching what the real dev-split measurement found:
    # ledger-lexical is the only stage that is ever uniquely load-bearing in this design.
    ledger = _ledger(sources=[_source("source:local:widget-parser", "Widget parser implementation guide")])
    with_lexical = cascade.run("research-ledger", "Where is the widget parser?", ledger=ledger)
    without_lexical = cascade.ablate("research-ledger", "Where is the widget parser?", drop="ledger-lexical", ledger=ledger)
    assert with_lexical.verdict == "answerable"
    assert without_lexical.verdict == "knowledge_incomplete"


def test_ablate_refuses_to_drop_the_verifier_stage():
    with pytest.raises(ServiceError) as excinfo:
        cascade.ablate("research-ledger", "any query", drop="ledger-verdict", ledger=_ledger())
    assert excinfo.value.code == "CASCADE_EXPERT_NOT_ABLATABLE"


def test_run_refuses_an_unknown_disabled_expert():
    with pytest.raises(ServiceError) as excinfo:
        cascade.run("research-ledger", "any query", disabled_experts=frozenset({"not-a-real-stage"}), ledger=_ledger())
    assert excinfo.value.code == "CASCADE_EXPERT_UNKNOWN"


def test_run_refuses_dropping_a_stage_that_belongs_to_a_different_cascade():
    with pytest.raises(ServiceError) as excinfo:
        cascade.run("kg-lookup-full-original-system", "any query", disabled_experts=frozenset({"ledger-exact"}))
    assert excinfo.value.code == "CASCADE_EXPERT_UNKNOWN"


# --- kg-lookup: a structurally different corpus, same shared plumbing ----------------------------

def _fake_kg_runner(payload, *, returncode=0):
    class _Completed:
        def __init__(self):
            self.returncode = returncode
            self.stdout = json.dumps(payload)

    def runner(argv, **kwargs):
        return _Completed()
    return runner


def test_kg_lookup_cascades_are_registered_with_one_shared_stage():
    for cascade_id in ("kg-lookup-full-original-system", "kg-lookup-eco-corpus-kg"):
        definition = cascade.get_cascade(cascade_id)
        assert definition is not None
        assert definition.stages == ("kg-find",)


def test_kg_lookup_full_original_system_normalizes_query_result_v1():
    payload = {"items": [{"id": "subsystem:nlke-app", "label": "NLKE-app", "kind": "subsystem", "score": 3.0}]}
    receipt = cascade.run(
        "kg-lookup-full-original-system", "NLKE", runner=_fake_kg_runner(payload),
    )
    assert receipt.verdict == "answerable"
    assert receipt.citations == ("subsystem:nlke-app",)
    assert receipt.stages_run == ("kg-find",)


def test_kg_lookup_eco_corpus_kg_normalizes_the_bare_node_array_with_the_same_expert():
    payload = [{"node_id": "code:doc_embeddings.py", "name": "doc_embeddings.py", "node_type": "code_unit", "score": 0.6}]
    receipt = cascade.run(
        "kg-lookup-eco-corpus-kg", "embed text into vectors", runner=_fake_kg_runner(payload),
    )
    assert receipt.verdict == "answerable"
    assert receipt.citations == ("code:doc_embeddings.py",)


def test_kg_lookup_abstains_honestly_when_the_pack_returns_nothing():
    receipt = cascade.run("kg-lookup-full-original-system", "no matches at all", runner=_fake_kg_runner([]))
    assert receipt.verdict == "knowledge_incomplete"
    assert receipt.abstained is True


def test_kg_lookup_never_reports_contradictory():
    # A bare node match has no contradicts[] edge to check -- this cascade family structurally
    # cannot produce that verdict, unlike research-ledger.
    payload = {"items": [{"id": "x", "label": "x", "kind": "subsystem", "score": 1.0}] * 5}
    receipt = cascade.run("kg-lookup-full-original-system", "term", runner=_fake_kg_runner(payload))
    assert receipt.verdict in ("answerable", "knowledge_incomplete")


def test_ablate_kg_lookups_only_stage_abstains_rather_than_crashing():
    receipt = cascade.ablate("kg-lookup-full-original-system", "term", drop="kg-find")
    assert receipt.verdict == "knowledge_incomplete"
    assert receipt.abstained is True


# --- miner-lookup-unified-kg: a third corpus family, same shared plumbing ----------------------

class _FakeMinerHit:
    def __init__(self, node_id, name, type_=None, score=1.0):
        self.node_id = node_id
        self.name = name
        self.type = type_
        self.score = score


class _FakeMinerRetriever:
    def __init__(self, hits=()):
        self._hits = hits
        self.closed = False

    def query(self, text, k=8):
        return list(self._hits)

    def close(self):
        self.closed = True


def _fake_miner_factory(hits):
    return lambda: _FakeMinerRetriever(hits)


def test_miner_lookup_cascade_is_registered_with_one_stage():
    definition = cascade.get_cascade("miner-lookup-unified-kg")
    assert definition is not None
    assert definition.stages == ("miner-retrieve",)


def test_miner_lookup_normalizes_hits_into_citations():
    hits = [_FakeMinerHit("code:a.py", "a.py", "code_unit", 0.9)]
    receipt = cascade.run("miner-lookup-unified-kg", "term", retriever_factory=_fake_miner_factory(hits))
    assert receipt.verdict == "answerable"
    assert receipt.citations == ("code:a.py",)
    assert receipt.stages_run == ("miner-retrieve",)


def test_miner_lookup_abstains_honestly_when_the_retriever_returns_nothing():
    receipt = cascade.run("miner-lookup-unified-kg", "no matches", retriever_factory=_fake_miner_factory([]))
    assert receipt.verdict == "knowledge_incomplete"
    assert receipt.abstained is True


def test_miner_lookup_never_reports_contradictory():
    hits = [_FakeMinerHit(f"code:{i}.py", f"{i}.py") for i in range(5)]
    receipt = cascade.run("miner-lookup-unified-kg", "term", retriever_factory=_fake_miner_factory(hits))
    assert receipt.verdict in ("answerable", "knowledge_incomplete")


def test_ablate_miner_lookups_only_stage_abstains_rather_than_crashing():
    receipt = cascade.ablate("miner-lookup-unified-kg", "term", drop="miner-retrieve")
    assert receipt.verdict == "knowledge_incomplete"
    assert receipt.abstained is True


# --- Integration: score the real, frozen 36-case development split -----------------------------

def _external_ledger_root() -> Path:
    configured = os.environ.get("NODE_AI_RESEARCH_LEDGER_ROOT")
    return Path(configured).expanduser() if configured else Path("/root/micro-moe")


def _dev_split_available() -> bool:
    root = _external_ledger_root()
    return (
        (root / "SOURCE-LEDGER.jsonl").is_file()
        and (root / "evaluation" / "PILOT-60-CASES.jsonl").is_file()
        and (root / "evaluation" / "PILOT-60-DEVELOPMENT-QRELS.jsonl").is_file()
    )


def _load_dev_cases_and_qrels(root: Path):
    cases = {
        row["case_id"]: row
        for row in (json.loads(line) for line in (root / "evaluation" / "PILOT-60-CASES.jsonl").read_text().splitlines())
    }
    dev_qrels = [
        json.loads(line)
        for line in (root / "evaluation" / "PILOT-60-DEVELOPMENT-QRELS.jsonl").read_text().splitlines()
    ]
    return cases, dev_qrels


def _score_dev_split(ledger, cases, dev_qrels, *, drop=None):
    correct = 0
    abstain_correct = 0
    abstain_total = 0
    for qrel in dev_qrels:
        case = cases[qrel["case_id"]]
        receipt = (
            cascade.ablate("research-ledger", case["query"], drop=drop, ledger=ledger)
            if drop else cascade.run("research-ledger", case["query"], ledger=ledger)
        )
        correct += receipt.verdict == case["expected_status"]
        if case["expected_status"] == "knowledge_incomplete":
            abstain_total += 1
            abstain_correct += receipt.abstained
    return correct, abstain_correct, abstain_total


@pytest.mark.skipif(not _dev_split_available(), reason="external research-ledger fixture not present on this host")
def test_cascade_scores_the_real_development_split():
    """The exit gate this phase was built against: a non-zero subset answered correctly, and
    correct abstention on every `insufficient-*` development case. The dev split exists
    specifically to be tuned against -- the held-out 24 cases stay sealed and are never read
    here. Thresholds below are the measured 2026-09-15 baseline (after the `_merge_candidates`
    scoring fix ablation itself surfaced -- see the marginal-gain test below) with headroom, not
    invented targets; a regression below them should fail this test, not be raised to match a
    bad run.
    """
    root = _external_ledger_root()
    ledger = research_ledger.load_ledger(root)
    assert ledger is not None
    cases, dev_qrels = _load_dev_cases_and_qrels(root)
    assert len(dev_qrels) == 36, "the development split is expected to be frozen at 36 cases"

    correct, abstain_correct, abstain_total = _score_dev_split(ledger, cases, dev_qrels)

    assert abstain_total == 6, "expected six insufficient-evidence cases in the development split"
    assert abstain_correct == abstain_total, (
        f"abstained correctly on only {abstain_correct}/{abstain_total} insufficient-evidence cases"
    )
    assert correct >= 28, f"measured baseline was 32/36; got {correct}/36 (regression floor is 28)"


@pytest.mark.skipif(not _dev_split_available(), reason="external research-ledger fixture not present on this host")
def test_ablation_reports_a_nonnegative_marginal_gain_per_retrieval_stage():
    """Phase 3's actual "ablation reports per-expert marginal gain" exit gate, done as a test per
    this project's own convention (an evaluation-shaped computation belongs in the test runner,
    not a bespoke script or a CLI batch-eval feature).

    This is also how the `_merge_candidates` scoring bug was found in the first place: an
    earlier run of exactly this measurement showed `ledger-exact` as net NEGATIVE (dropping it
    improved accuracy, 31->32) -- precisely the "component that appears useful only because
    another is broken" failure `07-EVALUATION-AND-EXPERIMENT-DESIGN.md`'s ablation discipline
    warns about. Fixed in `cascade._merge_candidates`, not papered over here; asserting
    non-negative marginal gain is what would have caught the original bug and now guards against
    a regression of the same shape.
    """
    root = _external_ledger_root()
    ledger = research_ledger.load_ledger(root)
    assert ledger is not None
    cases, dev_qrels = _load_dev_cases_and_qrels(root)

    baseline, _, _ = _score_dev_split(ledger, cases, dev_qrels)
    for stage in ("ledger-exact", "ledger-lexical", "ledger-evidence-link"):
        dropped, _, _ = _score_dev_split(ledger, cases, dev_qrels, drop=stage)
        marginal_gain = baseline - dropped
        assert marginal_gain >= 0, (
            f"'{stage}' is net negative: dropping it improved accuracy from {baseline}/36 to "
            f"{dropped}/36. A stage that hurts more than it helps is a scoring/ranking bug, not "
            "a property to leave undetected."
        )
    # ledger-lexical carries almost the entire cascade on this corpus; a regression that makes
    # it stop mattering (e.g. an accidental early-return) would be a bigger problem than a
    # marginal-gain sign flip and deserves its own explicit floor.
    dropped_lexical, _, _ = _score_dev_split(ledger, cases, dev_qrels, drop="ledger-lexical")
    assert baseline - dropped_lexical >= 15, (
        f"ledger-lexical's marginal gain collapsed to {baseline - dropped_lexical} points "
        f"(measured baseline: 25); it should still dominate the cascade's accuracy."
    )
