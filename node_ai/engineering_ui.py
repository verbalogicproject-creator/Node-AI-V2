"""Shared command services for home knowledge, workspace review and image jobs."""

import json
import shlex
import subprocess
from pathlib import Path

from node_ai_runtime import state_dir

from .contracts import ServiceError


def register(commands, common):
    for name, actions in (
        ("design", ("use-image",)),
        ("self", ("query", "build", "status", "coverage", "conflicts")),
        ("patch", ("propose", "show", "apply", "undo")),
        ("image", ("doctor", "setup", "generate", "edit", "add", "list")),
    ):
        sub = commands.add_parser(
            name,
            help={
                "design": "Propose a project asset from a render receipt",
                "self": "Inspect the Node-AI home graph",
                "patch": "Review workspace changes",
                "image": "Run local image workflows",
            }[name],
        )
        common(sub)
        sub.add_argument("action", choices=actions)
        sub.add_argument("value", nargs="?", default="")
        if name == "design":
            sub.add_argument("destination")
            sub.add_argument("--project", required=True)
        if name == "patch":
            sub.add_argument("--root", default=".")
            sub.add_argument(
                "--selection",
                help="JSON mapping of file indices to accepted hunk indices or null for whole files",
            )
        elif name == "image":
            sub.add_argument("--model", help="Built-in or registered image model ID")
            sub.add_argument(
                "--family",
                choices=(
                    "klein",
                    "klein-base",
                    "qwen",
                    "qwen-turbo",
                    "z-image-turbo",
                    "custom",
                    "standalone",
                ),
            )
            sub.add_argument("--cpu-text-encoder", action="store_true", help="Run the registered text encoder on CPU")
            sub.add_argument("--max-vram-gib", type=int, help="GPU memory budget for this image profile")
            for component in ("vae", "encoder", "vision", "clip_l", "clip_g", "t5xxl"):
                sub.add_argument(
                    "--" + component.replace("_", "-"),
                    help="Custom component path for this model",
                )
            sub.add_argument(
                "--profile", choices=("preview", "final"), default="preview"
            )
            sub.add_argument("--seed", type=int, default=42)
            sub.add_argument("--mmap", action="store_true", help="Ask the renderer to memory-map weights")
            sub.add_argument(
                "--steps", type=int, help="Override the preset sampling steps"
            )
            sub.add_argument(
                "--cfg", type=float, help="Override the preset guidance scale"
            )
            sub.add_argument("--reference")
            sub.add_argument("--output", help="Also save the PNG to a new output path")
            sub.add_argument("--width", type=int)
            sub.add_argument("--height", type=int)


def dispatch(opts):
    state = Path(getattr(opts, "state_dir", None) or state_dir())
    if opts.command == "design":
        from .web_builder import asset_patch
        return asset_patch(state, opts.value, opts.destination, opts.project)
    if opts.command == "self":
        from .home_graph import inspect

        return inspect(opts.action, opts.value, state)
    if opts.command == "patch":
        from .changes import change, plan

        if opts.action == "propose":
            return plan(
                Path(opts.root),
                state,
                json.loads(Path(opts.value).read_text(encoding="utf-8")),
            )
        return change(
            state,
            opts.value,
            opts.action,
            json.loads(opts.selection) if opts.selection else None,
        )
    from .image_catalog import profiles, register
    from .image_studio import doctor, render, setup

    if opts.action == "list":
        return {
            "models": {
                k: {"file": v["file"], "family": v["family"]}
                for k, v in profiles(state).items()
            }
        }
    if opts.action == "add":
        extras = {
            k: getattr(opts, k)
            for k in ("vae", "encoder", "vision", "clip_l", "clip_g", "t5xxl")
            if getattr(opts, k)
        }
        result = register(state, opts.model, opts.value, opts.family, extras,
                          cpu_text_encoder=opts.cpu_text_encoder, max_vram_gib=opts.max_vram_gib)
        from .home_graph import build

        try:
            build(state)
        except (OSError, ValueError) as exc:
            result["graph_refresh"] = f"Registration saved. Retry self build: {exc}"
        return result
    opts.model = opts.model or "klein"
    if opts.action == "doctor":
        return doctor(opts.model, state)
    if opts.action == "setup":
        return setup(opts.model, state)
    if opts.action == "edit" and not opts.reference:
        raise ValueError("Supply --reference for image editing")
    return render(
        opts.model,
        opts.value,
        opts.profile,
        opts.seed,
        opts.width,
        opts.height,
        opts.reference,
        state,
        output=opts.output,
        steps_override=opts.steps,
        cfg_override=opts.cfg,
        mmap=opts.mmap,
    )


