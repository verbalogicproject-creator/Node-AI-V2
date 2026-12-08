"""Regression guards for independent Atlas and editing-helper failure boundaries."""
from contextlib import redirect_stdout, redirect_stderr
import io
import json
import os
from unittest.mock import patch

import pytest

from node_ai.cli import run
import node_ai_runtime
from tools.checked_patch import checked_update, digest, PatchError


@pytest.mark.parametrize("value", [1801, None, True, -1, "1800"])
def test_atlas_context_budget_is_checked_by_consumer(tmp_path, value):
    def backend(args):
        print(json.dumps({"estimated_tokens": value, "selected": []}))
        return 0
    out = io.StringIO()
    with patch.dict(os.environ, {}, clear=True), patch.object(node_ai_runtime, "PROJECT_ROOT", tmp_path / "app"), \
         patch("tools.atlas_context.main", side_effect=backend), redirect_stdout(out), redirect_stderr(io.StringIO()):
        code = run(["atlas", "context", "--intent", "fixture", "--json"])
    assert code == 2
    assert json.loads(out.getvalue())["error"]["code"] == "ATLAS_BUDGET_EXCEEDED"


def test_header_only_deletion_is_refused(tmp_path):
    import subprocess
    root = tmp_path / "repo"
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    file = root / "fixture.txt"
    file.write_text("before\n")
    payload = tmp_path / "delete.patch"
    payload.write_text("diff --git a/fixture.txt b/fixture.txt\n--- a/fixture.txt\n+++ /dev/null\n@@ -1 +0,0 @@\n-before\n")
    with pytest.raises(PatchError):
        checked_update(root, payload, {"fixture.txt": digest(file)}, apply=True)
    assert file.read_text() == "before\n"
