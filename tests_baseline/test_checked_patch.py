"""Temporary Git repositories prove the fallback cannot silently widen a patch."""
import difflib
import os
from pathlib import Path
import subprocess

import pytest

from tools.checked_patch import PatchError, checked_update, digest


@pytest.fixture
def repository(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    (root / "app").mkdir()
    file = root / "app" / "file.txt"
    file.write_text("before\n")
    return root, file


def patch_file(root, relative="app/file.txt", before="before\n", after="after\n"):
    payload = f"diff --git a/{relative} b/{relative}\n" + "".join(difflib.unified_diff(
        before.splitlines(True), after.splitlines(True), fromfile="a/" + relative, tofile="b/" + relative))
    path = root.parent / "change.patch"
    path.write_text(payload)
    return path


def test_check_apply_reapply_and_no_git_index(repository):
    root, file = repository
    patch = patch_file(root)
    expected = {"app/file.txt": digest(file)}
    result = checked_update(root, patch, expected)
    assert not result["applied"] and file.read_text() == "before\n"
    result = checked_update(root, patch, expected, apply=True)
    assert result["applied"] and file.read_text() == "after\n"
    assert not (root / ".git" / "index").exists()
    with pytest.raises(PatchError):
        checked_update(root, patch, expected, apply=True)


def test_nested_project_root(repository):
    root, file = repository
    patch = patch_file(root, "file.txt")
    checked_update(root / "app", patch, {"file.txt": digest(file)}, apply=True)
    assert file.read_text() == "after\n"


def test_dirty_preimage_and_manifest_mismatch_refuse(repository):
    root, file = repository
    patch = patch_file(root)
    expected = {"app/file.txt": digest(file)}
    file.write_text("user changed this\n")
    with pytest.raises(PatchError):
        checked_update(root, patch, expected, apply=True)
    assert file.read_text() == "user changed this\n"
    with pytest.raises(PatchError):
        checked_update(root, patch, {}, apply=True)


@pytest.mark.parametrize("path", ["../escape.txt", ".git/config", ".env", "app/.env.secret", "app/source.db"])
def test_protected_paths_refuse(repository, path):
    root, file = repository
    with pytest.raises(PatchError):
        checked_update(root, patch_file(root, path), {path: digest(file)}, apply=True)
    assert file.read_text() == "before\n"


@pytest.mark.parametrize("kind", ["symlink", "hardlink"])
def test_links_refuse(repository, kind):
    root, file = repository
    link = root / "alias.txt"
    if kind == "symlink":
        try:
            link.symlink_to(file)
        except OSError:
            if os.name == "nt":
                pytest.skip("Windows symlink privilege unavailable")
            raise
    else:
        os.link(file, link)
    with pytest.raises(PatchError):
        checked_update(root, patch_file(root, "alias.txt"), {"alias.txt": digest(file)}, apply=True)
    assert file.read_text() == "before\n"


def test_invalid_context_is_all_or_nothing(repository):
    root, file = repository
    patch = patch_file(root, before="not the actual preimage\n")
    with pytest.raises(PatchError):
        checked_update(root, patch, {"app/file.txt": digest(file)}, apply=True)
    assert file.read_text() == "before\n"
