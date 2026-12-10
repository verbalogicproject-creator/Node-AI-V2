"""Interactive visual `/settings` menu for Node-AI-V2 (Swiss minimalist Rich UI)."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional

from rich.panel import Panel
from rich.table import Table

from node_ai.user_settings import (
    apply_settings_to_runtime,
    load_settings,
    reset_settings,
    save_settings,
    settings_path,
)
from node_ai.workflows.design_interview import DESIGN_MODEL_ROSTER, resolve_design_model

_RETENTION_CYCLE = ("default", "in_memory", "24h")
_COMPACT_CYCLE = (0, 40000, 60000, 100000)
_OS_EFFORT_CYCLE = ("none", "low", "medium", "high")
_VALID_EFFORTS = ("none", "low", "medium", "high", "xhigh")


def _pill_bool(val: bool, *, on_label: str = "ON", off_label: str = "OFF") -> str:
    return f"[bold green]{on_label}[/bold green]" if val else f"[dim]{off_label}[/dim]"


def _next_in_cycle(cur: Any, cycle: tuple) -> Any:
    try:
        return cycle[(cycle.index(cur) + 1) % len(cycle)]
    except ValueError:
        return cycle[0]


def render_settings_panel(console: Any, settings: Dict[str, Any], *, state_root: Optional[Path] = None) -> None:
    """Render the visual 11-row Swiss minimalist settings menu."""
    tbl = Table(border_style="bright_black", show_header=True, header_style="bold cyan", expand=True)
    tbl.add_column("#", style="dim", width=3, justify="right")
    tbl.add_column("Setting", style="bold white", width=30)
    tbl.add_column("Value", width=26)
    tbl.add_column("Effect", style="dim")

    thresh = int(settings.get("compact_threshold") or 0)
    thresh_txt = f"[cyan]{thresh:,} tok[/cyan]" if thresh > 0 else "[dim]OFF (manual /compact)[/dim]"
    bg_txt = (
        "[bold cyan]ON (background: true)[/bold cyan]"
        if settings.get("design_background_mode")
        else "[green]OFF (SSE streaming)[/green]"
    )
    rerank_val = str(settings.get("rerank_url") or "").strip()
    rerank_txt = f"[cyan]{rerank_val}[/cyan]" if rerank_val else "[dim]OFF[/dim]"

    rows = [
        ("1", "Prompt Cache Telemetry", _pill_bool(bool(settings.get("show_cache_telemetry", True))), "Show | Cache: XX% in turn footer"),
        ("2", "Prompt Cache Retention", f"[cyan]{settings.get('prompt_cache_retention', 'default')}[/cyan]", "Cycle: default -> in_memory -> 24h"),
        ("3", "Auto-Compaction Threshold", thresh_txt, "Cycle: off -> 40k -> 60k -> 100k tokens"),
        ("4", "/design Background Mode", bg_txt, "Toggle SSE stream vs async background polling"),
        ("5", "/design Cross-Stage KV Cache", _pill_bool(bool(settings.get("design_cross_stage_cache", True))), "Chain previous_response_id Stage 1 -> 2"),
        ("6", "OS Harness Effort", f"[cyan]{settings.get('os_effort', 'low')}[/cyan]", "Cycle: none -> low -> medium -> high"),
        ("7", "Live SSE Streaming", _pill_bool(bool(settings.get("stream_responses", True))), "Stream response tokens live in terminal"),
        ("8", "/design Interviewer", f"[cyan]{settings.get('design_interviewer_model')}[/cyan] ({settings.get('design_interviewer_effort')})", "Default Stage-1 model & effort"),
        ("9", "/design Planner", f"[cyan]{settings.get('design_planner_model')}[/cyan] ({settings.get('design_planner_effort')})", "Default Stage-2 model & effort"),
        ("10", "/design Builder", f"[cyan]{settings.get('design_builder_model')}[/cyan] ({settings.get('design_builder_effort')})", "Default Stage-3 model & effort"),
        ("11", "Local Reranker (bge-v2)", rerank_txt, "Toggle 127.0.0.1:8090 or set custom URL"),
    ]
    for num, name, val, desc in rows:
        tbl.add_row(num, name, val, desc)

    subtitle = f"Saved in {settings_path(state_root)}"
    console.print(
        Panel(
            tbl,
            title="[bold cyan]◆ Node-AI V2 Settings[/bold cyan] [dim]· Responses API, Caching, Compaction & /design[/dim]",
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


def run_interactive_settings_menu(repl: Any, raw_args: str = "", *, state_root: Optional[Path] = None) -> None:
    """Interactive `/settings` loop: toggle/cycle rows 1..11, `r` reset, `q`/Enter save & exit."""
    arg = (raw_args or "").strip().lower()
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

    while True:
        render_settings_panel(repl.console, settings, state_root=state_root)
        repl.console.print(
            "[dim]Type [bold]1-11[/bold] to toggle/edit · [bold]r[/bold] reset defaults · [bold]Enter/q[/bold] save & close[/dim]"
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
            settings["show_cache_telemetry"] = not bool(settings.get("show_cache_telemetry", True))
        elif choice == "2":
            settings["prompt_cache_retention"] = _next_in_cycle(
                settings.get("prompt_cache_retention", "default"), _RETENTION_CYCLE
            )
        elif choice == "3":
            settings["compact_threshold"] = _next_in_cycle(
                int(settings.get("compact_threshold") or 0), _COMPACT_CYCLE
            )
        elif choice == "4":
            settings["design_background_mode"] = not bool(settings.get("design_background_mode", False))
        elif choice == "5":
            settings["design_cross_stage_cache"] = not bool(settings.get("design_cross_stage_cache", True))
        elif choice == "6":
            settings["os_effort"] = _next_in_cycle(settings.get("os_effort", "low"), _OS_EFFORT_CYCLE)
        elif choice == "7":
            settings["stream_responses"] = not bool(settings.get("stream_responses", True))
        elif choice == "8":
            m, e = _pick_model_and_effort(
                repl.console, "Interviewer", settings["design_interviewer_model"], settings["design_interviewer_effort"]
            )
            settings["design_interviewer_model"], settings["design_interviewer_effort"] = m, e
        elif choice == "9":
            m, e = _pick_model_and_effort(
                repl.console, "Planner", settings["design_planner_model"], settings["design_planner_effort"]
            )
            settings["design_planner_model"], settings["design_planner_effort"] = m, e
        elif choice == "10":
            m, e = _pick_model_and_effort(
                repl.console, "Builder", settings["design_builder_model"], settings["design_builder_effort"]
            )
            settings["design_builder_model"], settings["design_builder_effort"] = m, e
        elif choice == "11":
            cur = str(settings.get("rerank_url") or "").strip()
            raw_u = input(f"  Reranker URL (Enter toggles OFF/http://127.0.0.1:8090) [{cur or 'OFF'}]: ").strip()
            if raw_u:
                settings["rerank_url"] = "" if raw_u.lower() in {"off", "none"} else raw_u
            else:
                settings["rerank_url"] = "" if cur else "http://127.0.0.1:8090"
        else:
            repl.console.print("[yellow]Enter 1-11, r (reset), or Enter/q to exit.[/yellow]")
            continue

        save_settings(settings, state_root=state_root)
        apply_settings_to_runtime(settings, repl=repl)

    save_settings(settings, state_root=state_root)
    apply_settings_to_runtime(settings, repl=repl)
    repl.console.print("[green]✓[/green] Settings saved and applied.")
