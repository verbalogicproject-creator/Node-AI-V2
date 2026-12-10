"""Offline tests for /design Luna (xhigh) -> Terra (high) -> Luna (medium) pipeline & browser_runtime KG nodes."""
from __future__ import annotations

from contextlib import closing
from pathlib import Path

from prompt_toolkit.completion import CompleteEvent
from prompt_toolkit.document import Document

from node_ai import memory_store
from node_ai.workflows.design_interview import (
    DesignInterviewConfig,
    DesignInterviewRunner,
    parse_design_args,
)
from node_ai.workflows.frontend_kg_builder import build_frontend_design_kg
from repl.graph_access import open_graph_connection
from repl.ui.smart_completer import NodeAISmartCompleter
from repl.utils.kg_tools import build_design_brief_pack
from tests_baseline.test_frontend_kg_eval import _make_mini_frontend_repos


class _MockChatLLM:
    def __init__(self, replies):
        self._replies = list(replies)
        self.calls = []

    def chat_with_context(self, prompt: str, context: str = "", max_tokens: int = 2000) -> str:
        self.calls.append((prompt, context))
        return self._replies.pop(0)


def _make_mock_builder(target_dir: Path):
    import io
    import json
    from repl.assistants.openai_assistant import OpenAIAssistant

    class _FakeResp:
        status = 200
        headers: dict = {}

        def __init__(self, body: bytes):
            self._buf = io.BytesIO(body)

        def read(self, n=-1):
            return self._buf.read(n)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    class _FakeOpener:
        def __init__(self):
            self._step = 0

        def open(self, req, timeout=30):
            self._step += 1
            if self._step == 1:
                body = {
                    "id": "resp_1",
                    "output": [
                        {
                            "type": "function_call",
                            "call_id": "call_1",
                            "name": "scaffold_write_files",
                            "arguments": json.dumps({
                                "output_dir": str(target_dir),
                                "files": [
                                    {
                                        "path": "index.html",
                                        "content": (
                                            "<!doctype html><html lang='en'><head><title>RAG Lab</title>"
                                            "<link rel='stylesheet' href='styles.css'></head>"
                                            "<body><h1>Systems Notes</h1></body></html>"
                                        ),
                                    },
                                    {
                                        "path": "styles.css",
                                        "content": (
                                            "body { background: #fafafa; color: #09090b; }\n"
                                            "a:focus-visible { outline: 2px solid #1d4ed8; }\n"
                                            "@media (prefers-reduced-motion: reduce) { * { animation: none; } }\n"
                                        ),
                                    },
                                ],
                            }),
                        }
                    ],
                }
            else:
                body = {
                    "id": "resp_2",
                    "output": [{"type": "message", "content": [{"type": "output_text", "text": "Built cleanly."}]}],
                }
            return _FakeResp(json.dumps(body).encode("utf-8"))

    llm = OpenAIAssistant(
        console=None,
        model="gpt-6-luna",
        reasoning_effort="medium",
        opener=_FakeOpener(),
    )
    llm.api_available = True
    llm._api_key = "sk-test-offline"
    llm._initialized = True
    return llm


def test_parse_design_args_defaults_to_luna_xhigh_and_terra_planner():
    opts = parse_design_args("dev blog for RAG and Python CLI")
    assert opts["interview_effort"] == "xhigh"
    assert opts["planner_model"] == "gpt-6.1-terra"
    assert opts["builder_model"] == "gpt-6-luna"
    assert opts["idea"] == "dev blog for RAG and Python CLI"

    opts2 = parse_design_args("--interview-effort high --planner luna --builder terra --out ./site my app")
    assert opts2["interview_effort"] == "high"
    assert opts2["planner_model"] == "gpt-6-luna"
    assert opts2["builder_model"] == "gpt-6.1-terra"
    assert opts2["output_dir"] == Path("./site")
    assert opts2["idea"] == "my app"


