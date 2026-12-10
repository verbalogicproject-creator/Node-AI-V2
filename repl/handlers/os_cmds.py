"""Conversational OS Harness and productive workflow REPL commands."""
from __future__ import annotations

from pathlib import Path
import shlex
import sys
import time
from typing import Any, Dict, Optional

from rich.markdown import Markdown
from rich.panel import Panel
from rich.table import Table

from node_ai.os_harness import OS_TOOL_SPECS, OSHarnessContext, OSHarnessSession
from node_ai.workflows.frontend_gate import run_frontend_gate
from node_ai_runtime import PROJECT_ROOT, state_dir as runtime_state_dir
from repl.ui.theme import format_tool_trace_line
from shared_config import get_kg_paths


class OSCommandsMixin:
    """Conversational OS Harness (os/agent/agent_mode) + summarize/scaffold/review commands."""

    def _build_os_context(self, *, auto_approve: bool = False) -> OSHarnessContext:
        def _approve(tool_name: str, preview: str, _args: Dict[str, Any]) -> bool:
            if getattr(self, "_tier3_policy", "prompt") == "dry_run":
                self.console.print(Panel(f"[yellow]Dry-Run Policy (no mutation)[/yellow]\nTool: [cyan]{tool_name}[/cyan]\n{preview}", border_style="yellow"))
                return False
            if auto_approve:
                return True
            if "proposal" in _args:
                from node_ai.engineering_ui import review
                return review(self, _args["proposal"])
            self.console.print(
                Panel(
                    f"[bold yellow]Tier-3 Approval Required[/bold yellow]\n"
                    f"Tool: [cyan]{tool_name}[/cyan]\n{preview}",
                    border_style="yellow",
                )
            )
            try:
                ans = input("Approve this action? [y/N]: ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                return False
            return ans in {"y", "yes"}

        def _on_switch(new_path: Path) -> None:
            try:
                self._switch_database(new_path)
            except Exception:
                self.config.db_path = str(new_path)

        return OSHarnessContext(
            db_path=Path(self.config.db_path),
            state_dir=runtime_state_dir(),
            kg_root=get_kg_paths().kg_root,
            workspace_root=Path.cwd(),
            approval_callback=_approve, on_output=lambda text: self.console.print(text, end="", markup=False, highlight=False),
            on_switch_kg=_on_switch,
            local_router=getattr(self, "local_router", None),
        )

    def _print_os_trace(self, entry: Dict[str, Any]) -> None:
        self.console.print(format_tool_trace_line(entry))

    def _get_or_create_os_session(
        self,
        *,
        force_local: bool = False,
        local_alias: Optional[str] = None,
        auto_approve: bool = False,
        effort: Optional[str] = None,
    ) -> OSHarnessSession:
        if force_local and hasattr(self, "local_router"):
            llm = self.local_router.for_role("os_agent", model_override=local_alias)
        else:
            llm = self._active_llm()

        chosen_effort = effort if effort is not None else getattr(self, "_os_effort", "low")
        existing = getattr(self, "_os_session", None)
        if existing is not None and existing.llm is llm and not auto_approve:
            existing.ctx.db_path = Path(self.config.db_path)
            existing.tool_reasoning_effort = chosen_effort
            return existing

        ctx = self._build_os_context(auto_approve=auto_approve)
        session = OSHarnessSession(
            llm,
            ctx,
            max_rounds=int(getattr(self, "_os_max_rounds", 8) or 8),
            on_trace=self._print_os_trace,
            tool_reasoning_effort=chosen_effort,
            show_thinking=bool(getattr(self, "_show_thinking", False)),
        )
        if not auto_approve:
            self._os_session = session
        return session

    def _show_os_tools_table(self) -> None:
        table = Table(title=f"Node-AI-V2 OS Harness Tool Bus ({len(OS_TOOL_SPECS)} Tools)")
        table.add_column("Tier", style="magenta", width=6)
        table.add_column("Tool", style="cyan", width=22)
        table.add_column("Policy", style="yellow", width=18)
        table.add_column("Description", style="white")
        policy_map = {1: "Auto (Read-Only)", 2: "Auto (state_dir/)", 3: "Prompt [y/N]"}
        for spec in OS_TOOL_SPECS:
            table.add_row(f"T{spec['tier']}", spec["name"], policy_map[spec["tier"]], spec["description"])
        self.console.print(table)

    def _run_os_turn(
        self,
        request_text: str,
        *,
        force_local: bool = False,
        local_alias: Optional[str] = None,
        auto_approve: bool = False,
        effort: Optional[str] = None,
    ) -> None:
        session = self._get_or_create_os_session(
            force_local=force_local,
            local_alias=local_alias,
            auto_approve=auto_approve,
            effort=effort,
        )
        label = self._llm_label(session.llm)
        eff_label = session.tool_reasoning_effort or "model-default"
        self.console.print(
            f"[cyan]OS Harness ({label}, effort={eff_label})[/cyan] "
            f"[dim]| KG: {Path(self.config.db_path).name}[/dim]"
        )
        t0 = time.perf_counter()
        streamed = {"any": False}

        def _on_token(delta: str) -> None:
            if not streamed["any"]:
                sys.stdout.write("\n")
                streamed["any"] = True
            sys.stdout.write(delta)
            sys.stdout.flush()

        use_stream = bool(getattr(self, "stream_responses", True)) and (
            session._is_openai() or session._is_remote_tool_capable()
        )
        from node_ai.working_context import working_set
        try:
            request_text = working_set(self).compose(session, request_text)
        except ValueError as exc:
            self.console.print(str(exc))
            return
        result = session.run_turn(request_text, on_token=_on_token if use_stream else None)
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        if streamed["any"]:
            sys.stdout.write("\n")
            sys.stdout.flush()
        else:
            self.console.print()
            self.console.print(Markdown(result.answer))
        cache_txt = ""
        show_cache = bool(getattr(self, "_user_settings", {}).get("show_cache_telemetry", True))
        if show_cache and result.input_tokens > 0:
            pct = int(round(100.0 * result.cached_tokens / result.input_tokens))
            cache_txt = f" | Cache: {pct}%"
        comp_txt = " | ↻ Auto-compacted" if getattr(result, "auto_compacted", False) else ""
        self.console.print(
            f"\n[dim]Backend: {result.backend} | Effort: {eff_label} | Rounds: {result.rounds} "
            f"| Tools: {len(result.trace)}{cache_txt}{comp_txt} | {elapsed_ms}ms[/dim]"
        )

    def _handle_unified_slash(self, line: str) -> bool:
        """Handle `/command` shortcuts directly from the unified prompt. Returns True to exit REPL."""
        parts = line.strip().split(None, 1)
        cmd = parts[0].lower()
        rest = parts[1].strip() if len(parts) > 1 else ""

        if cmd in {"/exit", "/quit"}:
            return bool(self.do_exit("--force"))
        if cmd in {"/self", "/palette", "/image", "/imagen-gen", "/diff", "/undo", "/fix", "/timeline", "/workspace", "/steer", "/cancel", "/ablate"}:
            from node_ai.engineering_ui import handle
            handle(self, cmd, rest)
            return False
        if cmd in {"/impact", "/context"}:
            from node_ai.working_context import command
            try:
                command(self, cmd, rest)
            except (OSError, ValueError) as exc:
                self.console.print(str(exc))
            return False
        if cmd in {"/plan", "/design"} and rest.startswith("resume "):
            from node_ai.workflows.build_run import resume
            try:
                resume(self, cmd[1:], rest[7:].strip())
            except (OSError, ValueError) as exc:
                self.console.print(str(exc))
            return False
        if cmd == "/design" and rest.split(" ", 1)[0] in {"new", "use-image"}:
            import subprocess
            from node_ai.web_builder import interactive, asset_patch
            from node_ai.engineering_ui import review
            from node_ai.changes import change
            try:
                if getattr(self, "_tier3_policy", "prompt") == "dry_run":
                    raise ValueError("Design writes are disabled in dry-run mode")
                if rest.partition(" ")[0] == "new":
                    interactive(self, rest.partition(" ")[2])
                else:
                    import shlex
                    args = shlex.split(rest, posix=False)[1:]
                    if len(args) != 2:
                        raise ValueError("/design use-image <receipt> <relative PNG destination>")
                    state = self.config.state_dir
                    record = asset_patch(state, args[0].strip('"'), args[1].strip('"'), Path.cwd())
                    selected = review(self, record)
                    if selected:
                        change(state, record["id"], "apply", selected)
            except (ValueError, OSError, subprocess.CalledProcessError) as exc:
                self.console.print(str(exc))
            return False
        if cmd == "/design":
            from node_ai.workflows.design_interview import run_interactive_design_interview
            run_interactive_design_interview(self, rest)
            return False
        if cmd == "/plan":
            from node_ai.workflows.plan_workflow import run_interactive_plan_workflow
            run_interactive_plan_workflow(self, rest)
            return False
        if cmd == "/settings":
            from repl.ui.settings_menu import run_interactive_settings_menu
            run_interactive_settings_menu(self, rest, state_root=Path(self.config.state_dir))
            return False
        if cmd == "/tools":
            self._show_os_tools_table()
            return False
        if cmd == "/trace":
            session = getattr(self, "_os_session", None)
            traces = session.history_traces if session else []
            if not traces:
                self.console.print("[dim]No OS tool calls recorded yet in this session.[/dim]")
            else:
                for idx, entry in enumerate(traces[-20:], 1):
                    self.console.print(f"  {idx}. {format_tool_trace_line(entry)}")
            return False
        if cmd == "/clear":
            if getattr(self, "_os_session", None):
                self._os_session.clear()
            self.console.print("[green]✓[/green] Conversation history cleared.")
            return False
        if cmd == "/compact":
            session = getattr(self, "_os_session", None)
            if session is None:
                self.console.print("[dim]No active OS Harness session to compact yet.[/dim]")
                return False
            res = session.compact()
            if res.get("ok"):
                self.console.print(f"[green]✓[/green] Server-side context compacted -> [cyan]{res.get('response_id')}[/cyan]")
            else:
                self.console.print(f"[yellow]{res.get('error', 'Compaction unavailable.')}[/yellow]")
            return False
        if cmd == "/use":
            self.do_use(rest)
            return False
        if cmd == "/kgs":
            self.do_list_kgs(rest)
            return False
        if cmd == "/stats":
            self.do_stats(rest)
            return False
        if cmd == "/viz":
            self.onecmd(f"viz_gen {rest}".strip())
            return False
        if cmd == "/model":
            self.do_model(rest)
            self._os_session = None
            return False
        if cmd == "/effort":
            val = rest.lower()
            if val in {"none", "low", "medium", "high", "xhigh"}:
                self._os_effort = val
                if getattr(self, "_os_session", None):
                    self._os_session.tool_reasoning_effort = val
                from node_ai.user_settings import load_settings, save_settings
                st = load_settings(self.config.state_dir)
                st["os_effort"] = val
                save_settings(st, state_root=self.config.state_dir)
                self.console.print(f"[green]✓[/green] Effort set to [cyan]{val}[/cyan] (persisted).")
            else:
                cur = getattr(self, "_os_effort", "low")
                self.console.print(f"[cyan]Current effort:[/cyan] {cur} (use: /effort none|low|medium|high|xhigh)")
            return False
        if cmd == "/gate":
            target = Path(rest) if rest else PROJECT_ROOT
            res = run_frontend_gate(target)
            badge = "[green]PASS[/green]" if res.get("ok") else "[red]FAIL[/red]"
            self.console.print(
                f"Frontend Gate {badge} · {res.get('files_scanned', 0)} files · "
                f"{res.get('fail_count', 0)} fail, {res.get('warn_count', 0)} warn"
            )
            for f in (res.get("findings") or [])[:15]:
                col = "red" if f["severity"] == "fail" else "yellow"
                self.console.print(f"  [{col}][{f['rule']}][/{col}] {f['file']}: {f['detail']}")
            return False
        if cmd == "/help":
            from repl.ui.smart_completer import SLASH_COMMANDS
            tbl = Table(title="Unified Prompt Shortcuts", border_style="bright_black")
            tbl.add_column("Shortcut", style="cyan", width=14)
            tbl.add_column("Action", style="white")
            for k, v in SLASH_COMMANDS.items():
                tbl.add_row(k, v)
            tbl.add_row("@node / @file", "Inline fuzzy mention of active KG nodes or workspace files")
            tbl.add_row("!<cmd>", "Run a shell command directly")
            tbl.add_row("<plain text>", "Chat with OS Harness (GPT-6-Luna / local GGUF + 22 tools)")
            self.console.print(tbl)
            return False

        # Fallback: strip leading `/` and dispatch to standard `do_<cmd>` if it exists
        bare = cmd.lstrip("/")
        if hasattr(self, f"do_{bare}"):
            return bool(self.onecmd(f"{bare} {rest}".strip()))
        self.console.print(f"[yellow]Unknown slash command:[/yellow] {cmd} (try /help)")
        return False

    def _dispatch_os_mode_line(self, line: str) -> None:
        cmd = line.strip()
        if not cmd:
            return
        low = cmd.lower()
        if low in {"exit", "quit", "/exit", "back"}:
            self.current_mode = "nai"
            self.console.print("[dim]Returned to NAI mode (nai>).[/dim]")
            return
        if low in {"tools", "help", "?"}:
            self._handle_unified_slash(f"/{'help' if low != 'tools' else 'tools'}")
            return
        if cmd.startswith("/"):
            self._handle_unified_slash(cmd)
            return
        self._run_os_turn(cmd)

    def do_os(self, args):
        """
        Enter conversational OS Harness mode (`os>`) or run a one-shot agentic OS turn.

        Usage:
            os                              Enter interactive os> conversational mode
            os "<request>"                  Execute one agentic OS turn with active LLM
            os --local [<alias>] "<req>"    Force local tool-calling model (default: llama31-8b-q4)
            os --tools                      Show the 20-tool 3-tier permissioned tool bus
        """
        raw = args.strip()
        if not raw:
            self.current_mode = "os"
            label = self._llm_label(self._active_llm())
            self.console.print(
                Panel(
                    f"[bold cyan]Node-AI-V2 Conversational OS Harness[/bold cyan]\n"
                    f"Backend: [green]{label}[/green] | Active KG: [yellow]{Path(self.config.db_path).name}[/yellow]\n"
                    f"Inline: [dim]/tools | /trace | /clear | /model | exit[/dim]",
                    border_style="cyan",
                )
            )
            return

        if raw in {"--tools", "tools"}:
            self._show_os_tools_table()
            return

        force_local = False
        local_alias = None
        auto_approve = False
        effort = None
        try:
            tokens = shlex.split(raw)
        except ValueError:
            tokens = raw.split()

        from repl.assistants.local_assistant import LOCAL_MODEL_ALIASES

        remaining = []
        idx = 0
        while idx < len(tokens):
            tok = tokens[idx]
            if tok == "--local":
                force_local = True
                if idx + 1 < len(tokens) and tokens[idx + 1].lower() in LOCAL_MODEL_ALIASES:
                    local_alias = tokens[idx + 1].lower()
                    idx += 2
                    continue
            elif tok == "--effort" and idx + 1 < len(tokens):
                val = tokens[idx + 1].lower()
                if val in {"none", "low", "medium", "high"}:
                    effort = val
                idx += 2
                continue
            elif tok == "--approve":
                auto_approve = True
            else:
                remaining.append(tok)
            idx += 1

        request_text = " ".join(remaining).strip()
        if not request_text:
            self.do_os("")
            return
        self._run_os_turn(
            request_text,
            force_local=force_local,
            local_alias=local_alias,
            auto_approve=auto_approve,
            effort=effort,
        )

    def do_agent(self, args):
        """Alias for `os` (Conversational OS Harness)."""
        self.do_os(args)

    def do_agent_mode(self, args):
        """
        Toggle automatic routing of unrecognized plain English in `nai>` to the OS Harness.

        Usage:
            agent_mode on | off | status
        """
        val = args.strip().lower()
        if val in {"on", "true", "enable"}:
            self.agent_mode = True
            self.console.print("[green]✓ agent_mode enabled — unrecognized plain English in nai> now routes to OS Harness.[/green]")
        elif val in {"off", "false", "disable"}:
            self.agent_mode = False
            self.console.print("[yellow]✓ agent_mode disabled.[/yellow]")
        else:
            state = "enabled" if getattr(self, "agent_mode", False) else "disabled"
            self.console.print(f"agent_mode is currently [cyan]{state}[/cyan]. Usage: agent_mode on|off|status")

    def do_summarize(self, args):
        """
        Summarize the active KG, a workspace file/folder, or a multi-KG topic.

        Usage:
            summarize kg [--offline] [--local]
            summarize <path> [--offline] [--local]
            summarize topic:<query> [--offline] [--local]
        """
        from node_ai.workflows.productivity import summarize_target

        raw = args.strip()
        if not raw:
            self.console.print("[yellow]Usage: summarize <kg|path|topic:query> [--offline] [--local][/yellow]")
            return

        tokens = shlex.split(raw) if raw else []
        offline = "--offline" in tokens
        use_local = "--local" in tokens
        target_parts = [t for t in tokens if t not in {"--offline", "--local"}]
        target = " ".join(target_parts).strip() or "kg"

        llm = None
        if not offline:
            llm = self.local_router.for_role("long_ctx") if use_local and hasattr(self, "local_router") else self._active_llm()

        res = summarize_target(
            target,
            db_path=Path(self.config.db_path),
            kg_root=get_kg_paths().kg_root,
            workspace_root=Path.cwd(),
            state_root=runtime_state_dir(),
            llm=llm,
            offline=offline,
        )
        self.console.print(Panel(Markdown(res["summary"]), title=f"Summary ({res['mode']}) — {res['target']}", border_style="cyan"))

    def do_scaffold(self, args):
        """
        Generate a KG-grounded multi-file project/module blueprint and optionally write it (approval-gated).

        Usage:
            scaffold "<spec>" --out <dir> [--offline] [--local] [--approve]
        """
        from node_ai.workflows.productivity import scaffold_project

        raw = args.strip()
        if not raw:
            self.console.print("[yellow]Usage: scaffold \"<spec>\" --out <dir> [--offline] [--local] [--approve][/yellow]")
            return

        tokens = shlex.split(raw)
        offline = False
        use_local = False
        approved = False
        out_dir = None
        spec_parts = []
        idx = 0
        while idx < len(tokens):
            tok = tokens[idx]
            if tok == "--offline":
                offline = True
            elif tok == "--local":
                use_local = True
            elif tok == "--approve":
                approved = True
            elif tok == "--out" and idx + 1 < len(tokens):
                out_dir = tokens[idx + 1]
                idx += 2
                continue
            else:
                spec_parts.append(tok)
            idx += 1

        spec = " ".join(spec_parts).strip()
        if not spec or not out_dir:
            self.console.print("[yellow]Both <spec> and --out <dir> are required.[/yellow]")
            return

        llm = None
        if not offline:
            llm = self.local_router.for_role("coder_local") if use_local and hasattr(self, "local_router") else self._active_llm()

        preview = scaffold_project(
            spec,
            out_dir,
            db_path=Path(self.config.db_path),
            workspace_root=Path.cwd(),
            llm=llm,
            offline=offline,
            approved=approved,
        )
        table = Table(title=f"Scaffold Blueprint ({preview['status']}) -> {preview['output_dir']}")
        table.add_column("Relative Path", style="cyan")
        table.add_column("Bytes", justify="right", style="green")
        for f in preview["files"]:
            table.add_row(f["path"], str(len(f["content"].encode("utf-8"))))
        self.console.print(table)
        if preview["status"] == "preview":
            self.console.print("[dim]Dry-run preview only. Re-run with --approve to write files to disk.[/dim]")

    def do_review(self, args):
        """
        Run deterministic AST + KG-grounded code review on a file or directory.

        Usage:
            review <path> [--offline] [--local]
        """
        from node_ai.workflows.productivity import review_code_path

        raw = args.strip()
        if not raw:
            self.console.print("[yellow]Usage: review <path> [--offline] [--local][/yellow]")
            return

        tokens = shlex.split(raw)
        offline = "--offline" in tokens
        use_local = "--local" in tokens
        target_parts = [t for t in tokens if t not in {"--offline", "--local"}]
        target = " ".join(target_parts).strip()

        llm = None
        if not offline:
            llm = self.local_router.for_role("critic") if use_local and hasattr(self, "local_router") else self._active_llm()

        res = review_code_path(
            target,
            db_path=Path(self.config.db_path),
            workspace_root=Path.cwd(),
            llm=llm,
            offline=offline,
        )
        table = Table(title=f"Code Review ({res['files_scanned']} files, {len(res['findings'])} findings)")
        table.add_column("Severity", style="yellow", width=10)
        table.add_column("File:Line", style="cyan", width=32)
        table.add_column("Message", style="white")
        for item in res["findings"][:25]:
            table.add_row(item["severity"], f"{item['file']}:{item['line']}", item["message"])
        self.console.print(table)
        if res.get("llm_review"):
            self.console.print(Panel(Markdown(res["llm_review"]), title="LLM Review Notes", border_style="green"))
