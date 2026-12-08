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

            # Code Generation
            "code": {
                "category": "Code Generation",
                "usage": "code [--local [<alias>]] <description>",
                "description": "Generate production code using active LLM (GPT-6-Luna) or local GGUF (llama31-8b-q4 / llama31-8b / minicpm5-15b) grounded in code_kg.db",
                "examples": [
                    "code how to parse JSON file",
                    "code --local upload file with progress bar",
                    "code --local minicpm5-15b create REST API endpoint"
                ],
                "notes": "Uses code_kg.db when available (falls back to active KG). --local routes to LocalModelRouter without changing your active REPL model.",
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
                "usage": "exit [--force]",
                "description": "Exit current mode or the REPL (saves session if --interactive mode)",
                "examples": ["exit", "exit --force"],
                "notes": "In interactive mode, automatically saves session state before exiting."
            },

            # AI & Multi-Provider
            "chat": {
                "category": "AI & Models",
                "usage": "chat [clear | stats]",
                "description": "Interactive KG-grounded chat with active LLM (default: GPT-6-Luna medium)",
                "examples": ["chat", "chat clear", "chat stats"]
            },
            "ask": {
                "category": "AI & Models",
                "usage": "ask [--agentic] <question>",
                "description": "One-off KG-grounded question (use --agentic for Responses API multi-hop KG tools)",
                "examples": ["ask what is prompt caching?", "ask --agentic trace cost optimization hubs"]
            },
            "codegen": {
                "category": "AI & Models",
                "usage": "codegen <description>",
                "description": "Generate code grounded in active KG patterns",
                "examples": ["codegen python batch API helper"]
            },
            "collab": {
                "category": "AI & Models",
                "usage": "collab <goal>",
                "description": "Multi-AI collaborative planning (primary LLM + stdlib Gemini reviewer)",
                "examples": ["collab design a KG retrieval benchmark"]
            },
            "model": {
                "category": "AI & Models",
                "usage": "model [openai|effort|local|nvidia|openrouter|claude|gemini|api|stream] <value>",
                "description": "Inspect or switch active provider, model, reasoning effort, API mode, or streaming",
                "examples": ["model", "model openai luna", "model effort high", "model local lfm25-8b", "model api responses"]
            },
            "ai_stats": {
                "category": "AI & Models",
                "usage": "ai_stats",
                "description": "Show session token, reasoning-token, and cost statistics for the active LLM",
                "examples": ["ai_stats"]
            },
            "auth": {
                "category": "AI & Models",
                "usage": "auth [openai|anthropic|google|logout <provider>]",
                "description": "Check or configure provider API keys and OAuth credentials",
                "examples": ["auth", "auth openai"]
            },

            # Mining, RAG & Analyzers
            "mine": {
                "category": "Mining & RAG",
                "usage": "mine [list | status | run <miner_id|core|all>]",
                "description": "Run the 15-miner KG enrichment suite into state_dir/miner_results.db (read-only source KG)",
                "examples": ["mine list", "mine run core", "mine status"]
            },
            "index_kg": {
                "category": "Mining & RAG",
                "usage": "index_kg [--tfidf] [--miners core|all]",
                "description": "One-command isolated TF-IDF + miner indexing into state_dir/",
                "examples": ["index_kg", "index_kg --tfidf"]
            },
            "rag": {
                "category": "Mining & RAG",
                "usage": "rag <question> [--task answer|synthesis|routing] [--k N] [--no-llm]",
                "description": "5-leg hybrid retrieval (MinerRetriever / BM25) + citation-backed LLM synthesis",
                "examples": ["rag compare caching and batching --task synthesis", "rag caching --no-llm"]
            },
            "analyze": {
                "category": "Mining & RAG",
                "usage": "analyze [list [category] | <tool_id> [args]]",
                "description": "Run standalone AI cost, thinking-budget, workflow, code-review & ingestion analyzers",
                "examples": ["analyze list", "analyze list all", "analyze task-classify --help"]
            },
            "audit_kg": {
                "category": "Mining & RAG",
                "usage": "audit_kg [--full] [--offline] [--json]",
                "description": "Whole-KG structural anomaly audit + bridge/cleanup proposals (`--full` uses qwen25-1m)",
                "examples": ["audit_kg --offline", "audit_kg --full"]
            },
            "viz_gen": {
                "category": "Mining & RAG",
                "usage": "viz_gen [\"<prompt>\"] [--mode 2d|3d|mermaid|dot|svg|dashboard] [--center <node>] [--max N] [--offline]",
                "description": "AI-compiled offline graph visualization generator (AntV G6, Three.js, Mermaid, DOT, SVG, Dashboard)",
                "examples": ["viz_gen \"show caching hubs as dashboard\"", "viz_gen --mode mermaid --max 25", "viz_gen --mode svg --offline"]
            },
            "kg_build": {
                "category": "Mining & RAG",
                "usage": "kg_build <source_path> [--name <kg_name>] [--offline]",
                "description": "Build a clean SQLite KG from Docs/Repo into state_dir/built_kgs/ (qwen35-router + qwen25-1m)",
                "examples": ["kg_build docs/reports --name reports-kg --offline"]
            },
            "bridge_kgs": {
                "category": "Mining & RAG",
                "usage": "bridge_kgs <kg_a> <kg_b> [--offline] [--max N]",
                "description": "Discover cross-KG bridges & conflicts into state_dir/proposals/ (qwen25-1m or offline)",
                "examples": ["bridge_kgs unified-kg.db code_kg.db --offline"]
            },
            "search_all": {
                "category": "Mining & RAG",
                "usage": "search_all <query> [--top-kgs N] [--limit N] [--no-llm]",
                "description": "Federated multi-KG search across all 65 KGs (qwen35-router + lfm25-8b RAG)",
                "examples": ["search_all prompt caching --no-llm", "search_all optimize batching --top-kgs 4"]
            },
            "enrich_kg": {
                "category": "Mining & RAG",
                "usage": "enrich_kg [--limit N] [--offline]",
                "description": "Draft neighbor-grounded missing node descriptions into state_dir/proposals/ (lfm25-8b)",
                "examples": ["enrich_kg --limit 10 --offline"]
            },
            "distill_memory": {
                "category": "Mining & RAG",
                "usage": "distill_memory [--save] [--offline]",
                "description": "Distill session history into reusable insights for state_dir/memory.db (gemma4-e4b)",
                "examples": ["distill_memory --offline", "distill_memory --save"]
            },
            "cluster": {
                "category": "Analysis",
                "usage": "cluster [show] [--labels] [--top N] [--save]",
                "description": "Run NetworkX Louvain community detection on the active read-only KG",
                "examples": ["cluster", "cluster --top 15 --save"]
            },

            # Governed Workspace, Profiles, Router, Memory & Lab
            "workspace": {
                "category": "Governed Workspace",
                "usage": "workspace <query|studio|providers|playground|codex|atlas|profiles|miners|tools|memory|lab|doctor> ...",
                "description": "Invoke the governed read-only/policy-checked node_ai CLI bridge",
                "examples": ["workspace providers status", "workspace playground runtime", "workspace codex status"]
            },
            "profile": {
                "category": "Governed Workspace",
                "usage": "profile [list | show <id> | set <id|off>]",
                "description": "Inspect or bind owner-governed inference profiles (router-strict, answer-grounded, etc.)",
                "examples": ["profile list", "profile set answer-grounded"]
            },
            "router": {
                "category": "Governed Workspace",
                "usage": "router [status | on | off | routes | route <text>]",
                "description": "Control the fail-closed natural-language command router",
                "examples": ["router status", "router on", "router routes"]
            },
            "atlas": {
                "category": "Governed Workspace",
                "usage": "atlas [status | check | context --intent \"<topic>\"]",
                "description": "Freshness-checked Project Atlas context packets (shortcut for workspace atlas)",
                "examples": ["atlas status", "atlas check"]
            },
            "codex": {
                "category": "Governed Workspace",
                "usage": "codex [status | query | ask | show | sources | conflicts | coverage | visualize]",
                "description": "Deterministic Codex knowledge database queries & offline 2D/3D explorer",
                "examples": ["codex status", "codex query \"approval policy\""]
            },
            "cascade": {
                "category": "Governed Workspace",
                "usage": "cascade [experts | explain | ablate --drop <id> <q> | <question>]",
                "description": "Enter interactive cascade> mode or run one-shot expert cascade commands",
                "examples": ["cascade", "cascade experts", "cascade explain"]
            },
            "memory": {
                "category": "Governed Workspace",
                "usage": "memory [status | inspect | record <key> :: <value> | recall <query> | forget <id>]",
                "description": "Isolated user-auditable memory store under state_dir/memory.db",
                "examples": ["memory status", "memory record caching :: use 5m TTL", "memory recall caching"]
            },
            "lab": {
                "category": "Governed Workspace",
                "usage": "lab [workflows | plan <id> | run <id> --approve]",
                "description": "Approval-gated Stage-2 KG/cascade workflow planner and receipt runner",
                "examples": ["lab workflows", "lab plan kg-audit", "lab run kg-audit --approve"]
            },

            # KG Management & MCP
            "list_kgs": {
                "category": "KG Management",
                "usage": "list_kgs [--ml] [--large]",
                "description": "List all Knowledge Graphs in NLKE_KG_ROOT with schema and ML indicators",
                "examples": ["list_kgs", "list_kgs --large"]
            },
            "use": {
                "category": "KG Management",
                "usage": "use <kg_name_or_number>",
                "description": "Switch the active read-only Knowledge Graph",
                "examples": ["use unified-kg.db", "use 1"]
            },
            "current_kg": {
                "category": "KG Management",
                "usage": "current_kg",
                "description": "Show details and schema capabilities of the active KG",
                "examples": ["current_kg"]
            },
            "mcp": {
                "category": "KG Management",
                "usage": "mcp [status | servers | tools <server> | call <server> <tool> [json_args]]",
                "description": "Inspect or call external MCP servers over JSON-RPC 2.0 stdio",
                "examples": ["mcp status", "mcp servers"]
            },
            "benchmark": {
                "category": "Utility",
                "usage": "benchmark [--rounds N] [--json]",
                "description": "Run bounded read-only query & traversal latency benchmarks on the active KG",
                "examples": ["benchmark", "benchmark --rounds 10 --json"]
            },
            "cap": {
                "category": "Utility",
                "usage": "cap [\"<goal>\" | --list | --status | --workflows]",
                "description": "Self-documenting capability & workflow discovery",
                "examples": ["cap", "cap --list", "cap --workflows"]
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
        self.console.print("\n[bold cyan]Node AI V2 - Command Reference[/bold cyan]")
        self.console.print("[dim]Primary LLM: GPT-6-Luna (medium) | Local GGUFs | 15-Miner Hybrid RAG | Governed Workspace[/dim]\n")

        # Categories
        category_order = [
            "Core", "AI & Models", "Mining & RAG", "Governed Workspace",
            "KG Management", "Perceptual", "Analysis", "Code Generation", "Session", "Utility"
        ]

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

        # Power features & hidden modes
        self.console.print("[bold yellow]Interactive Modes & Shortcuts:[/bold yellow]")

        special_table = Table(show_header=False, box=None, padding=(0, 2))
        special_table.add_column("Feature", style="green", width=22)
        special_table.add_column("Description", style="white")

        special_table.add_row("!<command>", "Run shell commands inline (e.g., !dir, !git status)")
        special_table.add_row("run cascade / cascade", "Enter cascade> prompt for deterministic expert cascades & ablation")
        special_table.add_row("visualize --ascii/--2d", "Zero-dep ASCII trees or offline AntV G6 2D HTML explorer")
        special_table.add_row("router on / NL input", "Fail-closed CommandRouter or offline NL intent dispatch")
        special_table.add_row("--interactive", "Persistent session state & focus restoration across restarts")
        special_table.add_row("--doctor --live", "CLI diagnostics (--live opts in to cloud/loopback probes)")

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
