#!/usr/bin/env python3
"""Split model-derived state from a project's graph-build ledger."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import time


EMBEDDING_MINERS = {
    "design_token_embed_16d",
    "named_attribute_70d",
    "node2vec_embed",
    "structural_embed",
    "tool_signature_embed_24d",
}
EMBEDDING_TABLES = {
    "design_token_embed_16d",
    "named_attribute_70d",
    "node2vec_embed_128d",
    "structural_embed_50d",
    "tool_signature_embed_24d",
}


def digest(path: str) -> str | None:
    if not os.path.isfile(path):
        return None
    value = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(chunk)
    return f"sha256:{value.hexdigest()}"


def ensure_runs(connection: sqlite3.Connection) -> None:
    connection.execute("""
        CREATE TABLE IF NOT EXISTS miner_runs (
            run_id TEXT PRIMARY KEY,
            miner_name TEXT NOT NULL,
            source_kg TEXT NOT NULL,
            schema_name TEXT,
            started_at REAL NOT NULL,
            completed_at REAL,
            node_count INTEGER,
            edge_count INTEGER,
            result_summary TEXT
        )
    """)


def ensure_snapshots(connection: sqlite3.Connection) -> None:
    connection.execute("""
        CREATE TABLE IF NOT EXISTS project_embedding_snapshots (
            source_kg TEXT PRIMARY KEY,
            graph_digest TEXT,
            migrated_at REAL NOT NULL,
            source_results_db TEXT NOT NULL,
            lineage_status TEXT NOT NULL DEFAULT 'migration-unverified'
        )
    """)
    columns = {
        row[1]
        for row in connection.execute(
            "PRAGMA table_info(project_embedding_snapshots)"
        )
    }
    if "lineage_status" not in columns:
        connection.execute(
            "ALTER TABLE project_embedding_snapshots "
            "ADD COLUMN lineage_status TEXT NOT NULL DEFAULT 'migration-unverified'"
        )


def copy_table(source: sqlite3.Connection, destination: sqlite3.Connection, table: str) -> int:
    ddl_row = source.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table,)
    ).fetchone()
    if not ddl_row:
        return 0
    destination.execute(ddl_row[0])
    columns = [row[1] for row in source.execute(f"PRAGMA table_info({table})")]
    placeholders = ",".join("?" for _ in columns)
    quoted = ",".join(f'"{column}"' for column in columns)
    rows = source.execute(f"SELECT {quoted} FROM {table}").fetchall()
    destination.executemany(
        f"INSERT OR REPLACE INTO {table} ({quoted}) VALUES ({placeholders})", rows
    )
    return len(rows)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True)
    parser.add_argument("--destination", required=True)
    parser.add_argument("--ledger-output", required=True)
    args = parser.parse_args()

    source_path = os.path.abspath(args.source)
    destination_path = os.path.abspath(args.destination)
    ledger_path = os.path.abspath(args.ledger_output)
    if not os.path.isfile(source_path):
        parser.error("--source must name an existing file")
    identities = {os.path.realpath(path) for path in (
        source_path, destination_path, ledger_path
    )}
    if len(identities) != 3:
        parser.error("source, destination, and ledger-output must be distinct files")

    source = sqlite3.connect(f"file:{source_path}?mode=ro", uri=True)
    destination = sqlite3.connect(destination_path)
    ledger = sqlite3.connect(ledger_path)
    try:
        ensure_runs(destination)
        ensure_runs(ledger)
        ensure_snapshots(destination)
        table_counts = {
            table: copy_table(source, destination, table)
            for table in sorted(EMBEDDING_TABLES)
        }
        runs = source.execute("SELECT * FROM miner_runs").fetchall()
        columns = [row[1] for row in source.execute("PRAGMA table_info(miner_runs)")]
        quoted = ",".join(f'"{column}"' for column in columns)
        placeholders = ",".join("?" for _ in columns)
        embedding_runs = [row for row in runs if row[1] in EMBEDDING_MINERS]
        graph_runs = [row for row in runs if row[1] not in EMBEDDING_MINERS]
        destination.executemany(
            f"INSERT OR REPLACE INTO miner_runs ({quoted}) VALUES ({placeholders})",
            embedding_runs,
        )
        ledger.executemany(
            f"INSERT OR REPLACE INTO miner_runs ({quoted}) VALUES ({placeholders})",
            graph_runs,
        )
        for source_kg in sorted({row[2] for row in embedding_runs}):
            destination.execute(
                "INSERT OR REPLACE INTO project_embedding_snapshots "
                "(source_kg, graph_digest, migrated_at, source_results_db, lineage_status) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    os.path.abspath(source_kg),
                    digest(source_kg),
                    time.time(),
                    source_path,
                    "migration-unverified",
                ),
            )
        destination.commit()
        ledger.commit()
        print(json.dumps({
            "embeddingRuns": len(embedding_runs),
            "graphRuns": len(graph_runs),
            "tables": table_counts,
            "destination": destination_path,
            "ledger": ledger_path,
        }, indent=2))
    finally:
        source.close()
        destination.close()
        ledger.close()


if __name__ == "__main__":
    main()
