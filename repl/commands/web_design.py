"""Interactive web design dispatch."""
import shlex
import subprocess
from pathlib import Path


def command(repl, arguments):
    action, _, rest = arguments.partition(" ")
    if action not in {"new", "use-image"}:
        from node_ai.workflows.design_interview import run_interactive_design_interview

        return run_interactive_design_interview(repl, arguments)

    from node_ai.changes import change
    from node_ai.engineering_ui import review
    from node_ai.web_builder import asset_patch, interactive

    try:
        if getattr(repl, "_tier3_policy", "prompt") == "dry_run":
            raise ValueError("Design writes are disabled in dry-run mode")
        if action == "new":
            return interactive(repl, rest)
        lexer = shlex.shlex(rest, posix=True)
        lexer.whitespace_split = True
        lexer.escape = lexer.commenters = ""
        values = list(lexer)
        if len(values) != 2:
            raise ValueError("/design use-image <receipt> <relative PNG destination>")
        state = repl.config.state_dir
        record = asset_patch(state, values[0], values[1], Path.cwd())
        selected = review(repl, record)
        if selected:
            change(state, record["id"], "apply", selected)
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        repl.console.print(str(exc))
