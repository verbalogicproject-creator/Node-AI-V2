"""Interactive evidence selection shared by previews and submitted user messages."""
from contextlib import closing
from hashlib import sha256
import sqlite3
import json
from pathlib import Path

from node_ai.bridges import digest
from node_ai.os_harness import OS_SYSTEM_PROMPT, responses_tool_schemas


class WorkingContext:
    def __init__(self):
        self.items = {}
        self.pins = set()
        self.dropped = set()

    def add(self, key, text, reason, *, path=None, file_hash=None):
        revision = sha256(text.encode()).hexdigest()
        self.items[key] = {"id": key, "text": text, "reason": reason, "revision": revision,
                           "path": str(path) if path else None}

        if path and Path(path).is_file():
            self.items[key]["file_hash"] = file_hash or digest(Path(path))

    def replace_plan_evidence(self, brief, workspace):
        previous = {k for k,v in self.items.items() if v["reason"] in {"KG retrieval", "workspace Atlas", "project memory"}}
        for key in previous:
            del self.items[key]
        for hit in brief["kg_hits"]:
            self.add("kg:" + str(hit["id"]), json.dumps(hit, ensure_ascii=False), "KG retrieval", path=brief["kg_path"], file_hash=brief["kg_revision"])
        for index, item in enumerate(brief["atlas_items"], 1):
            path = Path(workspace) / item.get("path", "")
            self.add(f"atlas:{index}", item["excerpt"], "workspace Atlas", path=path if path.resolve().is_relative_to(Path(workspace).resolve()) and path.is_file() else None)
        for mem in brief["memories"]:
            self.add("memory:" + str(mem["id"]), mem["value"], "project memory")
        self.pins.intersection_update(self.items)
        self.dropped.intersection_update(self.items)

    def preview(self, session, request=""):
        model = session.llm
        from node_ai.runtime_registry import LANES
        declared = next((e.serving.ctx_per_slot for lane in LANES for e in lane.endpoints
                         if e.alias == getattr(model, "MODEL", None) and e.serving), None)
        window = getattr(model, "context_window", None) or declared or 8192
        history = json.dumps(session.messages[1:], ensure_ascii=False)
        overhead = {"instructions": estimate(OS_SYSTEM_PROMPT), "history": estimate(history),
                    "request": estimate(request), "tools": estimate(json.dumps(responses_tool_schemas()))}
        budget = max(0, int(window) - sum(overhead.values()) - 1024)
        revisions = {}
        def current(path):
            if path not in revisions:
                file = Path(path)
                revisions[path] = digest(file) if file.is_file() else None
            return revisions[path]
        selected, omitted = [], []
        for key in sorted(self.items, key=lambda k: (k not in self.pins, k)):
            item = self.items[key]
            text = item["text"]
            cost = estimate(key + "\n" + text)
            reason = None
            if any(current(path) != revision
                   for path, revision in item.get("dependencies", {}).items()):
                reason = "source changed"
            elif key in self.dropped:
                reason = "dropped"
            elif item["path"] and current(item["path"]) != item.get("file_hash"):
                reason = "source changed"
            elif cost > budget:
                reason = "budget"
            if reason:
                omitted.append({"id": key, "reason": reason})
            else:
                selected.append({**item, "estimated_tokens": cost})
                budget -= cost
        return {"selected": selected, "omitted": omitted, "overhead": overhead, "window_estimate": window,
                "provider_managed_history": bool(session.last_response_id)}

    def compose(self, session, request):
        preview = self.preview(session, request)
        if any(o["id"] in self.pins for o in preview["omitted"]):
            raise ValueError("Pinned evidence is stale or exceeds the estimated budget. Review /context show.")
        self.last_selection = preview
        evidence = "\n".join(f"[{item['id']}] {item['text']}" for item in preview["selected"])
        return request + "\n\nWorkspace evidence:\n" + evidence if evidence else request


def estimate(text):
    return (len(text.encode()) + 3) // 4


def working_set(repl):
    workspace = Path(getattr(repl, "workspace_root", Path.cwd())).resolve()
    identity = (str(workspace), str(Path(repl.config.db_path).resolve()))
    store = Path(repl.config.state_dir).resolve() / "workspace-context.sqlite3"
    raw = None
    if store.is_file():
        with closing(sqlite3.connect(store.as_uri()+"?mode=ro",uri=True)) as db:
            row = db.execute("SELECT payload FROM contexts WHERE workspace=? AND graph=?",identity).fetchone()
            raw = row[0] if row else None
    if (getattr(repl,"_context_identity",None) != (store,identity)
            or getattr(repl,"_context_saved",None) != raw):
        ctx = WorkingContext()
        if raw:
            payload = json.loads(raw)
            ctx.items = payload["items"]
            ctx.pins = set(payload["pins"])
            ctx.dropped = set(payload["dropped"])
        repl._working_context = ctx
        repl._context_identity = (store,identity)
        repl._context_saved = raw
    return repl._working_context


def persist(repl):
    store, identity = repl._context_identity
    store.parent.mkdir(parents=True, exist_ok=True)
    ctx = repl._working_context
    raw = json.dumps({"items":ctx.items,"pins":sorted(ctx.pins),"dropped":sorted(ctx.dropped)},sort_keys=True)
    with closing(sqlite3.connect(store)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS contexts(workspace TEXT,graph TEXT,payload TEXT NOT NULL,PRIMARY KEY(workspace,graph))")
        row = db.execute("SELECT payload FROM contexts WHERE workspace=? AND graph=?",identity).fetchone()
        if (row[0] if row else None) != repl._context_saved:
            repl._context_identity = None
            raise ValueError("Workspace evidence changed in another session. Retry this selection.")
        db.execute("INSERT OR REPLACE INTO contexts VALUES(?,?,?)",(*identity,raw))
    repl._context_saved = raw


def command(repl, cmd, rest):
    from node_ai.impact import query
    workspace = Path(getattr(repl, "workspace_root", Path.cwd())).resolve()
    ctx = working_set(repl)
    if cmd == "/impact":
        result = query(rest, workspace, repl.config.state_dir)
        if len(result["matches"]) == 1:
            key = "impact:" + result["matches"][0]
            ctx.add(key, json.dumps(result, ensure_ascii=False), "impact query")
            paths = {loc["file"] for route in result["paths"] for loc in route}
            paths.add(result["definition"]["file"])
            ctx.items[key]["dependencies"] = {str(workspace / p): sha256((workspace / p).read_bytes()).hexdigest() for p in paths}
            persist(repl)
            repl.console.print(key)
        repl.console.print_json(data=result)
        return
    action, _, key = rest.partition(" ")
    if action == "file":
        from node_ai.os_harness import validate_safe_relative_file
        path = validate_safe_relative_file(workspace, key.strip('"'))
        with path.open("r", encoding="utf-8") as stream:
            excerpt = stream.read(4096)
        ctx.add("file:" + path.relative_to(workspace).as_posix(), excerpt, "selected workspace file", path=path)
    elif action in {"pin", "drop"}:
        if key not in ctx.items:
            raise ValueError("Unknown context ID")
        ctx.pins.discard(key)
        ctx.dropped.discard(key)
        (ctx.pins if action == "pin" else ctx.dropped).add(key)
    elif action == "clear":
        repl._working_context = WorkingContext()
        persist(repl)
        return
    elif action not in {"", "show"}:
        raise ValueError("Use /context show [request], file <path>, pin <id>, drop <id>, or clear")
    if action in {"file","pin","drop"}:
        persist(repl)
    repl.console.print_json(data=ctx.preview(repl._get_or_create_os_session(), key if action == "show" else ""))
