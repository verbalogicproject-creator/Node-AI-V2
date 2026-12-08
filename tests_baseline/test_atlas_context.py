"""Official offline Atlas integration, using only temporary source fixtures."""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from tools import atlas_context


class AtlasContextTests(unittest.TestCase):
    def test_missing_explicit_skill_fails_without_fallback(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(
                os.environ,{"PROJECT_ATLAS_SKILL":temp}):
            with self.assertRaises(FileNotFoundError):
                atlas_context.locate_skill()

    def test_invalid_budget_and_blank_intent_are_rejected(self):
        for args in (["--intent","query","--budget-tokens","10"],["--intent"," "]):
            with self.subTest(args=args), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                atlas_context.main(args)

    def test_fresh_context_has_citations_budget_and_stale_source_refuses(self):
        try:
            script = atlas_context.locate_skill()
        except FileNotFoundError as error:
            self.skipTest(str(error))
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp)
            readme = project / "README.md"
            readme.write_text("# Fixture Graph\nGraph retrieval uses read-only source connections.\n",encoding="utf8")
            atlas = project / "docs/atlas/project-atlas.html"
            build = subprocess.run([sys.executable,str(script),"init",str(project),
                "--output",str(atlas),"--knowledge-output",str(project/"docs/atlas/project-atlas.json"),
                "--exclude","docs/atlas","--date","2026-09-12"],
                text=True,capture_output=True,timeout=60)
            self.assertEqual(build.returncode,0,build.stderr)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = atlas_context.main(["--project",str(project),"--intent","graph retrieval",
                                           "--budget-tokens","1200","--format","json"])
            self.assertEqual(code,0)
            packet=json.loads(out.getvalue())
            self.assertEqual(packet["freshness"]["state"],"fresh")
            self.assertLessEqual(packet["estimated_tokens"],1200)
            self.assertTrue(packet["selected"])
            self.assertIn("README.md",packet["sources"])
            self.assertIn("omitted_count",packet)
            self.assertTrue(all(item.get("proof_limit") for item in packet["selected"]))
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(atlas_context.main(["--project",str(project),"--check"]),0)
            readme.write_text("# Changed fixture\n",encoding="utf8")
            err=io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertNotEqual(atlas_context.main(["--project",str(project),"--intent","graph"]),0)
            self.assertIn("stale",err.getvalue().lower())


if __name__ == "__main__":
    unittest.main()
