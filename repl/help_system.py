#!/usr/bin/env python3
"""
Enhanced Help System for Node AI REPL

Provides comprehensive, categorized help for all commands and features.
Day 2 enhancement: Covers NL queries, shell escape, code generation, interactive mode.
"""

from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.markdown import Markdown
from typing import Dict, List, Optional


class HelpSystem:
    """
    Comprehensive help system for Node AI REPL.

    Categories:
    - Core Commands (query, visualize, traverse, etc.)
    - Perceptual Navigation (focus, show, follow, back)
    - Analysis & Discovery (pattern, predict, path)
    - Session Management (replay, export)
    - Code Generation (code command)
    - Natural Language (phrase examples)
    - Shell Access (!command)
    - Interactive Mode (session persistence)
    - Utility Commands (stats, errors, help, exit)
    """

    def __init__(self):
        self.console = Console()
        self.commands = self._build_command_help()
        self.categories = self._build_categories()

    def _build_command_help(self) -> Dict[str, Dict]:
        """Build comprehensive command help database"""
        return {
            # Core Commands
            "query": {
                "category": "Core",
                "usage": "query <search_term> [--semantic] [--keyword] [--hybrid] [--top N] [--type TYPE]",
                "description": "Search the knowledge graph",
                "examples": [
                    "query caching",
                    "query caching --semantic --top 10",
                    'query "prompt optimization" --hybrid',
                    "query auth --type claude_api_feature"
                ],
                "flags": {
                    "--semantic": "Use semantic search (LSH-based)",
                    "--keyword": "Use keyword search with relevance ranking (default)",
                    "--hybrid": "Combine semantic + keyword search",
                    "--top N": "Return top N results (default: 10)",
                    "--type TYPE": "Filter by node type"
                },
                "natural_language": [
                    '"show me everything about caching" → query caching --semantic',
                    '"find nodes related to optimization" → query optimization --hybrid'
                ]
            },

            "visualize": {
                "category": "Core",
                "usage": "visualize",
                "description": "Visualize last query results in Textual TUI",
                "examples": [
                    "query caching",
                    "visualize  # Shows results in interactive TUI"
                ],
                "notes": "Run a query command first to have results to visualize. Controls: ↑/↓ navigate, Enter select, Q quit"
            },

            "traverse": {
                "category": "Core",
                "usage": "traverse <start_node> [--via <relationship>] [--depth N] [--incoming] [--both]",
                "description": "Multi-hop graph traversal from a starting node",
                "examples": [
                    'traverse "Prompt Caching"',
                    "traverse prompt_caching --via requires --depth 2",
                    "traverse auth_oauth --via enables --depth 1"
                ],
                "flags": {
                    "--via <rel>": "Relationship type to follow (e.g., 'requires', 'enables')",
                    "--depth N": "Maximum traversal depth (default: 1, max: 3)",
                    "--incoming": "Follow incoming edges instead of outgoing",
                    "--both": "Follow both incoming and outgoing edges"
                }
            },

            # Perceptual Navigation
            "focus": {
                "category": "Perceptual",
                "usage": "focus <node_name_or_id>",
                "description": "Move perception to a new node (like changing position in 3D space)",
                "examples": [
                    'focus "Prompt Caching"',
                    "focus prompt_caching"
                ],
                "notes": "Loads local neighborhood (view frustum). Only neighbors visible, not entire graph.",
                "natural_language": [
                    '"go to prompt caching" → focus "prompt caching"',
                    '"move to batch processing" → focus "batch processing"'
                ]
            },

            "show": {
                "category": "Perceptual",
                "usage": "show [--depth N]",
                "description": "Show what's visible from current position (like looking around)",
                "examples": [
                    "show",
                    "show --depth 3"
                ],
                "notes": "Shows nodes grouped by distance from current position. Requires 'focus' first.",
                "natural_language": [
                    '"what can I do from here" → show',
                    '"where am i" → show'
                ]
            },

            "follow": {
                "category": "Perceptual",
                "usage": "follow <edge_type>",
                "description": "Navigate along a specific edge type (like walking in a direction)",
                "examples": [
                    "follow requires",
                    "follow enables",
                    "follow implements"
                ],
                "notes": "Moves to first node of that edge type. Use 'show' to see available edge types.",
                "natural_language": [
                    '"navigate to requires" → follow requires',
                    '"follow the enables edge" → follow enables'
                ]
            },

            "back": {
                "category": "Perceptual",
                "usage": "back",
                "description": "Return to previous node (undo movement)",
                "examples": ["back"],
                "notes": "Like pressing 'back' in a browser - returns to where you were before.",
                "natural_language": ['"go back" → back', '"return" → back']
            },

            # Analysis & Discovery
            "path": {
                "category": "Analysis",
                "usage": "path <from_node> <to_node> [--weighted]",
                "description": "Find shortest path between two nodes",
                "examples": [
                    "path prompt_caching cost_optimization",
                    'path "Prompt Caching" "Cost Optimization"'
                ],
                "natural_language": [
                    '"find path from caching to batch" → path "caching" "batch"'
                ]
            },

            "pattern": {
                "category": "Analysis",
                "usage": "pattern show|update [flags]",
                "description": "Pattern discovery and display",
                "subcommands": {
                    "show": {
                        "usage": "pattern show [--nodes|--pairs|--sequences|--modes] [--top N]",
                        "description": "Display discovered patterns",
                        "examples": [
                            "pattern show",
                            "pattern show --nodes --top 20"
                        ]
                    },
                    "update": {
                        "usage": "pattern update [--min-support S] [--days D]",
                        "description": "Mine new patterns from interaction logs",
                        "examples": [
                            "pattern update",
                            "pattern update --min-support 3 --days 30"
                        ]
                    }
                },
                "natural_language": [
                    '"show patterns" → pattern show',
                    '"update patterns" → pattern update'
                ]
            },

            "predict": {
                "category": "Analysis",
                "usage": "predict [<node_name_or_id>] [--top N]",
                "description": "Predict next likely nodes using hybrid 4-level fallback",
                "examples": [
                    "predict",
                    'predict "Prompt Caching"',
                    "predict prompt_caching --top 10"
                ],
                "notes": "Uses Markov → Global → Semantic → Graph fallback. If no node specified, uses current focus.",
                "natural_language": [
                    '"predict what\'s next" → predict',
                    '"what follows this" → predict'
                ]
            },

            # Code Generation (Day 2)
            "code": {
                "category": "Code Generation",
                "usage": "code <description>",
                "description": "Generate code using StarCoder2-3B with code_kg context (Day 2 feature)",
                "examples": [
                    "code how to parse JSON file",
                    "code upload file with progress bar",
                    "code create REST API endpoint"
                ],
                "notes": "Uses 7,183+ extracted entities as context. Lazy-loaded on first use. Works with or without StarCoder2 model (graceful mock fallback).",
                "natural_language": [
                    '"how do i parse JSON" → code how do i parse JSON',
                    '"generate code for file upload" → code file upload'
                ]
            },

            # Session Management
            "replay": {
                "category": "Session",
                "usage": "replay list|load|<session_id> [flags]",
                "description": "Replay session from interaction log",
                "subcommands": {
                    "list": {
                        "usage": "replay list [--limit N] [--pattern TEXT]",
                        "description": "List recorded sessions",
                        "examples": [
                            "replay list",
                            "replay list --limit 10 --pattern test"
                        ]
                    },
                    "load": {
                        "usage": "replay load <session_id> [--from N] [--to M]",
                        "description": "Load session details",
                        "examples": [
                            "replay load test_session_049"
                        ]
                    },
                    "replay": {
                        "usage": "replay <session_id> [--from N] [--to M] [--validate]",
                        "description": "Replay a session",
                        "examples": [
                            "replay test_session_049",
                            "replay test_session_049 --from 0 --to 2"
                        ]
                    }
                },
                "natural_language": [
                    '"show my sessions" → replay list',
                    '"replay session X" → replay X'
                ]
            },

            "export": {
                "category": "Session",
                "usage": "export <session_id> [--format json|markdown] [--output FILE] [--from N] [--to M]",
                "description": "Export session as reusable workflow",
                "examples": [
                    "export test_session_049",
                    "export test_session_049 --format markdown",
                    "export test_session_049 --output workflow.json"
                ]
            },

            # Utility Commands
            "stats": {
                "category": "Utility",
                "usage": "stats [--dimensional]",
                "description": "Show database statistics",
                "examples": [
                    "stats",
                    "stats --dimensional"
                ],
                "notes": "Shows node count, edge count, dimensional structure, and cross-dimensional projections.",
                "natural_language": ['"show stats" → stats']
            },

            "errors": {
                "category": "Utility",
                "usage": "errors show|stats|similar [flags]",
                "description": "Error tracking and recovery system",
                "subcommands": {
                    "show": {
                        "usage": "errors show [--limit N]",
                        "description": "Show recent errors",
                        "examples": ["errors show", "errors show --limit 20"]
                    },
                    "stats": {
                        "usage": "errors stats [--days N]",
                        "description": "Show error statistics",
                        "examples": ["errors stats", "errors stats --days 7"]
                    },
                    "similar": {
                        "usage": "errors similar <error_id>",
                        "description": "Find similar errors with recovery suggestions",
                        "examples": ["errors similar 42"]
                    }
                },
                "natural_language": ['"show errors" → errors show']
            },

            "learn": {
                "category": "Utility",
                "usage": "learn <on|off|status>",
                "description": "Toggle interaction learning",
                "examples": [
                    "learn on",
                    "learn off",
                    "learn status"
                ]
            },

            "clear": {
                "category": "Utility",
                "usage": "clear",
                "description": "Clear the screen",
                "examples": ["clear"]
            },

            "exit": {
                "category": "Utility",
                "usage": "exit",
                "description": "Exit the REPL (saves session if --interactive mode)",
                "examples": ["exit"],
                "notes": "In interactive mode, automatically saves session state before exiting."
            }
        }

    def _build_categories(self) -> Dict[str, List[str]]:
        """Build command categories"""
        categories = {}
        for cmd, info in self.commands.items():
            cat = info.get("category", "Other")
            if cat not in categories:
                categories[cat] = []
            categories[cat].append(cmd)
        return categories

    def show_overview(self):
        """Show help overview with all categories"""
        self.console.print("\n[bold cyan]Node AI REPL - Command Reference[/bold cyan]")
        self.console.print("[dim]Day 2: Enhanced with NL queries, code generation, shell access, and session persistence[/dim]\n")

        # Categories
        category_order = ["Core", "Perceptual", "Analysis", "Code Generation", "Session", "Utility"]

        for cat in category_order:
            if cat not in self.categories:
                continue

            commands = self.categories[cat]

            # Category header
            self.console.print(f"[bold magenta]{cat} Commands:[/bold magenta]")

            # Commands table
            table = Table(show_header=False, box=None, padding=(0, 2))
            table.add_column("Command", style="cyan", width=20)
            table.add_column("Description", style="white")

            for cmd in sorted(commands):
                desc = self.commands[cmd]["description"]
                table.add_row(cmd, desc)

            self.console.print(table)
            self.console.print()

        # Day 2 special features
        self.console.print("[bold yellow]Day 2 Special Features:[/bold yellow]")

        special_table = Table(show_header=False, box=None, padding=(0, 2))
        special_table.add_column("Feature", style="green", width=20)
        special_table.add_column("Description", style="white")

        special_table.add_row("!<command>", "Run shell commands (e.g., !ls, !python3 script.py)")
        special_table.add_row("Natural Language", "Use plain English (e.g., 'show me everything about caching')")
        special_table.add_row("--interactive mode", "Session persistence and continuity")

        self.console.print(special_table)
        self.console.print()

        # Usage tips
        self.console.print("[bold cyan]Usage Tips:[/bold cyan]")
        self.console.print("  • Type [cyan]help <command>[/cyan] for detailed help on a specific command")
        self.console.print("  • Type [cyan]help nl[/cyan] for natural language examples")
        self.console.print("  • Type [cyan]help shell[/cyan] for shell escape usage")
        self.console.print("  • Type [cyan]help interactive[/cyan] for session persistence guide")
        self.console.print()

    def show_command_help(self, command: str):
        """Show detailed help for a specific command"""
        if command not in self.commands:
            self.console.print(f"[red]Unknown command: {command}[/red]")
            self.console.print("[dim]Type 'help' for available commands[/dim]")
            return

        info = self.commands[command]

        # Command header
        self.console.print(f"\n[bold cyan]{command}[/bold cyan] - {info['description']}")
        self.console.print()

        # Usage
        self.console.print("[bold]Usage:[/bold]")
        self.console.print(f"  {info['usage']}")
        self.console.print()

        # Subcommands (if any)
        if "subcommands" in info:
            self.console.print("[bold]Subcommands:[/bold]")
            for subcmd, subinfo in info["subcommands"].items():
                self.console.print(f"  [cyan]{subcmd}[/cyan]: {subinfo['description']}")
                self.console.print(f"    Usage: {subinfo['usage']}")
                if "examples" in subinfo:
                    for ex in subinfo["examples"]:
                        self.console.print(f"      Example: [dim]{ex}[/dim]")
            self.console.print()

        # Flags (if any)
        if "flags" in info:
            self.console.print("[bold]Flags:[/bold]")
            for flag, desc in info["flags"].items():
                self.console.print(f"  [yellow]{flag}[/yellow]: {desc}")
            self.console.print()

        # Examples
        if "examples" in info:
            self.console.print("[bold]Examples:[/bold]")
            for ex in info["examples"]:
                self.console.print(f"  [dim]{ex}[/dim]")
            self.console.print()

        # Natural language alternatives
        if "natural_language" in info:
            self.console.print("[bold green]Natural Language:[/bold green]")
            for nl in info["natural_language"]:
                self.console.print(f"  {nl}")
            self.console.print()

        # Notes (if any)
        if "notes" in info:
            self.console.print("[bold]Notes:[/bold]")
            self.console.print(f"  {info['notes']}")
            self.console.print()

    def show_natural_language_help(self):
        """Show natural language query examples"""
        self.console.print("\n[bold green]Natural Language Queries[/bold green]")
        self.console.print("[dim]Say what you want in plain English, system parses to commands[/dim]\n")

        categories = {
            "Search & Query": [
                ('"show me everything about caching"', 'query caching --semantic'),
                ('"find nodes related to optimization"', 'query optimization --hybrid'),
                ('"list all batch processing"', 'query batch processing --keyword --top 20'),
            ],
            "Navigation": [
                ('"go to prompt caching"', 'focus "prompt caching"'),
                ('"what can I do from here"', 'show'),
                ('"navigate to requires"', 'follow requires'),
                ('"go back"', 'back'),
            ],
            "Path Finding": [
                ('"find path from caching to batch"', 'path "caching" "batch"'),
                ('"explore from prompt caching"', 'traverse "prompt caching" --depth 2'),
            ],
            "Code Generation": [
                ('"how do i parse JSON"', 'code how do i parse JSON'),
                ('"generate code for file upload"', 'code file upload'),
            ],
            "Patterns & Prediction": [
                ('"show patterns"', 'pattern show'),
                ('"predict what\'s next"', 'predict'),
            ],
            "Session Management": [
                ('"show my sessions"', 'replay list'),
                ('"show stats"', 'stats'),
            ]
        }

        for cat, examples in categories.items():
            self.console.print(f"[bold cyan]{cat}:[/bold cyan]")
            for nl, cmd in examples:
                self.console.print(f"  {nl}")
                self.console.print(f"    [dim]→ {cmd}[/dim]")
            self.console.print()

    def show_shell_help(self):
        """Show shell escape usage"""
        self.console.print("\n[bold green]Shell Escape (Terminal Access)[/bold green]")
        self.console.print("[dim]Run shell commands without leaving REPL[/dim]\n")

        self.console.print("[bold]Syntax:[/bold]")
        self.console.print("  !<command>")
        self.console.print()

        self.console.print("[bold]Examples:[/bold]")
        examples = [
            ("!ls", "List files in current directory"),
            ("!ls -la", "List files with details"),
            ("!python3 script.py", "Run Python script"),
            ("!pip install package", "Install Python package"),
            ("!cat file.txt", "View file contents"),
            ("!tree -L 2", "Show directory tree (2 levels)"),
            ("!cp source dest", "Copy files"),
            ("!rm file.txt", "Delete file (be careful!)"),
        ]

        for cmd, desc in examples:
            self.console.print(f"  [cyan]{cmd}[/cyan]")
            self.console.print(f"    {desc}")
        self.console.print()

        self.console.print("[bold yellow]Safety Features:[/bold yellow]")
        self.console.print("  • 30-second timeout protection")
        self.console.print("  • Stdout/stderr captured and displayed")
        self.console.print("  • Return code reported (non-zero = error)")
        self.console.print()

        self.console.print("[bold red]Caution:[/bold red]")
        self.console.print("  • Destructive commands (rm, mv) are permanent!")
        self.console.print("  • Commands run in current directory")
        self.console.print("  • Long-running commands will timeout at 30s")
        self.console.print()

    def show_interactive_help(self):
        """Show interactive mode guide"""
        self.console.print("\n[bold green]Interactive Mode (Session Persistence)[/bold green]")
        self.console.print("[dim]Enable continuity across REPL sessions[/dim]\n")

        self.console.print("[bold]Launch:[/bold]")
        self.console.print("  python3 node_ai_repl.py --interactive")
        self.console.print()

        self.console.print("[bold]What Gets Saved:[/bold]")
        saved = [
            ("Session count", "Number of sessions (increments each time)"),
            ("Current focus", "Last node you focused on"),
            ("Perceptual history", "Last 50 nodes visited"),
            ("Preferences", "Default search mode, top N, view depth"),
            ("Command statistics", "Total commands, queries executed"),
        ]

        for item, desc in saved:
            self.console.print(f"  [cyan]{item}:[/cyan] {desc}")
        self.console.print()

        self.console.print("[bold]Session Lifecycle:[/bold]")
        self.console.print("  1. Launch with --interactive")
        self.console.print("  2. Greeting shows: Session #N, last session info")
        self.console.print("  3. Work as normal (all commands tracked)")
        self.console.print("  4. Exit (session state auto-saved)")
        self.console.print("  5. Next launch: Resume from where you left off")
        self.console.print()

        self.console.print("[bold]Example:[/bold]")
        self.console.print("  [dim]$ python3 node_ai_repl.py --interactive[/dim]")
        self.console.print("  [dim][Interactive Mode] Session #5[/dim]")
        self.console.print("  [dim]Last session: 2025-12-06 (42 commands)[/dim]")
        self.console.print("  [dim]Resuming from: prompt_caching[/dim]")
        self.console.print()

        self.console.print("[bold]State File:[/bold]")
        self.console.print("  Default: ~/.node_ai_session_state.json")
        self.console.print("  Custom: --session-file /path/to/state.json")
        self.console.print()


def main():
    """Test help system"""
    help_sys = HelpSystem()

    # Test overview
    print("=" * 70)
    print("OVERVIEW TEST")
    print("=" * 70)
    help_sys.show_overview()

    # Test command help
    print("\n" + "=" * 70)
    print("COMMAND HELP TEST (query)")
    print("=" * 70)
    help_sys.show_command_help("query")

    # Test NL help
    print("\n" + "=" * 70)
    print("NATURAL LANGUAGE HELP TEST")
    print("=" * 70)
    help_sys.show_natural_language_help()

    # Test shell help
    print("\n" + "=" * 70)
    print("SHELL ESCAPE HELP TEST")
    print("=" * 70)
    help_sys.show_shell_help()

    # Test interactive help
    print("\n" + "=" * 70)
    print("INTERACTIVE MODE HELP TEST")
    print("=" * 70)
    help_sys.show_interactive_help()


if __name__ == "__main__":
    main()
