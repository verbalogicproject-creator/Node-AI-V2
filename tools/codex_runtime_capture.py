#!/usr/bin/env python3
"""Capture Codex feature state and shell completions as versioned evidence."""

from __future__ import annotations

import argparse
from pathlib import Path

from tools.codex_source_contract import capture_runtime_catalogs


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codex", default="codex")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--timeout-seconds", type=float, default=15.0)
    args = parser.parse_args()
    result = capture_runtime_catalogs(args.codex, args.output, args.timeout_seconds)
    print(
        f"features={result['summary']['feature_count']} "
        f"enabled={result['summary']['enabled_features']} "
        f"shells={result['summary']['completion_shells']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
