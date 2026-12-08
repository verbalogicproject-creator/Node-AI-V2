"""Offline tests for exact / lexical / evidence-link retrieval over the research-evidence ledger.

Every test here uses a small synthetic ledger, never the real external `/root/micro-moe` fixture
-- that keeps the core retrieval logic covered on any host, including one that has never checked
out that repo. The integration test scoring the real 36 development cases lives in
`test_cascade.py` and skips cleanly when the fixture is absent.
"""
from __future__ import annotations

import json

from node_ai import research_ledger


def test_tokenize_drops_stopwords_and_short_tokens():
    assert research_ledger.tokenize("Where is the Luna tokenizer implemented?") == (
        "luna", "tokenizer", "implemented",
    )


def test_tokenize_keeps_hyphenated_compounds_as_one_token():
    # Correct for retrieval: "tf-idf" and "bm25s" are meaningful single units, not two words.
    assert "tf-idf" in research_ledger.tokenize("the tf-idf candidate")


def test_load_ledger_returns_none_when_root_is_absent(tmp_path):
    assert research_ledger.load_ledger(tmp_path / "does-not-exist") is None


def test_load_ledger_returns_none_when_source_ledger_file_is_missing(tmp_path):
    (tmp_path / "CLAIM-LEDGER.jsonl").write_text("", encoding="utf-8")
    assert research_ledger.load_ledger(tmp_path) is None


def _write_jsonl(path, rows):
    path.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")


def _synthetic_ledger(tmp_path):
    _write_jsonl(tmp_path / "SOURCE-LEDGER.jsonl", [
        {"stable_id": "source:local:widget-parser", "title": "Widget parser", "kind": "local-source",
         "location": "home:widget/parser.py", "resolution_status": "resolved-local", "proof_limit": None},
        {"stable_id": "source:web:widget-paper", "title": "Widget architecture paper", "kind": "paper",
         "location": None, "resolution_status": "resolved", "proof_limit": None},
    ])
    _write_jsonl(tmp_path / "CLAIM-LEDGER.jsonl", [
        {"claim_id": "claim:widget:001", "statement": "The widget parser handles nested braces.",
         "document": "doc.md", "section": "Parsing", "supports": ["source:local:widget-parser"],
         "contradicts": [], "epistemic_status": "observed", "proof_limit": None},
        {"claim_id": "claim:widget:002", "statement": "The widget parser does not handle nested braces.",
         "document": "doc.md", "section": "Known issues", "supports": ["source:web:widget-paper"],
         "contradicts": ["claim:widget:001"], "epistemic_status": "observed", "proof_limit": None},
    ])
    return research_ledger.load_ledger(tmp_path)


def test_synthetic_ledger_loads_with_expected_counts(tmp_path):
    ledger = _synthetic_ledger(tmp_path)
    assert ledger is not None
    assert len(ledger.sources) == 2
    assert len(ledger.claims) == 2


def test_exact_lookup_requires_every_entry_token_present_in_the_query(tmp_path):
    ledger = _synthetic_ledger(tmp_path)
    # "Widget parser" (both title tokens) is in the query -> exact hit.
    hits = research_ledger.exact_lookup(ledger, research_ledger.tokenize("widget parser location"))
    assert any(item.ledger_id == "source:local:widget-parser" for item in hits)
    # A query missing "parser" cannot exact-match the two-token title.
    hits = research_ledger.exact_lookup(ledger, research_ledger.tokenize("widget location"))
    assert not any(item.ledger_id == "source:local:widget-parser" for item in hits)


def test_lexical_retrieval_ranks_stronger_overlap_higher(tmp_path):
    ledger = _synthetic_ledger(tmp_path)
    hits = research_ledger.lexical_retrieval(ledger, research_ledger.tokenize("widget parser nested braces"))
    assert hits, "expected at least one lexical hit"
    assert hits[0].score >= hits[-1].score
    ids = {item.ledger_id for item in hits}
    assert "claim:widget:001" in ids or "claim:widget:002" in ids


def test_lexical_retrieval_returns_nothing_for_disjoint_vocabulary(tmp_path):
    ledger = _synthetic_ledger(tmp_path)
    assert research_ledger.lexical_retrieval(ledger, research_ledger.tokenize("completely unrelated topic")) == ()


def test_evidence_link_expansion_follows_claim_to_source_and_back(tmp_path):
    ledger = _synthetic_ledger(tmp_path)
    seed = research_ledger.Candidate("claim:widget:002", "claim", 1.0, "lexical")
    expanded = research_ledger.evidence_link_expansion(ledger, (seed,))
    expanded_ids = {item.ledger_id for item in expanded}
    # supports -> source:web:widget-paper; contradicts -> claim:widget:001
    assert "source:web:widget-paper" in expanded_ids
    assert "claim:widget:001" in expanded_ids


def test_evidence_link_expansion_from_a_source_finds_claims_that_cite_it(tmp_path):
    ledger = _synthetic_ledger(tmp_path)
    seed = research_ledger.Candidate("source:local:widget-parser", "source", 1.0, "lexical")
    expanded = research_ledger.evidence_link_expansion(ledger, (seed,))
    assert {item.ledger_id for item in expanded} == {"claim:widget:001"}


def test_evidence_link_expansion_never_revisits_a_seed_already_in_hand(tmp_path):
    ledger = _synthetic_ledger(tmp_path)
    seeds = (
        research_ledger.Candidate("claim:widget:001", "claim", 1.0, "exact"),
        research_ledger.Candidate("source:local:widget-parser", "source", 1.0, "exact"),
    )
    expanded = research_ledger.evidence_link_expansion(ledger, seeds)
    expanded_ids = {item.ledger_id for item in expanded}
    assert "claim:widget:001" not in expanded_ids
    assert "source:local:widget-parser" not in expanded_ids


def test_evidence_link_expansion_does_not_follow_the_separate_cite_namespace(tmp_path):
    _write_jsonl(tmp_path / "SOURCE-LEDGER.jsonl", [])
    _write_jsonl(tmp_path / "CLAIM-LEDGER.jsonl", [
        {"claim_id": "claim:x:001", "statement": "stmt", "document": None, "section": None,
         "supports": ["cite:93"], "contradicts": [], "epistemic_status": "observed", "proof_limit": None},
    ])
    ledger = research_ledger.load_ledger(tmp_path)
    seed = research_ledger.Candidate("claim:x:001", "claim", 1.0, "exact")
    assert research_ledger.evidence_link_expansion(ledger, (seed,)) == ()


def test_source_with_resolvable_local_location_reports_local_true(tmp_path):
    ledger = _synthetic_ledger(tmp_path)
    assert ledger.source("source:local:widget-parser").local is True
    assert ledger.source("source:web:widget-paper").local is False
