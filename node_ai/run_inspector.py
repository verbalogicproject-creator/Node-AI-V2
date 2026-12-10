"""Inspect durable build and patch journals and steer work at step boundaries."""

import json
import re
from pathlib import Path
from time import time_ns
from uuid import uuid4

from .changes import atomic
from .workflows.build_run import fingerprint


def folder_for(state, identifier):
    if not re.fullmatch(r"[a-f0-9]{32}", identifier):
        raise ValueError("Expected a build run ID")
    folder = Path(state) / "runs" / identifier
    if not (folder / "record.json").is_file():
        raise ValueError("Unknown build run")
    return folder


def control(state, identifier, action, message):
    folder = folder_for(state, identifier)
    if action == "steer" and not message.strip():
        raise ValueError("Supply a correction for the builder")
    record = json.loads((folder / "record.json").read_text(encoding="utf-8"))
    if record["status"] == "verified" and len(record["done"]) == len(record["steps"]):
        raise ValueError("This build has finished")
    target = folder / "control" / f"{time_ns()}-{uuid4().hex}.json"
    atomic(target, json.dumps({"action": action, "message": message}).encode())
    return {"run": identifier, "action": action, "status": "queued"}


def pending(folder, record):
    for path in sorted((folder / "control").glob("*.json")):
        if path.name not in record.get("received", []):
            yield path.name, json.loads(path.read_text(encoding="utf-8"))


def timeline(state, identifier="", workspace=None):
    state = Path(state)
    paths = (
        [folder_for(state, identifier) / "record.json"]
        if identifier
        else sorted(
            (state / "runs").glob("*/record.json"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
    )
    runs = []
    for path in paths:
        r = json.loads(path.read_text(encoding="utf-8"))
        if workspace and Path(r["target"]).resolve() != workspace:
            continue
        row = {k: r[k] for k in ("id", "kind", "target", "status")}
        row.update(
            goal=r.get("config", {}).get("idea"),
            completed=len(r["done"]),
            steps=len(r["steps"]),
            next_step=next(
                (s for s in r["steps"] if str(s["id"]) not in r["done"]), None
            ),
        )
        if (
            identifier
            or workspace
            or r["status"] in {"failed", "interrupted", "partial"}
        ):
            row.update(
                events=r["trace"],
                evidence=r.get("evidence", []),
                corrections=r.get("corrections", []),
                pending=r["pending"],
            )
            outputs = {}
            for hashes in r["done"].values():
                outputs.update(hashes)
            row["externally_changed"] = [
                name
                for name, value in outputs.items()
                if fingerprint(Path(name)) != value
            ]
        runs.append(row)
    result = {"runs": runs}
    if workspace:
        result["workspace"] = str(workspace)
        changes = (
            json.loads(p.read_text(encoding="utf-8"))
            for p in (state / "changes").glob("*/record.json")
        )
        result["changes"] = [
            {k: r[k] for k in ("id", "status")}
            for r in changes
            if Path(r["root"]) == workspace
        ]
    return result


def display(console, result):
    if not result["runs"]:
        console.print("No recorded build runs.")
        return
    for run in result["runs"]:
        console.print(
            f"{run['status']}  {run['completed']}/{run['steps']} steps  {run['goal'] or run['target']}",
            markup=False,
        )
        console.print(f"  /timeline {run['id']}", style="dim", markup=False)
        for event in run.get("events", []):
            for link in event.get("reviewed_bridges", []):
                console.print(
                    f"  {link['from_kg']} {link['from_id']} -> {link['to_kg']} {link['target_name']}",
                    markup=False,
                )
            console.print(
                f"  {event['step']}  {event['status']}  {event.get('command') or event['tool']}  {event.get('summary', '')}",
                markup=False,
            )
            if event.get("exit_code") not in (0, None):
                console.print(
                    event.get("stderr") or event.get("stdout") or "", markup=False
                )
            if event.get("log_dir"):
                console.print(event["log_dir"], style="dim", markup=False)
