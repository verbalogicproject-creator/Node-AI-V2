"""Reviewable workspace changes with crash reconciliation and content-addressed preimages."""

import base64
import json
import re
import sqlite3
import subprocess
from contextlib import closing
from difflib import SequenceMatcher, unified_diff
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from node_ai.os_harness import validate_safe_relative_file


def path_in(root, name):
    p = validate_safe_relative_file(root, name)
    if p == root or any(
        v.lower() in {".git", ".codex", ".agents"} for v in p.relative_to(root).parts
    ):
        raise ValueError("Protected workspace path")
    if p.exists() and not p.is_file():
        raise ValueError("Expected a regular file")
    return p


def snapshot(path):
    return path.read_bytes() if path.is_file() else None


def key(data):
    return sha256(data).hexdigest() if data is not None else None


def text(data):
    if data is None or b"\x00" in data:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeError:
        return None


def atomic(path, data):
    if data is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name("." + uuid4().hex + ".tmp")
    try:
        tmp.write_bytes(data)
        if path.is_file():
            tmp.chmod(path.stat().st_mode & 0o7777)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def plan(root, state, operations):
    root = Path(root).resolve()
    folder = Path(state) / "changes" / uuid4().hex
    folder.mkdir(parents=True)

    def store(data):
        h = key(data)
        if h:
            atomic(folder / h, data)
        return h

    items = []
    seen = set()
    for op in operations:
        name = op["path"]
        src = path_in(root, name)
        dest = path_in(root, op.get("to", name))
        kind = op.get("op", "write")
        if kind not in {"write", "delete", "rename"}:
            raise ValueError("Unknown change operation")
        if src in seen or dest in seen:
            raise ValueError("Overlapping file operations")
        seen.update([src, dest])
        before = snapshot(src)
        if kind == "rename" and (before is None or (src != dest and dest.exists())):
            raise ValueError("Rename requires a source and unused destination")
        if kind != "rename" and dest != src:
            raise ValueError("Only renames take a destination")
        if kind == "delete" and before is None:
            raise ValueError("Delete target missing")
        after = None if kind == "delete" else before
        if kind == "write":
            after = (
                base64.b64decode(op["base64"], validate=True)
                if "base64" in op
                else op["content"].encode("utf-8")
            )
            if (
                "base64" not in op
                and before
                and b"\r\n" in before
                and b"\n" not in before.replace(b"\r\n", b"")
            ):
                after = after.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        old, new = text(before), text(after)
        hunks = []
        if kind == "write" and old is not None and new is not None:
            a, b = old.splitlines(True), new.splitlines(True)
            for tag, i, j, k, l in SequenceMatcher(
                None, a, b, autojunk=False
            ).get_opcodes():
                if tag != "equal":
                    hunks.append([i, j, k, l])
        diff = (
            "".join(
                unified_diff(
                    (old or "").splitlines(True),
                    (new or "").splitlines(True),
                    fromfile=name,
                    tofile=op.get("to", name),
                )
            )
            if old is not None or new is not None
            else ""
        )
        items.append(
            {
                "op": kind,
                "path": name,
                "to": op.get("to", name),
                "before": store(before),
                "after": store(after),
                "old_bytes": len(before or b""),
                "new_bytes": len(after or b""),
                "hunks": hunks,
                "diff": diff,
            }
        )
    record = {
        "id": folder.name,
        "root": str(root),
        "status": "proposed",
        "items": items,
    }
    atomic(folder / "record.json", json.dumps(record).encode())
    return record


def selected_content(item, chosen, before, after):
    if (
        not item["hunks"]
        or not chosen
        or not set(chosen) <= set(range(len(item["hunks"])))
    ):
        raise ValueError("Invalid hunk selection")
    lines = before.decode().splitlines(True)
    new = after.decode().splitlines(True)
    for n in sorted(set(chosen), reverse=True):
        x, y, k, l = item["hunks"][n]
        lines[x:y] = new[k:l]
    return "".join(lines).encode()


