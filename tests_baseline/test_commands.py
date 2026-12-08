"""Actual command-dispatch regression: no providers, real temporary graph/state."""
import ast
import contextlib
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from rich.console import Console
from node_ai_repl import NodeAIREPL, REPLConfig


class CommandSmokeTests(unittest.TestCase):
    def test_retained_commands_and_source_immutability(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            graph = root / "graph.db"
            connection = sqlite3.connect(graph)
            connection.executescript("""
                CREATE TABLE nodes(id TEXT,name TEXT,type TEXT,description TEXT);
                CREATE TABLE edges(from_node TEXT,to_node TEXT,type TEXT);
                INSERT INTO nodes VALUES('a','Alpha','tool','alpha retrieval'),
                    ('b','Beta','tool','beta generation');
                INSERT INTO edges VALUES('a','b','uses');
            """)
            connection.close()
            before = graph.read_bytes()
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                repl = NodeAIREPL(REPLConfig(db_path=str(graph), state_dir=str(root / "state")))
                repl.console = Console(file=output, width=120)
                try:
                    commands = ['query Alpha', 'focus a', 'show', 'follow uses', 'back',
                                'traverse a', 'path a b', 'predict a', 'compose chatbot',
                                'generate chatbot', 'pattern show', 'pattern update',
                                'pattern show', 'stats', 'replay list', 'help query',
                                'capabilities --status']
                    for command in commands:
                        with self.subTest(command=command):
                            start = output.tell()
                            repl.onecmd(command)
                            response = output.getvalue()[start:]
                            self.assertNotIn("Traceback", response)
                            self.assertNotIn("Error executing", response)
                            self.assertNotIn("Error displaying", response)
                    self.assertEqual(before, graph.read_bytes())
                    self.assertNotEqual(str(graph), str(repl.logger.db_path))
                finally:
                    repl.close()

    def test_capability_ledger_covers_all_handlers(self):
        root = Path(__file__).resolve().parents[1]
        handlers = {name[3:] for name in dir(NodeAIREPL) if name.startswith("do_")}
        ledger = json.loads((root / "docs" / "capabilities.json").read_text())
        self.assertEqual(handlers, {item["command"] for item in ledger["commands"]})


if __name__ == "__main__":
    unittest.main()
