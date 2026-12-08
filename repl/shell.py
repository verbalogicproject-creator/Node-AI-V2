"""Core NodeAIREPL shell composing lifecycle, state safety, DB switching, and command mixins."""
import cmd
import hashlib
from pathlib import Path
import sys
from typing import Optional

from prompt_toolkit import PromptSession
from prompt_toolkit.auto_suggest import AutoSuggestFromHistory
from prompt_toolkit.completion import WordCompleter
from prompt_toolkit.history import FileHistory
from prompt_toolkit.input import DummyInput
from prompt_toolkit.output import DummyOutput
from rich.console import Console

from node_ai_runtime import PROJECT_ROOT
from repl.assistants import (
    GeminiAssistant,
    HaikuAssistant,
    LocalAssistant,
    LocalModelRouter,
    MCPAssistant,
    OpenAIAssistant,
    RemoteProviderAssistant,
)
from repl.auth import AnthropicOAuth, GoogleOAuth
from repl.config import REPLConfig
from repl.context_menu_navigator import ContextMenuNavigator
from repl.doc_searcher import DocumentationSearcher
from repl.graph_access import open_graph_connection
from repl.handlers import (
    AICommandsMixin,
    AuthCommandsMixin,
    CollabCommandsMixin,
    GovernanceCommandsMixin,
    GraphCommandsMixin,
    InputDispatchMixin,
    InterviewCommandsMixin,
    KGManagementCommandsMixin,
    LocalWorkflowsCommandsMixin,
    MLCommandsMixin,
    OSCommandsMixin,
    PatternCommandsMixin,
    PerceptualCommandsMixin,
    SessionCommandsMixin,
    SystemCommandsMixin,
    ToolsCommandsMixin,
    VisualizationCommandsMixin,
    WorkspaceCommandsMixin,
)
from repl.help_system import HelpSystem
from repl.interview import MetaMenuGenerator
from repl.nl_parser import NaturalLanguageParser
from repl.persistence import InterviewPersistenceManager, PlanPersistenceManager
from repl.session_manager import SessionManager
from repl.state_safety import assert_safe_state_target
from repl.utils.error_logger import ErrorLogger
from repl.utils.interaction_logger import InteractionLogger


def _resolve_dep(name: str, default):
    """Resolve dependency via node_ai_repl facade if patched in tests."""
    facade = sys.modules.get("node_ai_repl")
    if facade is not None and hasattr(facade, name):
        return getattr(facade, name)
    return default


