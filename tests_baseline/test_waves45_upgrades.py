"""Offline unit tests for Waves 4-5: Responses API, agentic KG tools, SSE streaming, memory, lab & MCP."""
from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

import pytest

from node_ai import cli, lab_runner, memory_store
from node_ai.contracts import ServiceError
from node_ai_repl import MCPAssistant, NodeAIREPL, OpenAIAssistant, REPLConfig

ROOT = Path(__file__).resolve().parents[1]


class _SeqResp:
    def __init__(self, payload: bytes):
        self._payload = payload
        self.headers = {"Content-Length": str(len(payload))}
        self.status = 200

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, size=-1):
        return self._payload if size < 0 else self._payload[:size]

    def __iter__(self):
        return iter(self._payload.splitlines(keepends=True))


class _SeqOpener:
    def __init__(self, payloads: list[bytes]):
        self._payloads = list(payloads)
        self.requests = []

    def open(self, request, timeout=None):
        self.requests.append((request, timeout))
        return _SeqResp(self._payloads.pop(0))


@pytest.fixture
def sample_kg(tmp_path):
    db = tmp_path / "sample-w45.db"
    with closing(sqlite3.connect(db)) as conn:
        conn.executescript(
            """
            CREATE TABLE nodes (id TEXT PRIMARY KEY, name TEXT, type TEXT, description TEXT);
            CREATE TABLE edges (from_node TEXT, to_node TEXT, type TEXT);
            INSERT INTO nodes VALUES
                ('n1', 'Prompt Caching', 'pattern', 'Caches repeated prompt prefixes.'),
                ('n2', 'Cost Optimization', 'category', 'Reduces LLM token cost.');
            INSERT INTO edges VALUES ('n1', 'n2', 'optimizes');
            """
        )
        conn.commit()
    return db