def change(state, identifier, action, selection=None):
    if action not in {"show", "apply", "undo"}:
        raise ValueError("Unknown change action")
    if not re.fullmatch("[a-f0-9]{32}", identifier):
        raise ValueError("Invalid change ID")
    folder = Path(state) / "changes" / identifier
    journal = folder / "record.json"
    if not journal.is_file():
        raise ValueError("Unknown change ID")
    if action == "show":
        return json.loads(journal.read_text(encoding="utf-8"))
    with closing(sqlite3.connect(folder.parent / "lock.db", timeout=10)) as lock:
        lock.execute("BEGIN IMMEDIATE")
        rec = json.loads(journal.read_text(encoding="utf-8"))
        if selection is not None:
            if not isinstance(selection, dict) or not set(selection) <= {
                str(i) for i in range(len(rec["items"]))
            }:
                raise ValueError("Invalid file selection")
            if any(
                v is not None
                and (not isinstance(v, list) or any(type(n) is not int for n in v))
                for v in selection.values()
            ):
                raise ValueError("Expected null or a list of hunk indices")

        def save():
            atomic(journal, json.dumps(rec).encode())

        def blob(h):
            if h is None:
                return None
            if not re.fullmatch("[0-9a-f]{64}", h):
                raise ValueError("Invalid patch blob digest")
            data = (folder / h).read_bytes()
            if key(data) != h:
                raise ValueError("Patch content digest mismatch")
            return data

        root = Path(rec["root"])
        undo = action == "undo"
        progress = "undoing" if undo else "applying"
        final = "undone" if undo else "applied"
        if rec["status"] == final:
            return rec
        if rec["status"] not in (progress, "applied" if undo else "proposed"):
            raise ValueError("Change cannot transition from " + rec["status"])
        if rec["status"] != progress:
            transitions = []
            for i, item in enumerate(rec["items"]):
                if undo and not item.get("accepted"):
                    continue
                if not undo and selection is not None and str(i) not in selection:
                    continue
                a, b = item["before"], item["after"]
                src, dst = item["path"], item["to"]
                if not undo:
                    chosen = selection.get(str(i)) if selection else None
                    if isinstance(chosen, list):
                        data = selected_content(item, chosen, blob(a), blob(b))
                        b = key(data)
                        atomic(folder / b, data)
                    item["accepted"] = True
                    item["applied_hash"] = b
                else:
                    a, b = item["applied_hash"], a
                    src, dst = dst, src
                path = path_in(root, src)
                current = snapshot(path)
                if key(current) != a:
                    if (
                        undo
                        and item["op"] == "write"
                        and all(
                            text(v) is not None for v in (current, blob(a), blob(b))
                        )
                    ):
                        with TemporaryDirectory(dir=folder) as temp:
                            paths = [
                                Path(temp) / n for n in ("current", "base", "restore")
                            ]
                            for p, data in zip(paths, (current, blob(a), blob(b))):
                                p.write_bytes(data)
                            merge = subprocess.run(
                                ["git", "merge-file", "-p", *map(str, paths)],
                                check=False,
                                capture_output=True,
                            )
                            if merge.returncode:
                                raise ValueError(
                                    "Overlapping edits during undo: " + src
                                )
                            b = key(merge.stdout)
                            atomic(folder / b, merge.stdout)
                            a = key(current)
                    else:
                        raise ValueError("File changed since review: " + src)
                if src != dst:
                    dest = path_in(root, dst)
                    if path == dest:
                        tmp = str(Path(src).with_name(".node-ai-" + identifier))
                        if path_in(root, tmp).exists():
                            raise ValueError("Rename temporary path exists")
                        transitions.extend(
                            [
                                [tmp, None, a],
                                [src, a, None],
                                [dst, None, b],
                                [tmp, a, None],
                            ]
                        )
                    else:
                        if dest.exists():
                            raise ValueError("Rename destination exists")
                        transitions.extend([[dst, None, b], [src, a, None]])
                else:
                    transitions.append([src, a, b])
            rec.update(status=progress, transitions=transitions, cursor=0)
            save()
        while rec["cursor"] < len(rec["transitions"]):
            name, old, new = rec["transitions"][rec["cursor"]]
            p = path_in(root, name)
            actual = key(snapshot(p))
            if actual != new:
                if actual != old:
                    raise ValueError("Concurrent edit: " + name)
                atomic(p, blob(new))
            rec["cursor"] += 1
            save()
        rec["status"] = final
        save()
        return rec
