import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3

import pytest

from node_ai import codex_publication
from node_ai.contracts import ServiceError
from tools import codex_db_build


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture(scope="module")
def candidate(tmp_path_factory):
    path = tmp_path_factory.mktemp("codex-publish-candidate") / "codex.db"
    codex_db_build.build(path)
    return path


def _variant(source, destination, logical):
    shutil.copyfile(source, destination)
    conn = sqlite3.connect(destination)
    conn.execute("UPDATE metadata SET value=? WHERE key='logical_digest'", (logical,))
    conn.execute("UPDATE build_receipt SET logical_digest=?", (logical,))
    conn.execute("UPDATE index_profiles SET core_digest=? WHERE status='ready'", (logical,))
    conn.commit()
    conn.execute("VACUUM")
    conn.close()
    return destination


def test_publish_is_atomic_validated_and_idempotent(tmp_path, candidate):
    root = tmp_path / "kgs"
    root.mkdir()
    receipt = tmp_path / "publish.json"
    logical = codex_publication.inspect_database(candidate)["logical_digest"]
    result = codex_publication.publish(candidate, root, logical, _sha(candidate), receipt_path=receipt)
    target = root / "codex.db"
    assert result["published"] is True and result["changed"] is True
    assert result["rollback_path"] is None
    assert _sha(target) == _sha(candidate)
    if os.name != "nt":
        assert target.stat().st_mode & 0o777 == 0o600
    assert json.loads(receipt.read_text())["target"]["logical_digest"] == logical
    again = codex_publication.publish(candidate, root, logical, _sha(candidate))
    assert again["changed"] is False and again["target"]["file_sha256"] == result["target"]["file_sha256"]


def test_replace_preserves_backup_and_rollback_is_digest_locked(tmp_path, candidate):
    root = tmp_path / "kgs"
    root.mkdir()
    original_logical = codex_publication.inspect_database(candidate)["logical_digest"]
    codex_publication.publish(candidate, root, original_logical, _sha(candidate))
    original_sha = _sha(root / "codex.db")
    replacement = _variant(candidate, tmp_path / "replacement.db", "a" * 64)
    replaced = codex_publication.publish(replacement, root, "a" * 64, _sha(replacement), replace=True)
    backup = Path(replaced["rollback_path"])
    replacement_sha = _sha(root / "codex.db")
    assert backup.is_file() and _sha(backup) == original_sha and replacement_sha != original_sha
    restored = codex_publication.rollback(root, backup, original_sha)
    assert restored["restored"] is True and _sha(root / "codex.db") == original_sha
    assert Path(restored["forward_rollback_path"]).is_file()
    assert _sha(Path(restored["forward_rollback_path"])) == replacement_sha


def test_publication_refuses_unapproved_or_unsafe_inputs(tmp_path, candidate):
    root = tmp_path / "kgs"
    root.mkdir()
    logical = codex_publication.inspect_database(candidate)["logical_digest"]
    with pytest.raises(ServiceError, match="approved digest"):
        codex_publication.publish(candidate, root, "f" * 64, _sha(candidate))
    with pytest.raises(ServiceError, match="approved SHA-256"):
        codex_publication.publish(candidate, root, logical, "f" * 64)
    codex_publication.publish(candidate, root, logical, _sha(candidate))
    variant = _variant(candidate, tmp_path / "variant.db", "b" * 64)
    with pytest.raises(ServiceError, match="already exists"):
        codex_publication.publish(variant, root, "b" * 64, _sha(variant))
    linked = tmp_path / "linked.db"
    other_root = tmp_path / "other-root"
    other_root.mkdir()
    try:
        linked.symlink_to(candidate)
    except OSError:
        if os.name != "nt":
            raise
    else:
        with pytest.raises(ServiceError, match="singly linked"):
            codex_publication.publish(linked, other_root, logical, _sha(candidate))


def test_rollback_rejects_wrong_location_and_digest(tmp_path, candidate):
    root = tmp_path / "kgs"
    root.mkdir()
    logical = codex_publication.inspect_database(candidate)["logical_digest"]
    codex_publication.publish(candidate, root, logical, _sha(candidate))
    outside = tmp_path / "codex.db.rollback-outside"
    shutil.copyfile(candidate, outside)
    with pytest.raises(ServiceError, match="configured KG root"):
        codex_publication.rollback(root, outside, _sha(outside))
    backup = root / "codex.db.rollback-manual"
    shutil.copyfile(candidate, backup)
    with pytest.raises(ServiceError, match="approved file digest"):
        codex_publication.rollback(root, backup, "0" * 64)


def _invoke_cli(args):
    from contextlib import redirect_stderr, redirect_stdout
    import io

    from node_ai import cli

    output = io.StringIO()
    errors = io.StringIO()
    with redirect_stdout(output), redirect_stderr(errors):
        code = cli.run(args)
    return code, output.getvalue(), errors.getvalue()


def test_cli_publish_makes_default_resolution_available(tmp_path, candidate, monkeypatch):
    monkeypatch.setattr(os, "environ", os.environ.copy())
    root = tmp_path / "kgs"
    root.mkdir()
    receipt = tmp_path / "receipt.json"
    logical = codex_publication.inspect_database(candidate)["logical_digest"]
    monkeypatch.delenv("NODE_AI_CODEX_DB", raising=False)
    code, output, errors = _invoke_cli([
        "--kg-root", str(root), "--db", str(candidate), "--json", "codex", "publish",
        "--expected-digest", logical, "--expected-sha256", _sha(candidate), "--receipt", str(receipt),
    ])
    response = json.loads(output)
    assert code == 0 and not errors and response["ok"]
    assert response["data"]["target"]["path"] == str(root / "codex.db")
    assert receipt.is_file()

    code, output, errors = _invoke_cli(["--kg-root", str(root), "codex", "status", "--json"])
    response = json.loads(output)
    assert code == 0 and not errors and response["ok"]
    assert response["data"]["path"] == str(root / "codex.db")
    assert response["data"]["metadata"]["logical_digest"] == logical


def test_cli_publish_requires_both_explicit_approval_digests(tmp_path, candidate, monkeypatch):
    monkeypatch.setattr(os, "environ", os.environ.copy())
    root = tmp_path / "kgs"
    root.mkdir()
    logical = codex_publication.inspect_database(candidate)["logical_digest"]
    code, output, errors = _invoke_cli([
        "--kg-root", str(root), "--db", str(candidate), "codex", "publish", "--json",
        "--expected-digest", logical,
    ])
    response = json.loads(output)
    assert code == 2 and not errors
    assert response["error"]["code"] == "INVALID_ARGUMENT"
    assert not (root / "codex.db").exists()