def test_openai_responses_api_and_agentic_readonly_kg_tool_loop(monkeypatch, sample_kg):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-responses-key-1234567890")
    before = sample_kg.read_bytes()

    round1 = json.dumps({
        "id": "resp_001",
        "output": [{
            "type": "function_call",
            "call_id": "call_1",
            "name": "kg_query",
            "arguments": json.dumps({"term": "Caching", "limit": 5}),
        }],
        "usage": {"input_tokens": 20, "output_tokens": 15, "output_tokens_details": {"reasoning_tokens": 8}},
    }).encode("utf-8")

    round2 = json.dumps({
        "id": "resp_002",
        "output_text": "Prompt Caching [node:n1] optimizes Cost Optimization [node:n2].",
        "output": [],
        "usage": {"input_tokens": 45, "output_tokens": 25, "output_tokens_details": {"reasoning_tokens": 12}},
    }).encode("utf-8")

    opener = _SeqOpener([round1, round2])
    llm = OpenAIAssistant(opener=opener)
    with closing(sqlite3.connect(sample_kg.as_uri() + "?mode=ro", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        answer = llm.chat_agentic("How does caching save cost?", conn, sample_kg)

    assert "[node:n1]" in answer
    assert len(opener.requests) == 2
    req1_body = json.loads(opener.requests[0][0].data)
    req2_body = json.loads(opener.requests[1][0].data)
    assert opener.requests[0][0].full_url == "https://api.openai.com/v1/responses"
    assert req1_body["reasoning"] == {"effort": "medium"}
    assert "temperature" not in req1_body
    assert req2_body["previous_response_id"] == "resp_001"
    assert req2_body["input"][0]["type"] == "function_call_output"
    assert "Prompt Caching" in req2_body["input"][0]["output"]
    assert llm.total_reasoning_tokens == 20
    assert sample_kg.read_bytes() == before


def test_openai_sse_streaming_chat_and_responses(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-stream-key-1234567890")
    chat_sse = (
        b'data: {"choices":[{"delta":{"content":"GPT-6-"}}]}\n\n'
        b'data: {"choices":[{"delta":{"content":"Luna"}}]}\n\n'
        b'data: {"choices":[],"usage":{"prompt_tokens":10,"completion_tokens":4,"completion_tokens_details":{"reasoning_tokens":2}}}\n\n'
        b"data: [DONE]\n\n"
    )
    llm = OpenAIAssistant(opener=_SeqOpener([chat_sse]))
    out = "".join(llm.chat_stream("Say name"))
    assert out == "GPT-6-Luna"
    assert llm.total_reasoning_tokens == 2

    resp_sse = (
        b'data: {"type":"response.output_text.delta","delta":"Responses "}\n\n'
        b'data: {"type":"response.output_text.delta","delta":"stream"}\n\n'
        b'data: {"type":"response.completed","response":{"id":"resp_stream_1","usage":{"input_tokens":7,"output_tokens":3,"output_tokens_details":{"reasoning_tokens":1}}}}\n\n'
    )
    llm2 = OpenAIAssistant(opener=_SeqOpener([resp_sse]))
    llm2.api_mode = "responses"
    out2 = "".join(llm2.chat_stream("Test responses stream"))
    assert out2 == "Responses stream"
    assert llm2.last_response_id == "resp_stream_1"
    assert llm2.total_reasoning_tokens == 1


def test_stage2_memory_store_and_cli_and_source_isolation(tmp_path, sample_kg, monkeypatch, capsys):
    state_dir = tmp_path / "state"
    monkeypatch.setenv("NLKE_STATE_DIR", str(state_dir))
    before = sample_kg.read_bytes()

    # Read-only status must not create memory.db
    st = memory_store.status(state_dir, protected_sources=[sample_kg])
    assert st["exists"] is False
    assert not (state_dir / "memory.db").exists()

    # Record -> inspect -> recall -> forget via CLI
    assert cli.run(["memory", "record", "--key", "caching_ttl", "--value", "Use 5m prompt cache", "--tags", "cost", "--json"]) == 0
    rec = json.loads(capsys.readouterr().out)["data"]
    assert rec["recorded"] is True
    entry_id = rec["id"]

    assert cli.run(["memory", "recall", "--query", "prompt cache", "--json"]) == 0
    recalled = json.loads(capsys.readouterr().out)["data"]
    assert len(recalled["matches"]) == 1 and recalled["matches"][0]["key"] == "caching_ttl"

    assert cli.run(["memory", "forget", "--entry-id", str(entry_id), "--json"]) == 0
    forgot = json.loads(capsys.readouterr().out)["data"]
    assert forgot["deleted"] is True
    assert sample_kg.read_bytes() == before


def test_stage2_lab_requires_approval_and_emits_receipt(tmp_path, sample_kg, monkeypatch, capsys):
    state_dir = tmp_path / "state"
    monkeypatch.setenv("NLKE_STATE_DIR", str(state_dir))
    before = sample_kg.read_bytes()

    # Must refuse without approval
    with pytest.raises(ServiceError) as exc_info:
        lab_runner.run_workflow("kg-audit", approved=False, db_path=sample_kg, state_root=state_dir)
    assert exc_info.value.code == "LAB_APPROVAL_REQUIRED"

    # Approved CLI run succeeds and emits receipt under state_dir/lab/
    rc = cli.run(["lab", "run", "--workflow", "kg-audit", "--approve", "--db", str(sample_kg), "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    receipt_path = Path(payload["data"]["receipt_path"])
    assert receipt_path.is_file()
    assert payload["data"]["result"]["nodes"] == 2
    assert sample_kg.read_bytes() == before


def test_mcp_stdio_client_roundtrip_with_readonly_node_ai_mcp_server(tmp_path, sample_kg):
    before = sample_kg.read_bytes()
    cfg_path = tmp_path / "mcp_servers.json"
    cfg_path.write_text(
        json.dumps({
            "enabled": ["node-ai-local"],
            "servers": {
                "node-ai-local": {
                    "type": "stdio",
                    "command": sys.executable,
                    "args": ["-m", "node_ai.mcp_server", "--db", str(sample_kg)],
                    "cwd": str(ROOT),
                }
            },
        }),
        encoding="utf-8",
    )

    client = MCPAssistant(silent=True, config_path=cfg_path)
    assert client.list_servers() == ["node-ai-local"]

    tools = client.list_tools("node-ai-local", live=True)
    tool_names = {t["name"] for t in tools}
    assert {"kg_query", "kg_neighbors", "kg_path", "kg_stats", "codex_query"} <= tool_names

    call_res = client.call_tool("node-ai-local", "kg_query", {"term": "Caching", "limit": 5})
    assert call_res["status"] == "ok"
    assert call_res["executed"] is True
    text_body = call_res["result"]["content"][0]["text"]
    parsed = json.loads(text_body)
    assert parsed["matches"][0]["name"] == "Prompt Caching"
    assert sample_kg.read_bytes() == before
