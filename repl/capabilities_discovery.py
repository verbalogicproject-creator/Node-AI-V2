#!/usr/bin/env python3
"""
Capabilities Discovery System for Node AI REPL

Self-documenting capability discovery that uses:
1. Source introspection (do_* methods with docstrings)
2. KG context (patterns, insights, playbooks)
3. Intent parsing (natural language → task categories)
4. Workflow generation (tool combinations for tasks)

This enables the system to answer:
- "What can you do?" → categorized overview
- "How do I X?" → task-specific workflow with examples
- "What tools help with X?" → relevant commands + combinations

Design Pattern: Meta-Menu Generation applied to self-documentation
"""

from typing import Dict, List, Optional, Tuple, Any
from dataclasses import dataclass
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.markdown import Markdown
import re


@dataclass
class Command:
    """Represents a discovered command with metadata."""
    name: str
    category: str
    description: str
    usage: str
    examples: List[str]
    combines_with: List[str]  # Other commands it works well with
    keywords: List[str]  # For intent matching


@dataclass
class Workflow:
    """A multi-step workflow combining commands."""
    name: str
    description: str
    steps: List[Tuple[str, str]]  # (command, explanation)
    use_case: str
    expected_outcome: str


class IntentMatcher:
    """
    Map natural language queries to capability categories.

    Uses keyword extraction + fuzzy matching to determine
    what the user wants to accomplish.
    """

    # Intent patterns: keyword → (category, confidence_boost)
    INTENT_PATTERNS = {
        # Discovery/Exploration
        'find': ('exploration', 0.8),
        'search': ('exploration', 0.9),
        'explore': ('exploration', 0.9),
        'discover': ('exploration', 0.8),
        'show': ('exploration', 0.7),
        'list': ('exploration', 0.7),
        'what': ('exploration', 0.6),

        # Building/Creating
        'build': ('creation', 0.9),
        'create': ('creation', 0.9),
        'generate': ('creation', 0.9),
        'make': ('creation', 0.8),
        'write': ('creation', 0.8),
        'code': ('creation', 0.9),
        'app': ('creation', 0.8),
        'project': ('creation', 0.7),

        # Analysis/Understanding
        'understand': ('analysis', 0.8),
        'analyze': ('analysis', 0.9),
        'pattern': ('analysis', 0.9),
        'cluster': ('analysis', 0.8),
        'path': ('analysis', 0.7),
        'relationship': ('analysis', 0.8),
        'connect': ('analysis', 0.7),

        # Visualization
        'visualize': ('visualization', 0.9),
        'graph': ('visualization', 0.8),
        '3d': ('visualization', 0.9),
        'chart': ('visualization', 0.7),
        'display': ('visualization', 0.6),

        # AI/Chat
        'chat': ('ai_interaction', 0.9),
        'ask': ('ai_interaction', 0.9),
        'haiku': ('ai_interaction', 0.8),
        'sonnet': ('ai_interaction', 0.8),
        'opus': ('ai_interaction', 0.8),
        'ai': ('ai_interaction', 0.8),
        'llm': ('ai_interaction', 0.7),

        # Database/KG
        'database': ('kg_management', 0.9),
        'switch': ('kg_management', 0.8),
        'kg': ('kg_management', 0.9),
        'knowledge': ('kg_management', 0.7),

        # Session/Interview
        'interview': ('session', 0.9),
        'start': ('session', 0.8),
        'project': ('session', 0.7),
        'plan': ('session', 0.8),
        'resume': ('session', 0.7),

        # Cost/Optimization
        'cost': ('optimization', 0.9),
        'cheap': ('optimization', 0.8),
        'optimize': ('optimization', 0.9),
        'fast': ('optimization', 0.7),
        'efficient': ('optimization', 0.8),

        # Error/Debug
        'error': ('debugging', 0.9),
        'debug': ('debugging', 0.9),
        'fix': ('debugging', 0.8),
        'problem': ('debugging', 0.7),
        'issue': ('debugging', 0.7),

        # Workspace (the governed node_ai package: providers, the expert cascade, codex, atlas).
        # Added alongside Workspace Commands in COMMAND_REGISTRY -- without entries here, those
        # six commands were unreachable from `cap "..."` for any query, not just an unlucky
        # phrasing: `intent_matcher.match()` runs first, and discover() calls
        # _show_overview() (never _find_relevant_commands()) when it returns nothing at all.
        # Verified live: "check provider status" and "run the expert cascade" both scored zero
        # and fell through before this was added.
        'provider': ('workspace', 0.9),
        'providers': ('workspace', 0.9),
        'cascade': ('workspace', 0.9),
        'ablate': ('workspace', 0.9),
        'playground': ('workspace', 0.9),
        'workspace': ('workspace', 0.8),
        'codex': ('workspace', 0.8),
        'expert': ('workspace', 0.7),
    }

    def match(self, query: str) -> List[Tuple[str, float]]:
        """
        Match query to intent categories with confidence scores.

        Returns list of (category, confidence) sorted by confidence.
        """
        query_lower = query.lower()
        words = re.findall(r'\w+', query_lower)

        scores: Dict[str, float] = {}

        for word in words:
            for keyword, (category, boost) in self.INTENT_PATTERNS.items():
                if keyword in word or word in keyword:
                    if category not in scores:
                        scores[category] = 0
                    scores[category] += boost

        # Normalize and sort
        sorted_scores = sorted(scores.items(), key=lambda x: x[1], reverse=True)
        return sorted_scores


