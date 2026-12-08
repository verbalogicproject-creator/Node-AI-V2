"""Governed node_ai workspace subcommand bridge and cascade-mode dispatch."""
import json
import shlex
import sys
from pathlib import Path

from rich.panel import Panel
from rich.syntax import Syntax
from rich.table import Table

from node_ai_runtime import PROJECT_ROOT


class WorkspaceCommandsMixin:
    """Governed node_ai workspace subcommand bridge and cascade-mode dispatch."""

    def _dispatch_cascade_mode_line(self, line):
        """Cascade mode's own tiny grammar: a handful of named sub-verbs (none of which collide
        with an existing top-level do_* -- checked before choosing these names, since `use` was
        already taken by KG switching), and bare text falls through to running it as a query
        against the bound cascade. This is the mode's whole point: no 'workspace playground run
        --query' boilerplate for the common case.
        """
        if not line:
            return
        if line.startswith('!'):
            shell_command = line[1:].strip()
            if not shell_command:
                self.console.print("[yellow]Usage: !<command>[/yellow]")
                return
            import subprocess
            self.console.print(f"[dim]$ {shell_command}[/dim]")
            try:
                result = subprocess.run(shell_command, shell=True, capture_output=True, text=True, timeout=30)
                if result.stdout:
                    self.console.print(result.stdout)
                if result.stderr:
                    self.console.print(f"[red]{result.stderr}[/red]")
            except subprocess.TimeoutExpired:
                self.console.print("[red]Command timeout (30s limit)[/red]")
            return

        # Plain whitespace split for the verb only -- never shlex here. A real question
        # ("Where is Luna's identifier tokenizer implemented?") is free text that commonly
        # contains apostrophes and quotes; shlex.split() on the whole line raised
        # "Invalid quoting" on every such question until this was caught by testing against a
        # real query, not just the sub-verbs. Only `ablate`'s own flag needs structured parsing,
        # and even there the trailing question is taken verbatim, never re-tokenized.
        head, _, remainder = line.partition(" ")
        verb = head.lower()
        remainder = remainder.strip()

        if verb in ("help", "?") and not remainder:
            self.console.print("\n[bold magenta]Cascade Mode[/bold magenta]")
            self.console.print("─" * 40)
            self.console.print(f"  [bold]<question>[/bold]         - Run the bound cascade ({self.cascade_id})")
            self.console.print("  [bold]experts[/bold]             - List every registered expert card")
            self.console.print("  [bold]explain[/bold]             - Show the bound cascade's stages, no I/O")
            self.console.print("  [bold]ablate --drop <id> <q>[/bold] - Run with one stage removed")
            self.console.print("  [bold]bind <cascade-id>[/bold]   - Switch the bound cascade")
            self.console.print("  [bold]exit[/bold]                - Return to terminal mode")
            self.console.print("─" * 40 + "\n")
            return

        if verb == "bind" and remainder:
            self.cascade_id = remainder.split(None, 1)[0]
            self.console.print(f"[dim]Bound cascade: {self.cascade_id}[/dim]")
            return
        if verb == "bind":
            self.console.print(f"[yellow]Usage: bind <cascade-id>[/yellow]  (currently: {self.cascade_id})")
            return

        if verb == "experts" and not remainder:
            returncode, stdout, stderr = self._run_workspace(["playground", "experts", "--json"])
            self._render_workspace_or_error(returncode, stdout, stderr)
            return

        if verb == "explain" and not remainder:
            returncode, stdout, stderr = self._run_workspace(
                ["playground", "explain", "--cascade", self.cascade_id, "--json"],
            )
            self._render_workspace_or_error(returncode, stdout, stderr)
            return

        if verb == "ablate":
            if not remainder.startswith("--drop "):
                self.console.print("[yellow]Usage: ablate --drop <expert-id> <question>[/yellow]")
                return
            after_flag = remainder[len("--drop "):].lstrip()
            drop_id, _, query = after_flag.partition(" ")
            query = query.strip()
            if not drop_id:
                self.console.print("[yellow]ablate --drop requires an expert id.[/yellow]")
                return
            if not query:
                self.console.print("[yellow]ablate also needs a question: ablate --drop <expert-id> <question>[/yellow]")
                return
            returncode, stdout, stderr = self._run_workspace(
                ["playground", "ablate", "--cascade", self.cascade_id, "--drop", drop_id, "--query", query, "--json"],
            )
            self._render_workspace_or_error(returncode, stdout, stderr)
            return

        # Anything else: the whole line, verbatim, is the question -- never re-tokenized.
        returncode, stdout, stderr = self._run_workspace(
            ["playground", "run", "--cascade", self.cascade_id, "--query", line, "--json"],
        )
        self._render_workspace_or_error(returncode, stdout, stderr)

    def _render_workspace_or_error(self, returncode, stdout, stderr):
        """Shared tail for cascade-mode sub-verbs: parse-and-render, or fail visibly."""
        if stderr:
            sys.stderr.write(stderr)
        try:
            response = json.loads(stdout)
        except ValueError:
            self.console.print(f"[red]workspace call failed (exit {returncode}); no JSON on stdout.[/red]")
            if stdout:
                self.console.print(f"[dim]{stdout.strip()}[/dim]")
            return
        self._render_workspace_response(response)

    def _run_workspace(self, arguments):
        """One bounded subprocess call to `python -m node_ai.workspace`. Returns
        (returncode, stdout, stderr); never raises -- timeout/OSError are reported through the
        same tuple shape (-1 exit code) so every caller has one error path to handle.
        """
        import subprocess
        root = PROJECT_ROOT
        try:
            result = subprocess.run(
                [sys.executable, "-m", "node_ai.workspace", "--db", str(self.config.db_path),
                 *arguments], cwd=root, text=True, capture_output=True, timeout=130,
            )
            return result.returncode, result.stdout, result.stderr
        except subprocess.TimeoutExpired:
            return 124, "", "Workspace command timed out; child process stopped."
        except OSError:
            return 1, "", "Workspace command could not start."

    def _render_workspace_response(self, response):
        """Dispatch a parsed `node-ai-response-v1` envelope to a dedicated renderer by its
        data payload's own `schema_version`, falling back to a syntax-highlighted JSON panel
        for anything this doesn't have a bespoke view for yet -- still far more legible than a
        raw indent=2 dump, and needs no new renderer added as the package grows.
        """
        if not response.get("ok", True):
            error = response.get("error") or {}
            self.console.print(Panel(
                f"[bold red]{error.get('code', 'ERROR')}[/bold red]\n{error.get('message', '')}",
                title=f"workspace {response.get('command', '')} — error", border_style="red",
            ))
            return
        data = response.get("data")
        schema = data.get("schema_version") if isinstance(data, dict) else None
        renderer = {
            "node-ai-runtime-registry-v1": self._render_playground_runtime,
            "node-ai-expert-registry-v1": self._render_playground_experts,
            "node-ai-cascade-plan-v1": self._render_cascade_plan,
            "node-ai-cascade-receipt-v1": self._render_cascade_receipt,
        }.get(schema)
        if renderer is not None:
            renderer(data)
            return
        if response.get("command") == "providers" and isinstance(data, dict) and "providers" in data:
            self._render_provider_status(data)
            return
        self._render_generic_json(response)

    def _render_provider_status(self, data):
        table = Table(title="Provider status")
        for heading in ("id", "transport", "configured/present", "auth verified", "live succeeded"):
            table.add_column(heading)
        live_words = {True: "yes", False: "no", None: "not attempted"}
        for row in data.get("providers", []):
            configured = row.get("configured", row.get("executable_present"))
            table.add_row(
                str(row.get("id", "")), str(row.get("transport", "")),
                "yes" if configured else "no",
                "yes" if row.get("authentication_verified") else "no",
                live_words.get(row.get("live_request_succeeded"), "?"),
            )
        self.console.print(table)
        self.console.print(f"[dim]{data.get('policy', '')}[/dim]")

    def _render_playground_runtime(self, data):
        table = Table(title="Declared local serving lanes")
        for heading in ("lane", "policy", "source present", "digest matches", "endpoints"):
            table.add_column(heading)
        digest_words = {True: "yes", False: "no", None: "n/a"}
        for lane in data.get("lanes", []):
            table.add_row(
                str(lane.get("id", "")), str(lane.get("policy", "")),
                "yes" if lane.get("source_present") else "no",
                digest_words.get(lane.get("digest_matches"), "?"),
                str(len(lane.get("endpoints", []))),
            )
        self.console.print(table)
        conflicts = data.get("port_conflicts", [])
        if conflicts:
            body = "\n".join(f"{c['lane']}:{c['port']} — {', '.join(c['claimants'])}" for c in conflicts)
            self.console.print(Panel(body, title=f"[red]{len(conflicts)} port conflict(s)[/red]", border_style="red"))
        self.console.print(f"[dim]{data.get('proof_limit', '')}[/dim]")

    def _render_playground_experts(self, data):
        table = Table(title="Registered experts")
        for heading in ("id", "class", "tenant", "capabilities"):
            table.add_column(heading)
        for item in data.get("experts", []):
            table.add_row(
                str(item.get("id", "")), str(item.get("class", "")), str(item.get("tenant", "")),
                ", ".join(item.get("capabilities", [])),
            )
        self.console.print(table)

    def _render_cascade_plan(self, data):
        stages = " → ".join(data.get("stages", []))
        body = (
            f"stages: {stages}\n"
            f"predicted swaps: {data.get('predicted_swaps')}   "
            f"memory envelope: {data.get('memory_envelope_mb')} MB\n\n"
            f"[dim]{data.get('proof_limit', '')}[/dim]"
        )
        self.console.print(Panel(body, title=f"Cascade plan — {data.get('cascade_id', '')}"))

    def _render_cascade_receipt(self, data):
        verdict = data.get("verdict", "")
        color = {"answerable": "green", "contradictory": "red", "knowledge_incomplete": "yellow"}.get(verdict, "white")
        citations = data.get("citations") or ()
        lines = [
            f"[bold {color}]{verdict}[/bold {color}]  "
            f"({data.get('candidate_count', 0)} candidates, stages: {', '.join(data.get('stages_run', []))})",
        ]
        if citations:
            lines.append("")
            lines.extend(f"  • {item}" for item in citations)
        lines.append("")
        lines.append(f"[dim]{data.get('proof_limit', '')}[/dim]")
        title = f"{data.get('cascade_id', '')} — {data.get('query', '')!r}"
        self.console.print(Panel("\n".join(lines), title=title))

    def _render_generic_json(self, response):
        text = json.dumps(response.get("data"), indent=2, ensure_ascii=True, sort_keys=True)
        self.console.print(Panel(
            Syntax(text, "json", theme="ansi_dark", word_wrap=True),
            title=f"workspace {response.get('command', '')}",
        ))

    def do_workspace(self, args):
        """Shared CLI inside the REPL: workspace query words --json; workspace --help.

        Legacy query flags remain on query. Workspace search is literal-v1.
        A separate process preserves parent configuration and session state.
        Rich-rendered by default; pass --json yourself for the raw envelope (e.g. piping/scripts).
        """
        try:
            arguments = shlex.split(args) or ["--help"]
        except ValueError:
            self.console.print("Invalid quoting. Try workspace --help.")
            return
        user_wants_raw_json = "--json" in arguments
        help_requested = any(flag in arguments for flag in ("--help", "-h"))
        subprocess_args = arguments if (user_wants_raw_json or help_requested) else [*arguments, "--json"]

        returncode, stdout, stderr = self._run_workspace(subprocess_args)
        self._workspace_exit_code = returncode
        if stderr:
            sys.stderr.write(stderr)

        if user_wants_raw_json or help_requested:
            sys.stdout.write(stdout)
            return
        try:
            response = json.loads(stdout)
        except ValueError:
            sys.stdout.write(stdout)
            return
        self._render_workspace_response(response)
