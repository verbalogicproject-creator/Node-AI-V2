#!/usr/bin/env python3
"""Record one MCP or official-HTTP documentation export in an ignored cache."""

from __future__ import annotations

import argparse
import os
import uuid
from pathlib import Path

from tools.codex_source_contract import (
    read_json,
    sha256_bytes,
    utc_now,
    validate_source_catalog,
    write_json,
)


RECEIPT_SCHEMA = "node-ai-codex-source-retrieval-receipts-v1"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, required=True)
    parser.add_argument("--source-id", required=True)
    parser.add_argument("--input", type=Path, required=True, help="Exact bytes exported by the selected transport")
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--transport", required=True, choices=("openai-developer-docs-mcp", "official-markdown-http", "openai-codex-git"))
    parser.add_argument("--final-url")
    parser.add_argument("--fetched-at")
    args = parser.parse_args()

    catalog = read_json(args.catalog)
    validate_source_catalog(catalog)
    by_id = {source["source_id"]: source for source in catalog["sources"]}
    if args.source_id not in by_id:
        parser.error(f"unknown source id: {args.source_id}")
    source = by_id[args.source_id]
    if args.transport not in source["acquisition"]:
        parser.error(f"transport is not allowed for {args.source_id}")
    payload = args.input.read_bytes()
    if args.transport != "openai-codex-git" and payload.lstrip().lower().startswith((b"<!doctype html", b"<html")):
        parser.error("refusing HTML where Markdown/text export was expected")
    args.cache.mkdir(parents=True, exist_ok=True)
    destination = args.cache / source["cache_file"]
    if destination.exists() and destination.read_bytes() != payload:
        parser.error(f"cache already contains different bytes for {args.source_id}; use a new snapshot directory")
    temporary = args.cache / f".{destination.name}.tmp-{uuid.uuid4().hex}"
    temporary.write_bytes(payload)
    os.replace(temporary, destination)

    receipts_path = args.cache / "retrieval-receipts.json"
    receipts = read_json(receipts_path) if receipts_path.exists() else {"schema_version": RECEIPT_SCHEMA, "sources": {}}
    if receipts.get("schema_version") != RECEIPT_SCHEMA:
        parser.error("unsupported retrieval receipt schema")
    receipts["sources"][args.source_id] = {
        "transport": args.transport,
        "requested_url": source["url"],
        "final_url": args.final_url or source["url"],
        "fetched_at": args.fetched_at or utc_now(),
        "bytes": len(payload),
        "sha256": sha256_bytes(payload),
        "cache_file": source["cache_file"],
        "status": "captured",
    }
    write_json(receipts_path, receipts)
    print(f"source={args.source_id} bytes={len(payload)} sha256={sha256_bytes(payload)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
