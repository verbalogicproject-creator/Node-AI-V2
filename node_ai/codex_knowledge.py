"""Read-only access to a versioned Codex knowledge database."""
from __future__ import annotations

from contextlib import closing
import json
import math
import os
from pathlib import Path
import re
import sqlite3

from .contracts import ServiceError

QUERY_SCHEMA = "node-ai-codex-query-v1"
DB_SCHEMA = "node-ai-codex-db-v1"
RETRIEVAL_RECIPE = "exact+field-aware-fts5-bm25+bounded-graph-1hop/v2"
_WORD = re.compile(r"[a-z0-9]+")
_STOPWORDS = frozenset(
    "a an and are as at be being by can codex do does for from how i in into is it its later me my of on one or "
    "that the this to what when where which why with another specific most whether".split()
)
_OMNIBUS_SOURCE_PENALTIES = {
    "docs:codex-manual": -2.2,
    "docs:developer-commands": -0.7,
    "docs:docs-index": -2.5,
}


def resolve_db(explicit: str | None = None) -> Path:
    if explicit:
        return Path(explicit).expanduser().resolve()
    env = os.environ.get("NODE_AI_CODEX_DB")
    if env:
        return Path(env).expanduser().resolve()
    from .services import configured_paths
    return (Path(configured_paths().kg_root) / "codex.db").resolve()


def _open(path: Path) -> sqlite3.Connection:
    if not path.is_file():
        raise ServiceError("CODEX_DB_MISSING", f"Codex knowledge database is missing: {path}")
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only=ON")
        schema = conn.execute("SELECT value FROM metadata WHERE key='schema_version'").fetchone()
        if not schema or schema[0] != DB_SCHEMA:
            conn.close()
            raise ServiceError("CODEX_DB_UNSUPPORTED", "Codex knowledge database schema is unsupported.")
        return conn
    except sqlite3.Error:
        raise ServiceError("CODEX_DB_UNREADABLE", "Codex knowledge database cannot be opened read-only.") from None


def status(path: Path) -> dict:
    with closing(_open(path)) as conn:
        meta = dict(conn.execute("SELECT key,value FROM metadata ORDER BY key"))
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        indexes = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='index'")}
        counts = {}
        for table in ("sources", "nodes", "edges", "commands", "options", "features", "chunks", "conflicts", "unresolved_fragments"):
            counts[table] = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        counts["chunk_terms"] = conn.execute("SELECT COUNT(*) FROM chunk_terms").fetchone()[0] if "chunk_terms" in tables else 0
        term_index = "chunk_terms" in tables
        exact_indexes = {"nodes_id_nocase", "nodes_name_nocase", "aliases_alias_nocase"}
        exact_index = exact_indexes <= indexes
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        foreign_keys = conn.execute("PRAGMA foreign_key_check").fetchall()
    acceleration = {
        "profile": "precomputed-terms+nocase-exact/v1" if term_index and exact_index else "compatibility-full-content/v1",
        "precomputed_chunk_terms": term_index,
        "nocase_exact_lookup": exact_index,
    }
    return {"schema_version": DB_SCHEMA, "path": str(path), "metadata": meta, "counts": counts,
            "runtime_retrieval_default": RETRIEVAL_RECIPE, "retrieval_acceleration": acceleration,
            "integrity": integrity, "foreign_key_violations": len(foreign_keys), "read_only": True}


def _stem(token: str) -> str:
    if token.endswith("ies") and len(token) > 4:
        return token[:-3] + "y"
    if token.endswith("ing") and len(token) > 5:
        base = token[:-3]
        return base[:-1] if len(base) > 2 and base[-1:] == base[-2:-1] else base
    if token.endswith("ed") and len(token) > 4:
        return token[:-2]
    if token.endswith("s") and len(token) > 3:
        return token[:-1]
    return token


def _meaningful_terms(text: str) -> list[str]:
    return [_stem(token) for token in _WORD.findall(text.lower())
            if token not in _STOPWORDS and len(token) > 1]


def _query_vocabulary(text: str) -> tuple[list[str], list[str]]:
    raw = [token for token in _WORD.findall(text.lower())
           if token not in _STOPWORDS and len(token) > 1]
    normalized = [_stem(token) for token in raw]
    lowered = text.lower()
    if "sign in" in lowered or "logged in" in lowered:
        normalized.append("login")
    if "writable director" in lowered:
        normalized.extend(("add", "dir"))
    return list(dict.fromkeys(raw)), list(dict.fromkeys(normalized))


