#!/usr/bin/env python3
"""Deterministically audit the retained Node AI donor against canonical source."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
import subprocess
from typing import Any

SCHEMA_VERSION = "node-ai-repository-consolidation-audit-v1"
PRIVATE_PREFIXES = (".env", ".vouch/", ".context-keeper/")
GENERATED_PARTS = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"}
CURATED_DISPOSITIONS = {
    "node_ai_repl.py": {
        "disposition": "integrated-compatibility-launcher",
        "phase": "repository-consolidation",
        "reason": "This tracked donor entrypoint intentionally forwards to canonical Node AI and remains the only maintained file in the donor tree.",
    },
    "CLAUDE.md": {
        "disposition": "retained-historical-guidance",
        "phase": "documentation",
        "reason": "Canonical owner manuals and current repository instructions are authoritative.",
    },
    "tools/base_miner.py": {
        "disposition": "superseded-by-canonical",
        "phase": "miner-foundation",
        "reason": "Canonical time_ns run IDs avoid same-second collisions.",
    },
    "tools/graph_embedder.py": {
        "disposition": "retained-for-bounded-reimplementation",
        "phase": "P3-RETRIEVAL/P6-TRAINING",
        "reason": "Donor schema-agnostic loading is useful, but graph_embedder remains an unqualified database writer and needs a separate write/evaluation contract.",
    },
    "tools/miner_retriever.py": {
        "disposition": "superseded-by-canonical",
        "phase": "P3-RETRIEVAL",
        "reason": "Canonical adds read-only optional-index access, diagnostics, reranker validation, and complete retrieval-leg evidence.",
    },
    "tools/universal_graph_adapter.py": {
        "disposition": "superseded-by-canonical",
        "phase": "P3-RETRIEVAL",
        "reason": "Canonical opens databases read-only and recognizes additional endpoint-column variants.",
    },
    "CONSOLIDATION.md": {
        "disposition": "superseded-by-canonical-documentation",
        "phase": "repository-consolidation",
        "reason": "docs/consolidation.md is the maintained evidence record.",
    },
    "DIAMONDS-REPORT.md": {
        "disposition": "retained-as-research-input",
        "phase": "P3-RETRIEVAL/P4-MEMORY/P8-ORCHESTRATION",
        "reason": "Promising prefetch, feedback, ensemble, schema-inference, and capability-discovery ideas require independent evaluation.",
    },
    "GEMINI.md": {
        "disposition": "retained-historical-capability-inventory",
        "phase": "documentation",
        "reason": "Contains useful command coverage and stale/unqualified product claims; capabilities.json and the owner manual remain authoritative.",
    },
    "complete-SOT.md": {
        "disposition": "retained-historical-capability-inventory",
        "phase": "documentation",
        "reason": "Historical source-of-truth claim is superseded by tested capability and obligation ledgers.",
    },
}


def run(repo: Path, *argv: str, check: bool = True) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(argv, cwd=repo, capture_output=True, check=check)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def status_entries(repo: Path) -> list[dict[str, str]]:
    raw = run(repo, "git", "status", "--porcelain=v1", "-z", "--untracked-files=all").stdout
    result = []
    for item in raw.split(b"\0"):
        if not item:
            continue
        result.append({
            "status": item[:2].decode("ascii", "replace"),
            "path": item[3:].decode("utf-8", "surrogateescape"),
        })
    return result


def historical_commits(repo: Path, donor: Path, canonical_rel: str) -> tuple[str, list[str]]:
    oid = run(repo, "git", "hash-object", str(donor)).stdout.decode().strip()
    exists = run(repo, "git", "cat-file", "-e", oid + "^{blob}", check=False).returncode == 0
    if not exists:
        return oid, []
    tracked = "extra/node-ai/" + canonical_rel
    found = run(
        repo,
        "git",
        "log",
        "--all",
        "--format=%H",
        "--find-object=" + oid,
        "--",
        tracked,
        check=False,
    ).stdout.decode().splitlines()
    return oid, found


def audit(repo: Path, canonical: Path, donor: Path) -> dict[str, Any]:
    status = status_entries(repo)
    donor_repo_rel = donor.relative_to(repo).as_posix()
    tracked_raw = run(repo, "git", "ls-files", "-z", "--", donor_repo_rel).stdout
    tracked = {
        item.decode("utf-8", "surrogateescape")
        for item in tracked_raw.split(b"\0")
        if item
    }
    records: list[dict[str, Any]] = []
    for path in sorted(p for p in donor.rglob("*") if p.is_file() or p.is_symlink()):
        rel = path.relative_to(donor).as_posix()
        if any(part in GENERATED_PARTS for part in Path(rel).parts) or rel.endswith((".pyc", ".pyo", ".log")):
            continue
        target = canonical / rel
        repo_rel = donor_repo_rel + "/" + rel
        record: dict[str, Any] = {"path": rel, "git_tracked": repo_rel in tracked}
        if rel == ".env" or any(rel.startswith(prefix) for prefix in PRIVATE_PREFIXES[1:]):
            record.update({
                "classification": "retained-local-private-state",
                "sha256": None,
                "hash_policy": "omitted-without-reading",
            })
        elif path.is_symlink():
            record.update({
                "classification": "retained-symlink",
                "sha256": None,
                "target": str(path.readlink()),
            })
        else:
            donor_hash = sha256(path)
            record["sha256"] = donor_hash
            if target.is_file():
                canonical_hash = sha256(target)
                record["canonical_sha256"] = canonical_hash
                if donor_hash == canonical_hash:
                    record["classification"] = "integrated-byte-identical"
                else:
                    oid, commits = historical_commits(repo, path, rel)
                    record["git_blob"] = oid
                    record["historical_canonical_commits"] = commits
                    record["classification"] = (
                        "superseded-historical-canonical-blob"
                        if commits
                        else "divergent-retained-donor"
                    )
            else:
                record["classification"] = "donor-only-retained"
        if rel in CURATED_DISPOSITIONS:
            record["curated_disposition"] = CURATED_DISPOSITIONS[rel]
        records.append(record)

    classifications = Counter(record["classification"] for record in records)
    status_top = Counter(entry["path"].split("/", 1)[0] for entry in status)
    head = run(repo, "git", "rev-parse", "HEAD").stdout.decode().strip()
    return {
        "schema_version": SCHEMA_VERSION,
        "repository": str(repo),
        "head": head,
        "canonical": str(canonical),
        "retained_donor": str(donor),
        "policy": {
            "donor": "Retained physically and ignored only after this hash-bound audit; new implementation belongs in canonical Node AI.",
            "private_state": "Paths are recorded without opening or hashing their contents.",
            "proof_limit": "Byte identity and Git history establish file disposition, not runtime capability quality.",
        },
        "git_status_before_consolidation": {
            "entries": len(status),
            "status_counts": dict(sorted(Counter(item["status"] for item in status).items())),
            "top_level_counts": dict(sorted(status_top.items())),
        },
        "donor_summary": {
            "files": len(records),
            "classification_counts": dict(sorted(classifications.items())),
            "curated_dispositions": len(CURATED_DISPOSITIONS),
        },
        "files": records,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--canonical", type=Path, required=True)
    parser.add_argument("--donor", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    repo = args.repo.expanduser().resolve(strict=True)
    canonical = args.canonical.expanduser().resolve(strict=True)
    donor = args.donor.expanduser().resolve(strict=True)
    payload = audit(repo, canonical, donor)
    rendered = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    if args.output:
        output = args.output.expanduser()
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(rendered)
    print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
