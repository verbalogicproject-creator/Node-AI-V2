#!/usr/bin/env python3
"""Compare two parsed Codex help corpora and produce a human-gated AI queue."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.codex_help_contract import ContractError, compare_corpora, read_json, write_json


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", type=Path, required=True)
    parser.add_argument("--after", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--ai-review-output", type=Path, required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.output.exists() or args.ai_review_output.exists():
            raise ContractError("output paths must not already exist")
        drift, review = compare_corpora(read_json(args.before), read_json(args.after))
        write_json(args.output, drift)
        write_json(args.ai_review_output, review)
    except (ContractError, OSError, json.JSONDecodeError, KeyError, TypeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, sort_keys=True))
        return 2
    print(json.dumps({"ok": True, "summary": drift["summary"], "review_items": len(review["items"])}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