def test_browser_runtime_nodes_and_full_luna_terra_pipeline(tmp_path: Path):
    src = _make_mini_frontend_repos(tmp_path / "repos")
    state = tmp_path / "state"
    built = build_frontend_design_kg(src, kg_name="frontend_design_kg_v2", state_root=state, generate_dashboard=False)
    db_path = Path(built["db_path"])
    assert built["type_counts"].get("browser_runtime", 0) == 5

    # Verify design_brief_pack surfaces browser_runtimes for Python/CLI/RAG queries
    with closing(open_graph_connection(db_path)) as conn:
        pack = build_design_brief_pack(
            conn,
            db_path,
            domain="developer blog with Python SQLite browser CLI",
            aesthetic="Swiss minimal",
            stack="react",
            state_dir=state,
        )
        assert len(pack["browser_runtimes"]) >= 2
        assert any("pyodide" in r["id"] or "pyscript" in r["id"] for r in pack["browser_runtimes"])

    # Run full 3-stage offline pipeline: Luna (xhigh) -> Terra (high) -> Builder + Gate
    mock_luna = _MockChatLLM([
        "Directions A/B/C. Q1: Which direction?",
        "Locked A. Q2: Interactive Pyodide CLI?",
        "Locked Pyodide. Q3: Stack React or Astro?",
        "Locked React. Q4: Constraints? [INTERVIEW_COMPLETE]",
    ])
    mock_terra = _MockChatLLM([
        "# Implementation Plan\n\n## Locked Tokens\n- Bg: `#FAFAFA`\n- Ink: `#09090B`\n"
        "## Browser Runtime\n- Lazy-load `runtime:pyodide_xterm_cli` on click.\n"
    ])
    out_dir = tmp_path / "built_site"
    mock_builder = _make_mock_builder(out_dir)

    cfg = DesignInterviewConfig(
        idea="RAG/KG-RAG dev blog with Python browser CLI",
        kg_path=db_path,
        state_dir=state,
        workspace_root=tmp_path,
    )
    assert cfg.interview_effort == "xhigh"
    assert cfg.planner_model == "gpt-6.1-terra"
    assert cfg.builder_effort == "medium"

    runner = DesignInterviewRunner(
        cfg,
        interview_llm=mock_luna,
        planner_llm=mock_terra,
        builder_llm=mock_builder,
    )

    q1 = runner.start_interview()
    assert "Q1" in q1
    assert runner.state.question_count == 1
    assert not runner.state.ready_for_plan

    runner.answer_turn("Direction A")
    runner.answer_turn("Yes, Pyodide + Xterm.js lazy-loaded")
    runner.answer_turn("React + Vite")
    assert runner.state.ready_for_plan is True

    plan_res = runner.generate_plan()
    assert Path(plan_res["plan_path"]).is_file()
    assert "pyodide_xterm_cli" in plan_res["plan_markdown"]
    assert plan_res["planner_model"] == "gpt-6.1-terra"

    build_res = runner.execute_plan(out_dir, approval_callback=lambda *_a: True)
    assert (out_dir / "index.html").is_file()
    assert (out_dir / "styles.css").is_file()
    assert build_res["gate"]["ok"] is True
    assert build_res["gate"]["fail_count"] == 0

    mem = memory_store.recall("RAG", state_root=state)
    assert len(mem["matches"]) >= 1


def test_design_slash_command_completion():
    comp = NodeAISmartCompleter(commands=["query", "use"])
    c1 = list(comp.get_completions(Document("/des", cursor_position=4), CompleteEvent(completion_requested=True)))
    assert any(c.text == "/design" for c in c1)

    c2 = list(comp.get_completions(Document("/design --int", cursor_position=13), CompleteEvent(completion_requested=True)))
    assert any("--interview-effort high" in c.text for c in c2)


def test_design_model_roster_includes_openai_and_nvidia_nim():
    from node_ai.workflows.design_interview import resolve_design_model

    assert resolve_design_model("luna") == ("openai", "gpt-6-luna")
    assert resolve_design_model("terra") == ("openai", "gpt-6.1-terra")
    assert resolve_design_model("sol") == ("openai", "gpt-5.6-sol")
    assert resolve_design_model("astra") == ("openai", "gpt-6-astra")
    assert resolve_design_model("kimi") == ("nvidia", "moonshotai/kimi-k3.1-pro")
    assert resolve_design_model("nemotron-ultra") == ("nvidia", "nvidia/nemotron-3-ultra-550b-a55b")
    assert resolve_design_model("nemotron-super") == ("nvidia", "nvidia/nemotron-3.5-super-vl-120b-a12b")
    assert resolve_design_model("minimax") == ("nvidia", "minimaxai/minimax-m3.1-flash")
    assert resolve_design_model("6") == ("nvidia", "nvidia/nemotron-3-ultra-550b-a55b")


