#!/usr/bin/env python3
"""Lossless capture, parsing, and drift contracts for Codex CLI help.

Raw bytes are authoritative. Structured fields are a reversible projection whose
source spans always point back to a captured raw file.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import uuid
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


CAPTURE_SCHEMA = "node-ai-codex-help-capture-v1"
CORPUS_SCHEMA = "node-ai-codex-help-corpus-v1"
DOCUMENT_SCHEMA = "node-ai-codex-help-document-v1"
DRIFT_SCHEMA = "node-ai-codex-help-drift-v1"
AI_REVIEW_SCHEMA = "node-ai-codex-help-ai-review-v1"

_COMMAND_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
_SECTION = re.compile(r"^([A-Za-z][A-Za-z0-9 /_-]*):$")
_COMMAND_ITEM = re.compile(r"^ {2}([A-Za-z0-9][A-Za-z0-9_-]*)(?: {2,}(.*))?$")
_OPTION_ITEM = re.compile(r"^(?: {2}| {6})(-{1,2}[A-Za-z0-9][A-Za-z0-9_-]*(?:.*))$")
_OPTION_FORM = re.compile(r"(?<![A-Za-z0-9_-])(-{1,2}[A-Za-z0-9][A-Za-z0-9_-]*)")
_ARGUMENT_ITEM = re.compile(r"^ {2}((?:\[[^\n]+\]|<[^\n]+>)(?:\.\.\.)?)\s*$")
_ALIASES = re.compile(r"\[aliases?:\s*([^\]]+)\]", re.IGNORECASE)
_DEFAULT = re.compile(r"\[default:\s*([^\]]+)\]", re.IGNORECASE)
_POSSIBLE = re.compile(r"\[possible values:\s*([^\]]+)\]", re.IGNORECASE)


class ContractError(RuntimeError):
    """Raised when capture integrity or a contract invariant fails."""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_digest(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return sha256_bytes(payload.encode("utf-8"))


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def read_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def command_slug(command_path: Iterable[str]) -> str:
    parts = list(command_path)
    return "root" if not parts else "__".join(parts)


def extract_subcommands(help_text: str) -> list[str]:
    """Return only command rows from a top-level ``Commands:`` section."""
    in_commands = False
    found: list[str] = []
    for raw_line in help_text.splitlines():
        if raw_line == "Commands:":
            in_commands = True
            continue
        if in_commands and _SECTION.fullmatch(raw_line):
            break
        if not in_commands:
            continue
        match = _COMMAND_ITEM.fullmatch(raw_line)
        if match and match.group(1) not in found:
            found.append(match.group(1))
    return found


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


def _stream_record(
    temp_root: Path,
    logical_name: str,
    argv_display: list[str],
    stdout: bytes,
    stderr: bytes,
    exit_code: int | None,
    timed_out: bool,
) -> dict[str, Any]:
    raw_dir = temp_root / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    stdout_path = raw_dir / f"{logical_name}.stdout.txt"
    stderr_path = raw_dir / f"{logical_name}.stderr.txt"
    stdout_path.write_bytes(stdout)
    stderr_path.write_bytes(stderr)
    return {
        "argv": argv_display,
        "exit_code": exit_code,
        "timed_out": timed_out,
        "stdout": {
            "path": stdout_path.relative_to(temp_root).as_posix(),
            "bytes": len(stdout),
            "sha256": sha256_bytes(stdout),
        },
        "stderr": {
            "path": stderr_path.relative_to(temp_root).as_posix(),
            "bytes": len(stderr),
            "sha256": sha256_bytes(stderr),
        },
    }


def capture_help_tree(
    codex_binary: str,
    output_dir: Path,
    *,
    max_depth: int = 5,
    max_commands: int = 512,
    timeout_seconds: float = 10.0,
) -> dict[str, Any]:
    """Capture ``--version`` and recursive ``--help`` output without a shell."""
    if max_depth < 0 or max_commands < 1 or timeout_seconds <= 0:
        raise ContractError("capture limits must be positive")
    if output_dir.exists():
        raise ContractError(f"output already exists: {output_dir}")

    resolved = shutil.which(codex_binary)
    if resolved is None:
        candidate = Path(codex_binary).expanduser()
        if candidate.is_file() and os.access(candidate, os.X_OK):
            resolved = str(candidate.resolve())
    if resolved is None:
        raise ContractError(f"Codex executable not found: {codex_binary}")

    temp_root = output_dir.parent / f".{output_dir.name}.tmp-{uuid.uuid4().hex}"
    temp_root.mkdir(parents=True)
    try:
        version_out, version_err, version_code, version_timeout = _run_read_only(
            [resolved, "--version"], timeout_seconds
        )
        version = _stream_record(
            temp_root,
            "version",
            ["codex", "--version"],
            version_out,
            version_err,
            version_code,
            version_timeout,
        )
        version["text"] = version_out.decode("utf-8", errors="replace").strip()

        queue: deque[tuple[str, ...]] = deque([tuple()])
        seen: set[tuple[str, ...]] = set()
        records: list[dict[str, Any]] = []
        discovery_omissions: list[dict[str, Any]] = []
        discovery_truncated = False
        while queue:
            path = queue.popleft()
            if path in seen:
                continue
            if len(records) >= max_commands:
                discovery_truncated = True
                break
            seen.add(path)
            argv = [resolved, *path, "--help"]
            stdout, stderr, exit_code, timed_out = _run_read_only(argv, timeout_seconds)
            record = _stream_record(
                temp_root,
                command_slug(path),
                ["codex", *path, "--help"],
                stdout,
                stderr,
                exit_code,
                timed_out,
            )
            record["command_path"] = list(path)
            children: list[str] = []
            if exit_code == 0 and not timed_out:
                children = extract_subcommands(stdout.decode("utf-8", errors="replace"))
                if len(path) < max_depth:
                    for child in children:
                        if not _COMMAND_NAME.fullmatch(child):
                            raise ContractError(f"unsafe discovered command token: {child!r}")
                        if child == "help":
                            discovery_omissions.append({
                                "command_path": [*path, child],
                                "reason": "clap-help-pseudo-command-is-represented-by-parent-and-does-not-accept---help",
                            })
                            continue
                        queue.append((*path, child))
                elif children:
                    discovery_truncated = True
            record["discovered_subcommands"] = children
            records.append(record)

        manifest = {
            "schema_version": CAPTURE_SCHEMA,
            "captured_at": utc_now(),
            "codex_binary": {"requested": codex_binary, "resolved": str(Path(resolved).resolve())},
            "version": version,
            "policy": {
                "allowed_invocations": ["codex --version", "codex [SUBCOMMAND ...] --help"],
                "shell": False,
                "stdin": "DEVNULL",
            },
            "limits": {
                "max_depth": max_depth,
                "max_commands": max_commands,
                "timeout_seconds": timeout_seconds,
            },
            "discovery_truncated": discovery_truncated,
            "discovery_omissions": discovery_omissions,
            "commands": records,
        }
        write_json(temp_root / "manifest.json", manifest)
        os.replace(temp_root, output_dir)
        return manifest
    except BaseException:
        shutil.rmtree(temp_root, ignore_errors=True)
        raise


def _safe_capture_file(capture_root: Path, relative: str) -> Path:
    candidate = (capture_root / relative).resolve()
    root = capture_root.resolve()
    if candidate != root and root not in candidate.parents:
        raise ContractError(f"capture path escapes root: {relative}")
    return candidate


def _verified_bytes(capture_root: Path, descriptor: dict[str, Any]) -> bytes:
    path = _safe_capture_file(capture_root, descriptor["path"])
    data = path.read_bytes()
    if len(data) != descriptor["bytes"]:
        raise ContractError(f"byte-count mismatch: {descriptor['path']}")
    if sha256_bytes(data) != descriptor["sha256"]:
        raise ContractError(f"digest mismatch: {descriptor['path']}")
    return data


def _source_ref(file_path: str, file_sha: str, lines: list[dict[str, Any]]) -> dict[str, Any]:
    payload = "".join(line["raw"] for line in lines).encode("utf-8")
    return {
        "file": file_path,
        "file_sha256": file_sha,
        "line_start": lines[0]["line_number"],
        "line_end": lines[-1]["line_number"],
        "byte_start": lines[0]["byte_start"],
        "byte_end": lines[-1]["byte_end"],
        "decoded_span_sha256": sha256_bytes(payload),
    }


def _line_records(raw: bytes) -> tuple[list[dict[str, Any]], bool]:
    records: list[dict[str, Any]] = []
    offset = 0
    decoded_losslessly = True
    for number, raw_line in enumerate(raw.splitlines(keepends=True), start=1):
        try:
            decoded = raw_line.decode("utf-8")
        except UnicodeDecodeError:
            decoded = raw_line.decode("utf-8", errors="replace")
            decoded_losslessly = False
        newline = ""
        content = decoded
        if content.endswith("\r\n"):
            content, newline = content[:-2], "\r\n"
        elif content.endswith("\n") or content.endswith("\r"):
            content, newline = content[:-1], content[-1]
        records.append(
            {
                "line_number": number,
                "byte_start": offset,
                "byte_end": offset + len(raw_line),
                "raw": decoded,
                "content": content,
                "newline": newline,
                "classification": None,
                "section": None,
                "entity_id": None,
            }
        )
        offset += len(raw_line)
    if not records and raw == b"":
        return [], True
    if offset != len(raw):
        raise ContractError("physical line accounting did not consume all bytes")
    return records, decoded_losslessly


def _metadata_from_description(description: str) -> dict[str, Any]:
    aliases_match = _ALIASES.search(description)
    default_match = _DEFAULT.search(description)
    possible_match = _POSSIBLE.search(description)
    examples: list[str] = []
    for line in description.splitlines():
        marker = re.search(r"\bExamples?:\s*(.+)$", line, re.IGNORECASE)
        if marker:
            examples.append(marker.group(1).strip())
    return {
        "aliases": [part.strip() for part in aliases_match.group(1).split(",")] if aliases_match else [],
        "default": default_match.group(1).strip() if default_match else None,
        "possible_values": [part.strip() for part in possible_match.group(1).split(",")] if possible_match else [],
        "examples": examples,
    }


def _finish_entity(entity: dict[str, Any], file_path: str, file_sha: str) -> dict[str, Any]:
    lines = entity.pop("_lines")
    description_lines = entity.pop("_description_lines")
    entity["description"] = "\n".join(line["content"].strip() for line in description_lines).strip()
    entity.update(_metadata_from_description(entity["description"]))
    entity["source"] = _source_ref(file_path, file_sha, lines)
    return entity


def parse_help_document(command_path: list[str], file_path: str, file_sha: str, raw: bytes) -> dict[str, Any]:
    lines, decoded_losslessly = _line_records(raw)
    known_sections = {"Usage", "Commands", "Arguments", "Options", "Example", "Examples"}
    section: str | None = None
    section_known = False
    current: dict[str, Any] | None = None
    usage: list[dict[str, Any]] = []
    examples: list[dict[str, Any]] = []
    commands: list[dict[str, Any]] = []
    arguments: list[dict[str, Any]] = []
    options: list[dict[str, Any]] = []
    preamble: list[dict[str, Any]] = []
    unparsed: list[dict[str, Any]] = []

    def finish_current() -> None:
        nonlocal current
        if current is None:
            return
        target = {"command": commands, "argument": arguments, "option": options}[current["kind"]]
        target.append(_finish_entity(current, file_path, file_sha))
        current = None

    for line in lines:
        content = line["content"]
        inline_usage = re.fullmatch(r"Usage:\s+(.+)", content)
        if inline_usage:
            finish_current()
            section = "Usage"
            section_known = True
            line["classification"] = "usage"
            line["section"] = section
            usage.append({"text": inline_usage.group(1), "source": _source_ref(file_path, file_sha, [line])})
            continue
        header = _SECTION.fullmatch(content)
        if header:
            finish_current()
            section = header.group(1)
            section_known = section in known_sections
            line["classification"] = "section_header" if section_known else "unparsed_section_header"
            line["section"] = section
            if not section_known:
                unparsed.append({"reason": "unknown-section-header", "source": _source_ref(file_path, file_sha, [line]), "raw": line["raw"]})
            continue
        line["section"] = section
        if content.strip() == "":
            if current is not None and section in {"Commands", "Arguments", "Options"}:
                line["classification"] = "description_blank"
                line["entity_id"] = current["id"]
                current["_lines"].append(line)
                current["_description_lines"].append(line)
            else:
                line["classification"] = "blank"
            continue
        if section == "Usage":
            finish_current()
            line["classification"] = "usage"
            usage.append({"text": content.strip(), "source": _source_ref(file_path, file_sha, [line])})
            continue
        if section in {"Example", "Examples"}:
            finish_current()
            line["classification"] = "example"
            examples.append({"text": content.strip(), "source": _source_ref(file_path, file_sha, [line])})
            continue

        match: re.Match[str] | None = None
        kind: str | None = None
        header_text: str | None = None
        if section == "Commands":
            match = _COMMAND_ITEM.fullmatch(content)
            if match:
                kind, header_text = "command", match.group(1)
        elif section == "Arguments":
            match = _ARGUMENT_ITEM.fullmatch(content)
            if match:
                kind, header_text = "argument", match.group(1)
        elif section == "Options":
            match = _OPTION_ITEM.fullmatch(content)
            if match:
                kind, header_text = "option", match.group(1).rstrip()

        if kind and header_text is not None:
            finish_current()
            entity_id = f"{'root' if not command_path else '.'.join(command_path)}:{kind}:{len(commands) + len(arguments) + len(options)}"
            line["classification"] = f"{kind}_header"
            line["entity_id"] = entity_id
            current = {
                "id": entity_id,
                "kind": kind,
                "raw_header": header_text,
                "_lines": [line],
                "_description_lines": [],
            }
            if kind == "command":
                current["name"] = match.group(1)
                if match.group(2):
                    synthetic = dict(line)
                    synthetic["content"] = match.group(2)
                    current["_description_lines"].append(synthetic)
            elif kind == "argument":
                current["name"] = header_text
                current["value_expression"] = header_text
            else:
                forms = _OPTION_FORM.findall(header_text)
                current["name"] = next((form for form in forms if form.startswith("--")), forms[0] if forms else header_text)
                current["forms"] = forms
                last_form_end = max((m.end() for m in _OPTION_FORM.finditer(header_text)), default=0)
                current["value_expression"] = header_text[last_form_end:].strip(" ,") or None
            continue

        if current is not None and section in {"Commands", "Arguments", "Options"} and content.startswith(" "):
            line["classification"] = "description_continuation"
            line["entity_id"] = current["id"]
            current["_lines"].append(line)
            current["_description_lines"].append(line)
            continue

        finish_current()
        if section is None:
            line["classification"] = "preamble"
            preamble.append({"text": content, "source": _source_ref(file_path, file_sha, [line])})
        else:
            reason = "unknown-section-content" if not section_known else "unrecognized-known-section-content"
            line["classification"] = "unparsed"
            unparsed.append({"reason": reason, "source": _source_ref(file_path, file_sha, [line]), "raw": line["raw"]})
    finish_current()

    missing = [line["line_number"] for line in lines if line["classification"] is None]
    if missing:
        raise ContractError(f"unaccounted lines in {file_path}: {missing}")
    decoded_text = "".join(line["raw"] for line in lines)
    round_trip = decoded_losslessly and decoded_text.encode("utf-8") == raw
    return {
        "schema_version": DOCUMENT_SCHEMA,
        "command_path": command_path,
        "source": {"file": file_path, "sha256": file_sha, "bytes": len(raw)},
        "preamble": preamble,
        "usage": usage,
        "examples": examples,
        "commands": commands,
        "arguments": arguments,
        "options": options,
        "unparsed": unparsed,
        "line_accounting": lines,
        "integrity": {
            "source_line_count": len(lines),
            "accounted_line_count": len(lines) - len(missing),
            "unparsed_line_count": sum(1 for line in lines if line["classification"].startswith("unparsed")),
            "utf8_round_trip": round_trip,
            "decode_replacements": not decoded_losslessly,
        },
    }


def parse_capture(capture_root: Path) -> dict[str, Any]:
    manifest_path = capture_root / "manifest.json"
    manifest = read_json(manifest_path)
    if manifest.get("schema_version") != CAPTURE_SCHEMA:
        raise ContractError("unsupported capture schema")
    if manifest.get("version", {}).get("argv") != ["codex", "--version"]:
        raise ContractError("unsafe or inconsistent version argv")
    if manifest["version"].get("exit_code") != 0 or manifest["version"].get("timed_out"):
        raise ContractError("Codex version capture failed")
    _verified_bytes(capture_root, manifest["version"]["stdout"])
    _verified_bytes(capture_root, manifest["version"]["stderr"])
    documents: list[dict[str, Any]] = []
    relationships: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    records = manifest.get("commands", [])
    record_paths = [tuple(record["command_path"]) for record in records]
    if len(record_paths) != len(set(record_paths)):
        raise ContractError("capture contains duplicate command paths")
    record_path_set = set(record_paths)
    expected_omissions: set[tuple[str, ...]] = set()
    missing_help_pages: list[list[str]] = []
    for record in records:
        path = tuple(record["command_path"])
        if record.get("argv") != ["codex", *path, "--help"]:
            raise ContractError(f"unsafe or inconsistent help argv for {path}")
        for child in record.get("discovered_subcommands", []):
            child_path = (*path, child)
            if child == "help":
                expected_omissions.add(child_path)
            elif child_path not in record_path_set:
                missing_help_pages.append(list(child_path))
    declared_omissions = {tuple(item["command_path"]) for item in manifest.get("discovery_omissions", [])}
    if declared_omissions != expected_omissions:
        raise ContractError("discovery omission ledger does not match advertised help pseudo-commands")
    for record in records:
        stdout = _verified_bytes(capture_root, record["stdout"])
        _verified_bytes(capture_root, record["stderr"])
        rediscovered = extract_subcommands(stdout.decode("utf-8", errors="replace"))
        if rediscovered != record.get("discovered_subcommands", []):
            raise ContractError(f"subcommand discovery drift inside capture: {record['command_path']}")
        if record.get("exit_code") != 0 or record.get("timed_out"):
            failures.append({"command_path": record["command_path"], "exit_code": record.get("exit_code"), "timed_out": record.get("timed_out", False)})
        document = parse_help_document(
            record["command_path"], record["stdout"]["path"], record["stdout"]["sha256"], stdout
        )
        documents.append(document)
        parent = ["codex", *record["command_path"]]
        for command in document["commands"]:
            child = [*parent, command["name"]]
            relationships.append({"type": "HAS_SUBCOMMAND", "source": parent, "target": child, "source_ref": command["source"]})
            for alias in command["aliases"]:
                relationships.append({"type": "HAS_ALIAS", "source": child, "target": alias, "source_ref": command["source"]})

    total_lines = sum(doc["integrity"]["source_line_count"] for doc in documents)
    accounted = sum(doc["integrity"]["accounted_line_count"] for doc in documents)
    unparsed_lines = sum(doc["integrity"]["unparsed_line_count"] for doc in documents)
    corpus = {
        "schema_version": CORPUS_SCHEMA,
        "capture": {
            "manifest": "manifest.json",
            "manifest_sha256": sha256_bytes(manifest_path.read_bytes()),
            "capture_schema_version": manifest["schema_version"],
            "captured_at": manifest["captured_at"],
            "codex_version": manifest["version"].get("text", ""),
            "discovery_truncated": manifest.get("discovery_truncated", False),
        },
        "documents": documents,
        "relationships": relationships,
        "capture_failures": failures,
        "completeness": {
            "root_help_present": tuple() in record_path_set,
            "captured_help_pages": len(records),
            "advertised_subcommands": sum(len(record.get("discovered_subcommands", [])) for record in records),
            "omitted_help_pseudo_commands": [list(path) for path in sorted(expected_omissions)],
            "missing_help_pages": sorted(missing_help_pages),
        },
        "summary": {
            "document_count": len(documents),
            "relationship_count": len(relationships),
            "source_line_count": total_lines,
            "accounted_line_count": accounted,
            "unparsed_line_count": unparsed_lines,
            "line_coverage": 1.0 if total_lines == 0 else accounted / total_lines,
            "utf8_round_trip_documents": sum(1 for doc in documents if doc["integrity"]["utf8_round_trip"]),
        },
    }
    validate_corpus(corpus)
    return corpus


def validate_corpus(corpus: dict[str, Any]) -> None:
    if corpus.get("schema_version") != CORPUS_SCHEMA:
        raise ContractError("unsupported corpus schema")
    documents = corpus.get("documents")
    relationships = corpus.get("relationships")
    if not isinstance(documents, list) or not isinstance(relationships, list):
        raise ContractError("corpus documents and relationships must be arrays")
    paths = [tuple(document.get("command_path", [])) for document in documents]
    if len(paths) != len(set(paths)):
        raise ContractError("corpus contains duplicate document command paths")

    total_lines = 0
    total_unparsed = 0
    utf8_round_trips = 0
    for document in documents:
        lines = document.get("line_accounting")
        integrity = document.get("integrity", {})
        if not isinstance(lines, list):
            raise ContractError("document line accounting must be an array")
        previous_end = 0
        for expected_number, line in enumerate(lines, start=1):
            if line.get("line_number") != expected_number:
                raise ContractError("document line numbers are not contiguous")
            if line.get("byte_start") != previous_end or not isinstance(line.get("byte_end"), int) or line["byte_end"] < previous_end:
                raise ContractError("document byte spans are not contiguous")
            if line.get("classification") is None:
                raise ContractError("document contains an unclassified line")
            previous_end = line["byte_end"]
        document_unparsed = sum(
            1 for line in lines if str(line.get("classification", "")).startswith("unparsed")
        )
        if integrity.get("source_line_count") != len(lines):
            raise ContractError("document source-line count is inconsistent")
        if integrity.get("accounted_line_count") != len(lines):
            raise ContractError("document accounted-line count is inconsistent")
        if integrity.get("unparsed_line_count") != document_unparsed:
            raise ContractError("document unparsed-line count is inconsistent")
        if document.get("source", {}).get("bytes") != previous_end:
            raise ContractError("document source byte count is inconsistent")
        total_lines += len(lines)
        total_unparsed += document_unparsed
        utf8_round_trips += bool(integrity.get("utf8_round_trip"))

    summary = corpus.get("summary", {})
    expected_summary = {
        "document_count": len(documents),
        "relationship_count": len(relationships),
        "source_line_count": total_lines,
        "accounted_line_count": total_lines,
        "unparsed_line_count": total_unparsed,
        "line_coverage": 1.0,
        "utf8_round_trip_documents": utf8_round_trips,
    }
    if summary != expected_summary:
        raise ContractError("corpus summary is inconsistent with document contents")
    if corpus.get("capture", {}).get("discovery_truncated"):
        raise ContractError("capture discovery was truncated")
    if corpus.get("capture_failures"):
        raise ContractError("one or more help captures failed")
    completeness = corpus.get("completeness", {})
    if not completeness.get("root_help_present"):
        raise ContractError("root help page is missing")
    if completeness.get("captured_help_pages") != len(documents):
        raise ContractError("captured help-page count is inconsistent")
    if completeness.get("missing_help_pages"):
        raise ContractError("advertised subcommands are missing help captures")


def _document_projection(document: dict[str, Any]) -> dict[str, Any]:
    def entity_projection(entity: dict[str, Any]) -> dict[str, Any]:
        return {key: entity.get(key) for key in (
            "kind", "name", "raw_header", "forms", "value_expression", "description",
            "aliases", "default", "possible_values", "examples"
        ) if key in entity}
    return {
        "preamble": [entry["text"] for entry in document.get("preamble", [])],
        "usage": [entry["text"] for entry in document.get("usage", [])],
        "examples": [entry["text"] for entry in document.get("examples", [])],
        "commands": [entity_projection(item) for item in document.get("commands", [])],
        "arguments": [entity_projection(item) for item in document.get("arguments", [])],
        "options": [entity_projection(item) for item in document.get("options", [])],
        "unparsed": [{"reason": item["reason"], "raw": item["raw"]} for item in document.get("unparsed", [])],
    }


def _field_delta(field: str, before_value: list[Any], after_value: list[Any]) -> dict[str, Any]:
    if field not in {"commands", "arguments", "options"}:
        return {"before": before_value, "after": after_value}
    before_by_name = {item["name"]: item for item in before_value}
    after_by_name = {item["name"]: item for item in after_value}
    common = sorted(before_by_name.keys() & after_by_name.keys())
    return {
        "added": [after_by_name[name] for name in sorted(after_by_name.keys() - before_by_name.keys())],
        "removed": [before_by_name[name] for name in sorted(before_by_name.keys() - after_by_name.keys())],
        "changed": [
            {"name": name, "before": before_by_name[name], "after": after_by_name[name]}
            for name in common
            if before_by_name[name] != after_by_name[name]
        ],
    }


def compare_corpora(before: dict[str, Any], after: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    validate_corpus(before)
    validate_corpus(after)
    before_docs = {tuple(doc["command_path"]): doc for doc in before["documents"]}
    after_docs = {tuple(doc["command_path"]): doc for doc in after["documents"]}
    added = sorted(after_docs.keys() - before_docs.keys())
    removed = sorted(before_docs.keys() - after_docs.keys())
    changed: list[dict[str, Any]] = []
    review_items: list[dict[str, Any]] = []

    for path in sorted(before_docs.keys() & after_docs.keys()):
        old_projection = _document_projection(before_docs[path])
        new_projection = _document_projection(after_docs[path])
        changes = [key for key in old_projection if old_projection[key] != new_projection[key]]
        if not changes:
            continue
        entry = {
            "command_path": list(path),
            "changed_fields": changes,
            "field_changes": {
                field: _field_delta(field, old_projection[field], new_projection[field])
                for field in changes
            },
            "before_source": before_docs[path]["source"],
            "after_source": after_docs[path]["source"],
            "before_projection_sha256": canonical_digest(old_projection),
            "after_projection_sha256": canonical_digest(new_projection),
        }
        changed.append(entry)
        ambiguous = sorted(changes)
        if ambiguous:
            review_seed = {"command_path": list(path), "changed_fields": ambiguous, "before": entry["before_projection_sha256"], "after": entry["after_projection_sha256"]}
            review_items.append({
                "id": canonical_digest(review_seed)[:20],
                "reason": "semantic-help-drift-requires-review",
                "command_path": list(path),
                "changed_fields": ambiguous,
                "change_summary": {field: entry["field_changes"][field] for field in ambiguous},
                "before_source": entry["before_source"],
                "after_source": entry["after_source"],
                "status": "pending-human-review",
                "ai_provider": None,
                "ai_analysis": None,
                "human_decision": None,
            })

    for path in removed:
        seed = {"removed_command_path": list(path), "source": before_docs[path]["source"]}
        review_items.append({
            "id": canonical_digest(seed)[:20],
            "reason": "command-removal-requires-review",
            "command_path": list(path),
            "changed_fields": ["command_removed"],
            "before_source": before_docs[path]["source"],
            "after_source": None,
            "status": "pending-human-review",
            "ai_provider": None,
            "ai_analysis": None,
            "human_decision": None,
        })

    drift = {
        "schema_version": DRIFT_SCHEMA,
        "before": {"codex_version": before["capture"]["codex_version"], "corpus_sha256": canonical_digest(before)},
        "after": {"codex_version": after["capture"]["codex_version"], "corpus_sha256": canonical_digest(after)},
        "added_commands": [list(path) for path in added],
        "removed_commands": [list(path) for path in removed],
        "changed_commands": changed,
        "summary": {"added": len(added), "removed": len(removed), "changed": len(changed)},
    }
    review = {
        "schema_version": AI_REVIEW_SCHEMA,
        "policy": {
            "provider_invocation": "disabled",
            "acceptance": "human-required",
            "purpose": "queue ambiguous drift for optional AI analysis and explicit human adjudication",
        },
        "items": sorted(review_items, key=lambda item: item["id"]),
        "summary": {"pending_human_review": len(review_items)},
    }
    return drift, review
