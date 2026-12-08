"""Frozen-fixture and receipt tests for local generation Gate B0."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from node_ai.generation import GenerationResult
from tools import local_generation_gate as gate


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "docs" / "providers" / "local-generation-gate-v2.json"


def test_gate_fixture_is_frozen_and_bounded():
    fixture = gate.load_fixture(FIXTURE)
    assert [case["id"] for case in fixture["cases"]] == [
        "json-extraction", "classification", "cited-evidence-answer", "insufficient-evidence-abstention"
    ]
    assert sum(case["max_output_tokens"] for case in fixture["cases"]) == 448
    assert fixture["policy"] == {
        "requests": 4, "sequential": True, "temperature": 0.0, "timeout_seconds": 45.0,
        "combined_max_output_tokens": 448, "data_class": "synthetic-public",
    }


def test_evaluators_are_deterministic():
    assert gate.evaluate({"kind": "exact-text", "expected": "YES"}, "YES\n")[0]
    assert not gate.evaluate({"kind": "exact-text", "expected": "YES"}, "yes")[0]
    assert gate.evaluate({"kind": "exact-json", "expected": {"a": 1}}, '{"a":1}')[0]
    assert not gate.evaluate({"kind": "exact-json", "expected": {"a": 1}}, "```json")[0]
    assert gate.evaluate({"kind": "required-substrings", "required": ["[1]", "HTTP"]}, "http [1]")[0]
    passed, detail = gate.evaluate(
        {"kind": "required-substrings", "required": ["[1]"], "forbidden": ["INSUFFICIENT_EVIDENCE"]},
        "Supported claim [1]. INSUFFICIENT_EVIDENCE",
    )
    assert not passed and detail == "forbidden: INSUFFICIENT_EVIDENCE"


def test_gate_runs_four_requests_sequentially_and_writes_secret_free_receipt(tmp_path):
    model_file = tmp_path / "model.gguf"
    loader_file = tmp_path / "loader.sh"
    key_file = tmp_path / "key"
    model_file.write_bytes(b"model")
    loader_file.write_text("loader")
    key_file.write_text("fixture-secret-value")
    key_file.chmod(0o600)
    output = tmp_path / "receipt.json"
    replies = iter([
        '{"project_code":"Orion","owner":"Mira","priority":"high"}',
        "SECURITY",
        "The transport is HTTP at 127.0.0.1 [1]; requests are sequential with a 448-token cap [2].",
        "INSUFFICIENT_EVIDENCE",
    ])
    observed = []

    def fake_generate(request, **kwargs):
        observed.append(request)
        return GenerationResult("local-openai", request.model, next(replies), "stop",
                                {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2},
                                1.0, "http://127.0.0.1:8157")

    args = SimpleNamespace(
        fixture=str(FIXTURE), output=str(output), endpoint="http://127.0.0.1:8157",
        api_key_file=str(key_file), model="fixture-model", model_file=str(model_file), loader_file=str(loader_file),
    )
    with patch("tools.local_generation_gate.generate_local", side_effect=fake_generate):
        receipt = gate.run(args)
    assert receipt["passed"] and len(observed) == 4
    assert [item.max_output_tokens for item in observed] == [96, 64, 192, 96]
    assert all(item.temperature == 0.0 and item.timeout_seconds == 45.0 for item in observed)
    serialized = output.read_text()
    assert "fixture-secret-value" not in serialized and str(key_file) not in serialized
    assert json.loads(serialized)["passed"] is True


def test_gate_cli_accepts_a_keyless_endpoint(tmp_path):
    # Cycle 2 Phase 4 made api_key_file optional on generate_local(); this script's own CLI
    # still marked it required, predating that relaxation -- a keyless endpoint (llama-swap, the
    # RAG stack, the loader) couldn't be gated at all without passing a bogus file. Verifies the
    # CLI parser itself, not just gate.run() (which was never gated by argparse in the first
    # place, since the other test above builds args as a bare SimpleNamespace).
    model_file = tmp_path / "model.gguf"
    loader_file = tmp_path / "loader.sh"
    model_file.write_bytes(b"model")
    loader_file.write_text("loader")
    output = tmp_path / "receipt.json"
    replies = iter([
        '{"project_code":"Orion","owner":"Mira","priority":"high"}',
        "SECURITY",
        "The transport is HTTP at 127.0.0.1 [1]; requests are sequential with a 448-token cap [2].",
        "INSUFFICIENT_EVIDENCE",
    ])
    observed = []

    def fake_generate(request, *, endpoint, api_key_file=None):
        observed.append(api_key_file)
        return GenerationResult("local-openai", request.model, next(replies), "stop",
                                {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2},
                                1.0, "http://127.0.0.1:8152")

    with patch("tools.local_generation_gate.generate_local", side_effect=fake_generate):
        code = gate.main([
            "--fixture", str(FIXTURE), "--output", str(output), "--endpoint", "http://127.0.0.1:8152",
            "--model", "fixture-model", "--model-file", str(model_file), "--loader-file", str(loader_file),
        ])
    assert code == 0
    assert observed == [None, None, None, None]
