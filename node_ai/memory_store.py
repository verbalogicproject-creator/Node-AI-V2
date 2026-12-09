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

VALID_CATEGORIES = frozenset({"note", "lesson", "constraint", "token", "rejection"})
_FORBIDDEN_CATEGORIES = frozenset({"template", "layout", "generated_html"})
_HTML_BLOB_MARKERS = ("<!doctype", "<html", "<section", "<style", "<div class=")

_DDL = """
CREATE TABLE IF NOT EXISTS memories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT NOT NULL,
    value TEXT NOT NULL,
    tags TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT 'note',
    project TEXT NOT NULL DEFAULT '',
    confidence REAL NOT NULL DEFAULT 1.0,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_memories_key ON memories(key);
"""


def _ensure_governance_columns(conn: sqlite3.Connection) -> None:
    cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(memories)").fetchall()}
    if "category" not in cols:
        conn.execute("ALTER TABLE memories ADD COLUMN category TEXT NOT NULL DEFAULT 'note'")
    if "project" not in cols:
        conn.execute("ALTER TABLE memories ADD COLUMN project TEXT NOT NULL DEFAULT ''")
    if "confidence" not in cols:
        conn.execute("ALTER TABLE memories ADD COLUMN confidence REAL NOT NULL DEFAULT 1.0")


def _check_anti_convergence(category: str, value: str) -> None:
    cat_low = (category or "note").strip().lower()
    if cat_low in _FORBIDDEN_CATEGORIES:
        raise ServiceError(
            "MEMORY_GOVERNANCE_REJECTED",
            f"Anti-convergence guard: category '{cat_low}' is disallowed; store concise constraints, tokens, rejections, or lessons instead.",
            2,
        )
    low_val = value.lower()
    if len(value) > 1500 and any(m in low_val for m in _HTML_BLOB_MARKERS):
        raise ServiceError(
            "MEMORY_GOVERNANCE_REJECTED",
            "Anti-convergence guard: refusing to store raw generated HTML/layout blobs (>1500 chars) in episodic memory.",
            2,
        )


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
    category: str = "note",
    project: str = "",
    confidence: float = 1.0,
    state_root: str | Path | None = None,
    protected_sources: Optional[List[str | Path]] = None,
) -> Dict[str, Any]:
    clean_key = (key or "").strip()
    clean_val = (value or "").strip()
    if not clean_key or not clean_val:
        raise ServiceError("INVALID_ARGUMENT", "memory record requires non-empty --key and --value.", 2)
    _check_anti_convergence(category, clean_val)
    clean_cat = (category or "note").strip().lower()
    if clean_cat not in VALID_CATEGORIES:
        clean_cat = "note"
    clean_proj = (project or "").strip()[:120]
    clean_conf = max(0.0, min(float(confidence), 1.0))

    path = memory_db_path(state_root, protected_sources=protected_sources)
    path.parent.mkdir(parents=True, exist_ok=True)
    now = time.time()
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.executescript(_DDL)
        _ensure_governance_columns(conn)
        cur = conn.execute(
            "INSERT INTO memories (key, value, tags, category, project, confidence, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (clean_key[:200], clean_val[:4000], (tags or "").strip()[:300], clean_cat, clean_proj, clean_conf, now, now),
        )
        entry_id = int(cur.lastrowid)
    return {
        "schema_version": SCHEMA_VERSION,
        "recorded": True,
        "id": entry_id,
        "key": clean_key[:200],
        "tags": (tags or "").strip()[:300],
        "category": clean_cat,
        "project": clean_proj,
        "confidence": clean_conf,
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
    category: str = "",
    project: str = "",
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
    clauses = ["(" + " OR ".join("(lower(key) LIKE ? OR lower(value) LIKE ? OR lower(tags) LIKE ?)" for _ in terms) + ")"]
    params: List[Any] = [v for t in terms for v in (f"%{t}%", f"%{t}%", f"%{t}%")]
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(memories)").fetchall()}
        has_gov = "category" in cols and "project" in cols
        if has_gov and category.strip():
            clauses.append("lower(category) = ?")
            params.append(category.strip().lower())
        if has_gov and project.strip():
            clauses.append("lower(project) = ?")
            params.append(project.strip().lower())
        select_cols = (
            "id, key, value, tags, category, project, confidence, created_at, updated_at"
            if has_gov
            else "id, key, value, tags, created_at, updated_at"
        )
        rows = conn.execute(
            f"SELECT {select_cols} FROM memories WHERE {' AND '.join(clauses)} ORDER BY updated_at DESC LIMIT ?",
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
