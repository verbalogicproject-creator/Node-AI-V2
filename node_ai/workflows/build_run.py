"""Durable, revision-bound workflow execution, with approval at each protected effect."""
from contextlib import closing, contextmanager
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
from uuid import uuid4

from node_ai import memory_store
from node_ai.contracts import ServiceError
from node_ai.os_harness import OSHarnessContext, OSHarnessSession, validate_safe_relative_file
from node_ai.workflows.frontend_gate import run_frontend_gate


STEP_PROMPT = """
End with a fenced node-ai-steps block containing a JSON array in execution order.
Each item has instruction (string), outputs (relative file paths), and checks
(exact shell verification commands to run from the output directory).
Each step depends on preceding steps. Include all required checks.
"""


def steps(plan):
    match = re.search(r"```node-ai-steps\s*\n(.*?)\n```", plan, re.S)
    if not match:
        return [{"id": 1, "instruction": plan, "outputs": [], "checks": []}]
    items = json.loads(match[1])
    if not isinstance(items, list) or not items:
        raise ValueError("Empty build step list")
    for index, item in enumerate(items, 1):
        if not isinstance(item, dict) or not isinstance(item.get("instruction"), str) or not item["instruction"].strip():
            raise ValueError("Invalid step instruction")
        for field in ("outputs", "checks"):
            if not isinstance(item.get(field), list) or not all(isinstance(s, str) and s.strip() for s in item[field]):
                raise ValueError("Invalid step " + field)
        item["id"] = index
    return items


def fingerprint(path):
    return sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def save(folder, record):
    tmp = folder / "record.tmp"
    tmp.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(folder / "record.json")


@contextmanager
def lock(folder):
    with closing(sqlite3.connect(folder / "lock.db", timeout=0)) as conn:
        try:
            conn.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            raise ValueError("Another executor holds this run") from exc
        yield


