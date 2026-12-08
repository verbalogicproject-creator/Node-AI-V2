"""Stage-2 isolated, user-auditable memory store (`state_dir/memory.db`).

Strict safety invariants:
- Never writes to or aliases any source KG database (checked via `assert_safe_state_target`).
- Read-only commands (`status`, `inspect`, `recall`) never create `memory.db` if absent.
- Only explicit user mutations (`record`, `forget`) create/modify `state_dir/memory.db`.
"""
from __future__ import annotations

from contextlib import closing
from pathlib import Path
import sqlite3
import time
from typing import Any, Dict, List, Optional

from node_ai_runtime import state_dir as default_state_dir
from repl.state_safety import assert_safe_state_target
from .contracts import ServiceError

SCHEMA_VERSION = "node-ai-memory-v1"

_DDL = """
CREATE TABLE IF NOT EXISTS memories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT NOT NULL,
    value TEXT NOT NULL,
    tags TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_memories_key ON memories(key);
"""


def memory_db_path(state_root: str | Path | None = None, *, protected_sources: Optional[List[str | Path]] = None) -> Path:
    base = Path(state_root).expanduser().resolve() if state_root else default_state_dir()
    target = base / "memory.db"
    assert_safe_state_target(target, protected_sources or [])
    return target


def status(state_root: str | Path | None = None, *, protected_sources: Optional[List[str | Path]] = None) -> Dict[str, Any]:
    path = memory_db_path(state_root, protected_sources=protected_sources)
    if not path.is_file():
        return {
            "schema_version": SCHEMA_VERSION,
            "path": str(path),
            "exists": False,
            "entry_count": 0,
            "isolated_from_source_kgs": True,
        }
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as conn:
        count = int(conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0])
    return {
        "schema_version": SCHEMA_VERSION,
        "path": str(path),
        "exists": True,
        "entry_count": count,
        "isolated_from_source_kgs": True,
    }


def record(
    key: str,
    value: str,
    *,
    tags: str = "",
    state_root: str | Path | None = None,
    protected_sources: Optional[List[str | Path]] = None,
) -> Dict[str, Any]:
    clean_key = (key or "").strip()
    clean_val = (value or "").strip()
    if not clean_key or not clean_val:
        raise ServiceError("INVALID_ARGUMENT", "memory record requires non-empty --key and --value.", 2)
    path = memory_db_path(state_root, protected_sources=protected_sources)
    path.parent.mkdir(parents=True, exist_ok=True)
    now = time.time()
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.executescript(_DDL)
        cur = conn.execute(
            "INSERT INTO memories (key, value, tags, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            (clean_key[:200], clean_val[:4000], (tags or "").strip()[:300], now, now),
        )
        entry_id = int(cur.lastrowid)
    return {
        "schema_version": SCHEMA_VERSION,
        "recorded": True,
        "id": entry_id,
        "key": clean_key[:200],
        "tags": (tags or "").strip()[:300],
        "path": str(path),
    }


def inspect_entries(
    *,
    limit: int = 20,
    state_root: str | Path | None = None,
    protected_sources: Optional[List[str | Path]] = None,
) -> Dict[str, Any]:
    bounded = max(1, min(int(limit), 100))
    path = memory_db_path(state_root, protected_sources=protected_sources)
    if not path.is_file():
        return {"schema_version": SCHEMA_VERSION, "path": str(path), "entries": []}
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT id, key, value, tags, created_at, updated_at FROM memories ORDER BY id DESC LIMIT ?",
            (bounded,),
        ).fetchall()
    return {
        "schema_version": SCHEMA_VERSION,
        "path": str(path),
        "entries": [dict(r) for r in rows],
    }


def recall(
    query: str,
    *,
    limit: int = 10,
    state_root: str | Path | None = None,
    protected_sources: Optional[List[str | Path]] = None,
) -> Dict[str, Any]:
    clean = (query or "").strip()
    if not clean:
        raise ServiceError("INVALID_ARGUMENT", "memory recall requires a non-empty query.", 2)
    bounded = max(1, min(int(limit), 50))
    path = memory_db_path(state_root, protected_sources=protected_sources)
    if not path.is_file():
        return {"schema_version": SCHEMA_VERSION, "query": clean, "matches": []}
    terms = [t for t in clean.lower().split()[:8] if t]
    clauses = " OR ".join("(lower(key) LIKE ? OR lower(value) LIKE ? OR lower(tags) LIKE ?)" for _ in terms)
    params = [v for t in terms for v in (f"%{t}%", f"%{t}%", f"%{t}%")]
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            f"SELECT id, key, value, tags, created_at, updated_at FROM memories "
            f"WHERE {clauses} ORDER BY updated_at DESC LIMIT ?",
            (*params, bounded),
        ).fetchall()
    return {
        "schema_version": SCHEMA_VERSION,
        "query": clean,
        "matches": [dict(r) for r in rows],
    }


def forget(
    entry_id: int,
    *,
    state_root: str | Path | None = None,
    protected_sources: Optional[List[str | Path]] = None,
) -> Dict[str, Any]:
    path = memory_db_path(state_root, protected_sources=protected_sources)
    if not path.is_file():
        return {"schema_version": SCHEMA_VERSION, "deleted": False, "id": int(entry_id)}
    with closing(sqlite3.connect(path)) as conn, conn:
        cur = conn.execute("DELETE FROM memories WHERE id = ?", (int(entry_id),))
        deleted = cur.rowcount > 0
    return {"schema_version": SCHEMA_VERSION, "deleted": deleted, "id": int(entry_id)}
