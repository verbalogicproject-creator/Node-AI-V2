"""Interactive seeded image selection for a reviewed project asset."""

import base64
import shlex
from pathlib import Path

from .changes import change, plan
from .os_harness import validate_safe_relative_file


def design_asset(repl, arguments):
    from .engineering_ui import review
    from .image_studio import render

    lexer = shlex.shlex(arguments, posix=True)
    lexer.escape = lexer.commenters = ""
    lexer.whitespace_split = True
    words = list(lexer)
    if len(words) < 4:
        raise ValueError(
            'Usage: /design asset "<project>" assets/hero.png MODEL "prompt"'
        )
    root, name, model = Path(words[0]).resolve(strict=True), words[1], words[2]
    if (
        not root.is_dir()
        or validate_safe_relative_file(root, name).suffix.lower() != ".png"
    ):
        raise ValueError("Select a project directory and relative PNG destination")
    if getattr(repl, "_tier3_policy", "prompt") == "dry_run":
        raise ValueError("Generating design assets is disabled by dry-run policy")
    state = Path(repl.config.state_dir)
    choices = []
    for seed in (42, 43):
        receipt = render(model, " ".join(words[3:]), seed=seed, state=state)
        choices.append(Path(receipt["output"]))
        repl.console.print(f"{len(choices)}. {receipt['output']}", markup=False)
    choice = input("Select preview 1 or 2, or Enter to skip: ").strip()
    if choice not in {"1", "2"}:
        return
    image = choices[int(choice) - 1]
    record = plan(
        root,
        state,
        [{"path": name, "base64": base64.b64encode(image.read_bytes()).decode()}],
    )
    accepted = review(repl, record)
    if accepted:
        change(state, record["id"], "apply", accepted)
        repl.console.print(
            f"Applied {name}. Undo with /undo {record['id']}", markup=False
        )
