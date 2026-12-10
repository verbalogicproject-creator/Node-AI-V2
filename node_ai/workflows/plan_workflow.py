"""Universal Node-AI-V2 `/plan` Workflow (Any Active KG + Atlas Workspace Context).

Generalizes the 3-stage Antigravity / Claude-Code planning pipeline to any engineering,
RAG, KG-RAG, Python/TS, CLI, or system-architecture goal on the currently active KG:
  1. Stage 1 — 4-Q A/B/C/D Architectural Interview (structured JSON cards, 8-model roster)
  2. Stage 2 — KG-Grounded Step-by-Step Implementation Plan (SSE stream or `--background`)
  3. Stage 3 — Approved Autonomous Execution via the 22-tool OS Harness
"""
from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone
import os
from pathlib import Path
import sys
from typing import Any, Callable, Dict, List, Optional

from rich.markdown import Markdown
from rich.panel import Panel

from node_ai import atlas_bridge, memory_store
from node_ai.os_harness import OSHarnessContext, OSHarnessSession
from node_ai.user_settings import load_settings
from node_ai.workflows.design_interview import (
    DESIGN_BATCH_JSON_SCHEMA,
    DesignInterviewConfig,
    DesignInterviewRunner,
    _collect_batch_answers,
    _is_llm_error_text,
    _prompt_model_and_effort_picker,
    _slug,
    parse_design_args,
    parse_question_batch,
)
from repl.assistants.openai_assistant import OpenAIAssistant
from repl.assistants.remote_assistant import RemoteProviderAssistant
from node_ai_runtime import PROJECT_ROOT, state_dir as default_state_dir
from repl.graph_access import open_graph_connection
from repl.state_safety import assert_safe_state_target
from repl.ui.theme import render_question_card, render_section_rule
from repl.utils.kg_retriever import retrieve_ranked_kg_hits

GENERAL_INTERVIEW_SYSTEM_PROMPT = (
    "You are a Principal Systems & Software Architect running an interactive Plan Mode interview inside Node-AI-V2.\n"
    "You are given grounded evidence from the active Knowledge Graph, workspace Atlas context, and project memory.\n"
    "Goal: Expand the user's raw goal into an unambiguous, production-grade architectural specification in 1-2 crisp batches.\n"
    "Rules:\n"
    "1. On the FIRST turn, return a strict JSON object (no markdown fences) with:\n"
    "   - `directions`: 2-3 high-level architectural approaches grounded in KG node IDs/workspace patterns\n"
    "   - `questions`: EXACTLY 4 numbered questions (id 1..4), each with:\n"
    "     * `topic`: short 2-4 word label (e.g., 'Core Architecture', 'Data & Storage', 'Interfaces & UX', 'Verification & Edge Cases')\n"
    "     * `question`: concise architectural question that expands or sharpens the idea\n"
    "     * `options`: EXACTLY 4 options with keys 'A', 'B', 'C', 'D' where A/B/C are concrete opinionated directions "
    "(with clear tradeoffs) and D is 'Custom instructions (specify your own preference)'\n"
    "2. Cite real KG node IDs when relevant; never invent files or APIs that don't exist.\n"
    "3. On follow-up turns, if any critical ambiguity remains, return JSON with `locked_summary`, `ready_for_plan: false`, "
    "and 1-4 clarifying questions. Once the architecture is clear, return JSON with `locked_summary`, `ready_for_plan: true`, "
    "and `questions: []`."
)

GENERAL_PLANNER_SYSTEM_PROMPT = (
    "You are a Principal Software Architect producing a complete, KG-grounded step-by-step Implementation Plan "
    "from a completed architectural interview.\n"
    "Output clean Markdown with these exact sections:\n"
    "1. **Architecture & Goal Summary** (what is being built, why, and key tradeoffs)\n"
    "2. **KG & Workspace Evidence** (exact cited node IDs, existing modules, and constraints)\n"
    "3. **File & Module Plan** (exact file paths with [NEW]/[MODIFY] and clear responsibilities)\n"
    "4. **Step-by-Step Implementation Sequence** (ordered, concrete steps with interfaces/schemas)\n"
    "5. **Edge Cases, Safety & Invariants** (error handling, boundaries, read-only/security rules)\n"
    "6. **Verification Plan** (exact automated tests and manual verification steps)\n"
    "Be concrete, actionable, and concise—no filler."
)


