"""Isolated configuration tests. No external credentials, graphs or network."""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
import warnings

import node_ai_runtime as runtime


class ConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.project = self.root / "node-ai"
        self.project.mkdir()
        self.env = patch.dict(os.environ, {}, clear=True)
        self.env.start()
        self.project_patch = patch.object(runtime, "PROJECT_ROOT", self.project)
        self.project_patch.start()
        runtime._PROVENANCE.clear()

    def tearDown(self):
        self.project_patch.stop()
        self.env.stop()
        self.temp.cleanup()

    def config(self):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            import shared_config
            return shared_config.get_kg_paths()

    def test_precedence_and_environment_credentials(self):
        env_file = self.project / ".env"
        env_file.write_text("NLKE_KG_ROOT=graphs\nANTHROPIC_API_KEY=file-secret\n", encoding="utf8")
        os.environ["ANTHROPIC_API_KEY"] = "exported-secret"
        os.environ["NLKE_KG_ROOT"] = str(self.root / "exported")
        result = runtime.bootstrap(["--kg-root", str(self.root / "cli"), "--db",
                                    str(self.root / "custom.db"), "query", "hello"])
        self.assertEqual(self.config().kg_root, self.root / "cli")
        self.assertEqual(self.config().node_ai, self.root / "custom.db")
        self.assertEqual(os.environ["ANTHROPIC_API_KEY"], "exported-secret")
        self.assertEqual(result.remaining_args, ["query", "hello"])
        self.assertEqual(result.config_provenance["paths"]["NLKE_KG_ROOT"], "cli")

    def test_project_env_is_cwd_independent(self):
        (self.project / ".env").write_text("NLKE_KG_ROOT=graphs\n", encoding="utf8")
        before = Path.cwd()
        try:
            os.chdir(self.root)
            runtime.bootstrap([])
        finally:
            os.chdir(before)
        self.assertEqual(self.config().kg_root, self.project / "graphs")

    def test_donor_fallback_is_reported(self):
        donor = self.root / "node-ai-unified"
        donor.mkdir()
        (donor / ".env").write_text("ANTHROPIC_API_KEY=donor-secret\n", encoding="utf8")
        opts = runtime.bootstrap([])
        self.assertEqual(opts.config_provenance["env_file_source"], "donor-fallback")
        self.assertEqual(os.environ["ANTHROPIC_API_KEY"], "donor-secret")

    def test_explicit_missing_env_is_error(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            runtime.bootstrap(["--env-file", str(self.root / "missing.env")])

    def test_state_and_unified_defaults(self):
        os.environ["NLKE_KG_ROOT"] = str(self.root / "graphs")
        os.environ["XDG_STATE_HOME"] = str(self.root / "state")
        paths = self.config()
        self.assertEqual(paths.node_ai, self.root / "graphs" / "unified-kg.db")
        self.assertEqual(paths.unified_master.name, "unified-master.db")
        self.assertEqual(paths.error_db, self.root / "state" / "node-ai" / "error.db")
        self.assertFalse(paths.error_db.parent.exists())
        paths.kg_root.mkdir()
        (paths.kg_root / "unified-complete.db").touch()
        self.assertEqual(self.config().unified_master.name, "unified-complete.db")

    def test_doctor_is_redacted_and_read_only(self):
        graphs = self.root / "graphs"
        graphs.mkdir()
        db = graphs / "unified-kg.db"
        with contextlib.closing(sqlite3.connect(db)) as conn, conn:
            conn.execute("CREATE TABLE nodes(node_id TEXT, name TEXT)")
        with contextlib.closing(sqlite3.connect(graphs / "history.db")) as conn, conn:
            conn.execute("CREATE TABLE events(message TEXT)")
        before = db.read_bytes()
        os.environ["ANTHROPIC_API_KEY"] = "never-print-this-secret"
        runtime.bootstrap(["--kg-root", str(graphs), "--state-dir", str(self.root / "state")])
        report = runtime.doctor_report()
        self.assertNotIn("never-print-this-secret", json.dumps(report))
        self.assertTrue(report["providers"]["anthropic"]["configured"])
        self.assertEqual(len(report["graphs"]), 1)
        self.assertEqual(len(report["support_databases"]), 1)
        self.assertEqual(before, db.read_bytes())
        self.assertFalse((self.root / "state").exists())
        self.assertEqual(report["primary_database"]["node_columns"], ["node_id", "name"])
        for table in ("kg_nodes", "kg_entities", "content_nodes"):
            alternate = self.root / (table + ".db")
            with contextlib.closing(sqlite3.connect(alternate)) as conn, conn:
                conn.execute("CREATE TABLE " + table + "(node_id TEXT, name TEXT)")
            original = alternate.read_bytes()
            self.assertEqual(runtime._database_status(alternate)["status"], "graph-candidate")
            self.assertEqual(alternate.read_bytes(), original)


    def test_dotenv_literal_no_expansion(self):
        env_file = self.project / ".env"
        env_file.write_text("export ANTHROPIC_API_KEY='literal-$VALUE-#-key'\n"
                            "NLKE_KG_ROOT=graphs # explanation\n", encoding="utf8")
        runtime.bootstrap([])
        self.assertEqual(os.environ["ANTHROPIC_API_KEY"], "literal-$VALUE-#-key")
        self.assertEqual(self.config().kg_root, self.project / "graphs")

    def test_library_import_does_not_parse_arguments(self):
        with patch("sys.argv", ["program", "--env-file", "/missing"]):
            spec = importlib.util.spec_from_file_location("runtime_isolation", runtime.__file__)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
        self.assertEqual(module._PROVENANCE, {})


if __name__ == "__main__":
    unittest.main()
