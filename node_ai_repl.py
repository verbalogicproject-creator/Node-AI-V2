#!/usr/bin/env python3
"""
Node AI REPL - Interactive Graph-Based AI Reasoning System (V2 Modular Entrypoint).

Thin CLI entrypoint and backward-compatible facade over the modular `repl/` package.
All core subsystems live in focused modules under `repl/`:
  - repl/config.py         (REPLConfig)
  - repl/auth/             (BaseOAuth2Client, AnthropicOAuth, GoogleOAuth)
  - repl/assistants/       (HaikuAssistant, GeminiAssistant, MCPAssistant)
  - repl/persistence/      (InterviewPersistenceManager, PlanPersistenceManager)
  - repl/interview/        (IntentParser, DomainAnalyzer, MetaMenuGenerator)
  - repl/handlers/         (14 focused command mixins)
  - repl/shell.py          (Core NodeAIREPL shell)

Usage:
    python node_ai_repl.py
    python node_ai_repl.py --doctor
    python node_ai_repl.py --command "query caching --keyword"
"""

import argparse
from pathlib import Path
import sqlite3
import sys

# Executable bootstrap precedes configuration singletons; imports do not parse argv.
_RUNTIME_OPTIONS = None
if __name__ == "__main__":
    from node_ai.cli import run as run_workspace, wants_workspace
    if wants_workspace(sys.argv[1:]):
        raise SystemExit(run_workspace(sys.argv[1:]))
    from node_ai_runtime import bootstrap, print_doctor
    _RUNTIME_OPTIONS = bootstrap()
    if _RUNTIME_OPTIONS.doctor:
        print_doctor(json_output=_RUNTIME_OPTIONS.json, live=getattr(_RUNTIME_OPTIONS, "live", False))
        raise SystemExit(0)

from prompt_toolkit import PromptSession  # noqa: E402
from boot_greeting import display_boot_greeting  # noqa: E402
from repl.assistants import (  # noqa: E402
    GeminiAssistant,
    HaikuAssistant,
    LocalAssistant,
    MCPAssistant,
    OpenAIAssistant,
    RemoteProviderAssistant,
)
from repl.auth import AnthropicOAuth, BaseOAuth2Client, GoogleOAuth  # noqa: E402
from repl.config import REPLConfig  # noqa: E402
from repl.context_menu_navigator import ContextMenuNavigator  # noqa: E402
from repl.doc_searcher import DocumentationSearcher  # noqa: E402
from repl.help_system import HelpSystem  # noqa: E402
from repl.interview import DomainAnalyzer, IntentParser, MetaMenuGenerator  # noqa: E402
from repl.nl_parser import NaturalLanguageParser  # noqa: E402
from repl.persistence import InterviewPersistenceManager, PlanPersistenceManager  # noqa: E402
from repl.session_manager import SessionManager  # noqa: E402
from repl.shell import NodeAIREPL  # noqa: E402
from repl.utils.error_logger import ErrorLogger  # noqa: E402
from repl.utils.interaction_logger import InteractionLogger  # noqa: E402

try:
    from shared_config import KG_PATHS, NODE_AI_DB, UNIFIED_MASTER_DB
    _SHARED_CONFIG_AVAILABLE = True
except ImportError:
    _SHARED_CONFIG_AVAILABLE = False
    NODE_AI_DB = str(Path.home() / "reasoning-graph" / "kgs" / "unified-kg.db")
    UNIFIED_MASTER_DB = str(Path.home() / "reasoning-graph" / "kgs" / "unified-master.db")

__all__ = [
    "REPLConfig",
    "NodeAIREPL",
    "OpenAIAssistant",
    "LocalAssistant",
    "RemoteProviderAssistant",
    "HaikuAssistant",
    "GeminiAssistant",
    "MCPAssistant",
    "BaseOAuth2Client",
    "AnthropicOAuth",
    "GoogleOAuth",
    "InterviewPersistenceManager",
    "PlanPersistenceManager",
    "IntentParser",
    "DomainAnalyzer",
    "MetaMenuGenerator",
    "PromptSession",
    "DocumentationSearcher",
    "ContextMenuNavigator",
    "SessionManager",
    "NaturalLanguageParser",
    "HelpSystem",
    "InteractionLogger",
    "ErrorLogger",
    "display_boot_greeting",
    "main",
]


def main(legacy_only=False):
    """Canonical CLI; one-shot commands and diagnostics do not require a terminal."""
    if not legacy_only:
        from node_ai.cli import run as run_workspace, wants_workspace
        if wants_workspace(sys.argv[1:]):
            return run_workspace(sys.argv[1:])
    from node_ai_runtime import bootstrap, print_doctor
    runtime = _RUNTIME_OPTIONS or bootstrap()
    if runtime.doctor:
        print_doctor(json_output=runtime.json)
        return 0
    parser = argparse.ArgumentParser(description="Node AI: query and navigate your knowledge graphs.")
    parser.add_argument("--interactive", action="store_true", help="Persist interactive session state")
    parser.add_argument("--session-file", help="Session state override")
    parser.add_argument("--command", action="append", default=[], help="Run a REPL command and exit; repeatable")
    parser.add_argument("--kg-root", help="Source KG catalog root")
    parser.add_argument("--db", help="Primary graph override")
    parser.add_argument("--env-file", help="Credential/configuration dotenv file")
    parser.add_argument("--state-dir", help="Operational state directory")
    parser.add_argument("--doctor", action="store_true", help="Inspect configuration without opening a session")
    parser.add_argument("--json", action="store_true", help="Machine-readable doctor output")
    args = parser.parse_args(runtime.remaining_args)
    config = REPLConfig()
    session_manager = None
    repl = None
    try:
        if args.interactive:
            from repl.state_safety import assert_safe_state_target
            session_path = args.session_file or str(Path(config.state_dir) / "session.json")
            assert_safe_state_target(session_path, [config.db_path])
            Path(config.state_dir).mkdir(parents=True, exist_ok=True)
            session_manager = SessionManager(state_file=session_path)
        repl = NodeAIREPL(config=config, interactive=args.interactive, session_manager=session_manager)
        if args.command:
            for command in args.command:
                if repl.onecmd(command):
                    break
        else:
            repl.console.print("Node AI · Type help, list_kgs, or query <words>. Use capabilities for feature status.")
            repl.cmdloop()
    except (OSError, ValueError, sqlite3.Error) as error:
        print(f"Node AI startup/command failed: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print()
    finally:
        if session_manager and repl:
            from repl.state_safety import assert_safe_state_target
            assert_safe_state_target(session_manager.state_file, [config.db_path, repl._default_db_path])
            session_manager.save_state()
        if repl:
            repl.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
