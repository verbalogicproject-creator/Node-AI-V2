#!/usr/bin/env python3
"""Provenance, licensing, and coverage contracts for Codex knowledge sources.

The installed CLI, official documentation, and runtime-generated catalogs are
separate evidence classes. Raw documentation remains outside Git unless its
catalog entry names a redistribution license.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlparse


SOURCE_CATALOG_SCHEMA = "node-ai-codex-source-catalog-v1"
SOURCE_LEDGER_SCHEMA = "node-ai-codex-source-ledger-v1"
DOC_CORPUS_SCHEMA = "node-ai-codex-doc-corpus-v1"
DOC_DOCUMENT_SCHEMA = "node-ai-codex-doc-document-v1"
RUNTIME_CAPTURE_SCHEMA = "node-ai-codex-runtime-capture-v1"
COVERAGE_SCHEMA = "node-ai-codex-source-coverage-v1"

ALLOWED_DOC_HOSTS = {"learn.chatgpt.com", "developers.openai.com"}
RUNTIME_SHELLS = ("bash", "elvish", "fish", "powershell", "zsh")
_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_LINK = re.compile(r"\[([^\]]+)\]\((https?://[^)]+|/[^)]+)\)")
_INLINE_CODE = re.compile(r"`([^`\n]+)`")
_CLI_COMMAND = re.compile(r"(?<![\w-])(codex(?:\s+[a-z][a-z0-9_-]*)*)")
_OPTION = re.compile(r"(?<![\w-])(--?[A-Za-z0-9][A-Za-z0-9_-]*)")
_FEATURE = re.compile(
    r"^(\S+)\s{2,}(stable|experimental|under development|deprecated|removed)\s{2,}(true|false)\s*$"
)
_MDX_CONTAINERS = {"ContentModeSwitch", "WorkflowSteps", "ToggleSection", "Tabs"}


class SourceContractError(RuntimeError):
    """Raised when source provenance or lossless accounting is invalid."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_digest(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return sha256_bytes(payload.encode("utf-8"))


def read_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def validate_source_catalog(catalog: dict[str, Any]) -> None:
    if catalog.get("schema_version") != SOURCE_CATALOG_SCHEMA:
        raise SourceContractError("unsupported source catalog schema")
    sources = catalog.get("sources")
    if not isinstance(sources, list) or not sources:
        raise SourceContractError("source catalog must contain sources")
    ids: set[str] = set()
    cache_files: set[str] = set()
    required_fields = {
        "source_id", "title", "url", "category", "required", "authority",
        "acquisition", "license", "cache_file",
    }
    for source in sources:
        if set(source) != required_fields:
            raise SourceContractError(f"unexpected source fields for {source.get('source_id')}")
        source_id = source["source_id"]
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", source_id) or source_id in ids:
            raise SourceContractError(f"invalid or duplicate source id: {source_id}")
        ids.add(source_id)
        parsed = urlparse(source["url"])
        if parsed.scheme != "https" or parsed.hostname not in ALLOWED_DOC_HOSTS | {"github.com"}:
            raise SourceContractError(f"source is not on an allowed official host: {source['url']}")
        if parsed.hostname == "github.com" and not parsed.path.startswith("/openai/codex"):
            raise SourceContractError(f"GitHub source is outside openai/codex: {source['url']}")
        cache_file = source["cache_file"]
        if Path(cache_file).name != cache_file or cache_file in cache_files:
            raise SourceContractError(f"unsafe or duplicate cache file: {cache_file}")
        cache_files.add(cache_file)
        license_info = source["license"]
        if license_info.get("status") not in {"apache-2.0", "unconfirmed"}:
            raise SourceContractError(f"unsupported license status for {source_id}")
        expected_policy = "include-with-attribution" if license_info["status"] == "apache-2.0" else "exclude-raw-from-git"
        if license_info.get("raw_commit_policy") != expected_policy:
            raise SourceContractError(f"unsafe raw commit policy for {source_id}")
        transports = source["acquisition"]
        if not isinstance(transports, list) or not transports:
            raise SourceContractError(f"source has no acquisition transport: {source_id}")


