"""Review and traverse a single directed bridge between revision-bound graph nodes."""
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

from repl.graph_access import open_graph_connection
from repl.state_safety import assert_safe_state_target


def digest(path):
    h = sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1048576), b""):
            h.update(chunk)
    return h.hexdigest()


def revisions(paths):
    result = {}
    for p in paths:
        if Path(str(p) + "-wal").exists():
            raise ValueError("Checkpoint the graph before reviewing its revision")
        result[p.name] = digest(p)
    return result


def candidates(state, root):
    for file in sorted((Path(state) / "proposals").glob("bridges_*.json")):
        data = json.loads(file.read_text(encoding="utf-8"))
        if data.get("graph_root") != str(root) or not data.get("revisions"):
            continue
        for edge in data["proposals"]:
            item = {**edge, "revisions": data["revisions"]}
            key = sha256(json.dumps(item, sort_keys=True).encode()).hexdigest()[:20]
            yield key, item


def review(action, key, root, state):
    root = Path(root).resolve()
    db = Path(state) / "bridge_reviews.db"
    items = dict(candidates(state, root))
    if key and key not in items:
        raise ValueError("Unknown bridge ID")
    decisions = {}
    if db.exists():
        with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
            decisions = dict(conn.execute("SELECT id, decision FROM reviews WHERE root=?", (str(root),)))
    if action in {"accept", "reject"}:
        if not key:
            raise ValueError("A bridge ID is required")
        edge = items[key]
        if action == "accept":
            for side in ("from", "to"):
                p = (root / edge[side + "_kg"]).resolve()
                if p.parent != root or revisions([p])[p.name] != edge["revisions"].get(p.name):
                    raise ValueError("Graph revision changed")
                with closing(open_graph_connection(p)) as source:
                    if not source.execute("SELECT 1 FROM nodes WHERE id=?", (edge[side + "_id"],)).fetchone():
                        raise ValueError("Missing bridge endpoint")
        assert_safe_state_target(db, [root / name for name in edge["revisions"]])
        with closing(sqlite3.connect(db)) as conn, conn:
            conn.execute("CREATE TABLE IF NOT EXISTS reviews(root TEXT, id TEXT, decision TEXT, PRIMARY KEY(root,id))")
            conn.execute("INSERT OR REPLACE INTO reviews VALUES (?,?,?)", (str(root), key, action))
        decisions[key] = action
    if action == "show" and not key:
        raise ValueError("A bridge ID is required")
    selected = [key] if key else sorted(items)
    result = []
    current = {}
    for k in selected:
        item = items[k]
        stale = False
        for name, expected in item["revisions"].items():
            p = (root / name).resolve()
            if p.parent != root or not p.is_file() or Path(str(p) + "-wal").exists():
                stale = True
                continue
            if name not in current:
                current[name] = digest(p)
            stale |= current[name] != expected
        result.append({"id": k, **item, "decision": decisions.get(k, "pending"), "stale": stale})
    return result


def lookup(hits, root, state):
    root = Path(root).resolve()
    if not (Path(state) / "bridge_reviews.db").is_file():
        return []
    seeds = {(h["source_kg"], str(h["id"])) for h in hits}
    rows = []
    for edge in review("list", None, root, state):
        if edge["stale"] or edge["decision"] != "accept" or (edge["from_kg"], str(edge["from_id"])) not in seeds:
            continue
        with closing(open_graph_connection(root / edge["to_kg"])) as source:
            row = source.execute("SELECT name, description FROM nodes WHERE id=?", (edge["to_id"],)).fetchone()
        if row:
            rows.append({**edge, "target_name": row[0], "target_excerpt": str(row[1] or "")[:450]})
        if len(rows) >= 25:
            break
    return rows