class GeneralPlanRunner(DesignInterviewRunner):
    """Domain-agnostic 3-stage `/plan` runner grounded in ANY active KG + Atlas workspace."""

    def load_kg_brief(self) -> Dict[str, Any]:
        """Load top-K ranked hits from the active KG + Atlas workspace context + project memory."""
        if getattr(self, "_kg_brief", None) is not None:
            return self._kg_brief
        try:
            top_k = max(3, min(20, int(os.environ.get("NODE_AI_RETRIEVAL_TOP_K", "10") or 10)))
        except ValueError:
            top_k = 10

        hits: List[Dict[str, Any]] = []
        if self.config.kg_path.is_file():
            try:
                with closing(open_graph_connection(self.config.kg_path)) as conn:
                    raw_hits = retrieve_ranked_kg_hits(
                        conn, str(self.config.kg_path), str(self.config.state_dir), self.config.idea, limit=top_k
                    )
                    for h in raw_hits:
                        hits.append({
                            "id": h.get("id", ""),
                            "name": h.get("name", ""),
                            "type": h.get("type", ""),
                            "description": str(h.get("description", ""))[:260],
                            "score": h.get("score", 0),
                        })
            except Exception:
                pass

        atlas_items = []
        try:
            atlas_res = atlas_bridge.load_atlas_context(
                self.config.workspace_root, query=self.config.idea, limit=6
            )
            atlas_items = atlas_res.get("items") or []
        except Exception:
            pass

        memories = []
        try:
            mem_res = memory_store.recall(
                query=self.config.idea[:120], limit=6, state_root=self.config.state_dir
            )
            memories = mem_res.get("entries", []) if isinstance(mem_res, dict) else list(mem_res or [])
        except Exception:
            pass

        self._kg_brief = {
            "kg_name": self.config.kg_path.name,
            "kg_hits": hits,
            "atlas_items": atlas_items,
            "memories": memories,
        }
        return self._kg_brief

    def _compact_kg_context(self) -> str:
        brief = self.load_kg_brief()
        lines = [f"ACTIVE KG: {brief.get('kg_name', 'unknown')}"]
        hits = brief.get("kg_hits") or []
        if hits:
            lines.append("TOP KG EVIDENCE:")
            for h in hits[:10]:
                lines.append(f"- [{h.get('id')}] ({h.get('type')}) {h.get('name')}: {h.get('description')}")
        atlas_items = brief.get("atlas_items") or []
        if atlas_items:
            lines.append("\nWORKSPACE ATLAS CONTEXT:")
            for it in atlas_items[:5]:
                lines.append(f"- {it.get('source', 'atlas')}: {str(it.get('snippet', ''))[:220]}")
        memories = brief.get("memories") or []
        if memories:
            lines.append("\nPROJECT MEMORY:")
            for m in memories[:5]:
                lines.append(f"- ({m.get('category', 'note')}) {str(m.get('content', ''))[:200]}")
        return "\n".join(lines)

    def start_interview(self) -> str:
        kg_ctx = self._compact_kg_context()
        system_msg = f"{GENERAL_INTERVIEW_SYSTEM_PROMPT}\n\n{kg_ctx}"
        user_msg = (
            f"User Goal: {self.config.idea}\n\n"
            f"Present 2-3 high-level architectural directions grounded in the KG/workspace evidence, "
            f"then provide EXACTLY 4 structured A/B/C/D questions to expand and lock the architecture. "
            f"Return ONLY the raw JSON object."
        )
        reply = self._call_llm(
            self._get_interview_llm(),
            user_msg,
            system=system_msg,
            json_schema=DESIGN_BATCH_JSON_SCHEMA,
            cache_key="node-ai-v2-plan-interview-v1",
            use_prev_response_id=True,
        )
        self.state.transcript.append({"role": "user", "content": f"Goal: {self.config.idea}"})
        self.state.transcript.append({"role": "assistant", "content": reply})
        self.state.questions_asked = 4
        return reply

    def answer_question(self, user_answer: str) -> str:
        self.state.transcript.append({"role": "user", "content": user_answer})
        kg_ctx = self._compact_kg_context()
        system_msg = f"{GENERAL_INTERVIEW_SYSTEM_PROMPT}\n\n{kg_ctx}"
        history_text = "\n\n".join(
            f"{m['role'].upper()}: {m['content']}" for m in self.state.transcript[-10:]
        )
        user_msg = (
            f"Interview transcript so far:\n{history_text}\n\n"
            f"Acknowledge the user's answers concisely in `locked_summary`. "
            f"If any critical architectural gaps remain, set `ready_for_plan: false` and ask 1-4 clarifying "
            f"A/B/C/D questions. Otherwise set `ready_for_plan: true` and `questions: []`. "
            f"Return ONLY the raw JSON object."
        )
        reply = self._call_llm(
            self._get_interview_llm(),
            user_msg,
            system=system_msg,
            json_schema=DESIGN_BATCH_JSON_SCHEMA,
            cache_key="node-ai-v2-plan-interview-v1",
            use_prev_response_id=True,
        )
        self.state.transcript.append({"role": "assistant", "content": reply})
        parsed = parse_question_batch(reply)
        if parsed and parsed.get("ready_for_plan"):
            self.state.completed = True
        elif "[INTERVIEW_COMPLETE]" in reply:
            self.state.completed = True
        return reply

    def generate_plan(
        self,
        *,
        on_token: Optional[Callable[[str], None]] = None,
        on_status: Optional[Callable[[str, float], None]] = None,
        use_background: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """Stage 2: Generate a complete KG-grounded engineering implementation plan."""
        kg_ctx = self._compact_kg_context()
        transcript_text = "\n\n".join(
            f"{m['role'].upper()}: {m['content']}" for m in self.state.transcript
        )
        system_msg = f"{GENERAL_PLANNER_SYSTEM_PROMPT}\n\n{kg_ctx}"
        user_msg = (
            f"Project Goal: {self.config.idea}\n\n"
            f"Completed Architectural Interview:\n{transcript_text}\n\n"
            f"Write the complete, KG-grounded step-by-step Implementation Plan now."
        )
        use_bg = self.config.background_plan if use_background is None else use_background
        chain_prev_id = (
            self._interview_last_response_id
            if (
                self.config.cross_stage_cache
                and getattr(self, "_interview_last_response_id", None)
                and self.config.planner_model == self.config.interview_model
            )
            else None
        )
        llm = self._get_planner_llm()
        if hasattr(self, "_call_llm_override") or getattr(type(self._call_llm), "__name__", "") == "MagicMock":
            plan_md = self._call_llm(llm, user_msg, system=system_msg, max_tokens=4000)
        elif use_bg and isinstance(llm, OpenAIAssistant) and hasattr(llm, "chat_responses_background"):
            plan_md = llm.chat_responses_background(
                user_msg,
                instructions=system_msg,
                previous_response_id=chain_prev_id,
                prompt_cache_key="node-ai-v2-plan-stage2-v1",
                on_status=on_status,
            )
        elif isinstance(llm, OpenAIAssistant) and hasattr(llm, "chat_responses_stream"):
            plan_md = llm.chat_responses_stream(
                user_msg,
                instructions=system_msg,
                previous_response_id=chain_prev_id,
                prompt_cache_key="node-ai-v2-plan-stage2-v1",
                on_token=on_token,
            )
        elif isinstance(llm, RemoteProviderAssistant) and hasattr(llm, "chat_stream") and on_token is not None:
            plan_md = llm.chat_stream(user_msg, kg_context=system_msg, on_token=on_token)
        else:
            plan_md = self._call_llm(llm, user_msg, system=system_msg, max_tokens=4000)
        if _is_llm_error_text(plan_md):
            return {
                "ok": False,
                "error": plan_md,
                "plan_path": "",
                "planner_model": self.config.planner_model,
                "planner_effort": self.config.planner_effort,
                "plan_markdown": "",
            }

        self.state.plan_markdown = plan_md
        plans_dir = self.config.state_dir / "plans"
        plans_dir.mkdir(parents=True, exist_ok=True)
        ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        plan_path = plans_dir / f"plan_{_slug(self.config.idea)}_{ts}.md"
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
        """Stage 3: Build approved plan via the 22-tool OS Harness and record concise memory."""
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
            f"Execute the approved implementation plan below inside `{target}` using `scaffold_write_files` "
            f"(and `run_shell_command` only if needed for verification; never touch .db or .env).\n\n"
            f"{self.state.plan_markdown[:9000]}"
        )
        turn = session.run_turn(build_prompt)

        try:
            summary_note = f"Plan for '{self.config.idea[:80]}' built into {target.name} (planner={self.config.planner_model})."
            memory_store.record(
                f"plan_{_slug(self.config.idea)[:24]}",
                summary_note,
                tags="plan-workflow",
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
        }


