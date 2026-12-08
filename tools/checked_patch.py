#!/usr/bin/env python3
"""Explicit, hash-bound update-only Git patch workflow for executor failures.

Dry-run by default. This is not an OS sandbox or a permission/approval bypass.
Host authorization is required independently for --apply. No Git index writes.
"""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import subprocess


class PatchError(ValueError):
    pass


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() if hasattr(hashlib, "file_digest") else hashlib.sha256(stream.read()).hexdigest()


def _git(cwd, *args, input_data=None):
    result = subprocess.run(["git", "-C", str(cwd), *args], input=input_data,
                            capture_output=True, timeout=30)
    if result.returncode:
        raise PatchError("Git validation/application failed; no automatic retry or repair was attempted.")
    return result.stdout


def _names(text):
    names = []
    for line in text.splitlines():
        if line.startswith("diff --git "):
            match = re.fullmatch(r"diff --git a/([A-Za-z0-9_./-]+) b/([A-Za-z0-9_./-]+)", line)
            if not match or match[1] != match[2]:
                raise PatchError("Only same-path text updates with simple relative paths are supported.")
            names.append(match[1])
        elif line.startswith(("rename ", "copy ", "new file ", "deleted file ", "old mode ", "new mode ", "GIT binary ", "Binary files ")):
            raise PatchError("Create/delete/rename/copy/mode/binary patches are not supported.")
    if not names or len(set(names)) != len(names):
        raise PatchError("Expected one diff section per updated file.")
    for name in names:
        path = PurePosixPath(name)
        if path.is_absolute() or any(part in ("..", ".git", ".codex", ".agents") for part in path.parts):
            raise PatchError("Protected or escaping patch target.")
        if any(part == ".env" or part.startswith(".env.") for part in path.parts) or path.suffix in (".db", ".sqlite", ".sqlite3"):
            raise PatchError("Credential and database targets are not supported.")
    return names


def checked_update(root, patch_path, expected, apply=False):
    root = Path(root).expanduser().resolve(strict=True)
    if not root.is_dir() or root == Path(root.anchor):
        raise PatchError("An explicit project directory is required.")
    patch_path = Path(patch_path).expanduser().resolve(strict=True)
    if patch_path.stat().st_size > 2_000_000:
        raise PatchError("Patch exceeds the 2 MB limit.")
    payload = patch_path.read_bytes()
    try:
        names = _names(payload.decode("utf-8"))
    except UnicodeError:
        raise PatchError("Patch must be UTF-8 text.") from None
    if set(names) != set(expected) or not all(re.fullmatch(r"[a-f0-9]{64}", value) for value in expected.values()):
        raise PatchError("An exact preimage SHA256 is required for every target, and no others.")

    def verify():
        for name in names:
            path = root / name
            # Refuse links, including parent directory links, before reading/writing.
            for part in (path, *path.parents):
                if part == root:
                    break
                if part.is_symlink():
                    raise PatchError("Symbolic-link targets or parents are not supported.")
            if not path.is_file() or path.stat().st_nlink != 1 or path.resolve() == patch_path:
                raise PatchError("Targets must be existing, singly-linked regular files distinct from the patch.")
            if digest(path) != expected[name]:
                raise PatchError("Preimage changed; inspect the current diff and create a new patch.")

    verify()
    git_root = Path(_git(root, "rev-parse", "--show-toplevel").decode().strip()).resolve()
    prefix = root.relative_to(git_root).as_posix()
    directory = [] if prefix == "." else ["--directory=" + prefix]
    base = ["apply", "--recount", *directory]
    if _git(git_root, *base, "--summary", "-", input_data=payload).strip():
        raise PatchError("Structural file changes are not supported, including header-only deletion.")
    stats = _git(git_root, *base, "--numstat", "-z", "-", input_data=payload)
    actual = []
    for item in stats.split(b"\x00"):
        if not item:
            continue
        fields = item.decode("utf-8").split("\t")
        if len(fields) != 3 or fields[0] == "-" or fields[1] == "-":
            raise PatchError("Unrecognized or binary patch target.")
        actual.append(fields[2])
    wanted = sorted(name if prefix == "." else prefix + "/" + name for name in names)
    if sorted(actual) != wanted:
        raise PatchError("Git-resolved targets differ from the approved manifest.")
    _git(git_root, *base, "--check", "--whitespace=error-all", "-", input_data=payload)
    verify()
    if apply:
        _git(git_root, *base, "--whitespace=error-all", "-", input_data=payload)
    return {"schema_version": "node-ai-checked-patch-v1", "applied": apply,
            "patch_sha256": hashlib.sha256(payload).hexdigest(),
            "targets": [{"path": name, "before": expected[name], "after": digest(root / name)} for name in names],
            "proof_limit": "Exact targets, preimages and Git check; not an OS sandbox or concurrency lock. No approval is implied."}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--patch", required=True, type=Path)
    parser.add_argument("--expect", action="append", default=[], metavar="RELATIVE_PATH=SHA256")
    parser.add_argument("--apply", action="store_true", help="Apply after checks; requires separate authority")
    args = parser.parse_args(argv)
    try:
        expected = {}
        for item in args.expect:
            name, sep, value = item.partition("=")
            if not sep or name in expected:
                raise PatchError("Expected unique relative-path=SHA256 entries.")
            expected[name] = value
        receipt = checked_update(args.root, args.patch, expected, args.apply)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        print(json.dumps({"ok": False, "error": "PATCH_REFUSED", "message": "Patch or preimage validation failed; inspect exact targets, hashes and patch syntax."}))
        return 2
    print(json.dumps({"ok": True, **receipt}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
