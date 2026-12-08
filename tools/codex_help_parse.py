#!/usr/bin/env python3
"""Parse and validate a lossless Codex help capture."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.codex_help_contract import ContractError, parse_capture, read_json, validate_corpus, write_json


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--capture", type=Path, help="Capture directory containing manifest.json")
    mode.add_argument("--validate", type=Path, help="Existing corpus JSON to validate")
    parser.add_argument("--output", type=Path, help="New corpus JSON path; required with --capture")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.capture:
            if args.output is None:
                raise ContractError("--output is required with --capture")
            if args.output.exists():
                raise ContractError(f"output already exists: {args.output}")
            corpus = parse_capture(args.capture)
            write_json(args.output, corpus)
        else:
            if args.output is not None:
                raise ContractError("--output cannot be used with --validate")
            corpus = read_json(args.validate)
            validate_corpus(corpus)
            manifest = args.validate.parent / "manifest.json"
            if not manifest.is_file():
                raise ContractError("validation requires sibling manifest.json and raw capture files")
            reparsed = parse_capture(args.validate.parent)
            if reparsed != corpus:
                raise ContractError("corpus does not exactly match the verified raw capture")
    except (ContractError, OSError, json.JSONDecodeError, KeyError, TypeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, sort_keys=True))
        return 2
    print(json.dumps({"ok": True, "schema_version": corpus["schema_version"], "summary": corpus["summary"]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