def _line_records(raw: bytes) -> tuple[list[dict[str, Any]], bool]:
    records: list[dict[str, Any]] = []
    offset = 0
    utf8 = True
    for number, raw_line in enumerate(raw.splitlines(keepends=True), start=1):
        try:
            decoded = raw_line.decode("utf-8")
        except UnicodeDecodeError:
            decoded = raw_line.decode("utf-8", errors="replace")
            utf8 = False
        content = decoded
        newline = ""
        if content.endswith("\r\n"):
            content, newline = content[:-2], "\r\n"
        elif content.endswith("\n") or content.endswith("\r"):
            content, newline = content[:-1], content[-1]
        records.append({
            "line_number": number,
            "byte_start": offset,
            "byte_end": offset + len(raw_line),
            "raw": decoded,
            "content": content,
            "newline": newline,
            "classification": None,
        })
        offset += len(raw_line)
    if offset != len(raw):
        raise SourceContractError("line accounting did not consume all bytes")
    return records, utf8


def parse_markdown_document(source_id: str, cache_file: str, raw: bytes) -> dict[str, Any]:
    """Parse useful Markdown structure while retaining every byte and unknown MDX."""
    lines, utf8 = _line_records(raw)
    headings: list[dict[str, Any]] = []
    links: list[dict[str, Any]] = []
    inline_code: list[dict[str, Any]] = []
    code_blocks: list[dict[str, Any]] = []
    unparsed: list[dict[str, Any]] = []
    frontmatter = bool(lines and lines[0]["content"] == "---")
    in_frontmatter = frontmatter
    in_fence = False
    fence_marker = ""
    current_code: dict[str, Any] | None = None

    for line in lines:
        content = line["content"]
        stripped = content.strip()
        if in_frontmatter:
            line["classification"] = "frontmatter"
            if line["line_number"] > 1 and stripped == "---":
                in_frontmatter = False
            continue
        fence = re.match(r"^\s*(```+|~~~+)(.*)$", content)
        if fence:
            marker = fence.group(1)
            line["classification"] = "code_fence"
            if not in_fence:
                in_fence = True
                fence_marker = marker[0]
                current_code = {
                    "language": fence.group(2).strip() or None,
                    "line_start": line["line_number"],
                    "line_end": line["line_number"],
                    "text": "",
                }
            elif marker[0] == fence_marker:
                in_fence = False
                assert current_code is not None
                current_code["line_end"] = line["line_number"]
                code_blocks.append(current_code)
                current_code = None
            continue
        if in_fence:
            line["classification"] = "code"
            assert current_code is not None
            current_code["text"] += line["raw"]
            continue
        heading = _HEADING.fullmatch(content)
        if heading:
            line["classification"] = "heading"
            headings.append({"level": len(heading.group(1)), "text": heading.group(2), "line": line["line_number"]})
        elif stripped == "":
            line["classification"] = "blank"
        elif re.match(r"^\s*</?([A-Z][A-Za-z0-9_.:-]*)(?:\s|>|/)", content):
            component = re.match(r"^\s*</?([A-Z][A-Za-z0-9_.:-]*)", content).group(1)
            if component in _MDX_CONTAINERS:
                line["classification"] = "mdx_structure"
            else:
                line["classification"] = "unparsed_mdx"
                unparsed.append({"reason": "mdx-component-requires-rendered-or-source-data-adapter", "component": component, "line": line["line_number"], "raw": line["raw"]})
        else:
            line["classification"] = "markdown"
        for match in _LINK.finditer(content):
            links.append({"label": match.group(1), "target": match.group(2), "line": line["line_number"]})
        for match in _INLINE_CODE.finditer(content):
            inline_code.append({"text": match.group(1), "line": line["line_number"]})

    if in_frontmatter:
        unparsed.append({"reason": "unterminated-frontmatter", "line": 1, "raw": lines[0]["raw"]})
    if in_fence and current_code is not None:
        unparsed.append({"reason": "unterminated-code-fence", "line": current_code["line_start"], "raw": current_code["text"]})
    if any(line["classification"] is None for line in lines):
        raise SourceContractError(f"unaccounted Markdown line in {source_id}")
    decoded = "".join(line["raw"] for line in lines)
    round_trip = utf8 and decoded.encode("utf-8") == raw
    return {
        "schema_version": DOC_DOCUMENT_SCHEMA,
        "source_id": source_id,
        "source": {"cache_file": cache_file, "bytes": len(raw), "sha256": sha256_bytes(raw)},
        "headings": headings,
        "links": links,
        "inline_code": inline_code,
        "code_blocks": code_blocks,
        "unparsed": unparsed,
        "line_accounting": lines,
        "integrity": {
            "source_line_count": len(lines),
            "accounted_line_count": len(lines),
            "unparsed_line_count": sum(1 for line in lines if line["classification"].startswith("unparsed")),
            "utf8_round_trip": round_trip,
            "decode_replacements": not utf8,
        },
    }


