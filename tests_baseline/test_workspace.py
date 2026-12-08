"""Phase 1 safety/contract tests. Temporary graphs; no credentials or network."""
from contextlib import closing, redirect_stdout, redirect_stderr
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from node_ai import cli, services
from node_ai.contracts import QueryRequest, Response, ServiceError
import node_ai_runtime

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(os, "environ", {"PATH": os.environ.get("PATH", ""),
                                       "NLKE_KG_ROOT": str(tmp_path),
                                       "NLKE_STATE_DIR": str(tmp_path / "state")})
    monkeypatch.setattr(node_ai_runtime, "PROJECT_ROOT", tmp_path / "app")
    monkeypatch.setattr(node_ai_runtime, "_PROVENANCE", {})
    monkeypatch.setattr("socket.socket.connect", Mock(side_effect=AssertionError("No network")))
    return tmp_path


def fixture_graph(path, family="nodes"):
    tables = {"nodes": ("nodes", "edges", "id", "from_node", "to_node"),
              "unified": ("unified_nodes", "unified_edges", "node_id", "source", "target"),
              "registry": ("kg_nodes", "kg_edges", "id", "source", "target")}
    nodes, edges, identity, source, target = tables[family]
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.executescript(f"CREATE TABLE {nodes}({identity} TEXT, name TEXT, type TEXT, description TEXT);"
                           f"CREATE TABLE {edges}({source} TEXT, {target} TEXT, type TEXT);")
        conn.executemany(f"INSERT INTO {nodes} VALUES(?,?,?,?)", [
            ("a", "caching", "tool", "cache data"),
            ("b", "aaa", "tool", "caching " + "x" * 1400),
            ("c", "100%_literal", "tool", "not a wildcard"),
            ("d", "--doctor", "tool", "literal flag"),
            ("e", "--json", "tool", "literal output flag"),
        ])
    return path