def _field_aware_fts(conn: sqlite3.Connection, text: str, limit: int) -> list[sqlite3.Row]:
    raw_terms, query_terms = _query_vocabulary(text)
    if not raw_terms:
        return []
    frequencies = {}
    for token in raw_terms:
        frequencies[token] = conn.execute(
            "SELECT COUNT(*) FROM chunks_fts WHERE chunks_fts MATCH ?", (f'"{token}"',)
        ).fetchone()[0]
    if sum(count == 0 for count in frequencies.values()) / len(frequencies) >= 0.5:
        return []
    known = [token for token in raw_terms if frequencies[token]]
    expression = " OR ".join(f'"{token}"' for token in known)
    term_index_ready = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='chunk_terms'"
    ).fetchone() is not None
    content_projection = "" if term_index_ready else ",c.content"
    rows = conn.execute(
        "SELECT c.id,c.node_id,c.source_id,c.title" + content_projection + ",c.line_start,c.line_end,"
        "bm25(chunks_fts) AS rank FROM chunks_fts JOIN chunks c ON c.id=chunks_fts.chunk_id "
        "WHERE chunks_fts MATCH ? ORDER BY rank,c.id LIMIT 1000", (expression,)
    ).fetchall()
    chunk_count = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
    weights = {}
    for token, frequency in frequencies.items():
        if frequency:
            normalized = _stem(token)
            weights[normalized] = max(weights.get(normalized, 0.0), math.log((chunk_count + 1) / (frequency + 1)) + 1)
    query_set = set(query_terms)
    total_weight = sum(weights.get(token, 1.0) for token in query_set)
    indexed_matches: dict[str, set[str]] | None = {} if term_index_ready else None
    if indexed_matches is not None:
        placeholders = ",".join("?" for _ in query_set)
        indexed_rows = conn.execute(
            f"SELECT chunk_id,term FROM chunk_terms WHERE term IN ({placeholders}) ORDER BY term,chunk_id",
            tuple(sorted(query_set)),
        ).fetchall()
        for indexed_row in indexed_rows:
            indexed_matches.setdefault(indexed_row["chunk_id"], set()).add(indexed_row["term"])
    candidates = {}
    for position, row in enumerate(rows):
        key = row["node_id"] or row["id"]
        title_terms = set(_meaningful_terms(row["title"]))
        title_matches = query_set & title_terms
        if indexed_matches is None:
            content = row["content"]
            if key.startswith("command:"):
                content = content.split("Usage:", 1)[0]
            content_matches = query_set & set(_meaningful_terms(content))
        else:
            content_matches = indexed_matches.get(row["id"], set())
        all_matches = title_matches | content_matches
        weighted_coverage = sum(weights.get(token, 1.0) for token in all_matches) / total_weight
        title_coverage = len(title_matches) / len(query_set)
        is_command = key.startswith("command:")
        is_option_or_feature = key.startswith(("option:", "feature:"))
        is_entity = is_command or is_option_or_feature
        entity_title_overlap = len(title_matches) / max(1, len(title_terms)) if is_entity else 0.0
        entity_subset = bool(
            is_entity and title_terms and
            (title_terms - {"help", "raw", "stdout", "txt"}) <= (query_set | {"run", "cli", "command", "line"})
        )
        if is_command:
            kind_boost = 1.8
        elif is_option_or_feature:
            kind_boost = 0.6
        elif row["source_id"].startswith("docs:") and row["source_id"] not in _OMNIBUS_SOURCE_PENALTIES:
            kind_boost = 0.4
        else:
            kind_boost = 0.0
        if key == "command:codex":
            kind_boost -= 1.5
        score = (
            5 * weighted_coverage + 4 * title_coverage + 3 * entity_title_overlap +
            (2.5 if entity_subset else 0.0) + kind_boost +
            _OMNIBUS_SOURCE_PENALTIES.get(row["source_id"], 0.0) + 1 / (position + 2)
        )
        current = candidates.get(key)
        if current is None or score > current[0]:
            candidates[key] = (score, row)
    ranked = sorted(candidates.values(), key=lambda item: (-item[0], item[1]["node_id"] or item[1]["id"]))
    selected = []
    groups = set()
    source_counts = {}
    for _, row in ranked:
        key = row["node_id"] or row["id"]
        option = re.search(r"--[a-z0-9-]+$", key)
        group = ("option", option.group()) if key.startswith("option:") and option else ("record", key)
        if group in groups or source_counts.get(row["source_id"], 0) >= 2:
            continue
        selected.append(row)
        groups.add(group)
        source_counts[row["source_id"]] = source_counts.get(row["source_id"], 0) + 1
        if len(selected) >= limit:
            break
    if not selected:
        return []
    selected_ids = [row["id"] for row in selected]
    placeholders = ",".join("?" for _ in selected_ids)
    hydrated = {
        row["id"]: row
        for row in conn.execute(
            f"SELECT id,node_id,source_id,title,content,line_start,line_end FROM chunks WHERE id IN ({placeholders})",
            selected_ids,
        ).fetchall()
    }
    return [hydrated[chunk_id] for chunk_id in selected_ids]


