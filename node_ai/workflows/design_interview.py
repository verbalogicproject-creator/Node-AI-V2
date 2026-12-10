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
from typing import Any, Callable, Dict, List, Optional

from rich.markdown import Markdown
from rich.panel import Panel

from node_ai import memory_store
from node_ai.os_harness import OSHarnessContext, OSHarnessSession
from node_ai.workflows.frontend_gate import run_frontend_gate
from node_ai_runtime import PROJECT_ROOT, state_dir as default_state_dir
from repl.assistants.openai_assistant import OPENAI_MODEL_ALIASES, OpenAIAssistant
from repl.graph_access import open_graph_connection
from repl.state_safety import assert_safe_state_target
from repl.utils.kg_tools import build_design_brief_pack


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
    output_dir: Optional[Path] = None


@dataclass
class DesignInterviewState:
    config: DesignInterviewConfig
    brief_pack: Dict[str, Any] = field(default_factory=dict)
    recalled_constraints: List[Dict[str, Any]] = field(default_factory=list)
    transcript: List[Dict[str, str]] = field(default_factory=list)
    question_count: int = 0
    ready_for_plan: bool = False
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

    def _make_openai(self, model_name: str, effort: str) -> OpenAIAssistant:
        resolved = OPENAI_MODEL_ALIASES.get(model_name.lower(), model_name)
        llm = OpenAIAssistant(self.console, model=resolved, reasoning_effort=effort)
        # High/xhigh reasoning + full file-by-file plans routinely take >60s non-streaming
        llm.TIMEOUT_SECONDS = 240.0 if effort in {"high", "xhigh", "max"} else 120.0
        llm.MAX_TOKENS = 16384
        return llm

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

    def generate_plan(self, *, refinement_note: str = "") -> Dict[str, Any]:
        """Stage 2: Hand off transcript + refreshed KG brief pack to Terra (high) and save Markdown plan."""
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
        plan_md = self._call_llm(self._get_planner_llm(), prompt, system=context_blob, max_tokens=4000)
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


def parse_design_args(raw_args: str) -> Dict[str, Any]:
    """Parse `/design [--from-transcript <file>] [--interview-effort xhigh|high|medium] [--planner terra|luna] [--builder luna|terra] [--out <dir>] <idea>`."""
    try:
        tokens = shlex.split(raw_args)
    except ValueError:
        tokens = raw_args.split()
    opts: Dict[str, Any] = {
        "interview_effort": "xhigh",
        "planner_model": "gpt-6.1-terra",
        "builder_model": "gpt-6-luna",
        "output_dir": None,
        "from_transcript": None,
        "idea_parts": [],
    }
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok == "--interview-effort" and i + 1 < len(tokens):
            opts["interview_effort"] = tokens[i + 1].lower()
            i += 2
        elif tok == "--planner" and i + 1 < len(tokens):
            val = tokens[i + 1].lower()
            opts["planner_model"] = OPENAI_MODEL_ALIASES.get(val, val)
            i += 2
        elif tok == "--builder" and i + 1 < len(tokens):
            val = tokens[i + 1].lower()
            opts["builder_model"] = OPENAI_MODEL_ALIASES.get(val, val)
            i += 2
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


