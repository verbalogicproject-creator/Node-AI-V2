#!/usr/bin/env python3
"""Offline, fail-closed context entrypoint for the installed Project Atlas skill."""
import argparse
import os
from pathlib import Path
import subprocess
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def locate_skill():
    explicit = os.environ.get("PROJECT_ATLAS_SKILL")
    if explicit:
        root = Path(explicit).expanduser()
    else:
        codex_root = Path(os.environ.get("CODEX_HOME", str(Path.home() / ".codex")))
        root = codex_root / "skills" / "project-atlas"
    script = root / "scripts" / "atlas.py"
    if not script.is_file():
        raise FileNotFoundError(
            "Project Atlas skill unavailable. Set PROJECT_ATLAS_SKILL to its installed "
            "directory or CODEX_HOME to the owning Codex directory; no fallback was used.")
    return script.resolve()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--intent", help="Bounded question or implementation intent")
    action.add_argument("--check", action="store_true", help="Validate snapshot and freshness")
    parser.add_argument("--budget-tokens", type=int, default=1800)
    parser.add_argument("--format", choices=("markdown","json"), default="markdown")
    parser.add_argument("--project", type=Path, default=PROJECT_ROOT)
    parser.add_argument("--atlas", type=Path)
    options = parser.parse_args(argv)
    if not 256 <= options.budget_tokens <= 8000:
        parser.error("--budget-tokens must be between 256 and 8000")
    if options.intent is not None and not options.intent.strip():
        parser.error("--intent must contain a bounded question")
    project = options.project.expanduser().resolve()
    atlas = (options.atlas or project / "docs" / "atlas" / "project-atlas.html").expanduser().resolve()
    try:
        script = locate_skill()
        if not atlas.is_file():
            raise FileNotFoundError("Atlas artifact missing. Refresh docs/atlas before requesting context.")
        if options.check:
            command = [sys.executable,str(script),"check",str(atlas),"--project",str(project)]
        else:
            command = [sys.executable,str(script),"context","--atlas",str(atlas),
                       "--project",str(project),"--intent",options.intent,
                       "--budget-tokens",str(options.budget_tokens),"--format",options.format,
                       "--retrieval","lexical"]
        # Never allow stale, semantic fallback, provider calls, or shell evaluation.
        result = subprocess.run(command, text=True, capture_output=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as error:
        print("Atlas context unavailable: " + str(error), file=sys.stderr)
        return 2
    if result.returncode:
        print(result.stderr.strip() or "Atlas validation/context failed.", file=sys.stderr)
        return result.returncode
    print(result.stdout, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