def build(runner, output_dir, approval_callback, on_trace, kind, *, existing=None):
    cfg = runner.config
    target = Path(output_dir).resolve()
    plan = runner.state.plan_markdown
    run_id = existing or uuid4().hex
    folder = cfg.state_dir / "runs" / run_id
    folder.mkdir(parents=True, exist_ok=bool(existing))
    with lock(folder):
        if existing:
            record = json.loads((folder / "record.json").read_text(encoding="utf-8"))
        else:
            record = {"id": run_id, "kind": kind, "target": str(target), "plan": plan,
                      "revision": sha256(plan.encode()).hexdigest(), "config": {k: str(v) if isinstance(v, Path) else v for k,v in asdict(cfg).items()},
                      "steps": steps(plan), "done": {}, "pending": None, "trace": [], "status": "started"}
            evidence = getattr(getattr(runner,"working_context",None),"last_selection",{})
            record["evidence"] = [{k:item.get(k) for k in ("id","path","revision","reason")} for item in evidence.get("selected",[])]
            save(folder, record)
        if runner.console is not None:
            runner.console.print(f"Build run {run_id}. Resume with /{kind} resume {run_id}")
        if record["revision"] != sha256(plan.encode()).hexdigest():
            raise ValueError("Approved plan revision changed")
        hashes = {}
        owners = {}
        for step in record["steps"]:
            key = str(step["id"])
            outputs = dict(record.get("effects", {}).get(key, {}))
            outputs.update(record["done"].get(key, {}))
            hashes.update(outputs)
            owners.update({path: step["id"] for path in outputs})
        pending = record.get("pending")
        if pending and pending["tool"] == "scaffold_write_files":
            hashes.update({p: h for p, h in pending["expected"].items() if fingerprint(Path(p)) == h})
        changed = [p for p, h in hashes.items() if fingerprint(Path(p)) != h]
        if pending and pending["tool"] == "scaffold_write_files":
            reconciled = [p for p,h in pending["expected"].items() if fingerprint(Path(p)) == h]
            if reconciled:
                record.setdefault("effects", {}).setdefault(pending["step"], {}).update({p: pending["expected"][p] for p in reconciled})
                record["trace"].append({"step": pending["step"], "tool": pending["tool"], "status": "ok",
                                        "files": reconciled, "summary": "Reconciled interrupted write"})
            if len(reconciled) == len(pending["expected"]):
                record["pending"] = pending = None
                save(folder, record)
        if changed or pending:
            reason = "Changed outputs: " + ", ".join(changed) if changed else "Interrupted action: " + pending["tool"]
            if not approval_callback or not approval_callback("resume", reason + ". Reconcile and retry incomplete work?", {}):
                raise ValueError("Resume cancelled")
            if changed:
                invalid = min(owners[p] for p in changed)
                record["done"] = {n:v for n,v in record["done"].items() if int(n) < invalid}
            record["pending"] = None
            save(folder, record)
        gate = {}
        answer = ""
        for step in record["steps"]:
            key = str(step["id"])
            if key in record["done"]:
                continue
            from node_ai.run_inspector import pending
            stop = False
            for name, command in pending(folder, record):
                record.setdefault("received", []).append(name)
                if command["action"] == "cancel":
                    stop = True
                else:
                    record.setdefault("corrections", []).append(command["message"])
            if stop:
                record["status"] = "interrupted"
                save(folder, record)
                break
            save(folder, record)
            expected = [validate_safe_relative_file(target, p) for p in step["outputs"]]
            previous = [e for e in record["trace"] if e["step"] == key]
            verified_files = {p: h for p,h in record.get("effects", {}).get(key, {}).items()
                              if fingerprint(Path(p)) == h}
            start = len(record["trace"])
            def approve(name, preview, args):
                decision = approval_callback(name, preview, args) if approval_callback else False
                if not decision:
                    return False
                intent = {"tool": name, "step": key, "expected": {}}
                if name == "scaffold_write_files":
                    for idx, item in enumerate(args["files"]):
                        if isinstance(decision, dict) and str(idx) not in decision:
                            continue
                        path = validate_safe_relative_file(target, item["path"])
                        expected_hash = sha256(item["content"].encode()).hexdigest()
                        if "proposal" in args:
                            proposal = args["proposal"]
                            entry = proposal["items"][idx]
                            expected_hash = entry["after"]
                            chosen = decision.get(str(idx)) if isinstance(decision,dict) else None
                            if chosen is not None:
                                from node_ai.changes import selected_content
                                blobs = cfg.state_dir / "changes" / proposal["id"]
                                data = selected_content(entry, chosen, (blobs/entry["before"]).read_bytes(),
                                                        (blobs/entry["after"]).read_bytes())
                                expected_hash = sha256(data).hexdigest()
                        intent["expected"][str(path)] = expected_hash
                if name == "run_shell_command":
                    intent["command"] = args["command"]
                record["pending"] = intent
                save(folder, record)
                return decision
            def trace(entry):
                if entry.get("exit_code") not in {None, 0}:
                    from node_ai.bridges import lookup
                    cited = re.findall(r"\[evidence:kg:([^\]]+)\]", step["instruction"])
                    if cited:
                        hits = [{"source_kg":cfg.kg_path.name,"id":node} for node in cited]
                        entry = {**entry,"reviewed_bridges":lookup(hits,cfg.kg_path.parent,cfg.state_dir)}
                record["trace"].append({**entry, "step": key})
                effects = record.setdefault("effects", {}).setdefault(key, {})
                for p in entry.get("files", []):
                    effects[p] = fingerprint(Path(p))
                if record["pending"] and entry["tool"] == record["pending"]["tool"]:
                    record["pending"] = None
                save(folder, record)
                if on_trace:
                    on_trace(entry)
            ctx = OSHarnessContext(cfg.kg_path, cfg.state_dir, cfg.kg_path.parent, cfg.workspace_root,
                                   approval_callback=approve, build_root=target,
                                   cancelled=lambda: any(c["action"] == "cancel" for _,c in pending(folder,record)),
                                   on_output=(lambda t: runner.console.print(t, end="", markup=False, highlight=False)) if runner.console else None)
            session = OSHarnessSession(runner._get_builder_llm(), ctx, on_trace=trace, tool_reasoning_effort=cfg.builder_effort)
            prompt = (f"Approved plan for {target}:\n{plan}\nExecute ONLY step {key}: {json.dumps(step)}. "
                      "Use scaffold_write_files for writes and run_shell_command for the specified checks.")
            if record.get("corrections"):
                prompt += "\nUser corrections in order: " + json.dumps(record["corrections"])
            if previous:
                prompt += "\nPreviously recorded effects for this step: " + json.dumps(previous)
                prompt += "\nVerified files already present: " + json.dumps(verified_files)
            try:
                turn = session.run_turn(prompt)
            except KeyboardInterrupt:
                record["status"] = "interrupted"
                save(folder, record)
                raise
            except (ServiceError, OSError, ValueError, RuntimeError) as exc:
                record["status"] = "interrupted"
                answer = f"Builder stopped ({type(exc).__name__})."
                break
            cancellations = [n for n,c in pending(folder,record) if c["action"] == "cancel"]
            if cancellations:
                record.setdefault("received", []).extend(cancellations)
                record["status"] = "interrupted"
                answer = "Cancelled by user."
                break
            if step is record["steps"][-1] and any(c["action"] == "steer" for _,c in pending(folder,record)):
                record["status"] = "interrupted"
                answer = "A correction arrived during the final step. Resume this run to apply it."
                break
            answer = turn.answer
            events = record["trace"][start:]
            files = [Path(p) for p in verified_files] + [Path(p) for e in events for p in e.get("files", [])]
            checks = {e.get("command") for e in events if e.get("exit_code") == 0}
            status = "verified"
            if any(e["status"] == "denied" for e in events):
                status = "denied"
            elif any(e["status"] == "error" for e in events) or turn.exhausted:
                status = "failed"
            elif not all(p.is_file() for p in expected) or not set(step["checks"]) <= checks:
                status = "partial"
            elif not files and not checks:
                status = "unverified"
            elif not step["checks"] and not expected and kind != "design":
                status = "unverified"
            record["status"] = status
            if status != "verified":
                break
            record["done"][key] = {str(p): fingerprint(p) for p in set(expected + files)}
            save(folder, record)
        if kind == "design":
            gate = run_frontend_gate(target) if target.exists() else {}
            if record["status"] == "verified" and not (gate.get("ok") and gate.get("files_scanned")):
                record["status"] = "failed"
                record["done"].pop(str(record["steps"][-1]["id"]), None)
            elif len(record["done"]) == len(record["steps"]) and gate.get("ok") and gate.get("files_scanned"):
                record["status"] = "verified"
        if record["status"] == "verified" and not record.get("memory_saved"):
            memory_store.record(f"build_{run_id}", f"Verified {cfg.idea} in {target.name}", category="constraint",
                                project=target.name, state_root=cfg.state_dir)
            record["memory_saved"] = True
        save(folder, record)
        return {"run_id":run_id, "status":record["status"], "output_dir":str(target), "builder_model":cfg.builder_model,
                "builder_effort":cfg.builder_effort, "answer":f"{answer}\n\nBuild outcome: {record['status']} (run {run_id})",
                "trace":record["trace"], "gate":gate}


def resume(repl, kind, run_id):
    from .design_interview import DesignInterviewConfig, DesignInterviewRunner
    from .plan_workflow import GeneralPlanRunner
    if not re.fullmatch(r"[a-f0-9]{32}", run_id):
        raise ValueError("Expected a run ID")
    state = Path(repl.config.state_dir)
    record = json.loads((state / "runs" / run_id / "record.json").read_text(encoding="utf-8"))
    if record["kind"] != kind:
        raise ValueError("Use the workflow that created this run")
    config = dict(record["config"])
    for key in ("state_dir", "kg_path", "workspace_root", "output_dir"):
        if config.get(key):
            config[key] = Path(config[key])
    cfg = DesignInterviewConfig(**config)
    if cfg.state_dir.resolve() != state.resolve():
        raise ValueError("Run state directory changed")
    runner = (GeneralPlanRunner if kind == "plan" else DesignInterviewRunner)(cfg)
    runner.state.plan_markdown = record["plan"]
    result = build(runner, record["target"], repl._build_os_context().approval_callback,
                   repl._print_os_trace, kind, existing=run_id)
    repl.console.print(result["answer"])