def run_interactive_design_interview(repl: Any, raw_args: str) -> None:
    """Interactive REPL entrypoint for `/design <idea>` or `/design --from-transcript <file>`."""
    opts = parse_design_args(raw_args)
    transcript_file: Optional[Path] = opts["from_transcript"]
    idea = opts["idea"]

    if transcript_file is not None:
        tf = transcript_file.expanduser()
        if not tf.is_file():
            # Also check state_dir/interviews/<name>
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
            "[cyan]Usage:[/cyan] /design [--from-transcript <file>] [--interview-effort xhigh|high] "
            "[--planner terra|luna] [--builder luna|terra] [--out <dir>] <your website/web-app idea>"
        )
        return

    state_root = default_state_dir()
    kg_path = resolve_frontend_kg_path(repl.config.db_path, state_root)
    cfg = DesignInterviewConfig(
        idea=idea,
        kg_path=kg_path,
        state_dir=state_root,
        workspace_root=PROJECT_ROOT,
        interview_effort=opts["interview_effort"],
        planner_model=opts["planner_model"],
        builder_model=opts["builder_model"],
        output_dir=opts["output_dir"],
    )
    runner = DesignInterviewRunner(cfg, console=repl.console)

    if transcript_file is not None:
        runner.state.transcript = [{"role": "user", "content": transcript_text}]
        runner.state.ready_for_plan = True
        repl.console.print(
            Panel(
                f"[bold cyan]Stage 1 Skipped — Loaded Saved Interview[/bold cyan]\n"
                f"Transcript: [white]{transcript_file}[/white]\n"
                f"Planner: [white]{cfg.planner_model}[/white] ([cyan]effort={cfg.planner_effort}[/cyan]) · "
                f"Builder: [white]{cfg.builder_model}[/white] ([cyan]effort={cfg.builder_effort}[/cyan]) · KG: [bold]{kg_path.name}[/bold]",
                border_style="bright_black",
            )
        )
    else:
        repl.console.print(
            Panel(
                f"[bold cyan]Stage 1 — Architectural Interview[/bold cyan]\n"
                f"Interviewer: [white]{cfg.interview_model}[/white] ([cyan]effort={cfg.interview_effort}[/cyan]) · "
                f"Planner: [white]{cfg.planner_model}[/white] ([cyan]effort={cfg.planner_effort}[/cyan]) · "
                f"Builder: [white]{cfg.builder_model}[/white] ([cyan]effort={cfg.builder_effort}[/cyan])\n"
                f"KG: [bold]{kg_path.name}[/bold] · Type [yellow]plan[/yellow] anytime after Q4 to generate the plan, or [yellow]cancel[/yellow] to exit.",
                border_style="bright_black",
            )
        )

        reply = runner.start_interview()
        repl.console.print(Markdown(reply))

        while not runner.state.ready_for_plan:
            try:
                ans = input(f"\n[Q{runner.state.question_count}/{cfg.max_questions}] you › ").strip()
            except (EOFError, KeyboardInterrupt):
                repl.console.print("\n[yellow]Design interview cancelled.[/yellow]")
                return
            if not ans:
                continue
            if ans.lower() in {"cancel", "quit", "exit"}:
                repl.console.print("[yellow]Design interview cancelled.[/yellow]")
                return
            reply = runner.answer_turn(ans)
            repl.console.print(Markdown(reply))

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

    # Stage 2: Terra step-by-step plan (with retry / Luna-high fallback on network/model failure)
    refinement = ""
    while True:
        repl.console.print(
            f"\n[bold cyan]Stage 2 — Generating KG-Grounded Plan with {cfg.planner_model} (effort={cfg.planner_effort})...[/bold cyan]"
        )
        plan_res = runner.generate_plan(refinement_note=refinement)
        if not plan_res.get("ok", True):
            repl.console.print(f"[red]Planner error:[/red] {plan_res.get('error', 'unknown error')}")
            try:
                fb = input("Planner failed — [R]etry / [F]allback to gpt-6-luna (high) / [C]ancel: ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                return
            if fb in {"f", "fallback"}:
                cfg.planner_model = "gpt-6-luna"
                runner._planner_llm = None
                continue
            if fb in {"r", "retry"}:
                runner._planner_llm = None
                continue
            repl.console.print("[yellow]Design plan cancelled.[/yellow]")
            return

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
            repl.console.print("[dim]Plan saved. Run /design again or build anytime.[/dim]")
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

    repl.console.print(
        f"\n[bold cyan]Stage 3 — Building with {cfg.builder_model} (effort={cfg.builder_effort})...[/bold cyan]"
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
