"""Digest-locked atomic publication and rollback for a Codex knowledge database."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import stat
import tempfile
from typing import Any

from .codex_knowledge import DB_SCHEMA, status
from .contracts import ServiceError

PUBLISH_SCHEMA = "node-ai-codex-publication-v1"
_DIGEST_LENGTH = 64


def _absolute_lexical(path: Path) -> Path:
    """Return an absolute path without resolving away the final path entry."""
    expanded = path.expanduser()
    return expanded if expanded.is_absolute() else Path.cwd() / expanded


def _sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _regular_file(path: Path, *, code: str) -> None:
    try:
        info = path.lstat()
    except FileNotFoundError:
        raise ServiceError(code, f"Codex database file is missing: {path}", 2) from None
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ServiceError(code, "Codex publication accepts only singly linked regular database files.", 2)


def _validate_digest(value: str, label: str) -> str:
    value = str(value).lower()
    if len(value) != _DIGEST_LENGTH or any(char not in "0123456789abcdef" for char in value):
        raise ServiceError("INVALID_ARGUMENT", f"{label} must be a 64-character lowercase SHA-256 digest.", 2)
    return value


def inspect_database(path: Path, expected_digest: str | None = None) -> dict[str, Any]:
    lexical_path = _absolute_lexical(path)
    _regular_file(lexical_path, code="CODEX_PUBLISH_SOURCE_INVALID")
    path = lexical_path.resolve()
    result = status(path)
    logical = result["metadata"].get("logical_digest", "")
    _validate_digest(logical, "Database logical digest")
    if expected_digest is not None and logical != _validate_digest(expected_digest, "Expected logical digest"):
        raise ServiceError("CODEX_PUBLISH_DIGEST_MISMATCH", "Candidate logical digest does not match the explicitly approved digest.", 2)
    if result["integrity"] != "ok" or result["foreign_key_violations"]:
        raise ServiceError("CODEX_PUBLISH_INTEGRITY_FAILED", "Candidate integrity or foreign-key validation failed.", 2)
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        build = conn.execute(
            "SELECT logical_digest,integrity_check,foreign_key_violations FROM build_receipt ORDER BY id LIMIT 1"
        ).fetchone()
        mismatched_indexes = conn.execute(
            "SELECT COUNT(*) FROM index_profiles WHERE status='ready' AND core_digest<>?", (logical,)
        ).fetchone()[0]
        conn.close()
    except sqlite3.Error:
        raise ServiceError("CODEX_PUBLISH_SOURCE_INVALID", "Candidate publication metadata is unreadable.", 2) from None
    if not build or build[0] != logical or build[1] != "ok" or build[2] != 0 or mismatched_indexes:
        raise ServiceError("CODEX_PUBLISH_RECEIPT_MISMATCH", "Candidate build receipt or ready-index digest does not match the database.", 2)
    return {
        "path": str(path),
        "bytes": path.stat().st_size,
        "file_sha256": _sha256(path),
        "logical_digest": logical,
        "codex_version": result["metadata"].get("codex_version"),
        "integrity": result["integrity"],
        "foreign_key_violations": result["foreign_key_violations"],
    }


def _validate_root(root: Path) -> Path:
    lexical_root = _absolute_lexical(root)
    try:
        info = lexical_root.lstat()
    except FileNotFoundError:
        raise ServiceError("CODEX_PUBLISH_ROOT_INVALID", "KG root must be an existing non-symlink directory.", 2) from None
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
        raise ServiceError("CODEX_PUBLISH_ROOT_INVALID", "KG root must be an existing non-symlink directory.", 2)
    return lexical_root.resolve()


def _fsync_directory(directory: Path) -> None:
    if os.name == "nt":
        return
    descriptor = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _copy_atomic(source: Path, destination: Path, expected_sha256: str) -> None:
    if destination.exists() and destination.is_symlink():
        raise ServiceError("CODEX_PUBLISH_TARGET_INVALID", "Publication refuses a symbolic-link target.", 2)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.name}.", suffix=".tmp", dir=destination.parent
    )
    temporary = Path(temporary_name)
    try:
        with source.open("rb") as incoming, os.fdopen(descriptor, "wb") as outgoing:
            shutil.copyfileobj(incoming, outgoing, length=1024 * 1024)
            outgoing.flush()
            os.fsync(outgoing.fileno())
        if os.name != "nt":
            os.chmod(temporary, 0o600)
        if _sha256(temporary) != expected_sha256:
            raise ServiceError("CODEX_PUBLISH_COPY_MISMATCH", "Atomic copy digest differs from the approved source.", 2)
        os.replace(temporary, destination)
        _fsync_directory(destination.parent)
    finally:
        if temporary.exists():
            temporary.unlink()


def _write_receipt(receipt_path: Path | None, receipt: dict[str, Any]) -> None:
    if receipt_path is None:
        return
    receipt_path = _absolute_lexical(receipt_path)
    if receipt_path.is_symlink():
        raise ServiceError("CODEX_PUBLISH_RECEIPT_INVALID", "Publication refuses a symbolic-link receipt target.", 2)
    receipt_path = receipt_path.resolve()
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    payload = (json.dumps(receipt, indent=2, sort_keys=True) + "\n").encode()
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{receipt_path.name}.", suffix=".tmp", dir=receipt_path.parent
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        if os.name != "nt":
            os.chmod(temporary, 0o600)
        os.replace(temporary, receipt_path)
        _fsync_directory(receipt_path.parent)
    finally:
        if temporary.exists():
            temporary.unlink()


def _backup_path(target: Path, file_sha256: str) -> Path:
    return target.with_name(f"{target.name}.rollback-{file_sha256[:16]}")


def _preserve_existing(target: Path, inspection: dict[str, Any]) -> Path:
    backup = _backup_path(target, inspection["file_sha256"])
    if backup.exists():
        _regular_file(backup, code="CODEX_PUBLISH_BACKUP_INVALID")
        if _sha256(backup) != inspection["file_sha256"]:
            raise ServiceError("CODEX_PUBLISH_BACKUP_COLLISION", "A rollback filename exists with different contents.", 2)
    else:
        _copy_atomic(target, backup, inspection["file_sha256"])
    return backup


def publish(
    candidate: Path,
    kg_root: Path,
    expected_digest: str,
    expected_sha256: str,
    *,
    replace: bool = False,
    receipt_path: Path | None = None,
) -> dict[str, Any]:
    root = _validate_root(kg_root)
    candidate_path = _absolute_lexical(candidate)
    approved = inspect_database(candidate_path, expected_digest)
    if approved["file_sha256"] != _validate_digest(expected_sha256, "Expected candidate file SHA-256"):
        raise ServiceError(
            "CODEX_PUBLISH_FILE_DIGEST_MISMATCH",
            "Candidate file does not match the explicitly approved SHA-256 digest.",
            2,
        )
    source = candidate_path.resolve()
    target = root / "codex.db"
    if source == target:
        raise ServiceError("CODEX_PUBLISH_SOURCE_IS_TARGET", "Candidate and publication target must be different files.", 2)
    previous = None
    backup = None
    changed = True
    if target.exists() or target.is_symlink():
        _regular_file(target, code="CODEX_PUBLISH_TARGET_INVALID")
        previous = inspect_database(target)
        if previous["file_sha256"] == approved["file_sha256"]:
            changed = False
        elif not replace:
            raise ServiceError("CODEX_PUBLISH_TARGET_EXISTS", "A different codex.db already exists; pass --replace-existing after reviewing its backup plan.", 2)
        else:
            backup = _preserve_existing(target, previous)
    if changed:
        _copy_atomic(source, target, approved["file_sha256"])
    published = inspect_database(target, expected_digest)
    if published["file_sha256"] != approved["file_sha256"]:
        raise ServiceError("CODEX_PUBLISH_VERIFY_FAILED", "Published file does not match the approved candidate.", 2)
    receipt = {
        "schema_version": PUBLISH_SCHEMA,
        "operation": "publish",
        "published": True,
        "changed": changed,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "candidate": approved,
        "target": published,
        "previous": previous,
        "rollback_path": str(backup) if backup else None,
        "receipt_path": str(receipt_path.expanduser().resolve()) if receipt_path else None,
        "proof_limit": "Local atomic copy, digest, SQLite integrity, build-receipt, and ready-index checks; retrieval quality is evaluated separately.",
    }
    _write_receipt(receipt_path, receipt)
    return receipt


def rollback(
    kg_root: Path,
    backup_path: Path,
    expected_sha256: str,
    *,
    receipt_path: Path | None = None,
) -> dict[str, Any]:
    root = _validate_root(kg_root)
    target = root / "codex.db"
    lexical_backup = _absolute_lexical(backup_path)
    _regular_file(lexical_backup, code="CODEX_PUBLISH_BACKUP_INVALID")
    backup = lexical_backup.resolve()
    if backup.parent != root or not backup.name.startswith("codex.db.rollback-"):
        raise ServiceError("CODEX_ROLLBACK_PATH_INVALID", "Rollback source must be a digest-named codex.db backup in the configured KG root.", 2)
    expected_sha256 = _validate_digest(expected_sha256, "Expected rollback SHA-256")
    restored_source = inspect_database(backup)
    if restored_source["file_sha256"] != expected_sha256:
        raise ServiceError("CODEX_ROLLBACK_DIGEST_MISMATCH", "Rollback source does not match the explicitly approved file digest.", 2)
    current = None
    forward = None
    if target.exists() or target.is_symlink():
        _regular_file(target, code="CODEX_PUBLISH_TARGET_INVALID")
        current = inspect_database(target)
        if current["file_sha256"] != restored_source["file_sha256"]:
            forward = _preserve_existing(target, current)
            _copy_atomic(backup, target, expected_sha256)
    else:
        _copy_atomic(backup, target, expected_sha256)
    restored = inspect_database(target)
    if restored["file_sha256"] != expected_sha256:
        raise ServiceError("CODEX_ROLLBACK_VERIFY_FAILED", "Restored codex.db does not match the approved backup.", 2)
    receipt = {
        "schema_version": PUBLISH_SCHEMA,
        "operation": "rollback",
        "restored": True,
        "changed": current is None or current["file_sha256"] != expected_sha256,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "source": restored_source,
        "target": restored,
        "replaced": current,
        "forward_rollback_path": str(forward) if forward else None,
        "receipt_path": str(receipt_path.expanduser().resolve()) if receipt_path else None,
        "proof_limit": "Digest-locked local rollback with atomic replacement and post-restore SQLite validation.",
    }
    _write_receipt(receipt_path, receipt)
    return receipt