class NodeAIREPL(
    WorkspaceCommandsMixin,
    GraphCommandsMixin,
    VisualizationCommandsMixin,
    MLCommandsMixin,
    PatternCommandsMixin,
    PerceptualCommandsMixin,
    KGManagementCommandsMixin,
    AICommandsMixin,
    AuthCommandsMixin,
    InterviewCommandsMixin,
    CollabCommandsMixin,
    SessionCommandsMixin,
    ToolsCommandsMixin,
    GovernanceCommandsMixin,
    LocalWorkflowsCommandsMixin,
    OSCommandsMixin,
    SystemCommandsMixin,
    InputDispatchMixin,
    cmd.Cmd,
):
    """
    Main REPL class for Node AI interactive shell.

    Composes focused command mixins from repl.handlers while managing
    database connections, read-only safety invariants, autocomplete,
    assistants, and the interactive prompt_toolkit command loop.
    """

    def __init__(
        self,
        config: Optional[REPLConfig] = None,
        interactive: bool = False,
        session_manager: Optional[SessionManager] = None,
    ):
        super().__init__()
        self.config = config or REPLConfig()
        self.config.commands = sorted(
            name[3:] for name in dir(type(self)) if name.startswith("do_") and name != "do_EOF"
        )
        self._default_db_path = self.config.db_path
        self._validate_state_paths(self.config.db_path, getattr(session_manager, "state_file", None))
        Path(self.config.state_dir).mkdir(parents=True, exist_ok=True, mode=0o700)
        self.prompt = self.config.prompt
        self.intro = self.config.intro_message

        # Rich console for formatting
        self.console = Console()

        # Interactive mode and session management
        self.interactive_mode = interactive
        self.session_manager = session_manager

        # Natural language parser and help system
        self.nl_parser = NaturalLanguageParser()
        self.help_system = HelpSystem()

        # Documentation searcher for self-awareness
        doc_searcher_cls = _resolve_dep("DocumentationSearcher", DocumentationSearcher)
        self.doc_searcher = doc_searcher_cls(PROJECT_ROOT)

        # Context menu navigator (initialized after database)
        self.menu_navigator = None
        self.menu_mode = False
        self.current_menu = None

        # Database connection
        self.db_conn = None
        self.db_cursor = None

        # Loggers (initialized after database)
        self.logger = None
        self.error_logger = None

        # Learning state and history
        self.learning_enabled = False
        self.command_history = []

        # Perceptual reasoner and query results
        self.perceptual_reasoner = None
        self.last_query_results = []
        self.last_query_text = ""

        # OS Harness & Wave 2/3 state
        self.active_inference_profile = None
        self.smart_router_enabled = False
        self.agent_mode = False
        self._os_session = None

        # Autocomplete vocabulary
        autocomplete_words = self.config.commands + [
            "--semantic", "--keyword", "--hybrid", "--top", "--type",
            "--via", "--depth", "--ascii", "--2d", "--offline", "--live",
            "--all", "--max", "--save", "--labels", "--tfidf", "--miners",
            "--task", "--k", "--no-llm", "--agentic", "--json", "--rounds",
            "--mode", "--center", "--name", "--top-kgs", "--limit", "--full",
            "--local", "--critic", "--escalate-cloud", "--approve", "--embeddings", "--out",
            "mermaid", "dot", "svg", "dashboard",
            "--algorithm", "dijkstra", "bfs",
            "router-strict", "extract-structured", "answer-grounded", "plan", "creative", "chat",
            "lfm25-8b", "llama31-8b", "llama31-8b-q4", "minicpm5-15b",
            "qwen25-1m", "qwen25-1m-ultra", "gemma4-e4b", "gemma4-e2b",
            "qwen35-router", "qwen35-4b-q8", "qwen3-embed", "bge-m3-embed",
            "openai", "effort", "local", "nvidia", "openrouter", "claude", "gemini",
            "requires", "enables", "optimizes", "implements", "uses",
            "claude_api_feature", "pattern", "category", "atomic_capability",
            "caching", "thinking", "batching", "streaming", "prompt",
            "context", "cost", "performance", "optimization", "agent",
        ]

        self.completer = WordCompleter(
            autocomplete_words,
            ignore_case=True,
            sentence=True,
        )

        # Initialize prompt_toolkit session with Windows non-TTY fallback
        history_path = Path(self.config.history_file)
        prompt_session_cls = _resolve_dep("PromptSession", PromptSession)
        self._use_stdin_fallback = not (sys.stdin.isatty() and sys.stdout.isatty())
        try:
            self.session = prompt_session_cls(
                input=None if sys.stdin.isatty() else DummyInput(),
                output=None if sys.stdout.isatty() else DummyOutput(),
                history=FileHistory(str(history_path)),
                auto_suggest=AutoSuggestFromHistory(),
                completer=self.completer,
            )
        except Exception:
            self._use_stdin_fallback = True
            self.session = prompt_session_cls(
                input=DummyInput(),
                output=DummyOutput(),
                history=FileHistory(str(history_path)),
                auto_suggest=AutoSuggestFromHistory(),
                completer=self.completer,
            )

        # Primary LLM: OpenAI GPT-6-Luna (medium reasoning effort by default)
        self.openai = OpenAIAssistant(self.console)
        self.llm = self.openai

        # Local GGUF & stdlib remote provider assistants (switchable via 'model local|nvidia|openrouter')
        self.local_llm = LocalAssistant(self.console, silent=True)
        self.local_router = LocalModelRouter(self.console)
        self.nvidia = RemoteProviderAssistant("nvidia", self.console, silent=True)
        self.openrouter = RemoteProviderAssistant("openrouter", self.console, silent=True)
        self.stream_responses = sys.stdout.isatty()

        # Optional secondary Claude assistant (switchable via 'model claude <name>')
        anthropic_oauth_cls = _resolve_dep("AnthropicOAuth", AnthropicOAuth)
        self.oauth = anthropic_oauth_cls(self.console)
        self.haiku = HaikuAssistant(self.console, oauth=self.oauth)
        self.chat_mode = False

        # Dual-mode / cascade prompts
        self.current_mode = "nai"
        self.terminal_prompt = "> "
        self.nai_prompt = "nai> "
        self.cascade_prompt = "cascade> "
        self.os_prompt = "os> "
        self.cascade_id = "research-ledger"
        self._mode_prompts = {
            "terminal": self.terminal_prompt,
            "nai": self.nai_prompt,
            "cascade": self.cascade_prompt,
            "os": self.os_prompt,
        }

        # Meta-menu generator for story-driven interviews
        self.meta_menu = MetaMenuGenerator(self.console)
        self.meta_menu_state = None
        self.interview_answers = {}

        # Google OAuth, Gemini assistant, MCP, Multi-AI Planner
        google_oauth_cls = _resolve_dep("GoogleOAuth", GoogleOAuth)
        self.google_oauth = google_oauth_cls(self.console)
        self.gemini = GeminiAssistant(self.console, oauth=self.google_oauth)
        self.mcp = MCPAssistant(self.console, silent=True)

        from multi_ai_planner import MultiAIPlanner
        self.multi_ai_planner = MultiAIPlanner(
            self.llm, self.gemini, self.console, mcp_assistant=self.mcp
        )

        # Persistence managers
        self.interview_persistence = InterviewPersistenceManager(
            self.console, state_dir=self.config.state_dir
        )
        self.plan_persistence = PlanPersistenceManager(
            self.console, state_dir=self.config.state_dir
        )
        self.current_interview_id = None

        # Initialize primary database
        self._init_database()

    def _init_database(self):
        """Bind a read-only source graph and separate operational state."""
        self._switch_database(self.config.db_path)
        self.console.print(f"[green]Connected[/green] to {self.config.db_path}")

    def _validate_state_paths(self, db_path, session_file=None):
        """Reject writable state targets aliasing any source graph."""
        path = Path(db_path).expanduser().resolve()
        graph_id = hashlib.sha256(str(path).encode()).hexdigest()[:16]
        state = Path(self.config.state_dir)
        sources = [path, self.config.db_path, self._default_db_path]
        targets = [
            self.config.error_db_path,
            self.config.history_file,
            state / ("interactions-" + graph_id + ".db"),
            state / "interviews" / "index.json",
            state / "plans" / "index.json",
        ]
        session_file = session_file or getattr(getattr(self, "session_manager", None), "state_file", None)
        if session_file is not None:
            targets.append(session_file)
        for target in targets:
            assert_safe_state_target(target, sources)

    def _switch_database(self, db_path):
        """Prepare graph-bound services first; preserve the old session on failure."""
        from tools.perceptual_kg_reasoner import PerceptualKGReasoner

        path = Path(db_path).expanduser().resolve()
        self._validate_state_paths(path)
        caps = self._detect_schema(path)
        if caps["schema"] == "unknown":
            raise ValueError(caps.get("error", "Unsupported graph schema"))

        menu_nav_cls = _resolve_dep("ContextMenuNavigator", ContextMenuNavigator)
        prepared = []
        try:
            connection = open_graph_connection(path)
            prepared.append(connection)
            reasoner = PerceptualKGReasoner(path, view_depth=2)
            prepared.append(reasoner.conn)
            navigator = menu_nav_cls(str(path))
            prepared.append(navigator.conn)
            graph_id = hashlib.sha256(str(path).encode()).hexdigest()[:16]
            log_path = Path(self.config.state_dir) / ("interactions-" + graph_id + ".db")
            logger = InteractionLogger(log_path, source_graph=str(path))
            prepared.append(logger.conn)
            Path(self.config.error_db_path).parent.mkdir(parents=True, exist_ok=True)
            error_logger = ErrorLogger(Path(self.config.error_db_path), logger.session_id)
            prepared.append(error_logger.conn)
        except Exception:
            for opened in prepared:
                opened.close()
            raise

        old = [self.db_conn]
        for name in ("perceptual_reasoner", "menu_navigator", "logger", "error_logger"):
            old.append(getattr(getattr(self, name, None), "conn", None))

        self.db_conn, self.db_cursor = connection, connection.cursor()
        self.perceptual_reasoner, self.menu_navigator = reasoner, navigator
        self.logger, self.error_logger = logger, error_logger
        self.config.db_path = str(path)
        self._interaction_db_path = str(log_path)
        self._current_schema, self._current_caps = "standard", caps
        self._current_tables = {"nodes": "nodes", "edges": "edges"}
        self.last_query_results, self.last_query_text = [], ""
        self.current_menu, self.menu_mode = None, False
        self._enhance_autocomplete_for_schema()

        for previous in old:
            if previous is not None:
                previous.close()

    def close(self):
        """Release every source/state connection."""
        for owner, attribute in (
            (self, "db_conn"),
            (self.logger, "conn"),
            (self.error_logger, "conn"),
            (self.perceptual_reasoner, "conn"),
            (self.menu_navigator, "conn"),
        ):
            connection = getattr(owner, attribute, None)
            if connection is not None:
                connection.close()

    def _enhance_autocomplete(self):
        """Load popular node names and add to autocomplete vocabulary."""
        try:
            self.db_cursor.execute("""
                SELECT n.name, COUNT(*) as degree
                FROM nodes n
                JOIN edges e ON (n.id = e.from_node OR n.id = e.to_node)
                GROUP BY n.id
                ORDER BY degree DESC
                LIMIT 200
            """)
            node_names = [row[0] for row in self.db_cursor.fetchall() if row[0]]
            current_words = self.completer.words
            enhanced_words = list(set(current_words + node_names))
            self.completer = WordCompleter(enhanced_words, ignore_case=True, sentence=True)
            self.session.completer = self.completer
            self.console.print(f"[green]✓[/green] Autocomplete enhanced with {len(node_names)} node names")
        except Exception as e:
            self.console.print(f"[yellow]Warning: Could not enhance autocomplete: {e}[/yellow]")

    def _enhance_autocomplete_for_schema(self):
        """Enhance autocomplete based on current schema."""
        try:
            nodes_table = getattr(self, "_current_tables", {}).get("nodes", "nodes")
            self.db_cursor.execute(f"""
                SELECT name FROM {nodes_table}
                WHERE name IS NOT NULL
                LIMIT 200
            """)
            node_names = [row[0] for row in self.db_cursor.fetchall() if row[0]]
            base_words = self.config.commands + [
                "--semantic", "--keyword", "--hybrid", "--top", "--type",
                "--via", "--depth", "--all", "--max", "--ml", "--large",
                "list_kgs", "use", "current_kg", "default",
            ]
            enhanced_words = list(set(base_words + node_names))
            self.completer = WordCompleter(enhanced_words, ignore_case=True, sentence=True)
            self.session.completer = self.completer
            self.console.print(f"[green]✓[/green] Autocomplete updated with {len(node_names)} nodes")
        except Exception as e:
            self.console.print(f"[dim]Autocomplete update skipped: {e}[/dim]")

    def cmdloop(self, intro=None):
        """Override cmdloop to use prompt_toolkit with dual-mode support."""
        self.preloop()

        if intro is not None:
            self.intro = intro
        if self.intro:
            self.console.print(self.intro)

        self.console.print("\n[dim]Terminal mode active. Type 'run nai' to enter AI mode.[/dim]")
        self.console.print("[dim]Type 'help' for shell hints, or any shell command directly.[/dim]\n")

        stop = None
        while not stop:
            try:
                current_prompt = self._mode_prompts.get(self.current_mode, self.nai_prompt)
                if getattr(self, "_use_stdin_fallback", False):
                    line = sys.stdin.readline()
                    if not line:
                        raise EOFError
                    line = line.rstrip("\r\n")
                else:
                    line = self.session.prompt(current_prompt)
                line = self.precmd(line)
                stop = self.onecmd(line)
                stop = self.postcmd(stop, line)
            except KeyboardInterrupt:
                if self.current_mode in ("nai", "cascade", "os"):
                    self.console.print("\n[yellow]Use 'exit' to leave current mode[/yellow]")
                else:
                    self.console.print("\n[yellow]Use 'exit' or Ctrl+D to quit[/yellow]")
            except EOFError:
                self.console.print("\n[cyan]Goodbye![/cyan]")
                break

        self.postloop()

    def precmd(self, line):
        """Pre-process command before execution."""
        if self.learning_enabled and line.strip():
            self.command_history.append(line.strip())
        return line

    def postcmd(self, stop, line):
        """Post-process after command execution."""
        if self.session_manager and line.strip():
            command_type = line.strip().split()[0] if line.strip() else ""
            self.session_manager.track_command(command_type)
            if self.perceptual_reasoner and self.perceptual_reasoner.current_node:
                self.session_manager.update_focus(self.perceptual_reasoner.current_node)
        return stop

    def emptyline(self):
        """Handle empty line (do nothing instead of repeating last command)."""
        pass

    def __del__(self):
        """Cleanup database connection."""
        if getattr(self, "db_conn", None):
            self.db_conn.close()
