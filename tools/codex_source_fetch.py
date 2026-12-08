#!/usr/bin/env python3
"""Fetch missing official Markdown sources when the Docs MCP cannot export them."""

from __future__ import annotations

import argparse
import os
import uuid
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from tools.codex_source_contract import (
    ALLOWED_DOC_HOSTS,
    read_json,
    sha256_bytes,
    utc_now,
    validate_source_catalog,
    write_json,
)


RECEIPT_SCHEMA = "node-ai-codex-source-retrieval-receipts-v1"


def _allowed_url(url: str) -> bool:
    parsed = urlparse(url)
    return parsed.scheme == "https" and parsed.hostname in ALLOWED_DOC_HOSTS


def fetch_one(url: str, timeout_seconds: float, max_bytes: int) -> tuple[bytes, str]:
    if not _allowed_url(url):
        raise ValueError(f"refusing non-official URL: {url}")
    request = Request(url, headers={"Accept": "text/markdown,text/plain;q=0.9", "User-Agent": "node-ai-codex-source-ledger/1"})
    with urlopen(request, timeout=timeout_seconds) as response:
        final_url = response.geturl()
        if not _allowed_url(final_url):
            raise ValueError(f"refusing redirect outside official docs: {final_url}")
        content_type = response.headers.get_content_type()
        payload = response.read(max_bytes + 1)
    if content_type == "text/html" or payload.lstrip().lower().startswith((b"<!doctype html", b"<html")):
        raise ValueError("official endpoint returned HTML instead of an ingestible Markdown/text representation")
    if len(payload) > max_bytes:
        raise ValueError(f"source exceeds {max_bytes} byte limit")
    return payload, final_url


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, required=True)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--source-id", action="append", help="Fetch only this catalog source; repeatable")
    parser.add_argument("--timeout-seconds", type=float, default=30.0)
    parser.add_argument("--max-bytes", type=int, default=8 * 1024 * 1024)
    args = parser.parse_args()
    if args.timeout_seconds <= 0 or args.max_bytes < 1:
        parser.error("limits must be positive")

    catalog = read_json(args.catalog)
    validate_source_catalog(catalog)
    requested = set(args.source_id or [])
    known = {source["source_id"] for source in catalog["sources"]}
    unknown = requested - known
    if unknown:
        parser.error(f"unknown source ids: {sorted(unknown)}")
    args.cache.mkdir(parents=True, exist_ok=True)
    receipts_path = args.cache / "retrieval-receipts.json"
    receipts = read_json(receipts_path) if receipts_path.exists() else {"schema_version": RECEIPT_SCHEMA, "sources": {}}
    if receipts.get("schema_version") != RECEIPT_SCHEMA:
        parser.error("unsupported retrieval receipt schema")

    captured = skipped = failed = 0
    for source in catalog["sources"]:
        source_id = source["source_id"]
        if requested and source_id not in requested:
            continue
        if "official-markdown-http" not in source["acquisition"]:
            skipped += 1
            continue
        destination = args.cache / source["cache_file"]
        if destination.exists():
            skipped += 1
            continue
        fetched_at = utc_now()
        try:
            payload, final_url = fetch_one(source["url"], args.timeout_seconds, args.max_bytes)
            temporary = args.cache / f".{destination.name}.tmp-{uuid.uuid4().hex}"
            temporary.write_bytes(payload)
            os.replace(temporary, destination)
            receipts["sources"][source_id] = {
                "transport": "official-markdown-http",
                "requested_url": source["url"],
                "final_url": final_url,
                "fetched_at": fetched_at,
                "bytes": len(payload),
                "sha256": sha256_bytes(payload),
                "cache_file": source["cache_file"],
                "status": "captured",
            }
            captured += 1
        except (HTTPError, URLError, OSError, ValueError) as exc:
            receipts["sources"][source_id] = {
                "transport": "official-markdown-http",
                "requested_url": source["url"],
                "final_url": None,
                "fetched_at": fetched_at,
                "bytes": 0,
                "sha256": None,
                "cache_file": source["cache_file"],
                "status": "failed",
                "error_type": type(exc).__name__,
                "error": str(exc)[:500],
            }
            failed += 1
    write_json(receipts_path, receipts)
    print(f"captured={captured} skipped={skipped} failed={failed}")
    return 2 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