def review(repl, record):
    selection = {}
    for i, item in enumerate(record["items"]):
        repl.console.print(
            f"{i + 1}. {item['op']}  {item['path']} -> {item['to']}", markup=False
        )
        if item["diff"]:
            from rich.syntax import Syntax

            repl.console.print(Syntax(item["diff"], "diff", word_wrap=True))
        else:
            repl.console.print(
                f"{item['old_bytes']} -> {item['new_bytes']} bytes; digest {item['after']}"
            )
        for n, (a, b, c, d) in enumerate(item["hunks"], 1):
            repl.console.print(f"  Hunk {n}  old {a + 1}..{b}, new {c + 1}..{d}")
        while True:
            answer = input(
                "Accept file [y], hunk numbers, full context [c], or Enter to skip: "
            ).strip()
            if answer.lower() != "c":
                break
            from rich.columns import Columns
            from rich.panel import Panel
            from rich.text import Text

            folder = Path(repl.config.state_dir) / "changes" / record["id"]
            panes = []
            for title, key in (("Before", "before"), ("After", "after")):
                raw = (folder / item[key]).read_bytes() if item[key] else b""
                try:
                    value = (
                        raw.decode("utf-8")
                        if b"\x00" not in raw
                        else f"{len(raw):,} binary bytes"
                    )
                except UnicodeDecodeError:
                    value = f"{len(raw):,} binary bytes"
                panes.append(Panel(Text(value), title=title))
            if repl.console.width >= 110:
                repl.console.print(Columns(panes, equal=True, expand=True))
            else:
                for pane in panes:
                    repl.console.print(pane)
        if answer.lower() == "y":
            selection[str(i)] = None
        elif answer:
            selection[str(i)] = [int(n) - 1 for n in answer.split()]
    return selection


def handle(repl, cmd, rest):
    from .changes import change
    from .home_graph import inspect

    state = Path(repl.config.state_dir)
    try:
        if cmd in {"/self", "/palette"}:
            action = (
                rest
                if cmd == "/self"
                and rest in {"build", "status", "coverage", "conflicts"}
                else "query"
            )
            result = inspect("palette" if cmd == "/palette" else action, rest, state)
            if cmd == "/palette" and "matches" in result:
                for match in result["matches"]:
                    repl.console.print(match["name"], style="bold cyan", markup=False)
                    repl.console.print(
                        match["description"].partition(' {"id":')[0], markup=False
                    )
                if not result["matches"]:
                    repl.console.print("No matching command. Try /palette resume.")
                return
        elif cmd == "/ablate":
            from .services import playground_ablate, playground_run

            parts = rest.split(maxsplit=2)
            if len(parts) != 3:
                raise ValueError("Usage: /ablate CASCADE STAGE QUESTION")
            cascade, stage, question = parts
            reduced = playground_ablate(cascade, question, stage)
            full = playground_run(cascade, question)
            result = {
                "baseline": full,
                "without_stage": reduced,
                "lost_citations": sorted(
                    set(full["citations"]) - set(reduced["citations"])
                ),
                "candidate_difference": full["candidate_count"]
                - reduced["candidate_count"],
            }
        elif cmd in {"/timeline", "/workspace", "/steer", "/cancel"}:
            from .run_inspector import control, timeline

            if cmd == "/workspace":
                result = timeline(
                    state, workspace=Path(rest.strip().strip(chr(34)) or ".").resolve()
                )
            elif cmd == "/timeline":
                result = timeline(state, rest.strip())
                if repl.console.is_terminal:
                    from .run_inspector import display

                    display(repl.console, result)
                    return
            else:
                identifier, _, message = rest.strip().partition(" ")
                result = control(state, identifier, cmd[1:], message)
        elif cmd == "/imagen-gen":
            from repl.commands.image_session import run

            return run(repl)
        elif cmd == "/image":
            from .cli import build_parser

            lexer = shlex.shlex(rest, posix=True)
            lexer.escape = ""
            lexer.commenters = ""
            lexer.whitespace_split = True
            try:
                opts = build_parser().parse_args(["image", *lexer])
            except ServiceError as exc:
                repl.console.print(str(exc))
                return
            opts.state_dir = str(state)
            result = dispatch(opts)
        elif cmd == "/fix":
            if not rest.strip():
                raise ValueError("Supply the failing test or change request")
            repl._run_os_turn(
                "Fix this workspace issue. Reproduce the failure, inspect implicated files, propose a minimal edit using scaffold_write_files, and verify with the focused test. Workspace: "
                + str(Path.cwd())
                + "\n"
                + rest
            )
            return
        else:
            parts = rest.split()
            if not parts:
                folder = state / "changes"
                records = sorted(
                    folder.glob("*/record.json"),
                    key=lambda p: p.stat().st_mtime,
                    reverse=True,
                )
                result = [
                    {k: r[k] for k in ("id", "status", "root")}
                    for r in (
                        json.loads(p.read_text(encoding="utf-8")) for p in records[:15]
                    )
                ]
            else:
                identifier = parts[0]
                record = change(state, identifier, "show")
                if cmd == "/undo":
                    if getattr(repl, "_tier3_policy", "prompt") == "dry_run":
                        raise ValueError("Undo disabled by dry-run policy")
                    if (
                        input(
                            f"Undo change {identifier} in {record['root']}? [y/N] "
                        ).lower()
                        != "y"
                    ):
                        return
                    result = change(state, identifier, "undo")
                elif record["status"] == "proposed":
                    if getattr(repl, "_tier3_policy", "prompt") == "dry_run":
                        repl.console.print_json(data=record)
                        return
                    selected = review(repl, record)
                    result = (
                        change(state, identifier, "apply", selected)
                        if selected
                        else {"status": "skipped"}
                    )
                else:
                    result = record
        repl.console.print_json(data=result)
    except (
        ValueError,
        OSError,
        subprocess.SubprocessError,
        ServiceError,
        EOFError,
    ) as exc:
        repl.console.print(str(exc), markup=False)