def query(path: Path, text: str, limit: int = 10) -> dict:
    if not isinstance(text, str) or not text.strip() or len(text) > 512 or "\x00" in text:
        raise ServiceError("INVALID_QUERY", "Query must contain 1–512 characters without NUL.", 2)
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ServiceError("INVALID_LIMIT", "Limit must be an integer between 1 and 100.", 2)
    q = text.strip()
    with closing(_open(path)) as conn:
        meta = dict(conn.execute("SELECT key,value FROM metadata ORDER BY key"))
        hits: dict[str, dict] = {}
        exact = conn.execute(
            "SELECT id,name,type,description,source_id,source_line_start,source_line_end FROM nodes "
            "WHERE id=? COLLATE NOCASE UNION "
            "SELECT id,name,type,description,source_id,source_line_start,source_line_end FROM nodes "
            "WHERE name=? COLLATE NOCASE UNION "
            "SELECT n.id,n.name,n.type,n.description,n.source_id,n.source_line_start,n.source_line_end "
            "FROM aliases a JOIN nodes n ON n.id=a.node_id WHERE a.alias=? COLLATE NOCASE "
            "ORDER BY id LIMIT ?", (q, q, q, limit)
        ).fetchall()
        for row in exact:
            hits[row["id"]] = _node_hit(row, "exact", 1.0)
        rows = _field_aware_fts(conn, q, limit)
        seed_nodes = []
        for i, row in enumerate(rows):
            key = row["node_id"] or row["id"]
            if key not in hits:
                hits[key] = {"id": key, "name": row["title"], "type": "chunk", "excerpt": row["content"][:1200],
                             "score": round(0.9 / (i + 1), 6), "legs": ["field-aware-fts5-bm25"],
                             "citation": _citation(row["source_id"], row["line_start"], row["line_end"], row["id"])}
            else:
                hits[key]["legs"].append("field-aware-fts5-bm25")
            if row["node_id"]:
                seed_nodes.append(row["node_id"])
        for seed in dict.fromkeys(seed_nodes[:5]):
            expanded = conn.execute(
                "SELECT n.id,n.name,n.type,n.description,n.source_id,n.source_line_start,n.source_line_end,e.edge_type "
                "FROM edges e JOIN nodes n ON n.id=CASE WHEN e.source=? THEN e.target ELSE e.source END "
                "WHERE e.source=? OR e.target=? ORDER BY e.edge_type,n.id LIMIT 10", (seed, seed, seed)
            ).fetchall()
            for row in expanded:
                if row["id"] not in hits:
                    item = _node_hit(row, "graph-1hop", 0.05)
                    item["relationship"] = row["edge_type"]
                    hits[row["id"]] = item
                elif "graph-1hop" not in hits[row["id"]]["legs"]:
                    hits[row["id"]]["legs"].append("graph-1hop")
        ordered = sorted(hits.values(), key=lambda h: (-h["score"], h["name"].casefold(), h["id"]))[:limit]
    return {"schema_version": QUERY_SCHEMA, "query": q, "limit": limit,
            "recipe": RETRIEVAL_RECIPE, "source_uri": path.as_uri(),
            "database_digest": meta.get("logical_digest"), "matches": ordered,
            "no_evidence": not bool(ordered), "generated_answer": None,
            "proof_limit": "Deterministic retrieval only; no dense embedding, reranking, or generated-answer claim."}


def _citation(source_id, line_start, line_end, record_id=None):
    out = {"source_id": source_id, "line_start": line_start, "line_end": line_end}
    if record_id:
        out["record_id"] = record_id
    return out


def _node_hit(row, leg: str, score: float) -> dict:
    return {"id": row["id"], "name": row["name"], "type": row["type"],
            "excerpt": (row["description"] or "")[:1200], "score": score, "legs": [leg],
            "citation": _citation(row["source_id"], row["source_line_start"], row["source_line_end"], row["id"])}


