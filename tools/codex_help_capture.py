#!/usr/bin/env python3
"""Safely capture the installed Codex CLI help tree."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.codex_help_contract import ContractError, capture_help_tree


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="New capture directory (must not exist)")
    parser.add_argument("--codex", default="codex", help="Codex executable or path")
    parser.add_argument("--max-depth", type=int, default=5)
    parser.add_argument("--max-commands", type=int, default=512)
    parser.add_argument("--timeout-seconds", type=float, default=10.0)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        manifest = capture_help_tree(
            args.codex,
            args.output,
            max_depth=args.max_depth,
            max_commands=args.max_commands,
            timeout_seconds=args.timeout_seconds,
        )
    except (ContractError, OSError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, sort_keys=True))
        return 2
    print(json.dumps({
        "ok": True,
        "schema_version": manifest["schema_version"],
        "output": str(args.output),
        "codex_version": manifest["version"]["text"],
        "commands_captured": len(manifest["commands"]),
        "discovery_truncated": manifest["discovery_truncated"],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