def _safe_cache_path(cache_root: Path, cache_file: str) -> Path:
    candidate = (cache_root / cache_file).resolve()
    root = cache_root.resolve()
    if root not in candidate.parents:
        raise SourceContractError(f"cache file escapes root: {cache_file}")
    return candidate


def build_doc_corpus(catalog: dict[str, Any], cache_root: Path) -> dict[str, Any]:
    validate_source_catalog(catalog)
    documents: list[dict[str, Any]] = []
    missing: list[str] = []
    for source in catalog["sources"]:
        path = _safe_cache_path(cache_root, source["cache_file"])
        if not path.is_file():
            missing.append(source["source_id"])
            continue
        documents.append(parse_markdown_document(source["source_id"], source["cache_file"], path.read_bytes()))
    total_lines = sum(doc["integrity"]["source_line_count"] for doc in documents)
    return {
        "schema_version": DOC_CORPUS_SCHEMA,
        "catalog_sha256": canonical_digest(catalog),
        "documents": documents,
        "missing_source_ids": missing,
        "summary": {
            "catalog_sources": len(catalog["sources"]),
            "captured_sources": len(documents),
            "missing_sources": len(missing),
            "source_lines": total_lines,
            "accounted_lines": total_lines,
            "unparsed_lines": sum(doc["integrity"]["unparsed_line_count"] for doc in documents),
            "utf8_round_trip_documents": sum(1 for doc in documents if doc["integrity"]["utf8_round_trip"]),
        },
    }


