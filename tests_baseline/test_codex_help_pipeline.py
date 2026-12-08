"""Regression tests for lossless Codex CLI help capture and drift review."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from tests_baseline.fixture_cli import make_test_cli
from tools.codex_help_contract import (
    AI_REVIEW_SCHEMA,
    CAPTURE_SCHEMA,
    CORPUS_SCHEMA,
    ContractError,
    capture_help_tree,
    compare_corpora,
    parse_capture,
    validate_corpus,
)


FAKE_CODEX = r'''#!/usr/bin/env python3
import json
import os
import sys

with open(os.environ["FAKE_CODEX_LOG"], "a", encoding="utf-8") as handle:
    handle.write(json.dumps(sys.argv[1:]) + "\n")

argv = sys.argv[1:]
if argv == ["--version"]:
    sys.stdout.write("codex-cli 9.9.9\n")
elif argv == ["--help"]:
    sys.stdout.write("""Fixture Codex

Usage: codex [OPTIONS] <COMMAND>

Commands:
  alpha  Alpha command [aliases: a]
  help   Print help

Options:
  -c, --config <key=value>
          Set config

      --color <COLOR>
          Select color
          [default: auto]
          [possible values: auto, never]

Notes:
  This future section must survive.
""")
elif argv == ["alpha", "--help"]:
    sys.stdout.write("""Alpha command

Usage: codex alpha [TARGET]

Arguments:
  [TARGET]
          Optional target

Options:
  -v, --verbose
          Show detail
""")
elif argv == ["help", "--help"]:
    sys.stdout.write("""Print help

Usage: codex help [COMMAND]...

Arguments:
  [COMMAND]...
          Command path
