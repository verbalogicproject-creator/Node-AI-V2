"""Explicit paid smoke test: two synthetic requests, <=128 output tokens each."""
import contextlib
import io
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest

from rich.console import Console
from node_ai_runtime import bootstrap
from node_ai_repl import HaikuAssistant, NodeAIREPL, REPLConfig


@unittest.skipUnless(os.environ.get("NODE_AI_LIVE_HAIKU") == "1", "explicit live opt-in required")
class LiveHaikuTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        bootstrap([])

    def test_minimal_request(self):
        assistant = HaikuAssistant()
        assistant.MAX_TOKENS = 128
        response = assistant.chat("Reply with exactly BASELINE_OK.")
        self.assertTrue(assistant.live_verified, assistant.last_error)
        self.assertIn("BASELINE_OK", response)
        print("Live Haiku minimal request: success; output_tokens=" + str(assistant.total_output_tokens))
        assistant.client.close()

    def test_repl_cited_synthetic_context(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            db = root / "synthetic.db"
            connection = sqlite3.connect(db)
            connection.executescript("""
                CREATE TABLE nodes(id TEXT PRIMARY KEY,name TEXT,type TEXT,description TEXT);
                CREATE TABLE edges(from_node TEXT,to_node TEXT,type TEXT);
                INSERT INTO nodes VALUES('verification','Stage1 verification','fixture',
                  'The Stage1 verification display color is cerulean.');
            """)
            connection.close()
            with contextlib.redirect_stdout(io.StringIO()):
                repl = NodeAIREPL(REPLConfig(db_path=str(db), state_dir=str(root / "state")))
            output = io.StringIO()
            repl.console = Console(file=output, width=140)
            repl.haiku.MAX_TOKENS = 128
            try:
                repl.do_ask("What is the Stage1 verification display color? Cite the node ID.")
                self.assertTrue(repl.haiku.live_verified, repl.haiku.last_error)
                self.assertIn("cerulean", output.getvalue())
                self.assertIn("verification", output.getvalue())
                print("Live Haiku synthetic KG command: success; output_tokens=" + str(repl.haiku.total_output_tokens))
            finally:
                if repl.haiku.client:
                    repl.haiku.client.close()
                repl.close()


if __name__ == "__main__":
    unittest.main()
