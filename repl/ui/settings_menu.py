"""Interactive visual `/settings` control center for Node-AI-V2 (Swiss minimalist Rich UI)."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional

from rich.panel import Panel
from rich.table import Table

from node_ai.model_resolver import apply_model_selection, resolve_model_spec
from node_ai.user_settings import (
    DEFAULT_SETTINGS,
    apply_settings_to_runtime,
    load_settings,
    parse_setting_value,
    reset_settings,
    save_settings,
    settings_path,
)
from node_ai.workflows.design_interview import DESIGN_MODEL_ROSTER, resolve_design_model

_RETENTION_CYCLE = ("default", "in_memory", "24h")
_COMPACT_CYCLE = (0, 40000, 60000, 100000)
_OS_EFFORT_CYCLE = ("none", "low", "medium", "high", "xhigh")
_MAX_ROUNDS_CYCLE = (4, 8, 12)
_TOP_K_CYCLE = (6, 10, 15)
_TIER3_CYCLE = ("prompt", "dry_run")
_VALID_EFFORTS = ("none", "low", "medium", "high", "xhigh")


def _pill_bool(val: bool, *, on_label: str = "ON", off_label: str = "OFF") -> str:
    return f"[bold green]{on_label}[/bold green]" if val else f"[dim]{off_label}[/dim]"


def _next_in_cycle(cur: Any, cycle: tuple) -> Any:
    try:
        return cycle[(cycle.index(cur) + 1) % len(cycle)]
    except ValueError:
        return cycle[0]


def render_settings_panel(console: Any, settings: Dict[str, Any], *, state_root: Optional[Path] = None) -> None:
    """Render the categorized 16-row Swiss minimalist Node-AI-V2 settings menu."""
    tbl = Table(border_style="bright_black", show_header=True, header_style="bold cyan", expand=True)
    tbl.add_column("#", style="dim", width=3, justify="right")
    tbl.add_column("Setting", style="bold white", width=30)
    tbl.add_column("Value", width=28)
    tbl.add_column("Effect", style="dim")

    thresh = int(settings.get("compact_threshold") or 0)
    thresh_txt = f"[cyan]{thresh:,} tok[/cyan]" if thresh > 0 else "[dim]OFF (manual /compact)[/dim]"
    bg_txt = (
        "[bold cyan]ON (background: true)[/bold cyan]"
        if settings.get("background_mode")
        else "[green]OFF (SSE streaming)[/green]"
    )
    rerank_val = str(settings.get("rerank_url") or "").strip()
    rerank_txt = f"[cyan]{rerank_val}[/cyan]" if rerank_val else "[dim]OFF[/dim]"
    kg_val = str(settings.get("default_kg") or "").strip()
    kg_txt = f"[cyan]{kg_val}[/cyan]" if kg_val else "[dim]catalog default[/dim]"
    tier3 = str(settings.get("tier3_policy") or "prompt")
    tier3_txt = "[green]prompt [y/N][/green]" if tier3 == "prompt" else "[yellow]dry_run (preview only)[/yellow]"

    def _section(title: str) -> None:
        tbl.add_row("", f"[bold bright_blue]── {title} ──[/bold bright_blue]", "", "")

    _section("Core Agent & Session")
    tbl.add_row("1", "Default Startup Model", f"[cyan]{settings.get('default_model', 'openai:gpt-6-luna')}[/cyan]", "Primary LLM on boot (luna, terra, kimi, minicpm5-15b...)")
    tbl.add_row("2", "Default Startup KG", kg_txt, "Auto-load KG on boot (blank = catalog default)")
    tbl.add_row("3", "OS Harness Effort", f"[cyan]{settings.get('os_effort', 'low')}[/cyan]", "Cycle: none -> low -> medium -> high -> xhigh")
    tbl.add_row("4", "OS Max Tool Rounds", f"[cyan]{settings.get('os_max_rounds', 8)}[/cyan]", "Cycle: 4 -> 8 -> 12 autonomous tool rounds/turn")
    tbl.add_row("5", "Live SSE Streaming", _pill_bool(bool(settings.get("stream_responses", True))), "Stream tokens live across OpenAI & NVIDIA/OpenRouter")
    tbl.add_row("6", "Show Thinking Tokens", _pill_bool(bool(settings.get("show_thinking", False))), "Display dim reasoning_content for NVIDIA thinking models")
    tbl.add_row("7", "Tier-3 Safety Policy", tier3_txt, "Cycle: prompt (safe [y/N]) <-> dry_run (preview only)")

    _section("Responses API & Context")
    tbl.add_row("8", "Prompt Cache Telemetry", _pill_bool(bool(settings.get("show_cache_telemetry", True))), "Show | Cache: XX% in OS Harness turn footer")
    tbl.add_row("9", "Prompt Cache Retention", f"[cyan]{settings.get('prompt_cache_retention', 'default')}[/cyan]", "Cycle: default -> in_memory -> 24h")
    tbl.add_row("10", "Auto-Compaction Threshold", thresh_txt, "Auto POST /v1/responses/compact (off/40k/60k/100k)")
    tbl.add_row("11", "Workflow Background Mode", bg_txt, "SSE stream vs background: true polling (/plan & /design)")
    tbl.add_row("12", "Cross-Stage KV Cache", _pill_bool(bool(settings.get("cross_stage_cache", True))), "Chain previous_response_id Stage 1 -> 2 (/plan & /design)")

    _section("Retrieval & Local GPU")
    tbl.add_row("13", "Local Reranker (bge-v2)", rerank_txt, "Toggle 127.0.0.1:8090 or set custom reranker URL")
    tbl.add_row("14", "KG Retrieval Top-K", f"[cyan]{settings.get('retrieval_top_k', 10)} hits[/cyan]", "Cycle: 6 -> 10 -> 15 ranked hits per KG query")

    _section("Workflows (/plan & /design)")
    tbl.add_row(
        "15",
        "Stage 1 Interviewer / Stage 2 Planner",
        f"[cyan]{settings.get('design_interviewer_model')}[/cyan] ({settings.get('design_interviewer_effort')}) -> [cyan]{settings.get('design_planner_model')}[/cyan] ({settings.get('design_planner_effort')})",
        "Edit Interviewer & Planner default models + efforts",
    )
    tbl.add_row(
        "16",
        "Stage 3 Builder",
        f"[cyan]{settings.get('design_builder_model')}[/cyan] ({settings.get('design_builder_effort')})",
        "Edit Stage-3 autonomous builder model & effort",
    )

    subtitle = f"Saved in {settings_path(state_root)}"
    console.print(
        Panel(
            tbl,
            title="[bold cyan]◆ Node-AI V2 Settings[/bold cyan] [dim]· Harness, Providers, Responses API, Retrieval & Workflows[/dim]",
            title_align="left",
            subtitle=f"[dim]{subtitle}[/dim]",
            subtitle_align="right",
            border_style="bright_black",
            padding=(0, 1),
        )
    )


def _pick_model_and_effort(console: Any, label: str, cur_model: str, cur_effort: str) -> tuple[str, str]:
    roster_hint = ", ".join(f"{i}:{e['key']}" for i, e in enumerate(DESIGN_MODEL_ROSTER, 1))
    console.print(f"[dim]Models: {roster_hint}[/dim]")
    raw_m = input(f"  {label} model [{cur_model}]: ").strip()
    new_model = resolve_design_model(raw_m)[1] if raw_m else cur_model
    raw_e = input(f"  {label} effort (none/low/medium/high/xhigh) [{cur_effort}]: ").strip().lower()
    new_effort = raw_e if raw_e in _VALID_EFFORTS else cur_effort
    return new_model, new_effort


def _handle_cli_set(repl: Any, rest: str, settings: Dict[str, Any], state_root: Optional[Path]) -> None:
    parts = rest.split(None, 1)
    if len(parts) < 2:
        keys = ", ".join(sorted(DEFAULT_SETTINGS.keys()))
        repl.console.print("[yellow]Usage: /settings set <key> <value>[/yellow]")
        repl.console.print(f"[dim]Keys: {keys}[/dim]")
        return
    key, raw_val = parts[0].strip(), parts[1].strip()
    try:
        parsed = parse_setting_value(key, raw_val)
    except (KeyError, ValueError) as exc:
        repl.console.print(f"[red]{exc}[/red]")
        return

    canonical = {"design_background_mode": "background_mode", "design_cross_stage_cache": "cross_stage_cache"}.get(key, key)
    if canonical == "default_model":
        res = resolve_model_spec(str(parsed))
        if res is None:
            repl.console.print(f"[red]Unknown model spec '{parsed}'. Try luna, terra, kimi, nemotron-super, minicpm5-15b.[/red]")
            return
        parsed = f"{res[0]}:{res[1]}"
        apply_model_selection(repl, parsed)

    settings[canonical] = parsed
    save_settings(settings, state_root=state_root)
    apply_settings_to_runtime(settings, repl=repl, apply_startup_targets=(canonical == "default_kg"))
    repl.console.print(f"[green]✓[/green] Set [cyan]{canonical}[/cyan] = [bold]{parsed}[/bold] (saved).")


def run_interactive_settings_menu(repl: Any, raw_args: str = "", *, state_root: Optional[Path] = None) -> None:
    """Interactive `/settings` loop: toggle/cycle rows 1..16, `set <k> <v>`, `r` reset, `q`/Enter save & exit."""
    raw = (raw_args or "").strip()
    arg = raw.lower()
    settings = load_settings(state_root)

    if arg == "show":
        render_settings_panel(repl.console, settings, state_root=state_root)
        return

    if arg == "reset":
        settings = reset_settings(state_root)
        apply_settings_to_runtime(settings, repl=repl)
        render_settings_panel(repl.console, settings, state_root=state_root)
        repl.console.print("[green]✓[/green] Settings reset to defaults.")
        return

    if arg.startswith("set ") or arg == "set":
        _handle_cli_set(repl, raw[3:].strip(), settings, state_root)
        return

    while True:
        render_settings_panel(repl.console, settings, state_root=state_root)
        repl.console.print(
            "[dim]Type [bold]1-16[/bold] to toggle/edit · [bold]r[/bold] reset defaults · [bold]Enter/q[/bold] save & close[/dim]"
        )
        try:
            choice = input("settings › ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            break

        if not choice or choice in {"q", "quit", "exit", "done"}:
            break
        if choice in {"r", "reset"}:
            settings = reset_settings(state_root)
            apply_settings_to_runtime(settings, repl=repl)
            repl.console.print("[green]✓[/green] Reset to defaults.")
            continue

        if choice == "1":
            cur = str(settings.get("default_model") or "openai:gpt-6-luna")
            repl.console.print("[dim]Aliases: luna, terra, sol, astra, kimi, nemotron-ultra, nemotron-super, minimax, llama31-8b-q4, minicpm5-15b[/dim]")
            raw_m = input(f"  Default startup model [{cur}]: ").strip()
            if raw_m:
                res = resolve_model_spec(raw_m)
                if res is not None:
                    spec = f"{res[0]}:{res[1]}"
                    settings["default_model"] = spec
                    apply_model_selection(repl, spec)
                else:
                    repl.console.print(f"[yellow]Unknown model alias '{raw_m}'.[/yellow]")
        elif choice == "2":
            cur = str(settings.get("default_kg") or "")
            raw_kg = input(f"  Default startup KG (blank or 'default' clears) [{cur or 'catalog default'}]: ").strip()
            if raw_kg.lower() in {"default", "none", "clear", "off"}:
                settings["default_kg"] = ""
            elif raw_kg:
                settings["default_kg"] = raw_kg
                if hasattr(repl, "do_use"):
                    try:
                        repl.do_use(raw_kg)
                    except Exception:
                        pass
        elif choice == "3":
            settings["os_effort"] = _next_in_cycle(settings.get("os_effort", "low"), _OS_EFFORT_CYCLE)
        elif choice == "4":
            settings["os_max_rounds"] = _next_in_cycle(int(settings.get("os_max_rounds") or 8), _MAX_ROUNDS_CYCLE)
        elif choice == "5":
            settings["stream_responses"] = not bool(settings.get("stream_responses", True))
        elif choice == "6":
            settings["show_thinking"] = not bool(settings.get("show_thinking", False))
        elif choice == "7":
            settings["tier3_policy"] = _next_in_cycle(settings.get("tier3_policy", "prompt"), _TIER3_CYCLE)
        elif choice == "8":
            settings["show_cache_telemetry"] = not bool(settings.get("show_cache_telemetry", True))
        elif choice == "9":
            settings["prompt_cache_retention"] = _next_in_cycle(
                settings.get("prompt_cache_retention", "default"), _RETENTION_CYCLE
            )
        elif choice == "10":
            settings["compact_threshold"] = _next_in_cycle(
                int(settings.get("compact_threshold") or 0), _COMPACT_CYCLE
            )
        elif choice == "11":
            settings["background_mode"] = not bool(settings.get("background_mode", False))
        elif choice == "12":
            settings["cross_stage_cache"] = not bool(settings.get("cross_stage_cache", True))
        elif choice == "13":
            cur = str(settings.get("rerank_url") or "").strip()
            raw_u = input(f"  Reranker URL (Enter toggles OFF/http://127.0.0.1:8090) [{cur or 'OFF'}]: ").strip()
            if raw_u:
                settings["rerank_url"] = "" if raw_u.lower() in {"off", "none"} else raw_u
            else:
                settings["rerank_url"] = "" if cur else "http://127.0.0.1:8090"
        elif choice == "14":
            settings["retrieval_top_k"] = _next_in_cycle(int(settings.get("retrieval_top_k") or 10), _TOP_K_CYCLE)
        elif choice == "15":
            m1, e1 = _pick_model_and_effort(
                repl.console, "Interviewer", settings["design_interviewer_model"], settings["design_interviewer_effort"]
            )
            m2, e2 = _pick_model_and_effort(
                repl.console, "Planner", settings["design_planner_model"], settings["design_planner_effort"]
            )
            settings["design_interviewer_model"], settings["design_interviewer_effort"] = m1, e1
            settings["design_planner_model"], settings["design_planner_effort"] = m2, e2
        elif choice == "16":
            m3, e3 = _pick_model_and_effort(
                repl.console, "Builder", settings["design_builder_model"], settings["design_builder_effort"]
            )
            settings["design_builder_model"], settings["design_builder_effort"] = m3, e3
        else:
            repl.console.print("[yellow]Enter 1-16, r (reset), or Enter/q to exit.[/yellow]")
            continue

        save_settings(settings, state_root=state_root)
        apply_settings_to_runtime(settings, repl=repl)

    save_settings(settings, state_root=state_root)
    apply_settings_to_runtime(settings, repl=repl)
    repl.console.print("[green]✓[/green] Settings saved and applied.")
