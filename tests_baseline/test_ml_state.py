"""Read-only ML helpers across source schemas with independent history."""
from contextlib import closing
import hashlib
from pathlib import Path
import sqlite3
import tempfile
import unittest

from repl.commands.ml_tools import execute_compose, execute_generate, execute_predict
from tools.agent_composer import AgentComposer
from tools.prompt_generator import PromptGenerator
from tools.hybrid_predictor import HybridPredictor


class MLStateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.paths = []
        for schema in ("standard","unified","node_id"):
            path = self.root / (schema+".db")
            nodes = "unified_nodes" if schema == "unified" else "nodes"
            edges = "unified_edges" if schema == "unified" else "edges"
            identifier = "id" if schema == "standard" else "node_id"
            source,target = ("source","target") if schema == "unified" else ("from_node","to_node")
            with closing(sqlite3.connect(path)) as conn, conn:
                conn.execute(f"CREATE TABLE {nodes}({identifier} TEXT,name TEXT,type TEXT,description TEXT)")
                conn.execute(f"CREATE TABLE {edges}({source} TEXT,{target} TEXT,type TEXT)")
                conn.executemany(f"INSERT INTO {nodes} VALUES (?,?,?,?)",[
                    ("a","cache pattern","pattern","cache evidence"),
                    ("b","cache capability","capability","cache tools"),
                    ("c","cache tool","tool","cache tool support")])
                conn.executemany(f"INSERT INTO {edges} VALUES (?,?,?)",[("a","b","uses"),("a","c","requires")])
            self.paths.append(path)
        self.history = self.root / "history.db"
        with closing(sqlite3.connect(self.history)) as conn, conn:
            conn.execute("CREATE TABLE interaction_log(session_id TEXT,query_text TEXT,top_result_id TEXT,timestamp REAL,command_type TEXT)")
            conn.executemany("INSERT INTO interaction_log VALUES (?,?,?,?,?)",[
                ("s1","cache","a",1,"query"),("s1","tools","c",2,"query"),
                ("s2","cache","a",3,"query"),("s2","tools","c",4,"query")])
        self.hashes = {p:hashlib.sha256(p.read_bytes()).hexdigest() for p in self.paths+[self.history]}

    def tearDown(self):
        self.temp.cleanup()

    def test_compose_generate_predict_across_three_schemas(self):
        for path in self.paths:
            with self.subTest(schema=path.stem):
                self.assertEqual(execute_compose(path,"cache")["status"],"success")
                self.assertEqual(execute_generate(path,"cache")["status"],"success")
                cold = execute_predict(path,"a")
                self.assertTrue(cold["success"])
                self.assertEqual(cold["level"],4)
                self.assertEqual({p["node"] for p in cold["predictions"]},{"b","c"})
                self.assertEqual(cold["stats"]["level1_coverage"],0)
                self.assertEqual(cold["stats"]["level3_coverage"],0)
        for path,digest in self.hashes.items():
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),digest)

    def test_separate_history_drives_personalized_predictions(self):
        for path in self.paths:
            with self.subTest(schema=path.stem):
                result = execute_predict(path,"a",history_db_path=self.history)
                self.assertTrue(result["success"])
                self.assertEqual(result["level"],1)
                self.assertEqual(result["predictions"][0]["node"],"c")
                self.assertEqual(result["stats"]["level2_coverage"],2)
        for path,digest in self.hashes.items():
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),digest)

    def test_missing_explicit_history_is_not_created(self):
        missing = self.root / "missing.db"
        result = execute_predict(self.paths[0],"a",history_db_path=missing)
        self.assertTrue(result["success"])
        self.assertEqual(result["level"],4)
        self.assertFalse(missing.exists())

    def test_all_source_helpers_reject_writes(self):
        for cls in (AgentComposer,PromptGenerator,HybridPredictor):
            with self.subTest(helper=cls.__name__):
                helper = cls(self.paths[0])
                try:
                    with self.assertRaises(sqlite3.OperationalError):
                        helper.conn.execute("CREATE TABLE main.forbidden(value TEXT)")
                finally:
                    helper.close()

    def test_history_connection_rejects_writes(self):
        predictor=HybridPredictor(self.paths[0],history_db_path=self.history)
        try:
            with self.assertRaises(sqlite3.OperationalError):
                predictor.markov.conn.execute("DELETE FROM interaction_log")
        finally:
            predictor.close()


if __name__ == "__main__":
    unittest.main()
