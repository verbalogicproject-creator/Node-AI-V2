"""Runtime regression for review-discovered graph collisions and logout."""
import contextlib
import io
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
from node_ai_repl import NodeAIREPL, REPLConfig

ROOT = Path(__file__).resolve().parents[1]

class SafetyIntegrationTests(unittest.TestCase):
    def test_startup_switch_and_session_overrides_cannot_mutate_graph(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            graphs = [root/"a.db",root/"b.db"]
            for path in graphs:
                conn=sqlite3.connect(path)
                conn.executescript("CREATE TABLE nodes(id TEXT,name TEXT,type TEXT);"
                                  "CREATE TABLE edges(from_node TEXT,to_node TEXT,type TEXT);")
                conn.close()
            originals = {path:path.read_bytes() for path in graphs}
            for field in ("error_db_path","history_file"):
                with self.subTest(field=field), self.assertRaises(ValueError):
                    NodeAIREPL(REPLConfig(db_path=str(graphs[0]),state_dir=str(root/"state"),
                                           **{field:str(graphs[0])}))
            with contextlib.redirect_stdout(io.StringIO()):
                repl=NodeAIREPL(REPLConfig(db_path=str(graphs[0]),state_dir=str(root/"state")))
            try:
                original_connection = repl.db_conn
                repl.config.error_db_path=str(graphs[1])
                with self.assertRaises(ValueError):
                    repl._switch_database(graphs[1])
                self.assertIs(repl.db_conn,original_connection)
                self.assertEqual(repl.config.db_path,str(graphs[0]))
            finally:
                repl.close()
            result=subprocess.run([sys.executable,str(ROOT/"node_ai_repl.py"),
                "--db",str(graphs[0]),"--state-dir",str(root/"state"),"--interactive",
                "--session-file",str(graphs[0]),"--command","exit"],
                capture_output=True,text=True,timeout=30)
            self.assertNotEqual(result.returncode,0)
            self.assertNotIn("Traceback",result.stderr)
            for path,original in originals.items():
                self.assertEqual(path.read_bytes(),original)

    def test_logout_invalidates_client_and_clears_both_google_aliases(self):
        with tempfile.TemporaryDirectory() as temporary, patch.object(Path,"home",return_value=Path(temporary)):
            # Exercise the actual command without any provider or graph creation.
            repl = object.__new__(NodeAIREPL)
            repl.db_conn = None
            repl.console = Mock()
            from node_ai_repl import HaikuAssistant, GeminiAssistant
            repl.haiku, repl.gemini = HaikuAssistant(), GeminiAssistant()
            for assistant in (repl.haiku,repl.gemini):
                assistant.client = Mock()
                assistant._initialized = assistant.api_available = True
                assistant.conversation_history=[{"role":"user","content":"private fixture"}]
            repl.haiku.live_verified=True
            clients=[repl.haiku.client,repl.gemini.client]
            with patch.dict(os.environ,{"ANTHROPIC_API_KEY":"fake","GEMINI_API_KEY":"fake",
                                        "GOOGLE_API_KEY":"fake"},clear=True):
                repl.do_auth("logout")
                self.assertNotIn("ANTHROPIC_API_KEY",os.environ)
                self.assertNotIn("GEMINI_API_KEY",os.environ)
                self.assertNotIn("GOOGLE_API_KEY",os.environ)
                self.assertFalse(repl.haiku._ensure_initialized())
            for assistant,client in zip((repl.haiku,repl.gemini),clients):
                self.assertIsNone(assistant.client)
                self.assertFalse(assistant.api_available)
                self.assertEqual(assistant.conversation_history,[])
                client.close.assert_called_once()
            self.assertFalse(repl.haiku.live_verified)