def invoke(args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = cli.run(args)
    return code, out.getvalue(), err.getvalue()


@pytest.mark.parametrize("family", ["nodes", "unified", "registry"])
def test_query_citations_and_source_preservation(isolated, family):
    graph = fixture_graph(isolated / "unified-kg.db", family)
    before = graph.read_bytes()
    code, out, err = invoke(["query", "caching", "--limit", "2", "--json"])
    result = json.loads(out)
    assert code == 0 and not err and result["ok"]
    assert result["schema_version"] == "node-ai-response-v1"
    assert [m["id"] for m in result["data"]["matches"]] == ["a", "b"]
    assert len(result["data"]["matches"][1]["excerpt"]) == 1200
    assert result["data"]["matches"][0]["citation"]["source_uri"] == graph.as_uri()
    assert not result["data"]["snapshot_bound"]
    assert graph.read_bytes() == before
    assert not (isolated / "state").exists()


@pytest.mark.parametrize("text,ids", [("%_", ["c"]), ("' OR 1=1 --", []), ("nothing", []), ("CACHING", ["a", "b"])])
def test_literal_search(isolated, text, ids):
    graph = fixture_graph(isolated / "graph.db")
    data = services.query_graph(graph, QueryRequest(text))
    assert [item["id"] for item in data["matches"]] == ids


@pytest.mark.parametrize("text,limit", [("", 10), (" ", 10), ("x" * 513, 10), ("x\x00", 10), ("x", 0), ("x", 101), ("x", True)])
def test_invalid_query(text, limit):
    with pytest.raises(ServiceError):
        QueryRequest(text, limit).validate()


def test_missing_and_unsupported_sources(isolated):
    code, out, _ = invoke(["query", "x", "--json"])
    assert code == 1 and json.loads(out)["error"]["code"] == "SOURCE_MISSING"
    assert not (isolated / "unified-kg.db").exists()
    db = isolated / "unified-kg.db"
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("CREATE TABLE events(id TEXT)")
    before = db.read_bytes()
    code, out, _ = invoke(["query", "x", "--json"])
    assert code == 1 and json.loads(out)["error"]["code"] == "UNSUPPORTED_GRAPH"
    assert db.read_bytes() == before


def test_global_options_before_and_after_command(isolated):
    graph = fixture_graph(isolated / "alternate.db")
    for args in (["--db", str(graph), "--json", "query", "caching"],
                 ["query", "caching", "--db", str(graph), "--json"]):
        code, out, err = invoke(args)
        assert code == 0 and not err
        assert json.loads(out)["data"]["source_uri"] == graph.as_uri()


def test_option_like_literal_query(isolated):
    fixture_graph(isolated / "unified-kg.db")
    code, out, _ = invoke(["--json", "query", "--", "--doctor"])
    assert code == 0 and json.loads(out)["data"]["matches"][0]["id"] == "d"
    code, out, _ = invoke(["query", "--", "--json"])
    assert code == 0 and out.startswith("Literal graph search") and "[e]" in out


def test_errors_do_not_echo_unknown_values(isolated):
    code, out, err = invoke(["providers", "--secret", "do-not-print-me", "--json"])
    assert code == 2 and not err
    assert "do-not-print-me" not in out
    assert json.loads(out)["error"]["code"] == "INVALID_ARGUMENT"
    code, out, err = invoke(["query", "x", "--limit", "0"])
    assert code == 2 and not out and err.startswith("INVALID_LIMIT")


def test_provider_status_never_claims_auth_or_prints_keys(isolated, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "private-sentinel")
    monkeypatch.setenv("NODE_AI_LOCAL_URL", "http://user:secret@localhost:8123")
    code, out, err = invoke(["providers", "--json"])
    assert code == 0 and not err
    assert "private-sentinel" not in out and "user:secret" not in out
    providers = json.loads(out)["data"]["providers"]
    assert all(p["authentication_verified"] is False and p["live_request_succeeded"] is None for p in providers)
    assert all(p["stage2_execution_available"] is False for p in providers)


def test_provider_status_reports_remote_adapter_availability(isolated):
    code, out, err = invoke(["providers", "--json"])
    assert code == 0 and not err
    providers = {p["id"]: p for p in json.loads(out)["data"]["providers"]}
    for provider_id in ("anthropic", "openai", "openrouter", "google", "nvidia"):
        assert providers[provider_id]["remote_adapter_available"] is True


def test_generate_remote_dispatches_to_the_correct_adapter_module():
    from node_ai.contracts import GenerationMessage, GenerationRequest
    from node_ai.generation import GenerationResult
    request = GenerationRequest((GenerationMessage("user", "hi"),), "some-model")
    fake_result = GenerationResult(
        "nvidia", "some-model", "OK", "stop",
        {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2}, 1.0, "https://integrate.api.nvidia.com",
    )
    with patch("node_ai.providers.nvidia.generate", Mock(return_value=fake_result)) as mocked:
        data = services.generate_remote("nvidia", request)
    mocked.assert_called_once_with(request)
    assert data["provider"] == "nvidia" and data["text"] == "OK"


def test_generate_remote_rejects_unknown_provider():
    from node_ai.contracts import GenerationMessage, GenerationRequest
    request = GenerationRequest((GenerationMessage("user", "hi"),), "some-model")
    with pytest.raises(ServiceError) as caught:
        services.generate_remote("not-a-real-provider", request)
    assert caught.value.code == "PROVIDER_NOT_CONFIGURED"


def test_generate_remote_surfaces_the_real_adapters_not_configured_error(monkeypatch):
    """No mocking here: proves the services-layer dispatch reaches the real,
    unmocked adapter's own configuration check, entirely offline (the
    adapter raises before any network call is attempted)."""
    from node_ai.contracts import GenerationMessage, GenerationRequest
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    request = GenerationRequest((GenerationMessage("user", "hi"),), "some-model")
    with pytest.raises(ServiceError) as caught:
        services.generate_remote("openrouter", request)
    assert caught.value.code == "PROVIDER_NOT_CONFIGURED"


def test_providers_generate_dispatches_via_provider_flag(isolated):
    from node_ai.generation import GenerationResult
    prompt = isolated / "prompt.txt"
    prompt.write_text("Return OK.", encoding="utf-8")
    fake_result = GenerationResult(
        "gemini", "gemini-3.5-flash", "OK", "STOP",
        {"input_tokens": 3, "output_tokens": 1, "total_tokens": 4}, 12.5,
        "https://generativelanguage.googleapis.com",
    )
    with patch("node_ai.providers.gemini.generate", Mock(return_value=fake_result)) as mocked:
        code, out, err = invoke(["providers", "generate", "--provider", "gemini", "--model", "gemini-3.5-flash",
                                 "--input", str(prompt), "--json"])
    assert code == 0 and not err
    data = json.loads(out)["data"]
    assert data["provider"] == "gemini" and data["text"] == "OK"
    mocked.assert_called_once()


def test_providers_generate_rejects_endpoint_flags_with_remote_provider(isolated):
    prompt = isolated / "prompt.txt"
    prompt.write_text("Return OK.", encoding="utf-8")
    code, out, err = invoke(["providers", "generate", "--provider", "nvidia", "--model", "x",
                             "--input", str(prompt), "--endpoint", "http://127.0.0.1:8157", "--json"])
    assert code == 2 and not err
    assert json.loads(out)["error"]["code"] == "INVALID_ARGUMENT"


def test_providers_generate_requires_model_for_remote_provider(isolated):
    prompt = isolated / "prompt.txt"
    prompt.write_text("Return OK.", encoding="utf-8")
    code, out, err = invoke(["providers", "generate", "--provider", "nvidia", "--input", str(prompt), "--json"])
    assert code == 2 and not err
    assert json.loads(out)["error"]["code"] == "PROVIDER_NOT_CONFIGURED"


def test_statuses_are_truthful_and_do_not_create_state(isolated):
    for command in ("studio", "train", "lab", "memory"):
        code, out, err = invoke([command, "status", "--json"])
        assert code == 0 and not err
        assert json.loads(out)["data"]["planned_actions"]
    assert not (isolated / "state").exists()
    code, out, _ = invoke(["train", "run", "--json"])
    assert code == 2 and not json.loads(out)["ok"]


def test_doctor_legacy_shape(isolated):
    code, out, _ = invoke(["--doctor", "--json"])
    assert code == 0 and "config" in json.loads(out)
    code, out, _ = invoke(["doctor", "--json"])
    assert code == 0 and "config" in json.loads(out)["data"]


def test_atlas_refuses_stale_backend(isolated):
    with patch("tools.atlas_context.main", return_value=2):
        code, out, _ = invoke(["atlas", "check", "--json"])
    assert code == 2 and json.loads(out)["error"]["code"] == "ATLAS_UNAVAILABLE"
    for args in (["atlas", "context"], ["atlas", "status", "--intent", "x"]):
        code, _, _ = invoke([*args, "--json"])
        assert code == 2


def test_query_cancellation_and_deadline(isolated):
    graph = fixture_graph(isolated / "unified-kg.db")
    with patch("node_ai.services.time.monotonic", side_effect=[0, 10, 10, 10, 10]):
        # A small fixture may finish before 1000 VM steps. Force a longer scan.
        with closing(sqlite3.connect(graph)) as conn, conn:
            conn.executemany("INSERT INTO nodes VALUES(?,?,?,?)", [(str(i), "x", "t", "x") for i in range(5000)])
        with pytest.raises(ServiceError, match="could not complete") as exc:
            services.query_graph(graph, QueryRequest("z"))
        assert exc.value.code == "QUERY_TIMEOUT"
    with patch("node_ai.cli.dispatch", side_effect=KeyboardInterrupt):
        code, out, _ = invoke(["memory", "--json"])
    assert code == 130 and json.loads(out)["error"]["code"] == "CANCELLED"


def test_stdlib_startup_without_ui_imports(isolated):
    script = ("import sys; from node_ai.cli import run; run(['--help']); "
              "assert not any(n in sys.modules for n in ['rich','numpy','anthropic','node_ai_repl'])")
    # Help exits through argparse, so inspect imports after catching its exit.
    script = "import sys\nfrom node_ai.cli import run\ntry: run(['--help'])\nexcept SystemExit: pass\nassert not any(n in sys.modules for n in ['rich','numpy','anthropic','node_ai_repl'])"
    result = subprocess.run([sys.executable, "-S", "-c", script], cwd=ROOT, capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("arguments", [["--command", "ask must-not-run"], ["--interactive"], ["--session-file", "state.json"], []])
def test_run_only_boundary_rejects_legacy(isolated, arguments):
    env_file = isolated / "empty.env"
    env_file.write_text("")
    result = subprocess.run([sys.executable, "-m", "node_ai.workspace", "--env-file", str(env_file),
                             "--state-dir", str(isolated / "state"), "--json", *arguments],
                            cwd=ROOT, capture_output=True, text=True, timeout=10)
    assert result.returncode == 2, result.stderr
    assert json.loads(result.stdout)["error"]["code"] == "INVALID_ARGUMENT"
    assert not (isolated / "state").exists()


def test_repl_workspace_active_graph_and_environment(isolated):
    import node_ai_repl
    graph = fixture_graph(isolated / "active.db", "unified")
    env_file = isolated / "empty.env"
    env_file.write_text("")
    # A real (if bare) instance, __init__ bypassed, rather than an unrelated SimpleNamespace:
    # do_workspace's Cycle 2 rich-rendering refactor calls self._run_workspace(...) and
    # self._render_workspace_response(...), instance methods a plain SimpleNamespace can never
    # resolve regardless of which do_workspace code path a given call exercises.
    fake = node_ai_repl.NodeAIREPL.__new__(node_ai_repl.NodeAIREPL)
    fake.config = SimpleNamespace(db_path=str(graph))
    fake.console = Mock()
    before = dict(os.environ)
    out = io.StringIO()
    with redirect_stdout(out):
        node_ai_repl.NodeAIREPL.do_workspace(fake, f'query caching --env-file "{env_file}" --json')
    assert fake._workspace_exit_code == 0
    assert json.loads(out.getvalue())["data"]["source_uri"] == graph.as_uri()
    assert dict(os.environ) == before
    assert not (isolated / "state").exists()


def test_terminal_escape_not_executed():
    out = io.StringIO()
    response = Response("query", {"limit": 1, "matches": [{"id": "a", "name": "\x1b[31m", "type": "t", "excerpt": "x"}], "source_uri": "fixture"})
    with redirect_stdout(out):
        cli.render(response)
    assert "\x1b" not in out.getvalue() and "\\u001b" in out.getvalue()