def test_4_question_abcd_batch_parsing_and_card_rendering():
    from rich.console import Console
    from node_ai.workflows.design_interview import parse_question_batch
    from repl.ui.theme import render_question_card

    raw = """```json
    {
      "thesis": "Build a Swiss editorial dev lab citing style:swiss_modernism_2_0.",
      "questions": [
        {"question": "Visual identity?", "why": "Sets palette", "options": {"A": "Editorial", "B": "Dark IDE", "C": "Brutalist", "D": "Custom"}},
        {"question": "Browser CLI?", "why": "Sets runtime", "options": {"A": "Pyodide", "B": "WebContainers", "C": "Both lazy", "D": "Custom"}},
        {"question": "Navigation?", "why": "Sets IA", "options": {"A": "Tabs", "B": "Sidebar", "C": "Single scroll", "D": "Custom"}},
        {"question": "Stack?", "why": "Sets build", "options": {"A": "React+Vite", "B": "Astro", "C": "Vanilla", "D": "Custom"}}
      ]
    }
    ```"""
    parsed = parse_question_batch(raw)
    assert parsed["parsed"] is True
    assert len(parsed["questions"]) == 4
    assert "swiss_modernism_2_0" in parsed["thesis"]

    console = Console(record=True, width=100)
    render_question_card(console, 1, 4, parsed["questions"][0])
    out = console.export_text()
    assert "Q1/4" in out
    assert "[A]" in out and "[D]" in out


def test_nvidia_nim_streaming_emits_reasoning_and_content(monkeypatch):
    import io
    import json
    from repl.assistants.remote_assistant import RemoteProviderAssistant

    monkeypatch.setenv("NVIDIA_API_KEY", "nvapi-test-sentinel")

    sse_lines = [
        b'data: {"choices":[{"delta":{"reasoning_content":"Thinking about GPUs..."}}]}\n',
        b'data: {"choices":[{"delta":{"content":"A limerick "}}]}\n',
        b'data: {"choices":[{"delta":{"content":"on CUDA."}}]}\n',
        b"data: [DONE]\n",
    ]

    class _FakeResp:
        def __iter__(self):
            return iter(sse_lines)
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False

    class _FakeOpener:
        def __init__(self):
            self.last_payload = None
        def open(self, req, timeout=180):
            self.last_payload = json.loads(req.data.decode("utf-8"))
            return _FakeResp()

    opener = _FakeOpener()
    llm = RemoteProviderAssistant("nvidia", model="nemotron-ultra", opener=opener)
    assert llm.MODEL == "nvidia/nemotron-3-ultra-550b-a55b"

    reasons, tokens = [], []
    out = llm.chat_stream("Write a limerick", on_token=tokens.append, on_reasoning=reasons.append)
    assert out == "A limerick on CUDA."
    assert "".join(reasons) == "Thinking about GPUs..."
    assert opener.last_payload["chat_template_kwargs"] == {"enable_thinking": True}
    assert opener.last_payload["max_tokens"] == 16384


def test_openai_responses_stream_supports_json_schema_cache_key_and_prev_id():
    import json
    from node_ai.workflows.design_interview import DESIGN_BATCH_JSON_SCHEMA
    from repl.assistants.openai_assistant import OpenAIAssistant

    sse = [
        b'data: {"type":"response.created","response":{"id":"resp_stream_42"}}\n',
        b'data: {"type":"response.output_text.delta","delta":"{\\"thesis\\":\\"Swiss\\","}\n',
        b'data: {"type":"response.output_text.delta","delta":"\\"questions\\":[]}"}\n',
        b'data: {"type":"response.completed","response":{"id":"resp_stream_42","usage":{"input_tokens":100,"output_tokens":20}}}\n',
        b"data: [DONE]\n",
    ]

    class _FakeResp:
        def __iter__(self):
            return iter(sse)
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False

    class _FakeOpener:
        def __init__(self):
            self.payload = None
        def open(self, req, timeout=60):
            self.payload = json.loads(req.data.decode("utf-8"))
            return _FakeResp()

    opener = _FakeOpener()
    llm = OpenAIAssistant(model="gpt-6.1-terra", reasoning_effort="high", opener=opener)
    llm.api_available = True
    llm._api_key = "sk-test-offline"
    llm._initialized = True

    tokens = []
    out = llm.chat_responses_stream(
        "Build plan",
        instructions="Static dev prompt",
        text_format=DESIGN_BATCH_JSON_SCHEMA,
        previous_response_id="resp_prev_1",
        prompt_cache_key="node-ai-v2-design-interview-v1",
        on_token=tokens.append,
    )
    assert out == '{"thesis":"Swiss","questions":[]}'
    assert "".join(tokens) == out
    assert llm.last_response_id == "resp_stream_42"
    assert opener.payload["previous_response_id"] == "resp_prev_1"
    assert opener.payload["prompt_cache_key"] == "node-ai-v2-design-interview-v1"
    assert opener.payload["text"]["format"]["type"] == "json_schema"
    assert opener.payload["text"]["format"]["strict"] is True
    assert opener.payload["stream"] is True
