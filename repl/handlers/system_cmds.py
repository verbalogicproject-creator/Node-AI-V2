"""Help, capability discovery, mode switching, and utility shell commands."""
import json
import os
from pathlib import Path

from rich.table import Table

from node_ai_runtime import PROJECT_ROOT


class SystemCommandsMixin:
    """Help, capability discovery, mode switching, and utility shell commands."""

    def do_help(self, args):
        """
        Show help for commands and features.

        Usage:
            help                  Show overview of all commands
            help <command>        Show detailed help for specific command
            help nl               Show natural language query examples
            help shell            Show shell escape usage
            help interactive      Show interactive mode guide

        Examples:
            help
            help query
            help focus
            help nl
            help shell
            help interactive
        """
        args = args.strip()

        if not args:
            # Show overview
            self.help_system.show_overview()
        elif args == "nl":
            # Natural language help
            self.help_system.show_natural_language_help()
        elif args == "shell":
            # Shell escape help
            self.help_system.show_shell_help()
        elif args == "interactive":
            # Interactive mode help
            self.help_system.show_interactive_help()
        else:
            # Specific command help
            handler = getattr(type(self), "do_" + args, None)
            if handler is not None and handler.__doc__:
                self.console.print(handler.__doc__)
            else:
                self.help_system.show_command_help(args)

    def do_capabilities(self, args):
        """
        Dynamic capability discovery - find what you can do based on goals.

        This is a SELF-DOCUMENTING system that understands natural language
        queries and returns task-specific guidance with tool combinations.

        Usage:
            cap                     Show capability overview
            cap "how do I X?"       Find commands for specific task
            cap --list              Full categorized command inventory (44 do_* commands,
                                     plus the governed node_ai package reached via workspace)
            cap --workflows         Show pre-built multi-step workflows

        Examples:
            cap "how do I build an app?"
            cap "optimize for cost"
            cap "explore the knowledge graph"
            cap "debug errors"
            cap "check provider status"
            cap "run the expert cascade"
            cap --list
            cap --workflows

        Categories Covered:
            - Graph Exploration (9 commands): query, traverse, path, explore...
            - AI Interaction (7 commands): chat, ask, codegen, collab, model...
            - KG Management (4 commands): list_kgs, use, current_kg, mcp
            - Visualization (3 commands): visualize, visualize_3d, viz3d
            - Code Generation (6 commands): generate, code, compose, pattern...
            - Session/Interview (4 commands): start, interviews, plans, replay
            - Error Tracking (1 command): errors
            - Utilities (10 commands): export, stats, run, benchmark...
            - Workspace Commands (6): workspace playground/providers/codex/atlas/studio/doctor
              -- the node_ai package (Cycle 1-2 work: providers, structured output, the expert
              cascade). Not do_* methods; reached via the workspace bridge or 'run cascade'.

        The system uses:
            1. Intent parsing (natural language → capability categories)
            2. Command registry (44 commands with combinations)
            3. Workflow templates (pre-built multi-step sequences)
            4. KG context (when available) for pattern suggestions
        """
        if args.strip() in ("--status", "--list"):
            ledger = PROJECT_ROOT / "docs" / "capabilities.json"
            if not ledger.is_file():
                self.console.print("Capability ledger unavailable; consult help <command>.")
                return
            table = Table(title="Stage 1 capability status")
            for heading in ("Command", "Status", "Qualification"):
                table.add_column(heading)
            for item in json.loads(ledger.read_text(encoding="utf-8"))["commands"]:
                table.add_row(item["command"], item["status"], item["proof_limit"])
            self.console.print(table)
            return

        try:
            from repl.capabilities_discovery import CapabilitiesDiscovery

            cap = CapabilitiesDiscovery(repl_instance=self, console=self.console)
            args = args.strip()

            if not args:
                # Show overview
                cap._show_overview()
            elif args == "--list":
                # Full inventory
                cap.list_all()
            elif args == "--workflows":
                # Show workflows
                cap.show_workflows()
            elif args.startswith('"') or args.startswith("'"):
                # Natural language query
                query = args.strip('"\'')
                cap.discover(query)
            else:
                # Treat as natural language query
                cap.discover(args)

        except ImportError as e:
            self.console.print(f"[red]Error loading capabilities module: {e}[/red]")
            self.console.print("[dim]Run: pip install rich[/dim]")
        except Exception as e:
            self.console.print(f"[red]Capabilities error: {e}[/red]")
            import traceback
            self.console.print(f"[dim]{traceback.format_exc()}[/dim]")

    def do_cap(self, args):
        """Alias for capabilities command. Type 'cap --help' for full docs."""
        self.do_capabilities(args)

    def do_run(self, args):
        """
        Run a program or switch modes.

        Multi-AI Workstation (2026-01-10):
        - 'run nai' switches from terminal mode to NAI mode
        - In NAI mode, you get AI features (query, chat, interview, etc.)
        - Use 'exit' in NAI mode to return to terminal

        Usage:
            run nai           - Enter NAI mode (AI features)
            run <program>     - Execute program (in terminal mode)

        Examples:
            > run nai         - Switch to AI mode
            > run python3 app.py  - Run Python script
        """
        args = args.strip()

        if not args:
            self.console.print("[yellow]Usage: run nai | run cascade | run <program>[/yellow]")
            self.console.print("[dim]'run nai' enters AI mode, 'run cascade' enters the expert-cascade mode, or run any program[/dim]")
            return

        # Check for mode switch
        if args.lower() == "nai":
            if self.current_mode == "nai":
                self.console.print("[dim]Already in NAI mode.[/dim]")
                return

            self.current_mode = "nai"
            self.console.print("\n[bold cyan]╔═══════════════════════════════════════════╗[/bold cyan]")
            self.console.print("[bold cyan]║      Entering NAI Mode (AI Features)      ║[/bold cyan]")
            self.console.print("[bold cyan]╚═══════════════════════════════════════════╝[/bold cyan]")
            self.console.print("\n[dim]Commands: query, chat, ask, auth, model, start, interview[/dim]")
            self.console.print("[dim]Type 'exit' to return to terminal mode.[/dim]\n")
            return

        if args.lower() == "os":
            self.do_os("")
            return

        if args.lower() == "cascade":
            if self.current_mode == "cascade":
                self.console.print("[dim]Already in cascade mode.[/dim]")
                return

            self.current_mode = "cascade"
            self.console.print("\n[bold magenta]╔═══════════════════════════════════════════╗[/bold magenta]")
            self.console.print("[bold magenta]║   Entering Cascade Mode (Expert Runner)   ║[/bold magenta]")
            self.console.print("[bold magenta]╚═══════════════════════════════════════════╝[/bold magenta]")
            self.console.print(f"\n[dim]Bound cascade: {self.cascade_id}. Type any question to run it.[/dim]")
            self.console.print("[dim]Commands: experts, explain, ablate --drop <id>, bind <cascade-id>[/dim]")
            self.console.print("[dim]Type 'exit' to return to terminal mode.[/dim]\n")
            return

        # In terminal mode, run as program
        if self.current_mode == "terminal":
            import subprocess
            self.console.print(f"[dim]$ {args}[/dim]")
            try:
                result = subprocess.run(
                    args,
                    shell=True,
                    capture_output=False,  # Stream output directly
                    text=True
                )
                if result.returncode != 0:
                    self.console.print(f"[yellow]Exit code: {result.returncode}[/yellow]")
            except Exception as e:
                self.console.print(f"[red]Error: {e}[/red]")
        else:
            # In NAI mode, only 'run nai' is meaningful
            self.console.print(f"[yellow]Unknown NAI command. Use shell via '!' prefix.[/yellow]")

    def do_benchmark(self, args):
        """
        Run bounded read-only performance benchmarks against the active KG.

        Usage:
            benchmark [--rounds N] [--json]

        Measures:
            - Keyword query latency (avg / p95 ms)
            - 2-hop graph traversal latency
            - Schema/node-count read latency
        """
        import time as _time
        from repl.commands.query import execute_query
        from repl.commands.traverse import execute_traverse

        parts = args.split()
        rounds = 5
        as_json = "--json" in parts
        for i, tok in enumerate(parts):
            if tok == "--rounds" and i + 1 < len(parts):
                try:
                    rounds = max(1, min(int(parts[i + 1]), 50))
                except ValueError:
                    pass

        sample_rows = self.db_conn.execute(
            "SELECT CAST(name AS TEXT) FROM nodes WHERE name IS NOT NULL LIMIT 5"
        ).fetchall()
        terms = [row[0].split()[0] for row in sample_rows if row[0] and row[0].split()] or ["caching"]

        query_ms = []
        for idx in range(rounds):
            term = terms[idx % len(terms)]
            t0 = _time.perf_counter()
            execute_query(self.config.db_path, term, mode="keyword", top_n=10)
            query_ms.append((_time.perf_counter() - t0) * 1000.0)

        traverse_ms = []
        start_name = sample_rows[0][0] if sample_rows else None
        if start_name:
            for _ in range(min(rounds, 3)):
                t0 = _time.perf_counter()
                execute_traverse(self.config.db_path, start_name, depth=2, direction="both")
                traverse_ms.append((_time.perf_counter() - t0) * 1000.0)

        def _summary(values):
            if not values:
                return {"runs": 0, "avg_ms": 0.0, "max_ms": 0.0}
            return {
                "runs": len(values),
                "avg_ms": round(sum(values) / len(values), 2),
                "max_ms": round(max(values), 2),
            }

        report = {
            "db": Path(self.config.db_path).name,
            "query_keyword": _summary(query_ms),
            "traverse_depth2": _summary(traverse_ms),
        }
        if as_json:
            self.console.print(json.dumps(report, indent=2))
            return

        table = Table(title=f"Read-Only Benchmark ({report['db']})")
        table.add_column("Operation", style="cyan")
        table.add_column("Runs", justify="right")
        table.add_column("Avg (ms)", style="green", justify="right")
        table.add_column("Max (ms)", style="yellow", justify="right")
        table.add_row(
            "query --keyword",
            str(report["query_keyword"]["runs"]),
            f"{report['query_keyword']['avg_ms']:.2f}",
            f"{report['query_keyword']['max_ms']:.2f}",
        )
        table.add_row(
            "traverse --depth 2",
            str(report["traverse_depth2"]["runs"]),
            f"{report['traverse_depth2']['avg_ms']:.2f}",
            f"{report['traverse_depth2']['max_ms']:.2f}",
        )
        self.console.print(table)

    def do_clear(self, args):
        """Clear the screen."""
        os.system('clear' if os.name == 'posix' else 'cls')

    def do_exit(self, args):
        """
        Exit current mode or the REPL.

        Multi-AI Workstation (2026-01-10):
        - In NAI mode: Returns to terminal mode
        - In terminal mode: Exits the program

        Usage:
            exit           - Exit current mode
            exit --force   - Force exit (from any mode)
        """
        args = args.strip().lower()

        # Force exit from any mode
        if args == "--force" or args == "-f":
            if self.session_manager:
                self.console.print("[dim]Saving session state...[/dim]")
                self.session_manager.save_state()
                self.console.print("[green]✓[/green] Session saved")
            self.console.print("\n[cyan]Goodbye![/cyan]")
            return True

        # Mode-aware exit
        if self.current_mode == "nai":
            # Return to terminal mode
            self.current_mode = "terminal"
            self.console.print("\n[bold yellow]╔═══════════════════════════════════════════╗[/bold yellow]")
            self.console.print("[bold yellow]║     Returning to Terminal Mode (>)        ║[/bold yellow]")
            self.console.print("[bold yellow]╚═══════════════════════════════════════════╝[/bold yellow]")
            self.console.print("\n[dim]Type 'run nai' to re-enter AI mode, or 'exit' to quit.[/dim]\n")
            return False  # Don't exit the main loop

        if self.current_mode == "cascade":
            # Return to terminal mode
            self.current_mode = "terminal"
            self.console.print("\n[bold yellow]╔═══════════════════════════════════════════╗[/bold yellow]")
            self.console.print("[bold yellow]║     Returning to Terminal Mode (>)        ║[/bold yellow]")
            self.console.print("[bold yellow]╚═══════════════════════════════════════════╝[/bold yellow]")
            self.console.print("\n[dim]Type 'run cascade' to re-enter cascade mode, or 'exit' to quit.[/dim]\n")
            return False  # Don't exit the main loop

        # Terminal mode: exit the program
        if self.session_manager:
            self.console.print("[dim]Saving session state...[/dim]")
            self.session_manager.save_state()
            self.console.print("[green]✓[/green] Session saved")

        self.console.print("\n[cyan]Goodbye![/cyan]")
        return True

    def do_EOF(self, args):
        """Handle Ctrl+D (EOF) - always exits the program."""
        # EOF should always exit, regardless of mode
        self.current_mode = "terminal"  # Reset mode
        return self.do_exit("--force")
