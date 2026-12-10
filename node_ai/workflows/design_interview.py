"""Luna (xhigh) -> Terra (high) -> Luna (medium) Frontend-Design Interview & Build Pipeline.

Three-stage KG-grounded frontend design & scaffolding workflow:
  1. Adaptive 4-7 Question Architectural Interview (`gpt-6-luna`, default effort=`xhigh`,
     overridable via `--interview-effort high|medium`).
  2. KG-Grounded Step-by-Step Implementation Plan (`gpt-6.1-terra`, effort=`high`,
     overridable via `--planner luna|terra`), persisted to `state_dir/plans/`.
  3. Approved Execution (`gpt-6-luna`, effort=`medium`, overridable via `--builder terra`)
     via Tier-3 `scaffold_write_files` + automatic `frontend_gate_check` + governed `memory_store`.
"""
from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import shlex
import sys
from typing import Any, Callable, Dict, List, Optional

from rich.markdown import Markdown
from rich.panel import Panel
from rich.table import Table

from node_ai import memory_store
from node_ai.os_harness import OSHarnessContext, OSHarnessSession
from node_ai.workflows.frontend_gate import run_frontend_gate
from node_ai_runtime import PROJECT_ROOT, state_dir as default_state_dir
from repl.assistants.openai_assistant import OPENAI_MODEL_ALIASES, OpenAIAssistant
from repl.assistants.remote_assistant import NVIDIA_MODEL_ALIASES, RemoteProviderAssistant
from repl.graph_access import open_graph_connection
from repl.state_safety import assert_safe_state_target
from repl.ui.theme import render_question_card, render_section_rule
from repl.utils.kg_tools import build_design_brief_pack


# Unified model roster selectable at the start of /design (OpenAI + NVIDIA NIM)
DESIGN_MODEL_ROSTER: List[Dict[str, str]] = [
    {"key": "luna", "provider": "openai", "model": "gpt-6-luna", "note": "OpenAI · Creative + tool-calling builder"},
    {"key": "terra", "provider": "openai", "model": "gpt-6.1-terra", "note": "OpenAI · Deep step-by-step architectural planner"},
    {"key": "sol", "provider": "openai", "model": "gpt-5.6-sol", "note": "OpenAI · Fast balanced cloud model"},
    {"key": "astra", "provider": "openai", "model": "gpt-6-astra", "note": "OpenAI · Flagship deep reasoning"},
    {"key": "kimi", "provider": "nvidia", "model": "moonshotai/kimi-k3.1-pro", "note": "NVIDIA NIM · Kimi K3.1 Pro (reasoning_effort)"},
    {"key": "nemotron-ultra", "provider": "nvidia", "model": "nvidia/nemotron-3-ultra-550b-a55b", "note": "NVIDIA NIM · 550B MoE thinking"},
    {"key": "nemotron-super", "provider": "nvidia", "model": "nvidia/nemotron-3.5-super-vl-120b-a12b", "note": "NVIDIA NIM · 120B VL thinking + tools"},
    {"key": "minimax", "provider": "nvidia", "model": "minimaxai/minimax-m3.1-flash", "note": "NVIDIA NIM · Fast 16K flash"},
]


def resolve_design_model(raw: str) -> tuple[str, str]:
    """Resolve a model alias or number (1..8) into `(provider, canonical_model_id)`."""
    clean = (raw or "").strip().lower()
    if clean.isdigit():
        idx = int(clean) - 1
        if 0 <= idx < len(DESIGN_MODEL_ROSTER):
            entry = DESIGN_MODEL_ROSTER[idx]
            return entry["provider"], entry["model"]
    for entry in DESIGN_MODEL_ROSTER:
        if clean in {entry["key"], entry["model"].lower()}:
            return entry["provider"], entry["model"]
    if clean in NVIDIA_MODEL_ALIASES:
        return "nvidia", NVIDIA_MODEL_ALIASES[clean]
    if clean in OPENAI_MODEL_ALIASES:
        return "openai", OPENAI_MODEL_ALIASES[clean]
    if "/" in raw:
        return "nvidia", raw.strip()
    return "openai", raw.strip() or "gpt-6-luna"


BATCH_INTERVIEW_SYSTEM_PROMPT = (
    "You are a principal frontend design & systems architect running an Antigravity/Claude-Code-grade "
    "Frontend Design Plan Mode interview grounded in the provided Frontend-Design KG brief pack.\n"
    "Given the user's project idea (and any prior round answers), return ONLY a valid JSON object "
    "with this exact shape:\n"
    "{\n"
    '  "thesis": "2-3 sentence sharp architectural framing + how to elevate this idea beyond generic templates, citing real KG node IDs",\n'
    '  "questions": [\n'
    "    {\n"
    '      "question": "Focused, high-leverage design or architectural question",\n'
    '      "why": "1-line rationale explaining the tradeoff or gap this resolves",\n'
    '      "options": {\n'
    '        "A": "Concrete grounded option (cite KG palette/font/style/component/runtime where relevant)",\n'
    '        "B": "Bold, contrasting alternative or high-value expansion of the idea",\n'
    '        "C": "Third distinct architectural or visual direction",\n'
    '        "D": "Custom instructions (describe your own preference)"\n'
    "      }\n"
    "    }\n"
    "  ]\n"
    "}\n"
    "Rules:\n"
    "- Emit EXACTLY 4 distinct questions covering: (1) Visual & Editorial Identity (anti-slop), "
    "(2) Signature Interactive Feature / Browser-CLI or Live Proof, (3) Information Architecture & Flows, "
    "(4) Tech Stack, Runtime & Hard Constraints.\n"
    "- Never invent KG node IDs not present in the provided KG brief pack."
)