""")
else:
    sys.stderr.write("operational invocation refused\n")
    raise SystemExit(91)
'''


def _fake_codex(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    executable = make_test_cli(tmp_path, FAKE_CODEX)
    log = tmp_path / "argv.jsonl"
    monkeypatch.setenv("FAKE_CODEX_LOG", str(log))
    return executable, log


def test_capture_only_invokes_version_and_help_and_preserves_raw(tmp_path, monkeypatch):
    executable, log = _fake_codex(tmp_path, monkeypatch)
    output = tmp_path / "capture"

    manifest = capture_help_tree(str(executable), output)

    invocations = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    assert invocations == [["--version"], ["--help"], ["alpha", "--help"]]
    assert all(argv == ["--version"] or argv[-1] == "--help" for argv in invocations)
    assert manifest["schema_version"] == CAPTURE_SCHEMA
    assert manifest["version"]["text"] == "codex-cli 9.9.9"
    assert manifest["discovery_omissions"] == [{
        "command_path": ["help"],
        "reason": "clap-help-pseudo-command-is-represented-by-parent-and-does-not-accept---help",
    }]
    root = manifest["commands"][0]
    stdout = (output / root["stdout"]["path"]).read_bytes()
    assert len(stdout) == root["stdout"]["bytes"]
    assert b"This future section must survive" in stdout
    assert (output / root["stderr"]["path"]).read_bytes() == b""


def test_parser_is_lossless_accounts_for_every_line_and_exposes_unknowns(tmp_path, monkeypatch):
    executable, _ = _fake_codex(tmp_path, monkeypatch)
    output = tmp_path / "capture"
    capture_help_tree(str(executable), output)

    corpus = parse_capture(output)

    assert corpus["schema_version"] == CORPUS_SCHEMA
    assert corpus["summary"]["line_coverage"] == 1.0
    assert corpus["summary"]["source_line_count"] == corpus["summary"]["accounted_line_count"]
    root = corpus["documents"][0]
    assert "".join(line["raw"] for line in root["line_accounting"]).encode() == (
        output / root["source"]["file"]
    ).read_bytes()
    assert [entry["text"] for entry in root["usage"]] == ["codex [OPTIONS] <COMMAND>"]
    assert root["commands"][0]["name"] == "alpha"
    assert root["commands"][0]["aliases"] == ["a"]
    color = next(item for item in root["options"] if item["name"] == "--color")
    config = next(item for item in root["options"] if item["name"] == "--config")
    assert config["description"] == "Set config"
    assert color["forms"] == ["--color"]
    assert color["value_expression"] == "<COLOR>"
    assert color["default"] == "auto"
    assert color["possible_values"] == ["auto", "never"]
    assert any(item["reason"] == "unknown-section-header" for item in root["unparsed"])
    assert any("future section" in item["raw"] for item in root["unparsed"])
    assert root["integrity"]["utf8_round_trip"] is True


def test_capture_digest_tampering_fails_closed(tmp_path, monkeypatch):
    executable, _ = _fake_codex(tmp_path, monkeypatch)
    output = tmp_path / "capture"
    manifest = capture_help_tree(str(executable), output)
    raw_path = output / manifest["commands"][0]["stdout"]["path"]
    raw_path.write_bytes(raw_path.read_bytes() + b"tampered\n")

    with pytest.raises(ContractError, match="byte-count mismatch"):
        parse_capture(output)


def test_drift_and_ai_queue_are_deterministic_and_human_gated(tmp_path, monkeypatch):
    executable, _ = _fake_codex(tmp_path, monkeypatch)
    output = tmp_path / "capture"
    capture_help_tree(str(executable), output)
    before = parse_capture(output)
    after = copy.deepcopy(before)
    after["capture"]["codex_version"] = "codex-cli 9.9.10"
    option = after["documents"][0]["options"][0]
    option["description"] = "Changed meaning"

    first_drift, first_queue = compare_corpora(before, after)
    second_drift, second_queue = compare_corpora(before, after)

    assert first_drift == second_drift
    assert first_queue == second_queue
    assert first_drift["summary"] == {"added": 0, "removed": 0, "changed": 1}
    option_changes = first_drift["changed_commands"][0]["field_changes"]["options"]
    assert option_changes["added"] == []
    assert option_changes["removed"] == []
    assert option_changes["changed"][0]["name"] == "--config"
    assert option_changes["changed"][0]["after"]["description"] == "Changed meaning"
    assert first_queue["schema_version"] == AI_REVIEW_SCHEMA
    assert first_queue["policy"]["provider_invocation"] == "disabled"
    assert first_queue["policy"]["acceptance"] == "human-required"
    assert first_queue["items"][0]["ai_provider"] is None
    assert first_queue["items"][0]["status"] == "pending-human-review"


def test_committed_codex_0153_3_capture_reparses_exactly():
    project_root = Path(__file__).resolve().parents[1]
    capture = project_root / "docs" / "codex-help" / "captures" / "codex-cli-0.153.3"
    expected = json.loads((capture / "corpus.json").read_text(encoding="utf-8"))

    actual = parse_capture(capture)

    assert actual == expected
    assert actual["summary"] == {
        "accounted_line_count": 2791,
        "document_count": 72,
        "line_coverage": 1.0,
        "relationship_count": 87,
        "source_line_count": 2791,
        "unparsed_line_count": 0,
        "utf8_round_trip_documents": 72,
    }
    assert actual["completeness"]["missing_help_pages"] == []
    assert len(actual["completeness"]["omitted_help_pseudo_commands"]) == 14


def test_corpus_validation_recomputes_summary(tmp_path, monkeypatch):
    executable, _ = _fake_codex(tmp_path, monkeypatch)
    output = tmp_path / "capture"
    capture_help_tree(str(executable), output)
    corpus = parse_capture(output)
    corpus["summary"]["document_count"] += 1

    with pytest.raises(ContractError, match="summary is inconsistent"):
        validate_corpus(corpus)


def test_contract_schema_documents_are_valid_json():
    project_root = Path(__file__).resolve().parents[1]
    contracts = project_root / "docs" / "codex-help" / "contracts"
    ids = {
        json.loads(path.read_text(encoding="utf-8"))["$id"]
        for path in sorted(contracts.glob("*.schema.json"))
    }
    assert ids == {
        "node-ai-codex-help-ai-review-v1",
        "node-ai-codex-help-capture-v1",
        "node-ai-codex-help-corpus-v1",
        "node-ai-codex-help-drift-v1",
        "node-ai-codex-runtime-capture-v1",
        "node-ai-codex-source-catalog-v1",
        "node-ai-codex-source-coverage-v1",
        "node-ai-codex-source-ledger-v1",
    }
