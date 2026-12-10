"""Tests for unified single-prompt REPL, smart fuzzy @node completer, and Swiss theme."""
from __future__ import annotations

from types import SimpleNamespace

from prompt_toolkit.completion import CompleteEvent
from prompt_toolkit.document import Document
from rich.console import Console

from repl.ui.smart_completer import NodeAISmartCompleter
from repl.ui.theme import (
    SWISS_PROMPT_STYLE,
    build_bottom_toolbar,
    build_prompt_fragments,
    build_rprompt_fragments,
    format_tool_trace_line,
    render_boot_card,
)


def _complete(completer: NodeAISmartCompleter, text: str):
    doc = Document(text, cursor_position=len(text))
    return list(completer.get_completions(doc, CompleteEvent(completion_requested=True)))


def test_smart_completer_slash_commands_and_context_args():
    comp = NodeAISmartCompleter(
        commands=["query", "use", "viz_gen", "list_kgs"],
        get_kg_catalog=lambda: [("frontend_design_kg_v2", "built KG"), ("unified-kg", "catalog KG")],
        get_node_entries=lambda: [("style:swiss_modernism_2_0", "ui_style"), ("palette:taste_white_link_blue", "color_palette")],
        get_workspace_files=lambda: [("node_ai_repl.py", "file"), ("llama-swap.yaml", "file")],
    )

    # 1. Fuzzy slash command completion
    slash = _complete(comp, "/eff")
    assert any(c.text == "/effort" for c in slash)

    # 2. `/use ` completes live KG catalog with display_meta
    kgs = _complete(comp, "/use front")
    assert len(kgs) == 1
    assert kgs[0].text == "frontend_design_kg_v2"
    assert "built KG" in str(kgs[0].display_meta)

    # 3. `/model ` completes RTX 3060 GGUF roster
    models = _complete(comp, "/model bge")
    assert any("bge-reranker-v2" in c.text for c in models)

    # 4. `/effort ` completes effort levels
    effs = _complete(comp, "/effort ")
    assert {c.text for c in effs} == {"none", "low", "medium", "high", "xhigh"}

    # 5. Inline `@` mention mid-sentence completes active KG nodes & files
    mentions = _complete(comp, "design a dashboard using @swiss")
    assert any(c.text == "@style:swiss_modernism_2_0" for c in mentions)

    file_mentions = _complete(comp, "review @llama")
    assert any(c.text == "@llama-swap.yaml" for c in file_mentions)

    # 6. Command-specific flags
    flags = _complete(comp, "viz_gen --m")
    assert any("--mode dashboard" in c.text for c in flags)


def test_swiss_theme_prompt_toolbar_boot_card_and_trace():
    console = Console(record=True, width=100)
    fake_repl = SimpleNamespace(
        console=console,
        config=SimpleNamespace(db_path="/tmp/frontend_design_kg_v2.db"),
        current_mode="nai",
        agent_mode=True,
        _os_effort="low",
        _cached_node_count=2399,
        _active_llm=lambda: object(),
        _llm_label=lambda _llm: "gpt-6-luna (medium)",
    )
    assert SWISS_PROMPT_STYLE is not None
    left = build_prompt_fragments(fake_repl)
    assert any("frontend_design_kg_v2" in txt for _cls, txt in left)

    right = build_rprompt_fragments(fake_repl)
    assert any("gpt-6-luna" in txt for _cls, txt in right)
    assert any("low" in txt for _cls, txt in right)

    toolbar = build_bottom_toolbar(fake_repl)
    joined = "".join(txt for _cls, txt in toolbar)
    assert "NODE-AI V2" in joined
    assert "frontend_design_kg_v2 (2,399n)" in joined
    assert "@node" in joined

    render_boot_card(fake_repl)
    out = console.export_text()
    assert "Node-AI V2" in out
    assert "frontend_design_kg_v2" in out

    trace = format_tool_trace_line({"tier": 1, "tool": "design_brief_pack", "status": "ok", "summary": "2 styles"})
    assert "design_brief_pack" in trace
    assert "├─" in trace