DESIGN_BATCH_JSON_SCHEMA: Dict[str, Any] = {
    "type": "json_schema",
    "name": "frontend_design_interview_batch",
    "strict": True,
    "schema": {
        "type": "object",
        "properties": {
            "thesis": {"type": "string"},
            "questions": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "question": {"type": "string"},
                        "why": {"type": "string"},
                        "options": {
                            "type": "object",
                            "properties": {
                                "A": {"type": "string"},
                                "B": {"type": "string"},
                                "C": {"type": "string"},
                                "D": {"type": "string"},
                            },
                            "required": ["A", "B", "C", "D"],
                            "additionalProperties": False,
                        },
                    },
                    "required": ["question", "why", "options"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["thesis", "questions"],
        "additionalProperties": False,
    },
}


def parse_question_batch(raw_text: str) -> Dict[str, Any]:
    """Parse structured 4-question JSON batch from model output (with resilient fallback)."""
    text = (raw_text or "").strip()
    # Extract fenced JSON if present
    m = re.search(r"```(?:json)?\s*(\{[\s\S]*?\})\s*```", text)
    blob = m.group(1) if m else text
    if not blob.startswith("{"):
        start = blob.find("{")
        end = blob.rfind("}")
        if start >= 0 and end > start:
            blob = blob[start : end + 1]
    try:
        data = json.loads(blob)
        if isinstance(data, dict) and isinstance(data.get("questions"), list) and data["questions"]:
            return {
                "parsed": True,
                "thesis": str(data.get("thesis") or "").strip(),
                "questions": data["questions"][:4],
                "raw": text,
            }
    except Exception:
        pass
    return {"parsed": False, "thesis": "", "questions": [], "raw": text}


INTERVIEW_SYSTEM_PROMPT = (
    "You are Luna, a principal frontend design architect running a focused 4-to-7 question "
    "architectural interview before handing off to Terra for the step-by-step implementation plan.\n"
    "Rules:\n"
    "- On Turn 1: analyze the user's idea against the provided Frontend-Design KG brief pack, "
    "propose 2-3 distinct, opinionated creative/architectural directions (citing real KG IDs like "
    "`style:...`, `palette:...`, `font:...`, `comp:...`, `runtime:...`), and ask Question 1.\n"
    "- On Turns 2-7: after each answer, briefly note what is now locked, identify the SINGLE "
    "highest-leverage unresolved gap across (a) aesthetic direction & density, (b) information "
    "architecture & key views, (c) tech stack & content/data model, (d) interactive components "
    "or in-browser CLI/code-execution runtime (Pyodide/PyScript Python+SQLite, WebContainers Node/TS, "
    "esbuild-wasm, or local-only Xterm+PTY), and (e) hard constraints & anti-slop guardrails. "
    "Ask ONE sharp question with concrete A/B/C options.\n"
    "- Keep each turn concise, concrete, and high-signal. Never invent KG node IDs not in context.\n"
    "- Once at least 4 questions are answered and no critical architectural gaps remain (or by Q7), "
    "end your message with the exact marker `[INTERVIEW_COMPLETE]`."
)

PLANNER_SYSTEM_PROMPT = (
    "You are Terra, a principal systems and frontend implementation planner. "
    "You receive a completed architectural interview transcript plus curated Frontend-Design KG "
    "evidence (styles, exact hex palettes, typography tracking/weights, UI components, stack rules, "
    "browser-CLI runtime recipes, and anti-slop rules).\n"
    "Produce a thorough, concrete, step-by-step Markdown implementation plan containing:\n"
    "1. **Architecture & Locked Design Tokens** (exact hex palette table, display/body/mono font "
    "stack with weights & tracking, spacing grid, cited `[KG: ...]` IDs).\n"
    "2. **Interactive / Browser-CLI Runtime Architecture** (if requested: exact lazy-load strategy, "
    "header/COOP-COEP requirements, security boundaries).\n"
    "3. **File Tree** (exact relative file paths to create).\n"
    "4. **Ordered Step-by-Step Build Plan** (numbered steps with exact component & code responsibilities).\n"
    "5. **Anti-Slop & Quality Gate Checklist** (a11y, focus-visible, reduced-motion, banned copy tells).\n"
    "Be explicit and deterministic so the builder model can implement cleanly on medium effort."
)


def _is_llm_error_text(text: str) -> bool:
    clean = (text or "").strip().lower()
    if not clean:
        return True
    return (
        clean.startswith("openai (") and ("request failed:" in clean or "setup failed:" in clean)
    ) or clean.startswith("error:")


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9_]+", "_", (text or "").strip().lower()).strip("_")[:48] or "design"


def resolve_frontend_kg_path(
    active_db: str | Path,
    state_dir: str | Path | None = None,
) -> Path:
    """Prefer `frontend_design_kg_v2.db` -> `frontend_design_kg.db` -> active DB."""
    base = Path(state_dir).expanduser().resolve() if state_dir else default_state_dir()
    built = base / "built_kgs"
    for name in ("frontend_design_kg_v2.db", "frontend_design_kg.db"):
        cand = built / name
        if cand.is_file():
            return cand
    return Path(active_db).expanduser().resolve()


@dataclass
class DesignInterviewConfig:
    idea: str
    kg_path: Path
    state_dir: Path
    workspace_root: Path
    interview_model: str = "gpt-6-luna"
    interview_effort: str = "xhigh"
    planner_model: str = "gpt-6.1-terra"
    planner_effort: str = "high"
    builder_model: str = "gpt-6-luna"
    builder_effort: str = "medium"
    min_questions: int = 4
    max_questions: int = 7
    background_plan: bool = False
    cross_stage_cache: bool = True
    output_dir: Optional[Path] = None


