#!/usr/bin/env python3
"""Build the official-doc ledger and cross-source coverage report."""

from __future__ import annotations

import argparse
from pathlib import Path

from tools.codex_source_contract import (
    build_coverage_report,
    build_doc_corpus,
    build_source_ledger,
    read_json,
    validate_runtime_capture,
    write_json,
)


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description=__doc__)
    result.add_argument("--catalog", type=Path, required=True)
    result.add_argument("--cache", type=Path, required=True, help="Ignored local directory holding raw Markdown")
    result.add_argument("--cli-corpus", type=Path, required=True)
    result.add_argument("--runtime-capture", type=Path, required=True)
    result.add_argument("--ledger-output", type=Path, required=True)
    result.add_argument("--coverage-output", type=Path, required=True)
    result.add_argument("--local-corpus-output", type=Path, help="Optional ignored lossless corpus for offline retrieval")
    result.add_argument("--receipts", type=Path, help="Optional source-id keyed retrieval receipt JSON")
    return result


def main() -> int:
    args = parser().parse_args()
    catalog = read_json(args.catalog)
    docs_corpus = build_doc_corpus(catalog, args.cache)
    receipt_map = read_json(args.receipts).get("sources", {}) if args.receipts else {}
    ledger = build_source_ledger(catalog, docs_corpus, receipt_map)
    runtime = validate_runtime_capture(args.runtime_capture)
    coverage = build_coverage_report(read_json(args.cli_corpus), docs_corpus, runtime)
    write_json(args.ledger_output, ledger)
    write_json(args.coverage_output, coverage)
    if args.local_corpus_output:
        write_json(args.local_corpus_output, docs_corpus)
    print(
        f"sources={ledger['summary']['catalog_sources']} "
        f"captured={ledger['summary']['captured_sources']} "
        f"missing_required={len(ledger['summary']['missing_required_sources'])} "
        f"unparsed={coverage['unparsed']['documentation_lines']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