def run_interactive_plan_workflow(repl: Any, raw_args: str) -> None:
    """Interactive `/plan` CLI entry point wired into the unified Node-AI-V2 prompt."""
    state_root = Path(getattr(repl.config, "state_dir", default_state_dir()))
    saved_settings = load_settings(state_root)
    opts = parse_design_args(raw_args, saved_settings=saved_settings)
    idea = opts["idea"]
    from_transcript = opts.get("from_transcript")

    if not idea and not from_transcript:
        repl.console.print("[bold cyan]What would you like to architect & plan?[/bold cyan]")
        try:
            idea = input("plan goal › ").strip()
        except (EOFError, KeyboardInterrupt):
            return
        if not idea:
            repl.console.print("[dim]Cancelled.[/dim]")
            return
    elif not idea and from_transcript:
        idea = Path(from_transcript).stem.replace("_", " ")

    kg_path = Path(str(repl.config.db_path)).expanduser().resolve()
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
        background_plan=bool(opts.get("background_plan", False)),
        cross_stage_cache=bool(opts.get("cross_stage_cache", True)),
    )
    if not opts.get("no_picker") and not opts.get("explicit_flags"):
        if not _prompt_model_and_effort_picker(repl, cfg, skip_interview=bool(from_transcript)):
            return
    runner = GeneralPlanRunner(cfg)

    if from_transcript:
        tpath = Path(from_transcript).expanduser()
        if not tpath.is_file():
            tpath = cfg.state_dir / "interviews" / from_transcript
        if not tpath.is_file():
            repl.console.print(f"[red]Transcript not found:[/red] {from_transcript}")
            return
        runner.load_transcript_file(tpath)
        repl.console.print(f"[green]✓[/green] Loaded interview transcript from [cyan]{tpath}[/cyan] (skipping Stage 1).")
    else:
        render_section_rule(repl.console, "Stage 1 — Architectural Plan Interview")
        repl.console.print(
            Panel(
                f"[dim]Interviewer:[/dim] [cyan]{cfg.interview_model}[/cyan] ({cfg.interview_effort})  ·  "
                f"[dim]Planner:[/dim] [cyan]{cfg.planner_model}[/cyan] ({cfg.planner_effort})  ·  "
                f"[dim]Builder:[/dim] [cyan]{cfg.builder_model}[/cyan] ({cfg.builder_effort})\n"
                f"[dim]Active KG:[/dim] [white]{kg_path.name}[/white]  ·  "
                f"[dim]Answer all 4 at once (e.g. [bold]1A 2C 3B 4A[/bold]) or press Enter to step.[/dim]",
                border_style="bright_black",
                padding=(0, 1),
            )
        )
        with repl.console.status(f"[cyan]{cfg.interview_model} ({cfg.interview_effort}) drafting 4 architectural questions...[/cyan]", spinner="dots"):
            reply = runner.start_interview()

        while True:
            batch = parse_question_batch(reply)
            if batch:
                if batch.get("directions"):
                    repl.console.print("\n[bold white]Architectural Directions[/bold white]")
                    for idx, d in enumerate(batch["directions"], 1):
                        repl.console.print(f"  [cyan]{idx}.[/cyan] {d}")
                if batch.get("locked_summary"):
                    repl.console.print(f"\n[green]✓ Locked:[/green] {batch['locked_summary']}")
                questions = batch.get("questions") or []
                if batch.get("ready_for_plan") or not questions or runner.state.completed:
                    break
                for q in questions:
                    render_question_card(repl.console, q)
                collected = _collect_batch_answers(repl, questions)
                if collected is None:
                    repl.console.print("[dim]Plan interview cancelled.[/dim]")
                    return
                if not collected:
                    break
                formatted = "\n".join(f"Q{qid}: {ans}" for qid, ans in sorted(collected.items()))
                with repl.console.status(f"[cyan]{cfg.interview_model} locking decisions...[/cyan]", spinner="dots"):
                    reply = runner.answer_question(formatted)
            else:
                repl.console.print(Markdown(reply))
                if runner.state.completed:
                    break
                try:
                    ans = input("you › ").strip()
                except (EOFError, KeyboardInterrupt):
                    return
                if ans.lower() in {"cancel", "exit", "quit"}:
                    return
                if ans.lower() == "plan":
                    break
                with repl.console.status(f"[cyan]{cfg.interview_model} thinking...[/cyan]", spinner="dots"):
                    reply = runner.answer_question(ans)

        try:
            t_saved = runner.save_transcript()
            repl.console.print(f"[dim]Transcript saved -> {t_saved}[/dim]")
        except Exception:
            pass

    render_section_rule(repl.console, f"Stage 2 — KG-Grounded Plan ({cfg.planner_model})")
    plan_res: Dict[str, Any] = {}
    next_use_bg = cfg.background_plan
    while True:
        streamed = {"any": False}

        def _on_plan_token(delta: str) -> None:
            if not streamed["any"]:
                sys.stdout.write("\n")
                streamed["any"] = True
            sys.stdout.write(delta)
            sys.stdout.flush()

        mode_hint = "background polling" if next_use_bg else "live stream"
        repl.console.print(f"[dim]{cfg.planner_model} ({cfg.planner_effort}) generating plan ({mode_hint})...[/dim]")
        if next_use_bg:
            with repl.console.status(f"[cyan]{cfg.planner_model} background job running...[/cyan]", spinner="dots") as st:
                def _on_bg_status(state_label: str, elapsed_s: float) -> None:
                    st.update(f"[cyan]{cfg.planner_model} background: {state_label} ({elapsed_s:.0f}s)...[/cyan]")
                plan_res = runner.generate_plan(on_status=_on_bg_status, use_background=True)
        else:
            plan_res = runner.generate_plan(on_token=_on_plan_token, use_background=False)
            if streamed["any"]:
                sys.stdout.write("\n")
                sys.stdout.flush()

        if plan_res.get("ok"):
            break
        repl.console.print(f"\n[red]Planner error:[/red] {plan_res.get('error')}")
        try:
            fb = input("Planner failed — [R]etry / [B]ackground retry / [F]allback to gpt-6-luna (high) / [C]ancel: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            return
        if fb.startswith("r"):
            next_use_bg = False
            continue
        if fb.startswith("b"):
            next_use_bg = True
            continue
        if fb.startswith("f"):
            runner.config.planner_model = "gpt-6-luna"
            runner.config.planner_effort = "high"
            runner._planner_llm = None
            next_use_bg = False
            continue
        return

    if not streamed["any"]:
        repl.console.print(Markdown(plan_res["plan_markdown"]))
    repl.console.print(f"\n[green]✓ Plan saved to[/green] [cyan]{plan_res['plan_path']}[/cyan]\n")

    try:
        choice = input("Next step — [B]uild now / [R]efine plan / [S]ave only: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        return
    if choice.startswith("r"):
        try:
            refinement = input("Refinement instructions: ").strip()
        except (EOFError, KeyboardInterrupt):
            return
        if refinement:
            runner.state.transcript.append({"role": "user", "content": f"Plan refinement: {refinement}"})
            plan_res = runner.generate_plan(use_background=cfg.background_plan)
            if plan_res.get("ok"):
                repl.console.print(Markdown(plan_res["plan_markdown"]))
                repl.console.print(f"\n[green]✓ Updated plan saved to[/green] [cyan]{plan_res['plan_path']}[/cyan]\n")
                choice = input("Build this updated plan now? [y/N]: ").strip().lower()
                if choice not in {"y", "yes"}:
                    return
            else:
                repl.console.print(f"[red]Refinement failed:[/red] {plan_res.get('error')}")
                return
    elif not choice.startswith("b"):
        repl.console.print("[dim]Plan saved. You can review or execute it anytime.[/dim]")
        return

    default_out = opts["output_dir"] or str(PROJECT_ROOT / f"scaffold_{_slug(idea)}")
    try:
        chosen_out = input(f"Target output directory [{default_out}]: ").strip() or default_out
    except (EOFError, KeyboardInterrupt):
        return

    render_section_rule(repl.console, f"Stage 3 — Building ({cfg.builder_model})")
    tier3_policy = str(getattr(repl, "_tier3_policy", "prompt"))

    def _approve(tool_name: str, preview: str, _args: Dict[str, Any]) -> bool:
        if tier3_policy == "dry_run":
            repl.console.print(Panel(f"[yellow]Dry-Run Policy (no mutation)[/yellow]\nTool: [cyan]{tool_name}[/cyan]\n{preview}", border_style="yellow"))
            return False
        repl.console.print(Panel(f"[bold yellow]Tier-3 Approval[/bold yellow]\nTool: [cyan]{tool_name}[/cyan]\n{preview}", border_style="yellow"))
        try:
            return input("Approve? [y/N]: ").strip().lower() in {"y", "yes"}
        except (EOFError, KeyboardInterrupt):
            return False

    build_res = runner.execute_plan(
        chosen_out,
        approval_callback=_approve,
        on_trace=getattr(repl, "_print_os_trace", None),
    )
    repl.console.print(Markdown(build_res["answer"]))
