"""Modular V2 architecture invariants and compatibility facade checks."""
import json
from pathlib import Path
import subprocess
import sys

import node_ai_repl as facade
from repl.assistants import GeminiAssistant, HaikuAssistant, MCPAssistant, OpenAIAssistant
from repl.auth import AnthropicOAuth, BaseOAuth2Client, GoogleOAuth
from repl.config import REPLConfig
from repl.interview import DomainAnalyzer, IntentParser, MetaMenuGenerator
from repl.persistence import InterviewPersistenceManager, PlanPersistenceManager
from repl.shell import NodeAIREPL

ROOT = Path(__file__).resolve().parents[1]


def test_facade_stays_thin_and_reexports_canonical_types():
    facade_lines = (ROOT / "node_ai_repl.py").read_text(encoding="utf-8").splitlines()
    assert len(facade_lines) <= 175, f"node_ai_repl.py regrew to {len(facade_lines)} lines"

    expected = {
        "REPLConfig": REPLConfig,
        "NodeAIREPL": NodeAIREPL,
        "OpenAIAssistant": OpenAIAssistant,
        "HaikuAssistant": HaikuAssistant,
        "GeminiAssistant": GeminiAssistant,
        "MCPAssistant": MCPAssistant,
        "BaseOAuth2Client": BaseOAuth2Client,
        "AnthropicOAuth": AnthropicOAuth,
        "GoogleOAuth": GoogleOAuth,
        "InterviewPersistenceManager": InterviewPersistenceManager,
        "PlanPersistenceManager": PlanPersistenceManager,
        "IntentParser": IntentParser,
        "DomainAnalyzer": DomainAnalyzer,
        "MetaMenuGenerator": MetaMenuGenerator,
    }
    for name, canonical in expected.items():
        assert getattr(facade, name) is canonical, f"{name} mismatch between facade and canonical module"


def test_oauth_clients_share_base_and_distinct_ports():
    assert issubclass(AnthropicOAuth, BaseOAuth2Client)
    assert issubclass(GoogleOAuth, BaseOAuth2Client)
    assert AnthropicOAuth.REDIRECT_PORT == 8765
    assert GoogleOAuth.REDIRECT_PORT == 8766
    assert AnthropicOAuth.TOKEN_FILE.name == "auth.json"
    assert GoogleOAuth.TOKEN_FILE.name == "google_auth.json"


def test_all_modular_handler_files_stay_manageable():
    handler_dir = ROOT / "repl" / "handlers"
    files = sorted(p for p in handler_dir.glob("*.py") if p.name != "__init__.py")
    assert len(files) >= 15
    for path in files:
        lines = len(path.read_text(encoding="utf-8").splitlines())
        assert lines <= 550, f"{path.name} exceeded size budget ({lines} lines)"


def test_all_repl_commands_match_capability_ledger():
    handlers = {name[3:] for name in dir(NodeAIREPL) if name.startswith("do_")}
    ledger = json.loads((ROOT / "docs" / "capabilities.json").read_text(encoding="utf-8"))
    assert handlers == {item["command"] for item in ledger["commands"]}


def test_workspace_cli_remains_isolated_from_repl_ui():
    script = (
        "import sys\n"
        "from node_ai.cli import run\n"
        "try:\n"
        "    run(['--help'])\n"
        "except SystemExit:\n"
        "    pass\n"
        "forbidden = [n for n in ('rich', 'numpy', 'anthropic', 'node_ai_repl', 'repl.shell') if n in sys.modules]\n"
        "assert not forbidden, f'Unexpected eager imports: {forbidden}'\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
