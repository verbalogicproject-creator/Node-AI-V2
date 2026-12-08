"""CLI-dispatch tests for `node-ai playground` -- runtime, experts, explain, run, ablate.

Offline by construction: `explain` never loads the ledger (pure plan), `run`/`ablate` on
`research-ledger` are exercised against an injected fixture ledger via the underlying
`cascade.run(..., ledger=...)` seam patched at the service boundary, and the two `kg-lookup-*`
cascades are exercised via the `cascade.run(..., runner=...)` subprocess seam. Nothing here
depends on the external `/root/micro-moe` fixture or on the real `query-full-original-system.py`/
`eco-query.py` subprocesses being reachable.
"""
from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import io
import json
from unittest.mock import patch

from node_ai import cli, research_ledger


def _run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = cli.run(argv)
    return code, out.getvalue(), err.getvalue()


def test_playground_runtime_still_dispatches_after_the_new_actions_were_added():
    code, out, err = _run(["playground", "runtime", "--json"])
    result = json.loads(out)
    assert code == 0 and not err
    assert result["data"]["schema_version"] == "node-ai-runtime-registry-v1"


def test_playground_experts_lists_all_seven_cards():
    code, out, err = _run(["playground", "experts", "--json"])
    result = json.loads(out)
    assert code == 0 and not err
    ids = {item["id"] for item in result["data"]["experts"]}
    assert ids == {
        "ledger-exact", "ledger-lexical", "ledger-evidence-link", "ledger-verdict",
        "kg-find", "ledger-rerank", "miner-retrieve",
    }


def test_playground_explain_returns_a_plan_without_touching_the_ledger():
    with patch("node_ai.research_ledger.load_ledger", side_effect=AssertionError("explain must not load the ledger")):
        code, out, err = _run(["playground", "explain", "--json"])
    result = json.loads(out)
    assert code == 0 and not err
    assert result["data"]["cascade_id"] == "research-ledger"
    assert result["data"]["predicted_swaps"] == 0


def test_playground_explain_rejects_an_unknown_cascade():
    code, out, err = _run(["playground", "explain", "--cascade", "no-such-cascade", "--json"])
    result = json.loads(out)
    assert code == 2 and result["error"]["code"] == "CASCADE_UNKNOWN"


def test_playground_run_requires_query():
    code, out, err = _run(["playground", "run", "--json"])
    result = json.loads(out)
    assert code == 2 and result["error"]["code"] == "INVALID_ARGUMENT"


def test_playground_run_uses_the_injected_ledger_seam():
    ledger = research_ledger.ResearchLedger(
        "synthetic", (research_ledger.SourceRecord(
            "source:local:widget-parser", "Widget parser", "local-source", "home:x",
            "resolved-local", None, research_ledger.tokenize("Widget parser"),
        ),), (),
    )
    with patch("node_ai.research_ledger.load_ledger", return_value=ledger):
        code, out, err = _run(["playground", "run", "--query", "Where is the widget parser?", "--json"])
    result = json.loads(out)
    assert code == 0 and not err
    assert result["data"]["verdict"] == "answerable"
    assert "source:local:widget-parser" in result["data"]["citations"]


def test_playground_run_abstains_honestly_when_no_ledger_is_configured():
    with patch("node_ai.research_ledger.load_ledger", return_value=None):
        code, out, err = _run(["playground", "run", "--query", "anything", "--json"])
    result = json.loads(out)
    assert code == 0 and not err
    assert result["data"]["verdict"] == "knowledge_incomplete"
    assert result["data"]["abstained"] is True


def test_playground_ablate_requires_query_and_drop():
    code, out, err = _run(["playground", "ablate", "--drop", "ledger-lexical", "--json"])
    result = json.loads(out)
    assert code == 2 and result["error"]["code"] == "INVALID_ARGUMENT"

    code, out, err = _run(["playground", "ablate", "--query", "anything", "--json"])
    result = json.loads(out)
    assert code == 2 and result["error"]["code"] == "INVALID_ARGUMENT"


def test_playground_ablate_drops_the_named_stage():
    ledger = research_ledger.ResearchLedger(
        "synthetic", (research_ledger.SourceRecord(
            "source:local:widget-parser", "Widget parser implementation guide", "local-source", "home:x",
            "resolved-local", None, research_ledger.tokenize("Widget parser implementation guide"),
        ),), (),
    )
    with patch("node_ai.research_ledger.load_ledger", return_value=ledger):
        code, out, err = _run([
            "playground", "ablate", "--query", "Where is the widget parser?", "--drop", "ledger-lexical", "--json",
        ])
    result = json.loads(out)
    assert code == 0 and not err
    assert result["data"]["verdict"] == "knowledge_incomplete"
    assert "ledger-lexical" not in result["data"]["stages_run"]


def test_playground_ablate_refuses_to_drop_the_verifier_stage():
    code, out, err = _run(["playground", "ablate", "--query", "x", "--drop", "ledger-verdict", "--json"])
    result = json.loads(out)
    assert code == 2 and result["error"]["code"] == "CASCADE_EXPERT_NOT_ABLATABLE"


def test_playground_run_kg_lookup_full_original_system_via_the_subprocess_seam():
    payload = {"items": [{"id": "subsystem:nlke-app", "label": "NLKE-app", "kind": "subsystem", "score": 3.0}]}

    class _Completed:
        returncode = 0
        stdout = json.dumps(payload)

    with patch("subprocess.run", return_value=_Completed()):
        code, out, err = _run([
            "playground", "run", "--cascade", "kg-lookup-full-original-system", "--query", "NLKE", "--json",
        ])
    result = json.loads(out)
    assert code == 0 and not err
    assert result["data"]["verdict"] == "answerable"
    assert "subsystem:nlke-app" in result["data"]["citations"]


def test_playground_run_kg_lookup_eco_corpus_kg_via_the_subprocess_seam():
    payload = [{"node_id": "code:doc_embeddings.py", "name": "doc_embeddings.py", "node_type": "code_unit", "score": 0.6}]

    class _Completed:
        returncode = 0
        stdout = json.dumps(payload)

    with patch("subprocess.run", return_value=_Completed()):
        code, out, err = _run([
            "playground", "run", "--cascade", "kg-lookup-eco-corpus-kg", "--query", "embed vectors", "--json",
        ])
    result = json.loads(out)
    assert code == 0 and not err
    assert result["data"]["verdict"] == "answerable"
    assert "code:doc_embeddings.py" in result["data"]["citations"]


def test_playground_run_miner_lookup_unified_kg_via_the_retriever_factory_seam():
    class _FakeHit:
        node_id, name, type, score = "code:a.py", "a.py", "code_unit", 0.9

    class _FakeRetriever:
        def query(self, text, k=8):
            return [_FakeHit()]

        def close(self):
            pass

    with patch("node_ai.miner_retrieval._default_retriever", return_value=_FakeRetriever()):
        code, out, err = _run([
            "playground", "run", "--cascade", "miner-lookup-unified-kg", "--query", "prompt caching", "--json",
        ])
    result = json.loads(out)
    assert code == 0 and not err
    assert result["data"]["verdict"] == "answerable"
    assert "code:a.py" in result["data"]["citations"]
