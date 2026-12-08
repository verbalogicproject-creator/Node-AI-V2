"""Tests for official documentation, runtime catalogs, and source coverage."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

import tools.codex_source_fetch as source_fetch

from tests_baseline.fixture_cli import make_test_cli
from tools.codex_source_contract import (
    COVERAGE_SCHEMA,
    DOC_CORPUS_SCHEMA,
    RUNTIME_CAPTURE_SCHEMA,
    SOURCE_LEDGER_SCHEMA,
    build_coverage_report,
    canonical_digest,
    build_doc_corpus,
    build_source_ledger,
    capture_runtime_catalogs,
    parse_markdown_document,
    validate_runtime_capture,
    validate_source_catalog,
)


FAKE_CODEX = r'''#!/usr/bin/env python3
import json
import os
import sys

with open(os.environ["FAKE_CODEX_RUNTIME_LOG"], "a", encoding="utf-8") as handle:
    handle.write(json.dumps(sys.argv[1:]) + "\n")

args = sys.argv[1:]
if args == ["--version"]:
    print("codex-cli 9.9.9")
elif args == ["features", "list"]:
    print("alpha_feature  stable             true")
    print("beta_feature   under development  false")
elif len(args) == 2 and args[0] == "completion" and args[1] in {"bash", "elvish", "fish", "powershell", "zsh"}:
    print("completion:" + args[1])
else:
    raise SystemExit(91)
'''


def _catalog(source_id: str = "guide") -> dict:
    return {
        "schema_version": "node-ai-codex-source-catalog-v1",
        "sources": [{
            "source_id": source_id,
            "title": "Guide",
            "url": "https://learn.chatgpt.com/docs/guide.md",
            "category": "cli-reference",
            "required": True,
            "authority": "fixture",
            "acquisition": ["openai-developer-docs-mcp", "official-markdown-http"],
            "license": {"status": "unconfirmed", "evidence_url": None, "raw_commit_policy": "exclude-raw-from-git"},
            "cache_file": "guide.md",
        }],
    }


def test_markdown_adapter_is_lossless_and_reports_unexpanded_mdx():
    raw = b"---\ntitle: Test\n---\n# CLI\n\nUse `codex exec` and `--json`.\n<ConfigTable client:load />\n```sh\ncodex exec task\n```\n"
    document = parse_markdown_document("guide", "guide.md", raw)

    assert "".join(line["raw"] for line in document["line_accounting"]).encode() == raw
    assert document["integrity"] == {
        "source_line_count": 10,
        "accounted_line_count": 10,
        "unparsed_line_count": 1,
        "utf8_round_trip": True,
        "decode_replacements": False,
    }
    assert document["headings"] == [{"level": 1, "text": "CLI", "line": 4}]
    assert document["inline_code"][0]["text"] == "codex exec"
    assert document["code_blocks"][0]["text"] == "codex exec task\n"
    assert document["unparsed"][0]["reason"].startswith("mdx-component")


def test_ledger_keeps_provenance_but_does_not_copy_raw_prose(tmp_path):
    catalog = _catalog()
    cache = tmp_path / "cache"
    cache.mkdir()
    secret_prose = "A deliberately unique sentence that must remain cache-local.\n"
    (cache / "guide.md").write_text("# Guide\n" + secret_prose, encoding="utf-8")
    corpus = build_doc_corpus(catalog, cache)
    ledger = build_source_ledger(catalog, corpus)

    assert corpus["schema_version"] == DOC_CORPUS_SCHEMA
    assert ledger["schema_version"] == SOURCE_LEDGER_SCHEMA
    assert ledger["summary"]["missing_required_sources"] == []
    assert ledger["sources"][0]["capture"]["utf8_round_trip"] is True
    assert secret_prose.strip() not in json.dumps(ledger)
    assert ledger["sources"][0]["license"]["raw_commit_policy"] == "exclude-raw-from-git"


def test_runtime_capture_executes_only_catalog_commands(tmp_path, monkeypatch):
    executable = make_test_cli(tmp_path, FAKE_CODEX)
    log = tmp_path / "runtime.jsonl"
    monkeypatch.setenv("FAKE_CODEX_RUNTIME_LOG", str(log))
    output = tmp_path / "runtime"

    manifest = capture_runtime_catalogs(str(executable), output)
    checked = validate_runtime_capture(output)
    invocations = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]

    assert checked == manifest
    assert manifest["schema_version"] == RUNTIME_CAPTURE_SCHEMA
    assert invocations == [
        ["--version"],
        ["features", "list"],
        ["completion", "bash"],
        ["completion", "elvish"],
        ["completion", "fish"],
        ["completion", "powershell"],
        ["completion", "zsh"],
    ]
    assert manifest["summary"] == {
        "feature_count": 2,
        "enabled_features": 1,
        "unparsed_feature_lines": 0,
        "completion_shells": 5,
    }


def test_coverage_retains_docs_cli_disagreements(tmp_path):
    catalog = _catalog()
    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / "guide.md").write_text("Use `codex exec`, `codex future`, and `--json`.\n", encoding="utf-8")
    docs = build_doc_corpus(catalog, cache)
    cli = {
        "documents": [
            {"command_path": [], "options": [{"forms": ["--json"]}]},
            {"command_path": ["exec"], "options": [{"forms": ["--full-auto"]}]},
        ]
    }
    runtime = {"features": [{"name": "alpha", "stage": "stable", "effective": True}], "unparsed_feature_lines": []}

    report = build_coverage_report(cli, docs, runtime)

    assert report["schema_version"] == COVERAGE_SCHEMA
    assert report["commands"]["documented_installed"] == ["codex", "codex exec"]
    assert report["commands"]["installed_without_doc_mention"] == []
    assert report["commands"]["unresolved_documentation_candidates"] == ["codex future"]
    assert report["source_conflicts"] == []
    assert report["options"]["shared_count"] == 1


def test_committed_catalog_has_full_exposure_categories_and_safe_license_policy():
    root = Path(__file__).resolve().parents[1]
    catalog = json.loads((root / "docs/codex-help/official/source-catalog.json").read_text(encoding="utf-8"))
    validate_source_catalog(catalog)
    categories = {source["category"] for source in catalog["sources"]}

    assert len(catalog["sources"]) >= 35
    assert {
        "discovery", "cli-reference", "configuration-reference", "security",
        "authentication", "models", "feature-lifecycle", "automation",
        "orchestration", "extension", "programmatic-interface", "workflow",
        "release-drift", "licensing",
    } <= categories
    for source in catalog["sources"]:
        if source["url"].startswith("https://learn.chatgpt.com"):
            assert source["license"]["status"] == "unconfirmed"
            assert source["license"]["raw_commit_policy"] == "exclude-raw-from-git"
    assert "docs/codex-help/cache/" in (root / ".gitignore").read_text(encoding="utf-8")


def test_committed_runtime_capture_validates_when_present():
    root = Path(__file__).resolve().parents[1]
    runtime = root / "docs/codex-help/captures/codex-cli-0.153.3/runtime"
    if runtime.exists():
        manifest = validate_runtime_capture(runtime)
        assert manifest["summary"]["feature_count"] > 0
        assert manifest["summary"]["unparsed_feature_lines"] == 0



def test_http_fallback_rejects_html_and_official_host_escape(monkeypatch):
    class Headers:
        def get_content_type(self):
            return "text/html"

    class Response:
        headers = Headers()

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def geturl(self):
            return "https://learn.chatgpt.com/docs/changelog"

        def read(self, _limit):
            return b"<!DOCTYPE html><title>Not Markdown</title>"

    monkeypatch.setattr(source_fetch, "urlopen", lambda *_args, **_kwargs: Response())
    with pytest.raises(ValueError, match="returned HTML"):
        source_fetch.fetch_one("https://learn.chatgpt.com/docs/changelog", 1.0, 1024)
    with pytest.raises(ValueError, match="non-official URL"):
        source_fetch.fetch_one("https://example.com/docs.md", 1.0, 1024)


def test_committed_ledger_and_coverage_are_bound_to_current_inputs():
    root = Path(__file__).resolve().parents[1]
    catalog = json.loads((root / "docs/codex-help/official/source-catalog.json").read_text(encoding="utf-8"))
    ledger = json.loads((root / "docs/codex-help/official/source-ledger.json").read_text(encoding="utf-8"))
    coverage = json.loads((root / "docs/codex-help/official/coverage-codex-cli-0.153.3.json").read_text(encoding="utf-8"))
    cli = json.loads((root / "docs/codex-help/captures/codex-cli-0.153.3/corpus.json").read_text(encoding="utf-8"))
    runtime = json.loads((root / "docs/codex-help/captures/codex-cli-0.153.3/runtime/manifest.json").read_text(encoding="utf-8"))

    assert ledger["catalog_sha256"] == canonical_digest(catalog)
    assert ledger["summary"]["catalog_sources"] == len(catalog["sources"])
    assert ledger["summary"]["missing_required_sources"] == []
    assert coverage["inputs"]["cli_corpus_sha256"] == canonical_digest(cli)
    assert coverage["inputs"]["runtime_manifest_sha256"] == canonical_digest(runtime)
    assert coverage["runtime_features"]["count"] == runtime["summary"]["feature_count"]
    assert coverage["unparsed"]["runtime_feature_lines"] == 0
    assert any(item["type"] == "DOCUMENTED_REMOVAL_STILL_EXPOSED_BY_INSTALLED_CLI" for item in coverage["source_conflicts"])
