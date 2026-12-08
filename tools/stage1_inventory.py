#!/usr/bin/env python3
"""Read-only graph relocation and miner-index qualification ledger.

Matching filenames only identify candidates, never compatibility. An index is
qualified only against an explicit source_sha256 recorded by its run. Current
old-path bytes do not establish what existed at training/index-build time.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from repl.graph_access import inspect_graph


def _sha256(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def describe_source(path):
    path = Path(path).expanduser().resolve()
    entry = {'path': str(path), 'source_identity': None, 'sha256': None}
    if not path.is_file():
        return dict(entry, status='missing_or_not_file')
    try:
        before = path.stat()
        digest = _sha256(path)
        after = path.stat()
        wal = Path(str(path) + '-wal')
        wal_active = wal.exists() and wal.stat().st_size > 0
        stable = (before.st_size, before.st_mtime_ns) == (after.st_size, after.st_mtime_ns)
        entry.update(sha256=digest, source_identity='sha256:' + digest,
                     size_bytes=after.st_size, wal_active=wal_active,
                     hash_stable=stable, status='present')
        entry['schema'] = inspect_graph(path)
    except (OSError, sqlite3.Error, ValueError) as exc:
        entry.update(status='unavailable', error=f'{type(exc).__name__}: {exc}')
    return entry


def _bound_digest(run):
    """Use only explicit source graph byte SHA256 fields, not generic digests."""
    candidates = [run.get('source_sha256')]
    try:
        summary = json.loads(run.get('result_summary') or '{}')
        if isinstance(summary, dict):
            candidates.append(summary.get('source_sha256'))
    except (TypeError, ValueError):
        pass
    for value in candidates:
        if isinstance(value, str) and len(value) == 64 and all(ch in '0123456789abcdefABCDEF' for ch in value):
            return value.lower()
    return None


def inventory(kg_root, results_dbs):
    root = Path(kg_root).expanduser().resolve()
    graphs = [describe_source(path) for path in sorted(root.glob('*.db'))] if root.is_dir() else []
    cache = {entry['path']: entry for entry in graphs}
    indexes = []
    for value in results_dbs:
        path = Path(value).expanduser().resolve()
        item = {'results_db': str(path), 'namespace': str(path.parent),
                'status': 'unavailable', 'runs': []}
        indexes.append(item)
        if not path.is_file():
            item['reason'] = 'Results database is missing; no file was created'
            continue
        try:
            conn = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)
            conn.row_factory = sqlite3.Row
            try:
                rows = [dict(row) for row in conn.execute('SELECT * FROM miner_runs ORDER BY started_at, run_id')]
            finally:
                conn.close()
            item['status'] = 'present'
        except sqlite3.Error as exc:
            item['reason'] = str(exc)
            continue
        for row in rows:
            old_raw = row.get('source_kg')
            old_path = Path(old_raw).expanduser() if isinstance(old_raw, str) else None
            # Relative recorded paths lack their historical working directory.
            resolved = str(old_path.resolve()) if old_path and old_path.is_absolute() else None
            if resolved and resolved not in cache:
                cache[resolved] = describe_source(resolved)
            source = cache.get(resolved) if resolved else None
            bound = _bound_digest(row)
            candidates = []
            for graph in graphs:
                if not old_path:
                    continue
                same_name = Path(graph['path']).name == old_path.name
                same_bound = bound is not None and graph['sha256'] == bound
                if not same_name and not same_bound:
                    continue
                usable = graph['status'] == 'present' and graph.get('hash_stable') and not graph.get('wal_active')
                equal_now = bool(source and source['status'] == 'present' and usable
                                 and source.get('hash_stable') and not source.get('wal_active')
                                 and source['sha256'] == graph['sha256'])
                if not usable:
                    status, reason = 'unavailable', 'Target snapshot unavailable, changing, or has active WAL'
                elif not row.get('completed_at'):
                    status, reason = 'unverified', 'Run has no completion receipt'
                elif bound is None:
                    status, reason = 'unverified', 'Run has no bound source_sha256; current-path equality cannot establish index freshness'
                elif not same_bound:
                    status, reason = 'stale', 'Target SHA256 differs from source SHA256 recorded by the run'
                else:
                    status, reason = 'compatible', 'Completed run explicitly binds the same source SHA256'
                candidates.append({'new_path': graph['path'], 'source_identity': graph['source_identity'],
                                   'source_bytes_equal_now': equal_now, 'index_status': status, 'reason': reason})
            item['runs'].append({
                'run_id': row.get('run_id'), 'miner_name': row.get('miner_name'),
                'old_path': old_raw, 'old_source': source,
                'bound_source_sha256': bound, 'completed_at': row.get('completed_at'),
                'candidates': candidates,
                'status': 'candidates_found' if candidates else 'unmatched',
            })
    return {
        'schema_version': 1, 'generated_at': datetime.now(timezone.utc).isoformat(),
        'kg_root': str(root), 'kg_root_exists': root.is_dir(),
        'policy': 'Inventory only; no path rewrites, index rebuilds, or source mutations. SHA256 describes main database bytes; active WAL prevents qualification.',
        'graphs': graphs, 'indexes': indexes,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kg-root', default=str(Path.home() / 'reasoning-graph/kgs'))
    parser.add_argument('--results-db', action='append', default=[])
    parser.add_argument('--output', help='Create a new private JSON report; defaults to stdout')
    args = parser.parse_args(argv)
    report = inventory(args.kg_root, args.results_db)
    encoded = json.dumps(report, indent=2, sort_keys=True) + '\n'
    if args.output:
        output = Path(args.output).expanduser().resolve()
        root = Path(args.kg_root).expanduser().resolve()
        inputs = {str(Path(p).expanduser().resolve()) for p in args.results_db}
        if output.suffix.lower() == '.db' or str(output) in inputs or output.is_relative_to(root):
            parser.error('--output must be a separate JSON report outside the source KG root')
        fd = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            stream.write(encoded)
    else:
        print(encoded, end='')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