def show(path: Path, identifier: str) -> dict:
    with closing(_open(path)) as conn:
        row = conn.execute(
            "SELECT n.* FROM nodes n LEFT JOIN aliases a ON a.node_id=n.id "
            "WHERE lower(n.id)=lower(?) OR lower(n.name)=lower(?) OR lower(a.alias)=lower(?) "
            "ORDER BY CASE WHEN lower(n.id)=lower(?) THEN 0 ELSE 1 END,n.id LIMIT 1",
            (identifier, identifier, identifier, identifier)).fetchone()
        if not row:
            raise ServiceError("CODEX_RECORD_NOT_FOUND", "No Codex record matches that identifier.", 2)
        edges = [dict(r) for r in conn.execute(
            "SELECT edge_type,source,target,weight FROM edges WHERE source=? OR target=? ORDER BY edge_type,source,target LIMIT 200",
            (row["id"], row["id"]))]
        aliases = [r[0] for r in conn.execute("SELECT alias FROM aliases WHERE node_id=? ORDER BY alias", (row["id"],))]
    return {"schema_version": "node-ai-codex-record-v1", "record": dict(row), "aliases": aliases, "edges": edges}


def list_sources(path: Path) -> dict:
    with closing(_open(path)) as conn:
        rows = [dict(r) for r in conn.execute(
            "SELECT id,title,kind,version,locator,sha256,license_status,line_count FROM sources ORDER BY id")]
    return {"schema_version": "node-ai-codex-sources-v1", "sources": rows}


def conflicts(path: Path) -> dict:
    with closing(_open(path)) as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM conflicts ORDER BY id")]
    return {"schema_version": "node-ai-codex-conflicts-v1", "conflicts": rows}


def coverage(path: Path) -> dict:
    with closing(_open(path)) as conn:
        meta = dict(conn.execute("SELECT key,value FROM metadata WHERE key LIKE 'coverage.%' ORDER BY key"))
        unresolved = conn.execute("SELECT COUNT(*) FROM unresolved_fragments").fetchone()[0]
    return {"schema_version": "node-ai-codex-coverage-v1", "coverage": meta, "unresolved_fragments": unresolved}


def indexes(path: Path) -> dict:
    with closing(_open(path)) as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM index_profiles ORDER BY id")]
    return {"schema_version": "node-ai-codex-indexes-v1", "profiles": rows,
            "policy": "Derived vectors are replaceable and must match the core database digest."}


def ask(path: Path, text: str, limit: int = 8) -> dict:
    packet = query(path, text, limit)
    return {"schema_version": "node-ai-codex-answer-v1", "question": text, "answer": None,
            "sufficient": False, "citations": [], "evidence": packet["matches"],
            "generation": {"status": "not-invoked", "reason": "A real generator requires its manual provider/resource gate."},
            "database_digest": packet["database_digest"]}


def visualize(
    path: Path,
    output: Path | None = None,
    limit: int = 1500,
    *,
    edge_limit: int = 5000,
    scope: str = "overview",
    center: str | None = None,
    depth: int = 1,
    layout: str = "semantic",
    mode: str = "2d",
) -> dict:
    from .graph_view import build_codex_graph_view
    from .graph_visualization import export_graph_html
    from .graph_visualization_3d import export_graph_3d_html, spatial_contract

    if mode not in {"2d", "3d"}:
        raise ServiceError("INVALID_ARGUMENT", "Visualization mode must be 2d or 3d.", 2)
    if mode == "3d":
        contract = spatial_contract()
        bounds = contract["projection"]
        if scope != "neighborhood" or not center:
            raise ServiceError(
                "CODEX_3D_REQUIRES_NEIGHBORHOOD",
                "3D visualization requires a bounded neighborhood: use --scope neighborhood and an exact --center or positional record.",
                2,
            )
        if limit > bounds["max_nodes"] or edge_limit > bounds["max_edges"]:
            raise ServiceError(
                "CODEX_3D_LIMIT_EXCEEDED",
                f"3D is limited to {bounds['max_nodes']} nodes and {bounds['max_edges']} edges; use 2D for larger projections.",
                2,
            )
        if depth > bounds["max_depth"]:
            raise ServiceError(
                "CODEX_3D_DEPTH_EXCEEDED",
                f"3D neighborhood depth is limited to {bounds['max_depth']}; use 2D for deeper projections.",
                2,
            )
    if output is None:
        state = Path(os.environ.get("NLKE_STATE_DIR", "~/.local/state/node-ai")).expanduser()
        output = state / "visualizations" / "codex" / f"codex-graph-{mode}.html"
    output = output.expanduser().resolve()
    with closing(_open(path)) as conn:
        view = build_codex_graph_view(
            conn,
            path,
            scope=scope,
            center=center,
            depth=depth,
            node_limit=limit,
            edge_limit=edge_limit,
            layout=layout,
            dimensions=3 if mode == "3d" else 2,
        )
    if mode == "3d":
        return export_graph_3d_html(view, output)
    return export_graph_html(view, output)
