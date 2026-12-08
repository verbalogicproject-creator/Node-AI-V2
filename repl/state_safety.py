"""Prevent writable operational state from aliasing a source knowledge graph."""
from contextlib import closing
from pathlib import Path
import sqlite3

GRAPH_TABLES = frozenset({
    'nodes', 'unified_nodes', 'kg_nodes', 'entities', 'kg_entities',
    'content_nodes',
})


def assert_safe_state_target(target, source_paths=()):
    """Return resolved target, or raise ValueError before opening it writable.

    Existing SQLite graph tables also protect inactive graphs not explicitly
    listed by the caller. Symlinks and hardlinks are checked without mutations.
    """
    path = Path(target).expanduser().resolve()
    for source in source_paths:
        if source is None:
            continue
        source_path = Path(source).expanduser().resolve()
        aliases = path == source_path
        if not aliases and path.exists() and source_path.exists():
            aliases = path.samefile(source_path)
        if aliases:
            raise ValueError(f'State target aliases a protected source graph: {path}')
    if not path.exists():
        return path
    if not path.is_file():
        raise ValueError(f'State target is not a regular file: {path}')
    try:
        with path.open('rb') as stream:
            header = stream.read(16)
        if header != b'SQLite format 3\x00':
            return path
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as conn:
            tables = {row[0].lower() for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type IN ('table', 'view')")}
        if tables & GRAPH_TABLES:
            raise ValueError(f'State target contains source graph tables: {path}')
    except (OSError, sqlite3.Error) as exc:
        raise ValueError(f'Cannot safely inspect state target: {path}') from exc
    return path