@dataclass
class DesignInterviewState:
    config: DesignInterviewConfig
    brief_pack: Dict[str, Any] = field(default_factory=dict)
    recalled_constraints: List[Dict[str, Any]] = field(default_factory=list)
    transcript: List[Dict[str, str]] = field(default_factory=list)
    question_count: int = 0
    ready_for_plan: bool = False
    interview_response_id: Optional[str] = None
    plan_markdown: str = ""
    plan_path: Optional[Path] = None


class DesignInterviewRunner:
    """Orchestrates Luna (xhigh) interview -> Terra (high) KG plan -> Luna (medium) build + gate."""

    def __init__(
        self,
        config: DesignInterviewConfig,
        *,
        console: Any = None,
        interview_llm: Any = None,
        planner_llm: Any = None,
        builder_llm: Any = None,
    ) -> None:
        self.config = config
        self.console = console
        self._interview_llm = interview_llm
        self._planner_llm = planner_llm
        self._builder_llm = builder_llm
        self.state = DesignInterviewState(config=config)

    def _make_llm(self, model_name: str, effort: str) -> Any:
        provider, resolved = resolve_design_model(model_name)
        if provider == "nvidia":
            llm = RemoteProviderAssistant(
                "nvidia",
                console=self.console,
                silent=True,
                model=resolved,
                reasoning_effort=effort,
            )
            llm.TIMEOUT_SECONDS = 240.0 if effort in {"high", "xhigh", "max"} else 150.0
            llm.MAX_TOKENS = 16384
            return llm
        llm = OpenAIAssistant(self.console, model=resolved, reasoning_effort=effort)
        llm.api_mode = "responses"
        # High/xhigh reasoning + full file-by-file plans routinely take >60s
        llm.TIMEOUT_SECONDS = 240.0 if effort in {"high", "xhigh", "max"} else 120.0
        llm.MAX_TOKENS = 16384
        return llm

    def _make_openai(self, model_name: str, effort: str) -> Any:
        return self._make_llm(model_name, effort)

    def _get_interview_llm(self) -> Any:
        if self._interview_llm is None:
            self._interview_llm = self._make_openai(self.config.interview_model, self.config.interview_effort)
        return self._interview_llm

    def _get_planner_llm(self) -> Any:
        if self._planner_llm is None:
            self._planner_llm = self._make_openai(self.config.planner_model, self.config.planner_effort)
        return self._planner_llm

    def _get_builder_llm(self) -> Any:
        if self._builder_llm is None:
            self._builder_llm = self._make_openai(self.config.builder_model, self.config.builder_effort)
        return self._builder_llm

    def _load_kg_brief(self, query_text: str, *, stack: str = "") -> Dict[str, Any]:
        if not self.config.kg_path.is_file():
            return {"error": f"KG not found: {self.config.kg_path}"}
        with closing(open_graph_connection(self.config.kg_path)) as conn:
            return build_design_brief_pack(
                conn,
                self.config.kg_path,
                domain=query_text,
                aesthetic=query_text,
                stack=stack,
                state_dir=self.config.state_dir,
            )

    def _call_llm(self, llm: Any, prompt: str, *, system: str, max_tokens: int = 2400) -> str:
        # Prefer chat_with_context (mocks) or OpenAIAssistant.chat(user_message, kg_context=...)
        if hasattr(llm, "chat_with_context"):
            return str(llm.chat_with_context(prompt, context=system, max_tokens=max_tokens))
        if hasattr(llm, "chat"):
            try:
                return str(llm.chat(prompt, kg_context=system))
            except TypeError:
                return str(llm.chat(f"{system}\n\n{prompt}"))
        raise RuntimeError(f"Unsupported LLM backend for design interview: {type(llm).__name__}")

    def request_question_batch(self, *, round_num: int = 1, prior_summary: str = "") -> Dict[str, Any]:
        """Generate a structured 4-question A/B/C/D batch grounded in frontend_design_kg_v2."""
        if not self.state.brief_pack:
            self.state.brief_pack = self._load_kg_brief(self.config.idea)
        if not self.state.recalled_constraints:
            try:
                mem = memory_store.recall(self.config.idea[:120], limit=5, state_root=self.config.state_dir)
                self.state.recalled_constraints = list(mem.get("matches") or [])
            except Exception:
                self.state.recalled_constraints = []

        context_blob = (
            f"{BATCH_INTERVIEW_SYSTEM_PROMPT}\n\n"
            f"=== FRONTEND-DESIGN KG BRIEF PACK ({self.config.kg_path.name}) ===\n"
            f"{json.dumps(self.state.brief_pack, ensure_ascii=False)[:5200]}\n\n"
            f"=== SAVED PROJECT CONSTRAINTS ===\n"
            f"{json.dumps(self.state.recalled_constraints, ensure_ascii=False)[:1000]}"
        )
        user_msg = (
            f"Project idea: {self.config.idea}\n"
            f"Interview Batch Round {round_num}.\n"
            + (f"Locked decisions from previous round:\n{prior_summary}\n" if prior_summary else "")
            + "Return the JSON object with `thesis` and exactly 4 high-leverage A/B/C/D questions."
        )
        self.state.transcript.append({"role": "user", "content": user_msg})
        llm = self._get_interview_llm()
        if isinstance(llm, OpenAIAssistant) and hasattr(llm, "chat_responses_stream"):
            raw = llm.chat_responses_stream(
                user_msg,
                instructions=context_blob,
                text_format=DESIGN_BATCH_JSON_SCHEMA,
                previous_response_id=self.state.interview_response_id,
                prompt_cache_key="node-ai-v2-design-interview-v1",
            )
            if llm.last_response_id:
                self.state.interview_response_id = llm.last_response_id
        else:
            raw = self._call_llm(llm, user_msg, system=context_blob, max_tokens=3200)
        if _is_llm_error_text(raw):
            return {"ok": False, "error": raw.strip(), "parsed": False, "thesis": "", "questions": [], "raw": raw}
        self.state.transcript.append({"role": "assistant", "content": raw})
        parsed = parse_question_batch(raw)
        parsed["ok"] = True
        self.state.question_count += len(parsed["questions"]) or 4
        return parsed

    def record_batch_answers(self, questions: List[Dict[str, Any]], answers: Dict[int, str]) -> str:
        """Format and append a 4-question batch of user choices into the interview transcript."""
        lines = ["User decisions for this batch:"]
        for idx, q in enumerate(questions, 1):
            q_title = str(q.get("question") or f"Q{idx}")
            ans = answers.get(idx, "A")
            lines.append(f"- Q{idx} ({q_title}): {ans}")
        summary = "\n".join(lines)
        self.state.transcript.append({"role": "user", "content": summary})
        return summary

    def start_interview(self) -> str:
        """Stage 1, Turn 1: Pull initial KG brief + constraints and ask Luna (xhigh) for directions + Q1."""
        self.state.brief_pack = self._load_kg_brief(self.config.idea)
        try:
            mem = memory_store.recall(self.config.idea[:120], limit=5, state_root=self.config.state_dir)
            self.state.recalled_constraints = list(mem.get("matches") or [])
        except Exception:
            self.state.recalled_constraints = []

        context_blob = (
            f"{INTERVIEW_SYSTEM_PROMPT}\n\n"
            f"=== FRONTEND-DESIGN KG BRIEF PACK ({self.config.kg_path.name}) ===\n"
            f"{json.dumps(self.state.brief_pack, ensure_ascii=False)[:5000]}\n\n"
            f"=== SAVED PROJECT CONSTRAINTS ===\n"
            f"{json.dumps(self.state.recalled_constraints, ensure_ascii=False)[:1000]}"
        )
        user_msg = f"Project idea: {self.config.idea}\nBegin Turn 1 of the 4-7 question architectural interview."
        self.state.transcript.append({"role": "user", "content": user_msg})
        reply = self._call_llm(self._get_interview_llm(), user_msg, system=context_blob, max_tokens=2000)
        self.state.transcript.append({"role": "assistant", "content": reply})
        self.state.question_count = 1
        return reply

    def answer_turn(self, user_reply: str) -> str:
        """Stage 1, Turns 2..7: Feed user's answer to Luna (xhigh) and get next gap-closing question."""
        clean = (user_reply or "").strip()
        self.state.transcript.append({"role": "user", "content": clean})

        if clean.lower() in {"plan", "done", "build plan", "/plan"}:
            self.state.ready_for_plan = True
            return "Interview complete — handing off to Terra to draft the step-by-step implementation plan."

        transcript_text = "\n\n".join(
            f"{m['role'].upper()}: {m['content']}" for m in self.state.transcript[-14:]
        )
        turn_num = self.state.question_count + 1
        prompt = (
            f"Conversation so far:\n{transcript_text}\n\n"
            f"This is Turn {turn_num} of {self.config.max_questions} (minimum {self.config.min_questions}). "
            f"Ask the next single highest-leverage gap question, or finish with [INTERVIEW_COMPLETE] "
            f"if >= {self.config.min_questions} questions are resolved."
        )
        context_blob = (
            f"{INTERVIEW_SYSTEM_PROMPT}\n\n"
            f"=== KG BRIEF PACK ===\n{json.dumps(self.state.brief_pack, ensure_ascii=False)[:4200]}"
        )
        reply = self._call_llm(self._get_interview_llm(), prompt, system=context_blob, max_tokens=2000)
        self.state.transcript.append({"role": "assistant", "content": reply})
        self.state.question_count = turn_num

        if "[INTERVIEW_COMPLETE]" in reply or self.state.question_count >= self.config.max_questions:
            self.state.ready_for_plan = True
        return reply

    def generate_plan(
        self,
        *,
        refinement_note: str = "",
        background: Optional[bool] = None,
        on_token: Optional[Callable[[str], None]] = None,
        on_status: Optional[Callable[[str, float], None]] = None,
    ) -> Dict[str, Any]:
        """Stage 2: Hand off transcript + refreshed KG brief pack to Terra (high) via SSE streaming or Background Mode."""
        combined_text = " ".join(m["content"] for m in self.state.transcript if m["role"] == "user")
        stack_guess = ""
        for st in ("nextjs", "react", "astro", "svelte", "vue", "html-tailwind", "shadcn"):
            if st in combined_text.lower():
                stack_guess = st
                break
        refreshed_pack = self._load_kg_brief(f"{self.config.idea} {combined_text[:300]}", stack=stack_guess)
        self.state.brief_pack = refreshed_pack

        transcript_text = "\n\n".join(f"{m['role'].upper()}: {m['content']}" for m in self.state.transcript)
        prompt = (
            f"=== COMPLETED ARCHITECTURAL INTERVIEW ===\n{transcript_text}\n\n"
            f"=== REFINEMENT NOTE ===\n{refinement_note or 'None'}\n\n"
            f"Write the complete, file-by-file Markdown implementation plan grounded in the KG evidence."
        )
        context_blob = (
            f"{PLANNER_SYSTEM_PROMPT}\n\n"
            f"=== FRONTEND-DESIGN KG BRIEF PACK ({self.config.kg_path.name}) ===\n"
            f"{json.dumps(refreshed_pack, ensure_ascii=False)[:6500]}"
        )
        use_bg = self.config.background_plan if background is None else bool(background)
        # Preserve Stage-1 KV cache when planner uses the same OpenAI model as interviewer
        chain_prev_id = (
            self.state.interview_response_id
            if self.config.cross_stage_cache
            and self.config.planner_model == self.config.interview_model
            and self.state.interview_response_id
            else None
        )
        llm = self._get_planner_llm()
        if use_bg and isinstance(llm, OpenAIAssistant) and hasattr(llm, "chat_responses_background"):
            plan_md = llm.chat_responses_background(
                prompt,
                instructions=context_blob,
                previous_response_id=chain_prev_id,
                prompt_cache_key="node-ai-v2-design-planner-v1",
                on_status=on_status,
            )
        elif isinstance(llm, OpenAIAssistant) and hasattr(llm, "chat_responses_stream"):
            plan_md = llm.chat_responses_stream(
                prompt,
                instructions=context_blob,
                previous_response_id=chain_prev_id,
                prompt_cache_key="node-ai-v2-design-planner-v1",
                on_token=on_token,
            )
        elif isinstance(llm, RemoteProviderAssistant) and hasattr(llm, "chat_stream") and on_token is not None:
            plan_md = llm.chat_stream(prompt, kg_context=context_blob, on_token=on_token)
        else:
            plan_md = self._call_llm(llm, prompt, system=context_blob, max_tokens=4000)
        if _is_llm_error_text(plan_md):
            return {
                "ok": False,
                "error": plan_md.strip(),
                "plan_path": None,
                "planner_model": self.config.planner_model,
                "planner_effort": self.config.planner_effort,
                "plan_markdown": "",
            }

        self.state.plan_markdown = plan_md

        plans_dir = self.config.state_dir / "plans"
        plans_dir.mkdir(parents=True, exist_ok=True)
        ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        plan_path = plans_dir / f"design_plan_{_slug(self.config.idea)}_{ts}.md"
        assert_safe_state_target(plan_path, [self.config.kg_path])
        plan_path.write_text(plan_md, encoding="utf-8")
        self.state.plan_path = plan_path
        return {
            "ok": True,
            "plan_path": str(plan_path),
            "planner_model": self.config.planner_model,
            "planner_effort": self.config.planner_effort,
            "plan_markdown": plan_md,
        }

    def execute_plan(
        self,
        output_dir: str | Path,
        *,
        approval_callback: Optional[Callable[[str, str, Dict[str, Any]], bool]] = None,
        on_trace: Optional[Callable[[Dict[str, Any]], None]] = None,
    ) -> Dict[str, Any]:
        """Stage 3: Build approved plan via Luna (medium) + scaffold_write_files, then run frontend_gate_check."""
        target = Path(output_dir).expanduser().resolve()
        ctx = OSHarnessContext(
            db_path=self.config.kg_path,
            state_dir=self.config.state_dir,
            kg_root=self.config.kg_path.parent,
            workspace_root=self.config.workspace_root,
            approval_callback=approval_callback,
        )
        session = OSHarnessSession(
            self._get_builder_llm(),
            ctx,
            on_trace=on_trace,
            tool_reasoning_effort=self.config.builder_effort,
        )
        build_prompt = (
            f"Execute the approved frontend implementation plan below by writing all project files "
            f"into `{target}` using `scaffold_write_files` (never touch .db or .env). "
            f"Follow every locked hex token, typography rule, component recipe, and anti-slop rule.\n\n"
            f"{self.state.plan_markdown[:9000]}"
        )
        turn = session.run_turn(build_prompt)

        gate = run_frontend_gate(target) if target.exists() else {"ok": False, "files_scanned": 0, "fail_count": 0, "warn_count": 0, "findings": []}

        # Persist concise project constraint memory (governed by anti-convergence guard)
        try:
            summary_note = f"Design plan for '{self.config.idea[:80]}' built into {target.name} (planner={self.config.planner_model})."
            memory_store.record(
                f"design_{_slug(self.config.idea)[:24]}",
                summary_note,
                tags="frontend,design-interview",
                category="constraint",
                project=target.name,
                state_root=self.config.state_dir,
            )
        except Exception:
            pass

        return {
            "output_dir": str(target),
            "builder_model": self.config.builder_model,
            "builder_effort": self.config.builder_effort,
            "answer": turn.answer,
            "trace": turn.trace,
            "gate": gate,
        }


