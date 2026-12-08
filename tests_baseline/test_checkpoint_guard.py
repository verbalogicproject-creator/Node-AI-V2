from pathlib import Path
import subprocess

from tools.checkpoint_guard import inspect


def _git(repo: Path, *args: str):
    subprocess.run(["git", *args], cwd=repo, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def test_staged_index_guard_checks_scope_and_whitespace(tmp_path):
    _git(tmp_path, "init", "-q")
    phase = tmp_path / "phase"
    phase.mkdir()
    (phase / "ok.txt").write_text("ok\n")
    (tmp_path / "outside.txt").write_text("outside\n")
    _git(tmp_path, "add", "phase/ok.txt", "outside.txt")

    scoped = inspect(tmp_path, ["phase/"])
    assert scoped["ok"] is False
    assert scoped["unexpected_paths"] == ["outside.txt"]

    _git(tmp_path, "reset", "-q", "outside.txt")
    assert inspect(tmp_path, ["phase/"])["ok"] is True

    (phase / "bad.txt").write_text("trailing space \n")
    _git(tmp_path, "add", "phase/bad.txt")
    bad = inspect(tmp_path, ["phase/"])
    assert bad["ok"] is False
    assert "staged-diff-check-failed" in bad["errors"]
