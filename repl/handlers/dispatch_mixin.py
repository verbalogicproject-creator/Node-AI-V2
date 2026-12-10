"""Natural-language input fallback, menu rendering, and command argument parsing."""
import shlex
from typing import Any, Dict

from rich.markdown import Markdown
from rich.panel import Panel
from rich.table import Table


class InputDispatchMixin:
    """Natural-language input fallback, menu rendering, and command argument parsing."""

    def default(self, line):
        """
        Handle unknown commands - with dual-mode support (2026-01-10)

        Multi-AI Workstation modes:
        1. Terminal mode: ALL unknown commands → bash execution (terminal-first)
        2. NAI mode: NL parsing, menu navigation, shell escape via '!'

        Day 2 features (NAI mode):
        1. Shell escape: !command - runs shell command
        2. Natural language: Parses common phrases to commands
        3. Fallback: Shows unknown command message
        """
        line = line.strip()

        # =========================================================================
        # TERMINAL-FIRST MODE (2026-01-10 - Multi-AI Workstation)
        # In terminal mode, execute unknown commands as bash directly
        # =========================================================================
        if self.current_mode == "terminal":
            # Special handling for 'help' in terminal mode
            if line.lower() in ('help', '?'):
                self.console.print("\n[bold cyan]Terminal Mode Help[/bold cyan]")
                self.console.print("─" * 40)
                self.console.print("  [bold]run nai[/bold]      - Enter AI mode (NAI features)")
                self.console.print("  [bold]exit[/bold]         - Exit the program")
                self.console.print("  [bold]clear[/bold]        - Clear screen")
                self.console.print("  [bold]<any>[/bold]        - Execute as shell command")
                self.console.print("─" * 40)
                self.console.print("[dim]Type 'run nai' for AI features like query, chat, interview[/dim]\n")
                return

            # Execute as bash command
            try:
                import subprocess
                self.console.print(f"[dim]$ {line}[/dim]")
                result = subprocess.run(
                    line,
                    shell=True,
                    capture_output=True,
                    text=True,
                    timeout=60  # 60 second timeout for terminal commands
                )

                # Display output
                if result.stdout:
                    self.console.print(result.stdout.rstrip())
                if result.stderr:
                    self.console.print(f"[red]{result.stderr.rstrip()}[/red]")

                # Show return code if non-zero
                if result.returncode != 0:
                    self.console.print(f"[yellow]Exit code: {result.returncode}[/yellow]")

            except subprocess.TimeoutExpired:
                self.console.print("[red]Command timeout (60s limit)[/red]")
            except Exception as e:
                self.console.print(f"[red]Error: {e}[/red]")

            return

        # =========================================================================
        # OS HARNESS MODE (os / run os) - natural language operates nai> via tools
        # =========================================================================
        if self.current_mode == "os":
            self._dispatch_os_mode_line(line)
            return

        # =========================================================================
        # CASCADE MODE (run cascade) - bare text is a query; a few named sub-verbs
        # =========================================================================
        if self.current_mode == "cascade":
            self._dispatch_cascade_mode_line(line)
            return

        # =========================================================================
        # NAI MODE - Original behavior with enhancements
        # =========================================================================

        # Day 2 Feature 1: Shell escape (!command) - still works in NAI mode
        if line.startswith('!'):
            shell_command = line[1:].strip()
            if not shell_command:
                self.console.print("[yellow]Usage: !<command>[/yellow]")
                self.console.print("[dim]Examples: !ls, !python3 script.py, !pip install package[/dim]")
                return

            self.console.print(f"[dim]$ {shell_command}[/dim]")

            try:
                import subprocess
                result = subprocess.run(
                    shell_command,
                    shell=True,
                    capture_output=True,
                    text=True,
                    timeout=30
                )

                # Display output
                if result.stdout:
                    self.console.print(result.stdout)
                if result.stderr:
                    self.console.print(f"[red]{result.stderr}[/red]")

                # Show return code if non-zero
                if result.returncode != 0:
                    self.console.print(f"[yellow]Exit code: {result.returncode}[/yellow]")

            except subprocess.TimeoutExpired:
                self.console.print("[red]Command timeout (30s limit)[/red]")
            except Exception as e:
                self.console.print(f"[red]Error executing shell command: {e}[/red]")

            return

        # Phase 3 Feature: Context Menu Navigation (guided discovery)
        # Handle menu choice if we're in menu mode
        if self.menu_mode and self.current_menu:
            try:
                # Parse user's choice (expecting a number)
                choice = int(line)
                action_type, action_target = self.menu_navigator.handle_choice(self.current_menu, choice)

                # Handle different action types
                if action_type == "cancel":
                    self.console.print("[dim]Menu cancelled. Returning to prompt.[/dim]")
                    self.menu_mode = False
                    self.current_menu = None
                    return

                elif action_type == "back":
                    previous_menu = self.menu_navigator.pop_menu()
                    if previous_menu:
                        self.current_menu = previous_menu  # Keep REPL state in sync
                        self.display_menu(previous_menu)
                    else:
                        self.console.print("[dim]Already at root. Exiting menu.[/dim]")
                        self.menu_mode = False
                        self.current_menu = None
                    return

                elif action_type == "command":
                    # Execute command and exit menu mode
                    self.console.print(f"[dim]→ Executing: {action_target}[/dim]")
                    self.menu_mode = False
                    self.current_menu = None
                    self.menu_navigator.navigate_to_root()  # Clear stack
                    self.onecmd(action_target)
                    return

                elif action_type == "menu":
                    # Navigate to next menu
                    if action_target.startswith("viz_menu_"):
                        keyword = action_target.replace("viz_menu_", "")
                        next_menu = self.menu_navigator.generate_visualization_menu(keyword)
                    elif action_target.startswith("code_menu_"):
                        keyword = action_target.replace("code_menu_", "")
                        next_menu = self.menu_navigator.generate_code_menu(keyword)
                    else:
                        self.console.print(f"[yellow]Menu '{action_target}' not yet implemented[/yellow]")
                        return

                    self.menu_navigator.push_menu(next_menu)
                    self.current_menu = next_menu  # Keep REPL state in sync
                    self.display_menu(next_menu)
                    return

                elif action_type == "shell":
                    # Execute shell command and exit menu mode
                    self.console.print(f"[dim]→ Executing: {action_target}[/dim]")
                    self.menu_mode = False
                    self.current_menu = None
                    self.menu_navigator.navigate_to_root()
                    self.onecmd(f"!{action_target}")
                    return

                elif action_type == "error":
                    self.console.print(f"[red]{action_target}[/red]")
                    self.display_menu(self.current_menu)  # Redisplay menu
                    return

            except ValueError:
                self.console.print("[red]Invalid choice. Please enter a number.[/red]")
                self.display_menu(self.current_menu)  # Redisplay menu
                return
            except Exception as e:
                self.console.print(f"[red]Error handling menu choice: {e}[/red]")
                self.menu_mode = False
                self.current_menu = None
                return

        # Check for ambiguous keywords (trigger context menu)
        if self.menu_navigator and self.menu_navigator.is_ambiguous_keyword(line):
            menu = self.menu_navigator.generate_root_menu(line)
            self.menu_navigator.push_menu(menu)
            self.display_menu(menu)
            self.menu_mode = True
            self.current_menu = menu
            return

        # Day 2 Feature 2: Self-awareness (answer questions about REPL itself)
        if self.doc_searcher.is_self_referential_question(line):
            answer = self.doc_searcher.answer_question(line)
            if answer:
                self.console.print("\n[cyan bold]REPL Documentation:[/cyan bold]\n")
                self.console.print(Markdown(answer))
                return
            # If no answer found, try capability summary for broad questions
            elif any(phrase in line.lower() for phrase in ['what can', 'capabilities', 'features', 'what do you']):
                summary = self.doc_searcher.get_capability_summary()
                self.console.print("\n[cyan bold]REPL Capabilities:[/cyan bold]\n")
                self.console.print(summary)
                return

        # Wave 3: Fail-closed CommandRouter shortcut & smart routing
        if getattr(self, "smart_router_enabled", False):
            try:
                from node_ai.command_router import deterministic_shortcut

                decision = deterministic_shortcut(line)
                if decision is not None:
                    if decision.action == "refuse":
                        self.console.print(f"[yellow]Router refused ({decision.reason_code}): {decision.message}[/yellow]")
                        return
                    if decision.action == "clarify":
                        self.console.print(f"[yellow]Router clarification needed: {decision.message}[/yellow]")
                        return
                    if decision.action == "invoke" and decision.argv:
                        argv_str = " ".join(
                            shlex.quote(tok) for tok in decision.argv if tok != "--json"
                        )
                        if decision.requires_approval:
                            self.console.print(
                                f"[yellow]Router proposed ({decision.effect}):[/yellow] workspace {argv_str}"
                            )
                            self.console.print(
                                "[dim]Approval required for non-read-only command. "
                                f"Run explicitly: workspace {argv_str}[/dim]"
                            )
                            return
                        self.console.print(f"[dim]→ [router:{decision.command}] workspace {argv_str}[/dim]")
                        self.do_workspace(argv_str)
                        return
            except Exception:
                pass

        # Unified single-prompt slash commands (`/tools`, `/use`, `/model`, `/effort`, `/exit`, ...)
        if line.startswith("/") and hasattr(self, "_handle_unified_slash"):
            return bool(self._handle_unified_slash(line))

        # Day 2 Feature 3: Natural language parsing
        parsed_command = self.nl_parser.parse(line)

        if parsed_command:
            self.console.print(f"[dim]→ {parsed_command}[/dim]")
            # Execute the parsed command
            self.onecmd(parsed_command)
            return

        # Conversational OS Harness fallback when agent_mode is enabled (default True in unified prompt)
        if getattr(self, "agent_mode", False) and hasattr(self, "_run_os_turn"):
            self._run_os_turn(line)
            return

        # Fallback: Unknown command
        self.console.print(f"[red]Unknown command: {line}[/red]")
        self.console.print("Type 'help' for available commands.")
        self.console.print("[dim]Tip: Try natural language (e.g., 'show me everything about caching')[/dim]")
        self.console.print("[dim]Tip: Ask about my capabilities (e.g., 'what can you do?')[/dim]")
        self.console.print("[dim]Tip: Run shell commands with ! prefix (e.g., '!ls')[/dim]")

    def display_menu(self, menu):
        """
        Display context menu with polished UI/UX (Phase 3).

        Uses Rich Panel and Table for beautiful terminal display.
        """
        from rich.panel import Panel
        from rich.table import Table

        # Create menu table
        table = Table(
            show_header=True,
            header_style="bold cyan",
            border_style="dim",
            title_style="bold cyan",
            show_lines=False,
            padding=(0, 1)
        )

        table.add_column("#", style="bold yellow", width=4, justify="right")
        table.add_column("Option", style="bold white", min_width=25)
        table.add_column("Description", style="dim", min_width=40)

        # Add menu options
        for i, option in enumerate(menu.options, 1):
            # Style special options differently
            if option.label.startswith('['):
                # Navigation/meta options (e.g., [Back], [Cancel], [Help])
                label_style = "dim italic"
                desc_style = "dim"
            else:
                # Regular options
                label_style = "white"
                desc_style = "dim white"

            table.add_row(
                str(i),
                f"[{label_style}]{option.label}[/{label_style}]",
                f"[{desc_style}]{option.description}[/{desc_style}]"
            )

        # Display context hint if available
        context_info = ""
        if 'keyword' in menu.context:
            keyword = menu.context['keyword']
            context_type = menu.context.get('context', 'general')
            context_info = f"[dim]Context: {context_type} | Keyword: '{keyword}'[/dim]\n"

        # Create panel with menu
        panel = Panel(
            table,
            title=f"[bold cyan]📋 {menu.title}[/bold cyan]",
            subtitle="[dim]Enter the number of your choice[/dim]",
            border_style="cyan",
            padding=(1, 2)
        )

        self.console.print()
        if context_info:
            self.console.print(context_info)
        self.console.print(panel)
        self.console.print()

    def _parse_args(self, args_str: str) -> Dict[str, Any]:
        """
        Parse command arguments into dict.

        Args:
            args_str: Raw argument string

        Returns:
            Dict with parsed arguments
        """
        try:
            parts = shlex.split(args_str)
        except ValueError:
            parts = args_str.split()

        parsed = {'term': ''}

        # Extract main term (non-flag arguments)
        term_parts = []
        i = 0
        while i < len(parts):
            part = parts[i]
            if part in {"--semantic", "--keyword", "--hybrid", "--incoming", "--outgoing",
                        "--all", "--weighted", "--labels", "--edges", "--force", "--legacy"}:
                parsed[part[2:]] = True
                i += 1
            elif part.startswith('--'):
                # Flag with value
                if i + 1 < len(parts) and not parts[i + 1].startswith('--'):
                    parsed[part[2:]] = parts[i + 1]
                    i += 2
                else:
                    parsed[part[2:]] = True
                    i += 1
            else:
                term_parts.append(part)
                i += 1

        parsed['term'] = ' '.join(term_parts)
        return parsed
