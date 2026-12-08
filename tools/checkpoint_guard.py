#!/usr/bin/env python3
"""Inspect the Git staged index before a Node AI checkpoint."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
from typing import Sequence

SCHEMA = "node-ai-staged-index-check-v1"


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args], cwd=repo, text=True, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, check=False,
    )


def inspect(repo: Path, allowed_prefixes: Sequence[str] = ()) -> dict:
    root_result = _git(repo, "rev-parse", "--show-toplevel")
    if root_result.returncode:
        return {"schema_version": SCHEMA, "ok": False, "error": "not-a-git-repository",
                "detail": root_result.stderr.strip()}
    root = Path(root_result.stdout.strip())
    names_result = _git(root, "diff", "--cached", "--name-only", "-z")
    names = [name for name in names_result.stdout.split("\0") if name]
    check = _git(root, "diff", "--cached", "--check")
    unexpected = [
        name for name in names
        if allowed_prefixes and not any(name.startswith(prefix) for prefix in allowed_prefixes)
    ]
    errors = []
    if not names:
        errors.append("staged-index-empty")
    if check.returncode:
        errors.append("staged-diff-check-failed")
    if unexpected:
        errors.append("unexpected-staged-paths")
    return {
        "schema_version": SCHEMA,
        "ok": not errors,
        "repository": str(root),
        "staged_paths": names,
        "allowed_prefixes": list(allowed_prefixes),
        "unexpected_paths": unexpected,
        "diff_check": {"returncode": check.returncode, "output": check.stdout + check.stderr},
        "errors": errors,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--allow-prefix", action="append", default=[])
    args = parser.parse_args(argv)
    result = inspect(args.repo, args.allow_prefix)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
