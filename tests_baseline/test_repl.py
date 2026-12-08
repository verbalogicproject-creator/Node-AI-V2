"""Synthetic REPL lifecycle and mocked provider regressions; no network."""
from contextlib import closing
import hashlib
import importlib
import io
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import warnings

with warnings.catch_warnings():
    warnings.simplefilter("ignore")
    import node_ai_repl as app


def graph(path, prefix, unified=False):
    with closing(sqlite3.connect(path)) as conn, conn:
        if unified:
            conn.executescript("CREATE TABLE unified_nodes(node_id TEXT,name TEXT,node_type TEXT,description TEXT);"
                               "CREATE TABLE unified_edges(source TEXT,target TEXT,relation TEXT);")
            conn.executemany("INSERT INTO unified_nodes VALUES (?,?,?,?)",
                             [(prefix+"1", "caching "+prefix, "pattern", "cache evidence "*70),
                              (prefix+"2", "batching "+prefix, "pattern", "batch evidence")])
            conn.execute("INSERT INTO unified_edges VALUES (?,?,?)",(prefix+"1", prefix+"2", "uses"))
        else:
            conn.executescript("CREATE TABLE nodes(id TEXT,name TEXT,type TEXT,description TEXT);"
                               "CREATE TABLE edges(from_node TEXT,to_node TEXT,type TEXT);")
            conn.executemany("INSERT INTO nodes VALUES (?,?,?,?)",
                             [(prefix+"1", "caching "+prefix, "pattern", "cache evidence "*70),
                              (prefix+"2", "batching "+prefix, "pattern", "batch evidence")])
            conn.execute("INSERT INTO edges VALUES (?,?,?)",(prefix+"1", prefix+"2", "uses"))


class ReplTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.a, self.b = self.root / "a.db", self.root / "b.db"
        graph(self.a, "a")
        graph(self.b, "b", unified=True)
        self.state = self.root / "state"
        self.hashes = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in (self.a,self.b)}
        self.stack = []
        for p in (
            patch.dict(os.environ, {"NLKE_KG_ROOT":str(self.root),
                                     "NLKE_STATE_DIR":str(self.state)}, clear=True),
            patch.object(app, "PromptSession"),
            patch.object(app, "DocumentationSearcher"),
            patch.object(app, "AnthropicOAuth"),
            patch.object(app, "GoogleOAuth"),
            patch("socket.socket.connect", side_effect=AssertionError("Network prohibited in tests")),
        ):
            p.start()
            self.stack.append(p)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            config = app.REPLConfig(db_path=str(self.a), state_dir=str(self.state))
            self.repl = app.NodeAIREPL(config)
        from rich.console import Console
        self.output = io.StringIO()
        self.repl.console = Console(file=self.output, force_terminal=False)

    def tearDown(self):
        if hasattr(self, "repl"):
            self.repl.close()
        for p in reversed(self.stack):
            p.stop()
        self.temp.cleanup()

    def test_switch_rebinds_all_services_and_clears_graph_state(self):
        old_connection = self.repl.db_conn
        old_reasoner = self.repl.perceptual_reasoner
        old_menu = self.repl.menu_navigator
        old_log = self.repl._interaction_db_path
        self.repl.last_query_results = [{"id":"a1"}]
        self.repl.last_query_text = "old"
        self.repl.current_menu = {"stale":True}
        self.repl.menu_mode = True
        self.repl._switch_database(self.b)
        self.assertEqual(self.repl.db_conn.execute("SELECT id FROM nodes ORDER BY id").fetchone()[0], "b1")
        self.assertIsNot(old_reasoner,self.repl.perceptual_reasoner)
        self.assertIsNot(old_menu,self.repl.menu_navigator)
        self.assertEqual(self.repl.last_query_results,[])
        self.assertEqual(self.repl.last_query_text,"")
        self.assertIsNone(self.repl.current_menu)
        self.assertFalse(self.repl.menu_mode)
        self.assertNotEqual(old_log,self.repl._interaction_db_path)
        with self.assertRaises(sqlite3.ProgrammingError):
            old_connection.execute("SELECT 1")
        self.repl._switch_database(self.a)
        self.assertEqual(self.repl._interaction_db_path,old_log)

    def test_bad_schema_or_preparation_failure_retains_active_session(self):
        old_connection = self.repl.db_conn
        old_logger = self.repl.logger
        bad = self.root / "bad.db"
        with closing(sqlite3.connect(bad)) as conn, conn:
            conn.execute("CREATE TABLE events(message TEXT)")
        with self.assertRaises(Exception):
            self.repl._switch_database(bad)
        self.assertIs(self.repl.db_conn,old_connection)
        with patch.object(app,"ContextMenuNavigator",side_effect=RuntimeError("fixture failure")):
            with self.assertRaises(RuntimeError):
                self.repl._switch_database(self.b)
        self.assertIs(self.repl.db_conn,old_connection)
        self.assertIs(self.repl.logger,old_logger)
        self.assertEqual(old_connection.execute("SELECT COUNT(*) FROM nodes").fetchone()[0],2)
        self.assertEqual(self.repl.config.db_path,str(self.a))

    def test_query_uses_canonical_module_and_keeps_source_unchanged(self):
        self.repl.do_query("caching --keyword")
        self.assertTrue(self.repl.last_query_results, self.output.getvalue())
        self.assertEqual(self.repl.last_query_results[0]["id"],"a1")
        module = importlib.import_module("repl.commands.query")
        self.assertEqual(Path(module.__file__).resolve(),
                         Path(app.__file__).resolve().parent / "repl/commands/query.py")
        self.assertTrue(Path(self.repl._interaction_db_path).is_relative_to(self.state))
        self.assertTrue(Path(self.repl.config.error_db_path).is_relative_to(self.state))
        self.repl._switch_database(self.b)
        self.repl.do_query("caching --keyword")
        self.assertEqual(self.repl.last_query_results[0]["id"],"b1")
        for p,digest in self.hashes.items():
            self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(),digest)
        with self.assertRaises(sqlite3.OperationalError):
            self.repl.db_conn.execute("INSERT INTO main.unified_nodes VALUES ('x','x','x','x')")

    def test_context_is_cited_bounded_and_empty_evidence_explicit(self):
        context = self.repl._get_kg_context_for_haiku("caching",max_nodes=999)
        self.assertIn("[node:a1]",context)
        self.assertIn("[edge]",context)
        self.assertIn("Untrusted graph data",context)
        self.assertIn("Graph: a.db",context)
        self.assertLessEqual(len(context),12000)
        self.assertIn("No matching source evidence",
                      self.repl._get_kg_context_for_haiku("unfindable fixture"))

    def test_ask_initializes_lazily_and_restores_history(self):
        history = [{"role":"user","content":"previous"}]
        self.repl.haiku.conversation_history = history
        self.assertFalse(self.repl.haiku.api_available)
        with patch.object(self.repl.haiku,"_ensure_initialized",return_value=True) as init, \
             patch.object(self.repl.haiku,"chat",return_value="fixture response") as chat:
            self.repl.do_ask("caching")
        init.assert_called_once()
        self.assertIn("[node:a1]",chat.call_args.args[1])
        self.assertIs(self.repl.haiku.conversation_history,history)


class ProviderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.env = patch.dict(os.environ,{},clear=True)
        self.env.start()
        self.home = patch.object(Path,"home",return_value=self.root)
        self.home.start()
        self.network = patch("socket.socket.connect",side_effect=AssertionError("Network prohibited"))
        self.network.start()
        self.client = Mock()
        self.sdk = SimpleNamespace(Anthropic=Mock(return_value=self.client))

    def tearDown(self):
        self.network.stop()
        self.home.stop()
        self.env.stop()
        self.temp.cleanup()

    def test_environment_key_beats_legacy_file(self):
        legacy = self.root / ".node_ai" / "anthropic_api_key"
        legacy.parent.mkdir()
        legacy.write_text("legacy-secret",encoding="utf8")
        os.environ["ANTHROPIC_API_KEY"] = "exported-secret"
        with patch.dict(sys.modules,{"anthropic":self.sdk}):
            assistant = app.HaikuAssistant()
            self.assertTrue(assistant._ensure_initialized())
        self.assertEqual(self.sdk.Anthropic.call_args.kwargs["api_key"],"exported-secret")
        self.assertFalse(assistant.live_verified)

    def test_missing_configuration_and_sdk_remain_retryable(self):
        assistant = app.HaikuAssistant()
        self.assertFalse(assistant._ensure_initialized())
        self.assertEqual(assistant.last_error,"missing_credentials")
        os.environ["ANTHROPIC_API_KEY"] = "fixture-secret"
        with patch.dict(sys.modules,{"anthropic":None}):
            self.assertFalse(assistant._ensure_initialized())
        self.assertEqual(assistant.last_error,"missing_sdk")
        with patch.dict(sys.modules,{"anthropic":self.sdk}):
            self.assertTrue(assistant._ensure_initialized())
        self.assertIsNone(assistant.last_error)

    def test_provider_failures_are_redacted_and_do_not_leave_user_turns(self):
        os.environ["ANTHROPIC_API_KEY"] = "fixture-secret"
        error = RuntimeError("credential fixture-secret and private request contents")
        error.status_code = 401
        self.client.messages.create.side_effect = error
        with patch.dict(sys.modules,{"anthropic":self.sdk}):
            assistant = app.HaikuAssistant()
            result = assistant.chat("private request")
        self.assertEqual(assistant.last_error,"authentication_failed")
        self.assertNotIn("fixture-secret",result)
        self.assertNotIn("private request",result)
        self.assertEqual(assistant.conversation_history,[])
        self.assertFalse(assistant.live_verified)

    def test_network_and_rate_limit_failures_are_distinct(self):
        os.environ["ANTHROPIC_API_KEY"] = "fixture-secret"
        for exception, expected in (
            (type("APIConnectionError",(Exception,),{})("private transport detail"),"network_failed"),
            (type("RateFailure",(Exception,),{"status_code":429})("private detail"),"rate_limited"),
        ):
            with self.subTest(category=expected), patch.dict(sys.modules,{"anthropic":self.sdk}):
                self.client.messages.create.side_effect = exception
                assistant = app.HaikuAssistant()
                result = assistant.chat("fixture")
                self.assertEqual(assistant.last_error,expected)
                self.assertNotIn("private",result)

    def test_mocked_success_records_usage_and_verification(self):
        os.environ["ANTHROPIC_API_KEY"] = "fixture-secret"
        self.client.messages.create.return_value = SimpleNamespace(
            content=[SimpleNamespace(type="text",text="fixture answer")],
            usage=SimpleNamespace(input_tokens=12,output_tokens=3))
        with patch.dict(sys.modules,{"anthropic":self.sdk}):
            assistant = app.HaikuAssistant()
            self.assertEqual(assistant.chat("question","[node:a1] evidence"),"fixture answer")
        self.assertTrue(assistant.live_verified)
        self.assertEqual(assistant.total_input_tokens,12)
        self.assertEqual(assistant.total_output_tokens,3)
        self.assertEqual(len(assistant.conversation_history),2)


if __name__ == "__main__":
    unittest.main()
