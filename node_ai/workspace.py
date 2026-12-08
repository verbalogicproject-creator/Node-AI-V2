"""Run-only subprocess boundary: deliberately no legacy REPL fallback."""
from .cli import run

raise SystemExit(run())