def parse_design_args(raw_args: str, *, saved_settings: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Parse `/design [--from-transcript <file>] [--interviewer <m>] [--interview-effort <e>] [--planner <m>] [--planner-effort <e>] [--builder <m>] [--builder-effort <e>] [--background] [--no-picker] [--out <dir>] <idea>`."""
    try:
        tokens = shlex.split(raw_args)
    except ValueError:
        tokens = raw_args.split()
    s = saved_settings or {}
    opts: Dict[str, Any] = {
        "interview_model": str(s.get("design_interviewer_model") or "gpt-6-luna"),
        "interview_effort": str(s.get("design_interviewer_effort") or "xhigh"),
        "planner_model": str(s.get("design_planner_model") or "gpt-6.1-terra"),
        "planner_effort": str(s.get("design_planner_effort") or "high"),
        "builder_model": str(s.get("design_builder_model") or "gpt-6-luna"),
        "builder_effort": str(s.get("design_builder_effort") or "medium"),
        "output_dir": None,
        "from_transcript": None,
        "background_plan": bool(s.get("background_mode", s.get("design_background_mode", False))),
        "cross_stage_cache": bool(s.get("cross_stage_cache", s.get("design_cross_stage_cache", True))),
        "no_picker": False,
        "explicit_flags": False,
        "idea_parts": [],
    }
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok == "--interviewer" and i + 1 < len(tokens):
            _, opts["interview_model"] = resolve_design_model(tokens[i + 1])
            opts["explicit_flags"] = True
            i += 2
        elif tok == "--interview-effort" and i + 1 < len(tokens):
            opts["interview_effort"] = tokens[i + 1].lower()
            opts["explicit_flags"] = True
            i += 2
        elif tok == "--planner" and i + 1 < len(tokens):
            _, opts["planner_model"] = resolve_design_model(tokens[i + 1])
            opts["explicit_flags"] = True
            i += 2
        elif tok == "--planner-effort" and i + 1 < len(tokens):
            opts["planner_effort"] = tokens[i + 1].lower()
            opts["explicit_flags"] = True
            i += 2
        elif tok == "--builder" and i + 1 < len(tokens):
            _, opts["builder_model"] = resolve_design_model(tokens[i + 1])
            opts["explicit_flags"] = True
            i += 2
        elif tok == "--builder-effort" and i + 1 < len(tokens):
            opts["builder_effort"] = tokens[i + 1].lower()
            opts["explicit_flags"] = True
            i += 2
        elif tok == "--no-picker":
            opts["no_picker"] = True
            i += 1
        elif tok == "--background":
            opts["background_plan"] = True
            i += 1
        elif tok == "--out" and i + 1 < len(tokens):
            opts["output_dir"] = Path(tokens[i + 1])
            i += 2
        elif tok in {"--from-transcript", "--transcript"} and i + 1 < len(tokens):
            opts["from_transcript"] = Path(tokens[i + 1])
            i += 2
        else:
            opts["idea_parts"].append(tok)
            i += 1
    opts["idea"] = " ".join(opts["idea_parts"]).strip()
    return opts


def _prompt_model_and_effort_picker(repl: Any, cfg: DesignInterviewConfig, *, skip_interview: bool) -> bool:
    """Interactive Antigravity/Claude-Code style model + effort selector. Returns False if cancelled."""
    render_section_rule(repl.console, "Frontend Design Plan Mode", "Model & Effort Setup")
    tbl = Table(border_style="bright_black", show_header=True, header_style="bold cyan")
    tbl.add_column("#", style="dim", width=3)
    tbl.add_column("Alias", style="bold white", width=15)
    tbl.add_column("Model ID", style="cyan", width=36)
    tbl.add_column("Role / Provider", style="dim")
    for idx, entry in enumerate(DESIGN_MODEL_ROSTER, 1):
        tbl.add_row(str(idx), entry["key"], entry["model"], entry["note"])
    repl.console.print(tbl)
    repl.console.print("[dim]Press Enter to keep defaults, or type alias/# (e.g. `astra`, `kimi`, `6`).[/dim]")

    try:
        if not skip_interview:
            raw_im = input(f"  Interviewer model [luna = {cfg.interview_model}]: ").strip()
            if raw_im.lower() in {"cancel", "quit", "exit"}:
                return False
            if raw_im:
                _, cfg.interview_model = resolve_design_model(raw_im)
            raw_ie = input(f"  Interviewer effort (low/medium/high/xhigh) [{cfg.interview_effort}]: ").strip().lower()
            if raw_ie in {"none", "low", "medium", "high", "xhigh"}:
                cfg.interview_effort = raw_ie

        raw_pm = input(f"  Planner model [terra = {cfg.planner_model}]: ").strip()
        if raw_pm.lower() in {"cancel", "quit", "exit"}:
            return False
        if raw_pm:
            _, cfg.planner_model = resolve_design_model(raw_pm)
        raw_pe = input(f"  Planner effort (low/medium/high/xhigh) [{cfg.planner_effort}]: ").strip().lower()
        if raw_pe in {"none", "low", "medium", "high", "xhigh"}:
            cfg.planner_effort = raw_pe

        raw_bm = input(f"  Builder model [luna = {cfg.builder_model}]: ").strip()
        if raw_bm.lower() in {"cancel", "quit", "exit"}:
            return False
        if raw_bm:
            _, cfg.builder_model = resolve_design_model(raw_bm)
        raw_be = input(f"  Builder effort (low/medium/high/xhigh) [{cfg.builder_effort}]: ").strip().lower()
        if raw_be in {"none", "low", "medium", "high", "xhigh"}:
            cfg.builder_effort = raw_be
    except (EOFError, KeyboardInterrupt):
        return False
    return True


def _collect_batch_answers(repl: Any, questions: List[Dict[str, Any]]) -> Optional[Dict[int, str]]:
    """Collect A/B/C/D answers for 4 question cards (supports 1-line shorthand `1A 2C 3B 4D: ...` or stepped Q1..Q4)."""
    repl.console.print(
        "[dim]Answer each card with [bold]A / B / C / D[/bold] (or type shorthand like [cyan]1A 2C 3B 4A[/cyan], or [yellow]cancel[/yellow]).[/dim]"
    )
    answers: Dict[int, str] = {}
    for idx, q in enumerate(questions, 1):
        opts = q.get("options") if isinstance(q.get("options"), dict) else {}
        try:
            raw = input(f"  Q{idx} [A/B/C/D] › ").strip()
        except (EOFError, KeyboardInterrupt):
            return None
        if raw.lower() in {"cancel", "quit", "exit"}:
            return None

        # Detect 1-line shorthand on Q1 (e.g. "1A 2C 3B 4A")
        if idx == 1 and re.search(r"\b1\s*[a-dA-D]\b", raw) and re.search(r"\b2\s*[a-dA-D]\b", raw):
            for m in re.finditer(r"\b([1-4])\s*([a-dA-D])(?::\s*([^1-4]+))?", raw):
                q_num = int(m.group(1))
                letter = m.group(2).upper()
                extra = (m.group(3) or "").strip()
                q_opts = questions[q_num - 1].get("options", {}) if q_num <= len(questions) else {}
                answers[q_num] = f"{letter}: {extra or q_opts.get(letter, '')}".strip(": ")
            for rem in range(1, len(questions) + 1):
                answers.setdefault(rem, f"A: {questions[rem - 1].get('options', {}).get('A', '')}")
            return answers

        up = raw.upper()
        if up in {"A", "B", "C"}:
            answers[idx] = f"{up} — {opts.get(up, '')}"
        elif up == "D" or not raw:
            try:
                custom = input(f"    Q{idx} custom instructions › ").strip()
            except (EOFError, KeyboardInterrupt):
                return None
            answers[idx] = f"D (Custom) — {custom or 'Keep defaults'}"
        else:
            answers[idx] = f"D (Custom) — {raw}"
    return answers


def run_interactive_design_interview(repl: Any, raw_args: str) -> None:
    """Interactive Antigravity/Claude-Code REPL entrypoint for `/design <idea>` or `/design --from-transcript <file>`."""
    from node_ai.user_settings import load_settings
    saved = getattr(repl, "_user_settings", None) or load_settings()
    opts = parse_design_args(raw_args, saved_settings=saved)
    transcript_file: Optional[Path] = opts["from_transcript"]
    idea = opts["idea"]

    if transcript_file is not None:
        tf = transcript_file.expanduser()
        if not tf.is_file():
            cand = default_state_dir() / "interviews" / tf.name
            if cand.is_file():
                tf = cand
            else:
                repl.console.print(f"[red]Transcript file not found:[/red] {transcript_file}")
                return
        transcript_text = tf.read_text(encoding="utf-8", errors="replace").strip()
        if not idea:
            first_line = transcript_text.splitlines()[0] if transcript_text else tf.stem
            idea = first_line.replace("Project Idea:", "").strip()[:140] or tf.stem
        transcript_file = tf
    elif not idea:
        repl.console.print(
            "[cyan]Usage:[/cyan] /design [--from-transcript <file>] [--interviewer luna|terra|sol|astra|kimi|nemotron-ultra|nemotron-super|minimax] "
            "[--interview-effort xhigh|high] [--planner terra|luna|...] [--builder luna|...] [--out <dir>] <your website/web-app idea>"
        )
        return

    state_root = default_state_dir()
    kg_path = resolve_frontend_kg_path(repl.config.db_path, state_root)
    cfg = DesignInterviewConfig(
        idea=idea,
        kg_path=kg_path,
        state_dir=state_root,
        workspace_root=PROJECT_ROOT,
        interview_model=opts["interview_model"],
        interview_effort=opts["interview_effort"],
        planner_model=opts["planner_model"],
        planner_effort=opts["planner_effort"],
        builder_model=opts["builder_model"],
        builder_effort=opts["builder_effort"],
        background_plan=opts["background_plan"],
        cross_stage_cache=opts["cross_stage_cache"],
        output_dir=opts["output_dir"],
    )

    if not opts["no_picker"] and not opts["explicit_flags"]:
        if not _prompt_model_and_effort_picker(repl, cfg, skip_interview=transcript_file is not None):
            repl.console.print("[yellow]Design session cancelled.[/yellow]")
            return

    runner = DesignInterviewRunner(cfg, console=repl.console)

    if transcript_file is not None:
        runner.state.transcript = [{"role": "user", "content": transcript_text}]
        runner.state.ready_for_plan = True
        render_section_rule(repl.console, "Stage 1 Skipped", f"Loaded {transcript_file.name}")
    else:
        round_num = 1
        prior_summary = ""
        while True:
            render_section_rule(
                repl.console,
                f"Stage 1 — Design Plan Interview (Round {round_num})",
                f"{cfg.interview_model} ({cfg.interview_effort}) · KG: {kg_path.name}",
            )
            with repl.console.status(
                f"[cyan]Thinking with {cfg.interview_model} (effort={cfg.interview_effort})...[/cyan]",
                spinner="dots",
            ):
                batch = runner.request_question_batch(round_num=round_num, prior_summary=prior_summary)

            if not batch.get("ok"):
                repl.console.print(f"[red]Interviewer error:[/red] {batch.get('error')}")
                return

            if batch.get("parsed") and batch.get("questions"):
                if batch.get("thesis"):
                    repl.console.print(
                        Panel(
                            Markdown(batch["thesis"]),
                            title="[bold cyan]Architectural Direction & Expansion Thesis[/bold cyan]",
                            title_align="left",
                            border_style="cyan",
                            padding=(0, 2),
                        )
                    )
                qs = batch["questions"]
                for idx, q in enumerate(qs, 1):
                    render_question_card(repl.console, idx, len(qs), q)
                ans_map = _collect_batch_answers(repl, qs)
                if ans_map is None:
                    repl.console.print("[yellow]Design interview cancelled.[/yellow]")
                    return
                prior_summary = runner.record_batch_answers(qs, ans_map)
            else:
                # Graceful fallback if model answered in Markdown instead of JSON
                repl.console.print(Markdown(batch.get("raw", "")))
                try:
                    raw_ans = input("\nYour answers (or 'cancel') › ").strip()
                except (EOFError, KeyboardInterrupt):
                    return
                if raw_ans.lower() in {"cancel", "quit", "exit"}:
                    return
                runner.state.transcript.append({"role": "user", "content": raw_ans})
                prior_summary = raw_ans

            try:
                nxt = input("\nNext — [P]roceed to Implementation Plan / [M]ore (4 deeper Qs) / [C]ancel: ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                return
            if nxt in {"m", "more"}:
                round_num += 1
                continue
            if nxt in {"c", "cancel", "quit", "exit"}:
                repl.console.print("[yellow]Design interview cancelled.[/yellow]")
                return
            break

        # Auto-save completed transcript so it is never lost
        try:
            int_dir = state_root / "interviews"
            int_dir.mkdir(parents=True, exist_ok=True)
            ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
            saved_t = int_dir / f"interview_{_slug(idea)}_{ts}.md"
            assert_safe_state_target(saved_t, [kg_path])
            saved_t.write_text(
                "\n\n".join(f"### {m['role'].upper()}\n{m['content']}" for m in runner.state.transcript),
                encoding="utf-8",
            )
            repl.console.print(f"[dim]✓ Interview transcript saved to {saved_t}[/dim]")
        except Exception:
            pass

    # Stage 2: Planner generates KG-grounded step-by-step plan (SSE default + --background / [B]ackground retry)
    refinement = ""
    use_bg = cfg.background_plan
    while True:
        mode_lbl = "background polling" if use_bg else "streaming"
        render_section_rule(
            repl.console,
            "Stage 2 — KG-Grounded Implementation Plan",
            f"{cfg.planner_model} ({cfg.planner_effort}) · {mode_lbl}",
        )
        streamed = {"any": False}

        def _on_plan_token(delta: str) -> None:
            if not streamed["any"]:
                sys.stdout.write("\n")
                streamed["any"] = True
            sys.stdout.write(delta)
            sys.stdout.flush()

        if use_bg:
            with repl.console.status(f"[cyan]Background job queued ({cfg.planner_model})...[/cyan]", spinner="dots") as st:
                def _on_bg_status(status: str, elapsed: float) -> None:
                    st.update(f"[cyan]Background ({cfg.planner_model}): {status} ({int(elapsed)}s)...[/cyan]")
                plan_res = runner.generate_plan(refinement_note=refinement, background=True, on_status=_on_bg_status)
        else:
            plan_res = runner.generate_plan(refinement_note=refinement, background=False, on_token=_on_plan_token)
            if streamed["any"]:
                sys.stdout.write("\n")
                sys.stdout.flush()

        if not plan_res.get("ok", True):
            repl.console.print(f"[red]Planner error:[/red] {plan_res.get('error', 'unknown error')}")
            try:
                fb = input(
                    "Planner failed — [B]ackground retry / [R]etry stream / [F]allback model (luna, kimi, nemotron-ultra) / [C]ancel: "
                ).strip()
            except (EOFError, KeyboardInterrupt):
                return
            low_fb = fb.lower()
            if low_fb in {"c", "cancel"} or not low_fb:
                repl.console.print("[yellow]Design plan cancelled.[/yellow]")
                return
            if low_fb in {"b", "background"}:
                use_bg = True
                runner._planner_llm = None
                continue
            if low_fb in {"r", "retry"}:
                runner._planner_llm = None
                continue
            if low_fb in {"f", "fallback"}:
                cfg.planner_model = "gpt-6-luna"
            else:
                _, cfg.planner_model = resolve_design_model(fb)
            runner._planner_llm = None
            continue

        if not streamed["any"]:
            repl.console.print(Markdown(plan_res["plan_markdown"]))
        repl.console.print(f"\n[green]✓[/green] Plan saved to [cyan]{plan_res['plan_path']}[/cyan]")

        try:
            choice = input("\nNext step — [B]uild now / [R]efine plan / [S]ave only: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            return
        if choice in {"r", "refine"}:
            refinement = input("Refinement instructions: ").strip()
            continue
        if choice not in {"b", "build"}:
            repl.console.print("[dim]Plan saved. Run /design --from-transcript anytime.[/dim]")
            return
        break

    # Stage 3: Execute & Quality Gate
    out_dir = cfg.output_dir
    if out_dir is None:
        default_out = PROJECT_ROOT / f"scaffold_{_slug(idea)}"
        raw_out = input(f"Target output directory [{default_out}]: ").strip()
        out_dir = Path(raw_out) if raw_out else default_out

    def _approve(tool_name: str, preview: str, _args: Dict[str, Any]) -> bool:
        repl.console.print(Panel(f"[bold yellow]Approve {tool_name}?[/bold yellow]\n{preview}", border_style="yellow"))
        try:
            return input("Write these files? [y/N]: ").strip().lower() in {"y", "yes"}
        except (EOFError, KeyboardInterrupt):
            return False

    render_section_rule(
        repl.console,
        "Stage 3 — Build & Quality Gate",
        f"{cfg.builder_model} ({cfg.builder_effort}) -> {out_dir}",
    )
    res = runner.execute_plan(out_dir, approval_callback=_approve, on_trace=getattr(repl, "_print_os_trace", None))
    repl.console.print(Markdown(res["answer"]))
    gate = res["gate"]
    if gate.get("files_scanned", 0) == 0:
        repl.console.print("\n[bold]Frontend Quality Gate:[/bold] [yellow]SKIPPED[/yellow] · 0 files written")
    else:
        badge = "[green]PASS[/green]" if gate.get("ok") else "[red]FAIL[/red]"
        repl.console.print(
            f"\n[bold]Frontend Quality Gate:[/bold] {badge} · "
            f"{gate.get('files_scanned', 0)} files · {gate.get('fail_count', 0)} fail, {gate.get('warn_count', 0)} warn"
        )
    for f in (gate.get("findings") or [])[:12]:
        col = "red" if f["severity"] == "fail" else "yellow"
        repl.console.print(f"  [{col}][{f['rule']}][/{col}] {f['file']}: {f['detail']}")