class CapabilitiesDiscovery:
    """
    Self-documenting capability discovery system.

    Usage:
        cap = CapabilitiesDiscovery(repl_instance)
        cap.discover("how do I build a web app?")
        cap.list_all()
        cap.show_workflow("app_from_interview")
    """

    # Command metadata with combinations and keywords
    COMMAND_REGISTRY = {
        # Graph Exploration
        'query': {
            'category': 'Graph Exploration',
            'description': 'Search the knowledge graph with semantic/keyword/hybrid modes',
            'combines_with': ['traverse', 'visualize', 'focus', 'explore'],
            'keywords': ['search', 'find', 'lookup', 'discover']
        },
        'traverse': {
            'category': 'Graph Exploration',
            'description': 'Multi-hop graph traversal following relationships',
            'combines_with': ['query', 'path', 'visualize_3d'],
            'keywords': ['walk', 'follow', 'hop', 'navigate', 'relationship']
        },
        'path': {
            'category': 'Graph Exploration',
            'description': 'Find shortest path between two nodes',
            'combines_with': ['query', 'traverse', 'visualize'],
            'keywords': ['connect', 'route', 'between', 'link']
        },
        'explore': {
            'category': 'Graph Exploration',
            'description': 'Schema-aware interactive exploration (works with ANY KG)',
            'combines_with': ['query', 'use', 'current_kg'],
            'keywords': ['browse', 'interactive', 'navigate', 'discover']
        },
        'focus': {
            'category': 'Graph Exploration',
            'description': 'Move perception to a specific node (camera movement)',
            'combines_with': ['show', 'follow', 'back'],
            'keywords': ['goto', 'move', 'position', 'center']
        },
        'show': {
            'category': 'Graph Exploration',
            'description': 'Show neighbors from current position',
            'combines_with': ['focus', 'follow', 'back'],
            'keywords': ['view', 'display', 'neighbors', 'connections']
        },
        'follow': {
            'category': 'Graph Exploration',
            'description': 'Navigate along an edge type',
            'combines_with': ['focus', 'show', 'back'],
            'keywords': ['walk', 'traverse', 'edge', 'relationship']
        },
        'back': {
            'category': 'Graph Exploration',
            'description': 'Return to previous node (undo movement)',
            'combines_with': ['focus', 'follow', 'show'],
            'keywords': ['undo', 'return', 'previous', 'history']
        },
        'cluster': {
            'category': 'Graph Exploration',
            'description': 'Display UMAP clusters (2D visualization)',
            'combines_with': ['query', 'pattern', 'visualize'],
            'keywords': ['group', 'cluster', 'umap', 'similar']
        },

        # AI Interaction
        'chat': {
            'category': 'AI Interaction',
            'description': 'Interactive chat with Haiku 4.5 (KG-enhanced)',
            'combines_with': ['use', 'model', 'codegen'],
            'keywords': ['talk', 'converse', 'ai', 'haiku', 'llm']
        },
        'ask': {
            'category': 'AI Interaction',
            'description': 'One-shot question to Haiku with KG context',
            'combines_with': ['use', 'query', 'codegen'],
            'keywords': ['question', 'single', 'quick', 'ai']
        },
        'codegen': {
            'category': 'AI Interaction',
            'description': 'Generate code using Haiku with KG patterns as context',
            'combines_with': ['query', 'use', 'model', 'start'],
            'keywords': ['code', 'generate', 'implement', 'write', 'programming']
        },
        'collab': {
            'category': 'AI Interaction',
            'description': 'Multi-AI collaborative planning (Claude + Gemini)',
            'combines_with': ['model', 'start', 'plans'],
            'keywords': ['collaborate', 'multi-ai', 'gemini', 'claude', 'adversarial']
        },
        'model': {
            'category': 'AI Interaction',
            'description': 'Switch AI model (Haiku/Sonnet/Opus, Gemini 2.5/3.0)',
            'combines_with': ['chat', 'ask', 'codegen', 'collab'],
            'keywords': ['switch', 'haiku', 'sonnet', 'opus', 'gemini', 'select']
        },
        'auth': {
            'category': 'AI Interaction',
            'description': 'OAuth authentication for Anthropic/Google APIs',
            'combines_with': ['chat', 'model', 'collab'],
            'keywords': ['login', 'authenticate', 'oauth', 'token', 'api']
        },
        'haiku_stats': {
            'category': 'AI Interaction',
            'description': 'Show Haiku usage statistics and costs',
            'combines_with': ['chat', 'ask', 'codegen'],
            'keywords': ['cost', 'usage', 'tokens', 'statistics', 'billing']
        },

        # KG Management
        'list_kgs': {
            'category': 'KG Management',
            'description': 'List all 62+ available Knowledge Graph databases',
            'combines_with': ['use', 'current_kg'],
            'keywords': ['databases', 'list', 'available', 'kgs']
        },
        'use': {
            'category': 'KG Management',
            'description': 'Switch to a different KG database at runtime',
            'combines_with': ['list_kgs', 'current_kg', 'query', 'chat'],
            'keywords': ['switch', 'change', 'database', 'select']
        },
        'current_kg': {
            'category': 'KG Management',
            'description': 'Show currently active KG with statistics',
            'combines_with': ['list_kgs', 'use', 'stats'],
            'keywords': ['active', 'current', 'which', 'status']
        },
        'mcp': {
            'category': 'KG Management',
            'description': 'Interact with MCP (Model Context Protocol) servers',
            'combines_with': ['query', 'chat'],
            'keywords': ['mcp', 'protocol', 'server', 'external']
        },

        # Visualization
        'visualize': {
            'category': 'Visualization',
            'description': 'Visualize query results in Textual TUI',
            'combines_with': ['query', 'traverse', 'path'],
            'keywords': ['display', 'tui', 'interactive', 'view']
        },
        'visualize_3d': {
            'category': 'Visualization',
            'description': 'Launch Three.js 3D graph visualization in browser',
            'combines_with': ['query', 'traverse', 'cluster'],
            'keywords': ['3d', 'three.js', 'browser', 'force-directed', 'graph']
        },
        'viz3d': {
            'category': 'Visualization',
            'description': 'Generate Three.js 3D visualization of KG clusters',
            'combines_with': ['query', 'cluster', 'pattern'],
            'keywords': ['3d', 'visualization', 'clusters', 'spatial']
        },

        # Code Generation
        'generate': {
            'category': 'Code Generation',
            'description': 'Prompt generation from goal description',
            'combines_with': ['pattern', 'compose', 'codegen'],
            'keywords': ['prompt', 'generate', 'goal', 'template']
        },
        'code': {
            'category': 'Code Generation',
            'description': 'Generate code using active LLM (GPT-6-Luna) or local GGUF (llama31-8b-q4 / minicpm5-15b) with KG context',
            'combines_with': ['query', 'pattern', 'codegen', 'review', 'scaffold'],
            'keywords': ['local', 'code', 'generate', 'llama31', 'luna']
        },
        'compose': {
            'category': 'Code Generation',
            'description': 'Agent composition from patterns',
            'combines_with': ['pattern', 'generate', 'codegen'],
            'keywords': ['agent', 'compose', 'combine', 'patterns']
        },
        'pattern': {
            'category': 'Code Generation',
            'description': 'Pattern discovery and display from KG',
            'combines_with': ['query', 'compose', 'codegen'],
            'keywords': ['pattern', 'discover', 'insight', 'playbook']
        },
        'learn': {
            'category': 'Code Generation',
            'description': 'Toggle interaction learning mode',
            'combines_with': ['replay', 'errors'],
            'keywords': ['learn', 'record', 'training', 'interaction']
        },
        'predict': {
            'category': 'Code Generation',
            'description': 'Predict next likely nodes using hybrid multi-level approach',
            'combines_with': ['query', 'traverse', 'pattern'],
            'keywords': ['predict', 'next', 'suggest', 'recommend']
        },

        # Session/Interview
        'start': {
            'category': 'Session/Interview',
            'description': 'Start new project with guided interview (KILLER FEATURE)',
            'combines_with': ['interviews', 'plans', 'codegen'],
            'keywords': ['new', 'project', 'interview', 'begin', 'app']
        },
        'interviews': {
            'category': 'Session/Interview',
            'description': 'List and manage saved interviews',
            'combines_with': ['start', 'plans', 'codegen'],
            'keywords': ['list', 'saved', 'interview', 'history']
        },
        'plans': {
            'category': 'Session/Interview',
            'description': 'List and manage generated plans',
            'combines_with': ['start', 'interviews', 'codegen'],
            'keywords': ['list', 'plans', 'generated', 'implementations']
        },
        'replay': {
            'category': 'Session/Interview',
            'description': 'Replay session from interaction log',
            'combines_with': ['learn', 'errors', 'export'],
            'keywords': ['replay', 'playback', 'session', 'history']
        },

        # Error Tracking
        'errors': {
            'category': 'Error Tracking',
            'description': 'Error tracking, analysis, and recovery system',
            'combines_with': ['replay', 'learn'],
            'keywords': ['error', 'debug', 'issue', 'problem', 'fix']
        },

        # Utilities
        'export': {
            'category': 'Utilities',
            'description': 'Export session as reusable workflow',
            'combines_with': ['replay', 'interviews', 'plans'],
            'keywords': ['export', 'save', 'workflow', 'share']
        },
        'stats': {
            'category': 'Utilities',
            'description': 'Show database statistics',
            'combines_with': ['current_kg', 'list_kgs'],
            'keywords': ['statistics', 'count', 'size', 'info']
        },
        'run': {
            'category': 'Utilities',
            'description': 'Run program or switch modes (run nai, run cascade)',
            'combines_with': ['exit'],
            'keywords': ['run', 'execute', 'mode', 'nai', 'cascade']
        },
        'benchmark': {
            'category': 'Utilities',
            'description': 'Run performance benchmarks',
            'combines_with': ['stats'],
            'keywords': ['benchmark', 'performance', 'speed', 'test']
        },

        # Workspace Commands: the governed node_ai package, reached via `workspace <name>`
        # (subprocess bridge, node_ai/workspace.py -> node_ai.cli.run()) or, for playground,
        # also the dedicated `run cascade` mode. None of this was discoverable through `cap`
        # before -- it fully worked (verified live), it just wasn't in this registry.
        'workspace playground': {
            'category': 'Workspace Commands',
            'description': 'Run the deterministic expert cascade (retrieval + verdict, or an ablation) over the research ledger or a live graph domain pack',
            'combines_with': ['workspace providers', 'query'],
            'keywords': ['cascade', 'playground', 'ablate', 'expert', 'ledger', 'verdict',
                         'answerable', 'contradictory', 'abstain', 'run cascade']
        },
        'workspace providers': {
            'category': 'Workspace Commands',
            'description': 'Inspect remote/local provider configuration, or run one bounded generation request',
            'combines_with': ['workspace playground', 'model', 'auth'],
            'keywords': ['provider', 'status', 'anthropic', 'openai', 'gemini', 'nvidia',
                         'openrouter', 'generate', 'configured', 'api key']
        },
        'workspace codex': {
            'category': 'Workspace Commands',
            'description': 'Query, publish, or roll back the local Codex knowledge database with citation evidence',
            'combines_with': ['workspace atlas', 'query'],
            'keywords': ['codex', 'knowledge', 'publish', 'rollback', 'citation', 'evidence', 'visualize']
        },
        'workspace atlas': {
            'category': 'Workspace Commands',
            'description': 'Check freshness or retrieve bounded context from the official Atlas engine',
            'combines_with': ['workspace codex'],
            'keywords': ['atlas', 'freshness', 'context', 'stale']
        },
        'workspace studio': {
            'category': 'Workspace Commands',
            'description': 'Inspect graph engineering status and the source catalog',
            'combines_with': ['workspace train'],
            'keywords': ['studio', 'graph engineering', 'catalog', 'source']
        },
        'workspace doctor': {
            'category': 'Workspace Commands',
            'description': 'Offline configuration and resource diagnostics for the node_ai package',
            'combines_with': ['workspace playground'],
            'keywords': ['doctor', 'diagnostic', 'config', 'health', 'node_ai']
        },
    }

    # Pre-built workflows for common tasks
    WORKFLOWS = {
        'build_app': Workflow(
            name='Build App from Interview',
            description='Complete app generation using story-driven interview',
            steps=[
                ('start', 'Begin guided interview with dynamic questions'),
                ('(answer 5 questions)', 'System generates context-aware questions'),
                ('plans', 'Review generated implementation plan'),
                ('codegen full app from interview', 'Generate complete multi-file app'),
            ],
            use_case='Building a new application from scratch',
            expected_outcome='Working multi-file application with frontend, backend, docs'
        ),
        'explore_kg': Workflow(
            name='Explore Knowledge Graph',
            description='Discover patterns and insights in the KG',
            steps=[
                ('list_kgs', 'See available databases (62+)'),
                ('use unified-complete.db', 'Switch to comprehensive KG'),
                ('query "your topic"', 'Search for relevant nodes'),
                ('traverse "node_name" --depth 2', 'Explore relationships'),
                ('visualize_3d', 'See 3D force-directed visualization'),
            ],
            use_case='Understanding the knowledge structure',
            expected_outcome='Visual understanding of topic relationships'
        ),
        'cost_optimize': Workflow(
            name='Cost-Optimized AI Usage',
            description='Minimize API costs while getting quality results',
            steps=[
                ('model haiku', 'Switch to cheapest Claude model ($0.001/turn)'),
                ('haiku_stats', 'Check current usage'),
                ('ask "your question"', 'One-shot query (cheaper than chat)'),
                ('codegen --batch', 'Use batch mode for code generation'),
            ],
            use_case='Budget-conscious AI interaction',
            expected_outcome='~90% cost reduction vs Opus'
        ),
        'debug_errors': Workflow(
            name='Error Analysis & Recovery',
            description='Track and learn from errors',
            steps=[
                ('errors show', 'See recent errors'),
                ('errors stats', 'Aggregate error patterns'),
                ('errors similar', 'Find similar past errors'),
                ('learn on', 'Enable learning from interactions'),
            ],
            use_case='Debugging and improving system behavior',
            expected_outcome='Understanding and prevention of recurring errors'
        ),
        'multi_ai': Workflow(
            name='Multi-AI Collaboration',
            description='Use Claude + Gemini for adversarial refinement',
            steps=[
                ('model sonnet', 'Set Claude model'),
                ('model gemini 2.5-pro', 'Set Gemini model'),
                ('collab "complex task"', 'Start multi-AI planning'),
                ('(2+ rounds)', 'Claude analyzes → Gemini reviews → Claude refines'),
            ],
            use_case='Complex tasks requiring multiple perspectives',
            expected_outcome='Higher quality plans with consensus document'
        ),
    }

    def __init__(self, repl_instance=None, console=None):
        """
        Initialize capabilities discovery.

        Args:
            repl_instance: Optional reference to NodeAIREPL for live introspection
            console: Rich console for output
        """
        self.repl = repl_instance
        self.console = console or Console()
        self.intent_matcher = IntentMatcher()
        self._commands: Dict[str, Command] = {}
        self._build_commands()

    def _build_commands(self):
        """Build command objects from registry."""
        for name, meta in self.COMMAND_REGISTRY.items():
            self._commands[name] = Command(
                name=name,
                category=meta['category'],
                description=meta['description'],
                usage=f"{name} <args>",  # Will be enhanced from docstrings
                examples=[],  # Will be populated from help_system
                combines_with=meta['combines_with'],
                keywords=meta['keywords']
            )

    def discover(self, query: str) -> None:
        """
        Discover capabilities based on natural language query.

        This is the main entry point for dynamic discovery.

        Args:
            query: Natural language query like "how do I build an app?"
        """
        # Match intent
        intents = self.intent_matcher.match(query)

        if not intents:
            self._show_overview()
            return

        primary_intent = intents[0][0]
        confidence = intents[0][1]

        # Show matched intent
        self.console.print(f"\n[cyan]Intent detected:[/cyan] {primary_intent} (confidence: {confidence:.0%})")

        # Find relevant commands
        relevant_commands = self._find_relevant_commands(primary_intent, query)

        # Show capabilities
        self._show_capabilities(query, primary_intent, relevant_commands)

        # Suggest workflow if applicable
        self._suggest_workflow(primary_intent)

        # Offer follow-up
        self._offer_followup(relevant_commands)

    def _find_relevant_commands(self, intent: str, query: str) -> List[Command]:
        """Find commands relevant to the intent and query."""
        relevant = []
        query_words = set(re.findall(r'\w+', query.lower()))

        # Map intent to categories
        intent_to_categories = {
            'exploration': ['Graph Exploration'],
            'creation': ['Code Generation', 'Session/Interview'],
            'analysis': ['Graph Exploration', 'Code Generation'],
            'visualization': ['Visualization'],
            'ai_interaction': ['AI Interaction'],
            'kg_management': ['KG Management'],
            'session': ['Session/Interview'],
            'optimization': ['AI Interaction', 'Utilities'],
            'debugging': ['Error Tracking', 'Utilities'],
            'workspace': ['Workspace Commands'],
        }

        target_categories = intent_to_categories.get(intent, [])

        for cmd in self._commands.values():
            score = 0

            # Category match
            if cmd.category in target_categories:
                score += 2

            # Keyword match
            keyword_matches = len(query_words & set(cmd.keywords))
            score += keyword_matches

            # Description match
            desc_words = set(re.findall(r'\w+', cmd.description.lower()))
            score += len(query_words & desc_words) * 0.5

            if score > 0:
                relevant.append((cmd, score))

        # Sort by score and return top 5
        relevant.sort(key=lambda x: x[1], reverse=True)
        return [cmd for cmd, _ in relevant[:5]]

    def _show_capabilities(self, query: str, intent: str, commands: List[Command]) -> None:
        """Display discovered capabilities."""
        self.console.print(Panel(
            f"[bold]Query:[/bold] {query}\n"
            f"[bold]Focus:[/bold] {intent.replace('_', ' ').title()}",
            title="[bold cyan]Capability Discovery[/bold cyan]",
            border_style="cyan"
        ))

        if not commands:
            self.console.print("[yellow]No specific commands found. Try 'cap --list' for full inventory.[/yellow]")
            return

        # Create table
        table = Table(title="Relevant Commands", show_header=True)
        table.add_column("Command", style="green", width=15)
        table.add_column("Description", width=45)
        table.add_column("Combines With", style="dim", width=25)

        for cmd in commands:
            combines = ", ".join(cmd.combines_with[:3])
            if len(cmd.combines_with) > 3:
                combines += "..."
            table.add_row(cmd.name, cmd.description, combines)

        self.console.print(table)

    def _suggest_workflow(self, intent: str) -> None:
        """Suggest a pre-built workflow based on intent."""
        workflow_map = {
            'creation': 'build_app',
            'exploration': 'explore_kg',
            'optimization': 'cost_optimize',
            'debugging': 'debug_errors',
            'ai_interaction': 'multi_ai',
        }

        workflow_key = workflow_map.get(intent)
        if workflow_key and workflow_key in self.WORKFLOWS:
            workflow = self.WORKFLOWS[workflow_key]

            self.console.print(f"\n[bold yellow]Suggested Workflow: {workflow.name}[/bold yellow]")
            self.console.print(f"[dim]{workflow.description}[/dim]\n")

            for i, (cmd, explanation) in enumerate(workflow.steps, 1):
                self.console.print(f"  [cyan]{i}.[/cyan] [green]{cmd}[/green] - {explanation}")

            self.console.print(f"\n[dim]Expected: {workflow.expected_outcome}[/dim]")

    def _offer_followup(self, commands: List[Command]) -> None:
        """Offer interactive follow-up options."""
        if not commands:
            return

        self.console.print("\n[bold]Follow-up options:[/bold]")
        self.console.print("  [dim]•[/dim] Type [cyan]help <command>[/cyan] for detailed usage")
        self.console.print("  [dim]•[/dim] Type [cyan]cap --workflows[/cyan] to see all workflows")
        self.console.print("  [dim]•[/dim] Type [cyan]cap --list[/cyan] for full command inventory")
        self.console.print("  [dim]•[/dim] Ask another question: [cyan]cap \"how do I...\"[/cyan]")

    def list_all(self) -> None:
        """Show complete categorized command inventory."""
        # Computed from the live registry, not a hand-maintained count -- a hardcoded "44
        # commands across 8 categories" string here is exactly the kind of claim that silently
        # goes stale the next time an entry is added (as it already had: this repo's
        # do_capabilities docstring separately claims 44 do_* commands, a different count from
        # what this registry actually held before Workspace Commands were added to it).
        category_count = len({cmd.category for cmd in self._commands.values()})
        self.console.print(Panel(
            "[bold]Node AI REPL - Complete Capability Inventory[/bold]\n"
            f"[dim]{len(self._commands)} commands across {category_count} categories[/dim]",
            title="[bold cyan]All Capabilities[/bold cyan]",
            border_style="cyan"
        ))

        # Group by category
        by_category: Dict[str, List[Command]] = {}
        for cmd in self._commands.values():
            if cmd.category not in by_category:
                by_category[cmd.category] = []
            by_category[cmd.category].append(cmd)

        for category, commands in sorted(by_category.items()):
            self.console.print(f"\n[bold yellow]{category}[/bold yellow] ({len(commands)} commands)")
            self.console.print("-" * 50)

            for cmd in sorted(commands, key=lambda c: c.name):
                self.console.print(f"  [green]{cmd.name:15}[/green] {cmd.description[:50]}...")

    def show_workflows(self) -> None:
        """Display all pre-built workflows."""
        self.console.print(Panel(
            "[bold]Pre-Built Workflows[/bold]\n"
            "[dim]Multi-step command sequences for common tasks[/dim]",
            title="[bold cyan]Available Workflows[/bold cyan]",
            border_style="cyan"
        ))

        for key, workflow in self.WORKFLOWS.items():
            self.console.print(f"\n[bold yellow]{workflow.name}[/bold yellow]")
            self.console.print(f"[dim]Use case: {workflow.use_case}[/dim]")

            for i, (cmd, explanation) in enumerate(workflow.steps, 1):
                self.console.print(f"  {i}. [green]{cmd}[/green] - {explanation}")

            self.console.print(f"  [cyan]→ {workflow.expected_outcome}[/cyan]")

    def _show_overview(self) -> None:
        """Show high-level capability overview."""
        overview = """
# Node AI REPL Capabilities

## What You Can Do

### 🔍 Explore Knowledge (9 commands)
Search, traverse, and navigate 676K+ edges across 62 databases.
→ query, traverse, path, explore, focus, show, follow, back, cluster

### 🤖 AI Interaction (7 commands)
Chat with Haiku/Sonnet/Opus, generate code, multi-AI collaboration.
→ chat, ask, codegen, collab, model, auth, haiku_stats

### 🗄️ KG Management (4 commands)
Switch between 62+ knowledge graphs at runtime.
→ list_kgs, use, current_kg, mcp

### 📊 Visualization (3 commands)
2D TUI and 3D browser-based graph visualization.
→ visualize, visualize_3d, viz3d

### ⚡ Code Generation (6 commands)
Pattern-based code generation with KG context.
→ generate, code, compose, pattern, learn, predict

### 📋 Session/Interview (4 commands)
Story-driven interviews → full app generation.
→ start, interviews, plans, replay

### 🔧 Utilities (10 commands)
Error tracking, export, stats, benchmarks.
→ errors, export, stats, run, benchmark, help, clear, exit

### 🧪 Workspace Commands (6 commands)
The governed node_ai package: expert cascade, providers, codex, atlas, studio, doctor.
→ workspace playground, workspace providers, workspace codex, workspace atlas,
  workspace studio, workspace doctor -- or 'run cascade' for the cascade's own mode.

## Ask Me Anything!
Try: cap "how do I build an app?"
     cap "optimize for cost"
     cap "explore the knowledge graph"
"""
        self.console.print(Markdown(overview))


# Entry point for testing
if __name__ == "__main__":
    cap = CapabilitiesDiscovery()
    cap.discover("how do I build a web app?")