def build_source_ledger(
    catalog: dict[str, Any],
    corpus: dict[str, Any],
    receipts: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build a Git-safe ledger: hashes and counts are retained, raw prose is not."""
    validate_source_catalog(catalog)
    docs = {doc["source_id"]: doc for doc in corpus.get("documents", [])}
    receipts = receipts or {}
    entries: list[dict[str, Any]] = []
    for source in catalog["sources"]:
        doc = docs.get(source["source_id"])
        receipt = receipts.get(source["source_id"])
        entry = {
            "source_id": source["source_id"],
            "title": source["title"],
            "url": source["url"],
            "category": source["category"],
            "required": source["required"],
            "authority": source["authority"],
            "acquisition_priority": source["acquisition"],
            "license": source["license"],
            "capture": None,
            "retrieval": receipt,
        }
        if doc:
            entry["capture"] = {
                **doc["source"],
                "source_lines": doc["integrity"]["source_line_count"],
                "unparsed_lines": doc["integrity"]["unparsed_line_count"],
                "utf8_round_trip": doc["integrity"]["utf8_round_trip"],
                "heading_count": len(doc["headings"]),
                "link_count": len(doc["links"]),
                "inline_code_count": len(doc["inline_code"]),
                "code_block_count": len(doc["code_blocks"]),
            }
        entries.append(entry)
    ledger = {
        "schema_version": SOURCE_LEDGER_SCHEMA,
        "catalog_sha256": canonical_digest(catalog),
        "raw_storage_policy": {
            "unconfirmed_license": "local ignored cache only; do not commit or redistribute",
            "apache_2_0": "may be included with license and attribution",
            "database_projection": "preserve source identity and do not silently merge conflicting claims",
        },
        "sources": entries,
        "summary": {
            "catalog_sources": len(entries),
            "captured_sources": sum(entry["capture"] is not None for entry in entries),
            "required_sources": sum(entry["required"] for entry in entries),
            "missing_required_sources": [entry["source_id"] for entry in entries if entry["required"] and entry["capture"] is None],
            "unconfirmed_license_sources": sum(entry["license"]["status"] == "unconfirmed" for entry in entries),
            "apache_2_0_sources": sum(entry["license"]["status"] == "apache-2.0" for entry in entries),
        },
    }
    return ledger


def _run_read_only(argv: list[str], timeout_seconds: float) -> tuple[bytes, bytes, int | None, bool]:
    env = os.environ.copy()
    env.update({"NO_COLOR": "1", "CLICOLOR": "0", "TERM": "dumb", "COLUMNS": "100"})
    try:
        result = subprocess.run(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
            timeout=timeout_seconds,
            env=env,
        )
        return result.stdout, result.stderr, result.returncode, False
    except subprocess.TimeoutExpired as exc:
        return exc.stdout or b"", exc.stderr or b"", None, True


def _runtime_record(root: Path, name: str, argv: list[str], stdout: bytes, stderr: bytes, code: int | None, timeout: bool) -> dict[str, Any]:
    raw = root / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    out_path = raw / f"{name}.stdout.txt"
    err_path = raw / f"{name}.stderr.txt"
    out_path.write_bytes(stdout)
    err_path.write_bytes(stderr)
    return {
        "argv": argv,
        "exit_code": code,
        "timed_out": timeout,
        "stdout": {"path": out_path.relative_to(root).as_posix(), "bytes": len(stdout), "sha256": sha256_bytes(stdout)},
        "stderr": {"path": err_path.relative_to(root).as_posix(), "bytes": len(stderr), "sha256": sha256_bytes(stderr)},
    }


def capture_runtime_catalogs(codex_binary: str, output_dir: Path, timeout_seconds: float = 15.0) -> dict[str, Any]:
    """Capture feature state and generated completions without invoking a shell."""
    if output_dir.exists() or timeout_seconds <= 0:
        raise SourceContractError("runtime output must not exist and timeout must be positive")
    resolved = shutil.which(codex_binary)
    if resolved is None:
        candidate = Path(codex_binary).expanduser()
        if candidate.is_file() and os.access(candidate, os.X_OK):
            resolved = str(candidate.resolve())
    if resolved is None:
        raise SourceContractError(f"Codex executable not found: {codex_binary}")
    temp = output_dir.parent / f".{output_dir.name}.tmp-{uuid.uuid4().hex}"
    temp.mkdir(parents=True)
    invocations = [
        ("version", [resolved, "--version"]),
        ("features-list", [resolved, "features", "list"]),
        *((f"completion-{shell}", [resolved, "completion", shell]) for shell in RUNTIME_SHELLS),
    ]
    try:
        records = []
        for name, argv in invocations:
            stdout, stderr, code, timeout = _run_read_only(argv, timeout_seconds)
            record = _runtime_record(temp, name, ["codex", *argv[1:]], stdout, stderr, code, timeout)
            record["kind"] = "version" if name == "version" else "feature-state" if name == "features-list" else "shell-completion"
            records.append(record)
        if any(record["exit_code"] != 0 or record["timed_out"] for record in records):
            raise SourceContractError("one or more runtime catalog captures failed")
        features_text = (temp / records[1]["stdout"]["path"]).read_text(encoding="utf-8")
        features = []
        unknown_feature_lines = []
        for number, line in enumerate(features_text.splitlines(), start=1):
            match = _FEATURE.fullmatch(line)
            if match:
                features.append({"name": match.group(1), "stage": match.group(2), "effective": match.group(3) == "true", "line": number})
            elif line.strip():
                unknown_feature_lines.append({"line": number, "raw": line})
        manifest = {
            "schema_version": RUNTIME_CAPTURE_SCHEMA,
            "captured_at": utc_now(),
            "codex_binary": {"requested": codex_binary, "resolved": str(Path(resolved).resolve())},
            "policy": {
                "shell": False,
                "stdin": "DEVNULL",
                "feature_state_is_machine_specific": True,
                "allowed_invocations": ["codex --version", "codex features list", "codex completion SHELL"],
            },
            "records": records,
            "features": features,
            "unparsed_feature_lines": unknown_feature_lines,
            "summary": {
                "feature_count": len(features),
                "enabled_features": sum(feature["effective"] for feature in features),
                "unparsed_feature_lines": len(unknown_feature_lines),
                "completion_shells": len(RUNTIME_SHELLS),
            },
        }
        write_json(temp / "manifest.json", manifest)
        os.replace(temp, output_dir)
        return manifest
    except BaseException:
        shutil.rmtree(temp, ignore_errors=True)
        raise


def validate_runtime_capture(root: Path) -> dict[str, Any]:
    manifest = read_json(root / "manifest.json")
    if manifest.get("schema_version") != RUNTIME_CAPTURE_SCHEMA:
        raise SourceContractError("unsupported runtime capture schema")
    allowed = {
        ("codex", "--version"),
        ("codex", "features", "list"),
        *(("codex", "completion", shell) for shell in RUNTIME_SHELLS),
    }
    if {tuple(record["argv"]) for record in manifest.get("records", [])} != allowed:
        raise SourceContractError("runtime capture invocation set is incomplete or unsafe")
    for record in manifest["records"]:
        if record.get("exit_code") != 0 or record.get("timed_out"):
            raise SourceContractError("runtime capture contains a failure")
        for stream in ("stdout", "stderr"):
            descriptor = record[stream]
            path = _safe_cache_path(root, descriptor["path"])
            data = path.read_bytes()
            if len(data) != descriptor["bytes"] or sha256_bytes(data) != descriptor["sha256"]:
                raise SourceContractError("runtime stream integrity failure")
    return manifest


def _doc_text(document: dict[str, Any]) -> str:
    return "".join(line["raw"] for line in document.get("line_accounting", []))


def build_coverage_report(cli_corpus: dict[str, Any], docs_corpus: dict[str, Any], runtime: dict[str, Any]) -> dict[str, Any]:
    """Compare evidence classes without treating prose-shaped candidates as facts."""
    cli_commands = {"codex"}
    cli_options: set[str] = set()
    for document in cli_corpus.get("documents", []):
        path = document.get("command_path", [])
        cli_commands.add(" ".join(["codex", *path]))
        cli_options.update(option for item in document.get("options", []) for option in item.get("forms", []))

    docs_by_id = {document["source_id"]: _doc_text(document) for document in docs_corpus.get("documents", [])}
    docs_text = "\n".join(docs_by_id.values())
    normalized_docs_text = re.sub(r"\s+", " ", docs_text)
    documented_installed = sorted(
        command for command in cli_commands
        if re.search(r"(?<![A-Za-z0-9_-])" + re.escape(command) + r"(?![A-Za-z0-9_-])", normalized_docs_text)
    )
    installed_without_mention = sorted(cli_commands - set(documented_installed))

    fragments: list[str] = []
    for document in docs_corpus.get("documents", []):
        fragments.extend(item["text"] for item in document.get("inline_code", []))
        for block in document.get("code_blocks", []):
            fragments.extend(block["text"].splitlines())
    candidates: set[str] = set()
    known_top_level = {command.split()[1] for command in cli_commands if len(command.split()) > 1}
    for fragment in fragments:
        for match in re.finditer(r"(?<![\w-])codex(?:[ \t]+[a-z][a-z0-9_-]*)*", fragment):
            tokens = match.group(0).split()
            if len(tokens) > 1 and tokens[1] not in known_top_level:
                candidates.add(" ".join(tokens[:2]))

    documented_options = {match.group(1) for match in _OPTION.finditer(docs_text)}
    shared_options = sorted(cli_options & documented_options)
    conflicts: list[dict[str, Any]] = []
    removal_text = docs_by_id.get("mcp-server-removal", "").lower()
    if "codex mcp-server" in cli_commands and "removed" in removal_text:
        conflicts.append({
            "type": "DOCUMENTED_REMOVAL_STILL_EXPOSED_BY_INSTALLED_CLI",
            "subject": "codex mcp-server",
            "installed_evidence": "version-pinned recursive --help corpus",
            "documentation_source_id": "mcp-server-removal",
            "disposition": "retain both source claims and require human review before semantic resolution or promotion",
        })
    return {
        "schema_version": COVERAGE_SCHEMA,
        "inputs": {
            "cli_corpus_sha256": canonical_digest(cli_corpus),
            "docs_corpus_sha256": canonical_digest(docs_corpus),
            "runtime_manifest_sha256": canonical_digest(runtime),
        },
        "commands": {
            "installed_count": len(cli_commands),
            "documented_installed_count": len(documented_installed),
            "documented_installed": documented_installed,
            "installed_without_doc_mention": installed_without_mention,
            "unresolved_documentation_candidates": sorted(candidates),
        },
        "options": {
            "installed_distinct_count": len(cli_options),
            "documented_mention_distinct_count": len(documented_options),
            "shared_count": len(shared_options),
            "installed_without_doc_mention": sorted(cli_options - documented_options),
            "documentation_only_mentions": sorted(documented_options - cli_options),
        },
        "runtime_features": {
            "count": len(runtime.get("features", [])),
            "enabled": sorted(feature["name"] for feature in runtime.get("features", []) if feature["effective"]),
            "by_stage": {
                stage: sorted(feature["name"] for feature in runtime.get("features", []) if feature["stage"] == stage)
                for stage in ("stable", "experimental", "under development", "deprecated", "removed")
            },
        },
        "unparsed": {
            "documentation_lines": sum(doc["integrity"]["unparsed_line_count"] for doc in docs_corpus.get("documents", [])),
            "runtime_feature_lines": len(runtime.get("unparsed_feature_lines", [])),
        },
        "source_conflicts": conflicts,
        "policy": {
            "installed_cli_authority": "version-pinned observed command surface",
            "official_docs_authority": "documented semantics and cross-surface capabilities",
            "candidate_rule": "prose-shaped command candidates are not promoted to facts",
            "conflict_resolution": "no silent overwrite; AI analysis is advisory and human acceptance is required",
        },
    }
