"""Canonical console and preserved donor entrypoint agree outside either root."""
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
DONOR = ROOT.parent / "node-ai-unified" / "node_ai_repl.py"

class EntrypointTests(unittest.TestCase):
    def test_canonical_console_and_donor_with_readonly_graph(self):
        if not DONOR.is_file():
            self.skipTest("Optional donor compatibility tree not present")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            graph = root / "graph.db"
            conn = sqlite3.connect(graph)
            conn.executescript("CREATE TABLE nodes(id TEXT,name TEXT,type TEXT,description TEXT);"
                "CREATE TABLE edges(from_node TEXT,to_node TEXT,type TEXT);"
                "INSERT INTO nodes VALUES('n','fixture','tool','retrieval fixture');")
            conn.close()
            original = graph.read_bytes()
            env = dict(os.environ)
            env.pop("ANTHROPIC_API_KEY",None)
            for entrypoint in (ROOT/"node_ai_repl.py",DONOR):
                with self.subTest(entrypoint=entrypoint):
                    result = subprocess.run([sys.executable,str(entrypoint),"--db",str(graph),
                        "--state-dir",str(root/"state"),"--command","query fixture --keyword"],
                        cwd=root,env=env,capture_output=True,text=True,timeout=30)
                    self.assertEqual(result.returncode,0,result.stderr)
                    self.assertIn("fixture",result.stdout)
                    self.assertNotIn("Error executing",result.stdout)
                    self.assertEqual(graph.read_bytes(),original)
                    doctor = subprocess.run([sys.executable,str(entrypoint),"--db",str(graph),
                        "--doctor","--json"],cwd=root,env=env,capture_output=True,text=True,timeout=30)
                    self.assertEqual(doctor.returncode,0,doctor.stderr)
                    self.assertIsInstance(json.loads(doctor.stdout),dict)
            console = ROOT/".venv/bin/node-ai"
            if console.is_file():
                result = subprocess.run([str(console),"--doctor","--json","--db",str(graph)],
                    cwd=root,env=env,capture_output=True,text=True,timeout=30)
                self.assertEqual(result.returncode,0,result.stderr)
                json.loads(result.stdout)

    def test_legacy_python_import_resolves_canonical_class(self):
        if not DONOR.is_file():
            self.skipTest("Optional donor compatibility tree not present")
        script = ("import importlib.util, inspect; "
                  "s=importlib.util.spec_from_file_location('legacy_node_ai', "+repr(str(DONOR))+"); "
                  "m=importlib.util.module_from_spec(s); s.loader.exec_module(m); "
                  "print(inspect.getfile(m.NodeAIREPL))")
        result = subprocess.run([sys.executable,"-c",script],cwd=tempfile.gettempdir(),
                                 capture_output=True,text=True,timeout=30)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(Path(result.stdout.strip()), ROOT/"node_ai_repl.py")
