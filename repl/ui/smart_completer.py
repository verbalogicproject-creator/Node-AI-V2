"""Context-aware fuzzy completer with descriptions (`display_meta`) and inline `@node` mentions."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from prompt_toolkit.completion import Completer, Completion
from prompt_toolkit.document import Document

SLASH_COMMANDS: Dict[str, str] = {
    "/plan": "Universal 4-Q A/B/C/D Plan Mode on ANY active KG -> Plan -> Build",
    "/design": "Frontend specialist 4-Q interview -> Terra KG plan -> build + gate",
    "/settings": "Interactive visual settings menu (show | set <k> <v> | reset)",
    "/tools": "List all 22 OS Harness tools & permission tiers",
    "/context": "Inspect evidence, pin or drop an item, or clear task context",
    "/self": "Query Node-AI capabilities, availability and evidence",
    "/timeline": "Inspect build runs or expand a run ID",
    "/workspace": "Recover goals, checks and pending patches by project directory",
    "/steer": "Queue a correction for a build run ID",
    "/cancel": "Interrupt a build by run ID",
    "/ablate": "Compare full and reduced expert cascades with citations",
    "/palette": "Discover commands by intent",
    "/imagen-gen": "Choose an image model, customize settings, generate previews, variants and finals",
    "/image": "Register a GGUF, list models, diagnose, generate or edit",
    "/diff": "Inspect changes and select hunks",
    "/undo": "Undo an approved change",
    "/fix": "Reproduce, edit and verify a workspace issue",
    "/impact": "Find source-located callers and tests for a symbol",
    "/trace": "Show recent OS Harness tool calls",
    "/clear": "Clear conversational OS Harness history",
    "/compact": "Compact server-side OpenAI Responses context (saves tokens)",
    "/use": "Switch active Knowledge Graph (.db)",
    "/model": "Switch & persist active LLM (e.g. /model kimi, /model terra)",
    "/effort": "Set reasoning effort (none|low|medium|high|xhigh)",
    "/viz": "Generate interactive 2D/3D KG visualization",
    "/gate": "Run frontend_gate_check quality audit on a directory",
    "/stats": "Show active KG node/edge counts & top types",
    "/kgs": "List all available KGs (catalog + built_kgs)",
    "/help": "Show unified prompt shortcuts & commands",
    "/exit": "Exit Node-AI immediately",
}

MODEL_CANDIDATES: Tuple[Tuple[str, str], ...] = (
    ("luna", "OpenAI gpt-6-luna (default reasoning + tools)"),
    ("terra", "OpenAI gpt-6.1-terra (deep architectural planner)"),
    ("sol", "OpenAI gpt-5.6-sol (fast balanced cloud)"),
    ("astra", "OpenAI gpt-6-astra (flagship reasoning)"),
    ("kimi", "NVIDIA NIM moonshotai/kimi-k3.1-pro (reasoning_effort + 22 tools)"),
    ("nemotron-ultra", "NVIDIA NIM nemotron-3-ultra-550b-a55b (550B thinking + 22 tools)"),
    ("nemotron-super", "NVIDIA NIM nemotron-3.5-super-vl-120b-a12b (120B VL + 22 tools)"),
    ("minimax", "NVIDIA NIM minimaxai/minimax-m3.1-flash (fast 16K + 22 tools)"),
    ("openai luna", "OpenAI gpt-6-luna (explicit provider)"),
    ("openai terra", "OpenAI gpt-6.1-terra (explicit provider)"),
    ("nvidia kimi", "NVIDIA NIM moonshotai/kimi-k3.1-pro"),
    ("local llama31-8b-q4", "4.65 GB · Zero-swap OS Harness tool-calling"),
    ("local minicpm5-15b", "8.49 GB · MoE 512K deep reasoning & coding"),
    ("local qwen35-router", "2.71 GB · Fast zero-swap intent router"),
    ("local qwen35-4b-q8", "4.30 GB · High-precision compact chat"),
    ("local gemma4-e4b", "4.77 GB · Balanced synthesis & prose"),
    ("local gemma4-e2b", "2.97 GB · Ultra-fast lightweight chat"),
    ("local lfm25-8b", "8.39 GB · MoE synthesis"),
    ("local qwen25-1m", "7.54 GB · Long-context 64K analysis"),
    ("local qwen3-embed", "0.60 GB · Dense KG embeddings"),
    ("local bge-reranker-v2", "0.59 GB · Cross-encoder reranker"),
    ("openrouter", "Remote OpenRouter provider"),
    ("claude", "Secondary Anthropic Claude assistant"),
)

EFFORT_CANDIDATES: Tuple[Tuple[str, str], ...] = (
    ("none", "Fastest · zero reasoning tokens"),
    ("low", "Fast · recommended for tool-calling rounds"),
    ("medium", "Balanced · deeper synthesis & design"),
    ("high", "Deep architectural reasoning"),
    ("xhigh", "Maximum depth · interview & flagship planning"),
)

COMMAND_FLAGS: Dict[str, Tuple[Tuple[str, str], ...]] = {
    "query": (
        ("--hybrid", "Combined semantic + keyword search"),
        ("--keyword", "Exact keyword search"),
        ("--semantic", "Semantic retrieval"),
        ("--top", "Number of results"),
        ("--type", "Filter by node_type"),
    ),
    "viz_gen": (
        ("--mode dashboard", "Obsidian-grade interactive 2D dashboard"),
        ("--mode 3d", "Three.js 3D force-directed graph"),
        ("--mode svg", "Static spring-layout SVG"),
        ("--mode mermaid", "Mermaid diagram"),
        ("--center", "Focus on a center node"),
        ("--max", "Maximum nodes to render"),
    ),
    "visualize_3d": (
        ("--max", "Max nodes (default 500)"),
        ("--save", "Custom output HTML path"),
    ),
    "kg_build": (
        ("--preset frontend-design", "Curated 3-repo frontend-design KG"),
        ("--name", "Output KG name"),
        ("--max-files", "Max source files to scan"),
        ("--all-stacks", "Include mobile/desktop stacks"),
    ),
    "index_kg": (
        ("--embeddings", "Build dense vector index via qwen3-embed"),
    ),
    "scaffold": (
        ("--approve", "Write files directly without preview"),
        ("--local", "Use local RTX 3060 GGUF model"),
        ("--out", "Target output directory"),
    ),
    "review": (
        ("--local", "Use local RTX 3060 GGUF model"),
    ),
    "summarize": (
        ("--local", "Use local RTX 3060 GGUF model"),
    ),
}


def _fuzzy_match(needle: str, haystack: str) -> Optional[int]:
    """Return a match score (higher is better) if needle fuzzy-matches haystack, else None."""
    n = needle.lower()
    h = haystack.lower()
    if not n:
        return 100
    if h.startswith(n):
        return 1000 - len(h)
    idx = h.find(n)
    if idx >= 0:
        return 500 - idx * 2 - len(h)
    # Subsequence fuzzy match
    pos = 0
    for ch in n:
        found = h.find(ch, pos)
        if found < 0:
            return None
        pos = found + 1
    return 100 - pos


class NodeAISmartCompleter(Completer):
    """Context-aware fuzzy completer for unified Node-AI-V2 prompt."""

    def __init__(
        self,
        *,
        commands: Iterable[str],
        get_kg_catalog: Optional[Callable[[], List[Tuple[str, str]]]] = None,
        get_node_entries: Optional[Callable[[], List[Tuple[str, str]]]] = None,
        get_workspace_files: Optional[Callable[[], List[Tuple[str, str]]]] = None,
    ) -> None:
        self._commands = sorted(set(commands))
        self._get_kg_catalog = get_kg_catalog
        self._get_node_entries = get_node_entries
        self._get_workspace_files = get_workspace_files

    def _yield_scored(
        self,
        candidates: Iterable[Tuple[str, str]],
        prefix: str,
        *,
        start_position: int,
        limit: int = 18,
    ) -> Iterable[Completion]:
        scored: List[Tuple[int, str, str]] = []
        for text, meta in candidates:
            sc = _fuzzy_match(prefix, text)
            if sc is None and meta:
                msc = _fuzzy_match(prefix, meta)
                if msc is not None:
                    sc = msc - 300
            if sc is not None:
                scored.append((sc, text, meta))
        scored.sort(key=lambda item: (-item[0], item[1]))
        for _sc, text, meta in scored[:limit]:
            yield Completion(text, start_position=start_position, display_meta=meta)

    def get_completions(self, document: Document, complete_event) -> Iterable[Completion]:
        before = document.text_before_cursor
        stripped = before.lstrip()

        # 1. Inline `@` mention anywhere in the prompt -> live KG nodes + workspace files
        word = document.get_word_before_cursor(pattern=None)
        at_idx = before.rfind("@")
        if at_idx >= 0 and (at_idx == 0 or before[at_idx - 1].isspace()):
            mention_fragment = before[at_idx + 1 :]
            if " " not in mention_fragment:
                cands: List[Tuple[str, str]] = []
                if self._get_node_entries is not None:
                    for nid, ntype in self._get_node_entries():
                        cands.append((f"@{nid}", f"node · {ntype}" if ntype else "node"))
                if self._get_workspace_files is not None:
                    for rel_path, desc in self._get_workspace_files():
                        cands.append((f"@{rel_path}", desc))
                yield from self._yield_scored(
                    cands,
                    f"@{mention_fragment}",
                    start_position=-(len(mention_fragment) + 1),
                    limit=16,
                )
                return

        # 2. Leading slash commands (`/tools`, `/use`, `/model`, `/effort`, ...)
        if stripped.startswith("/"):
            parts = stripped.split(None, 1)
            cmd = parts[0].lower()
            has_space = len(parts) > 1 or stripped.endswith(" ")
            arg = parts[1] if len(parts) > 1 else ""

            if not has_space:
                yield from self._yield_scored(
                    SLASH_COMMANDS.items(),
                    cmd,
                    start_position=-len(cmd),
                )
                return

            if cmd == "/use" and self._get_kg_catalog is not None:
                yield from self._yield_scored(
                    self._get_kg_catalog(),
                    arg,
                    start_position=-len(arg),
                )
                return
            if cmd == "/model":
                yield from self._yield_scored(
                    MODEL_CANDIDATES,
                    arg,
                    start_position=-len(arg),
                )
                return
            if cmd == "/effort":
                yield from self._yield_scored(
                    EFFORT_CANDIDATES,
                    arg,
                    start_position=-len(arg),
                )
                return
            if cmd == "/settings":
                yield from self._yield_scored(
                    (("show", "Display current settings panel"), ("reset", "Restore all defaults")),
                    arg,
                    start_position=-len(arg),
                )
                return
            if cmd == "/viz":
                yield from self._yield_scored(
                    COMMAND_FLAGS["viz_gen"],
                    arg,
                    start_position=-len(arg),
                )
                return
            if cmd == "/design":
                last_tok = arg.split()[-1] if arg and not arg.endswith(" ") else ""
                yield from self._yield_scored(
                    (
                        ("--from-transcript", "Skip Stage 1 and plan from a saved interview file"),
                        ("--background", "Run Stage-2 plan in OpenAI Background Mode (zero timeout risk)"),
                        ("--interview-effort high", "Faster interview (default: xhigh)"),
                        ("--interview-effort xhigh", "Maximum architectural depth (default)"),
                        ("--planner terra", "Use gpt-6.1-terra for step-by-step plan (default)"),
                        ("--planner luna", "Use gpt-6-luna for step-by-step plan"),
                        ("--builder luna", "Use gpt-6-luna medium to build (default)"),
                        ("--builder terra", "Use gpt-6.1-terra to build"),
                        ("--out", "Target scaffold output directory"),
                    ),
                    last_tok,
                    start_position=-len(last_tok),
                )
                return
            return

        # 3. Context-specific argument completion for built-in REPL commands
        parts = stripped.split(None, 1)
        if not parts:
            # Empty prompt Tab -> show slash commands first
            yield from self._yield_scored(SLASH_COMMANDS.items(), "", start_position=0, limit=12)
            return

        first = parts[0].lower()
        has_space = len(parts) > 1 or stripped.endswith(" ")
        arg = parts[1] if len(parts) > 1 else ""

        if has_space:
            if first in {"use", "switch"} and self._get_kg_catalog is not None:
                yield from self._yield_scored(self._get_kg_catalog(), arg, start_position=-len(arg))
                return
            if first == "model":
                yield from self._yield_scored(MODEL_CANDIDATES, arg, start_position=-len(arg))
                return
            if first in COMMAND_FLAGS:
                last_tok = arg.split()[-1] if arg and not arg.endswith(" ") else ""
                yield from self._yield_scored(COMMAND_FLAGS[first], last_tok, start_position=-len(last_tok))
                return
            # For query/neighbors/path, offer KG nodes
            if first in {"query", "neighbors", "path", "inspect"} and self._get_node_entries is not None:
                last_tok = arg.split()[-1] if arg and not arg.endswith(" ") else ""
                yield from self._yield_scored(self._get_node_entries(), last_tok, start_position=-len(last_tok))
                return
            return

        # 4. First-token command completion (only when typing a single word)
        cmd_cands = [(c, "command") for c in self._commands] + list(SLASH_COMMANDS.items())
        yield from self._yield_scored(cmd_cands, first, start_position=-len(first), limit=16)
