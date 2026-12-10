"""Swiss minimalist terminal design system for Node-AI-V2 REPL.

Palette (dark neutral + single crisp accent, zero rainbow clutter):
  - Surface / menu bg: #18181B
  - Selected item:     #1D4ED8 (white fg)
  - Primary accent:    #38BDF8 / #60A5FA
  - Muted metadata:    #A1A1AA
  - Border / dividers: #27272A
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Tuple

from prompt_toolkit.styles import Style
from rich.panel import Panel
from rich.text import Text

SWISS_PROMPT_STYLE = Style.from_dict({
    # Prompt tokens
    "prompt.mark": "bold #38BDF8",
    "prompt.kg": "bold #F4F4F5",
    "prompt.model": "#38BDF8",
    "prompt.effort": "#A1A1AA",
    "prompt.sep": "#52525B",
    "prompt.arrow": "bold #60A5FA",
    "prompt.mode": "bold #F59E0B",
    # Right prompt
    "rprompt.model": "#A1A1AA",
    "rprompt.effort": "#60A5FA",
    "rprompt.sep": "#52525B",
    # Bottom status toolbar
    "bottom-toolbar": "bg:#18181B #D4D4D8",
    "toolbar.brand": "bold #38BDF8 bg:#18181B",
    "toolbar.key": "#71717A bg:#18181B",
    "toolbar.val": "bold #F4F4F5 bg:#18181B",
    "toolbar.sep": "#3F3F46 bg:#18181B",
    "toolbar.hint": "#A1A1AA bg:#18181B",
    # Completion dropdown
    "completion-menu": "bg:#18181B #E4E4E7",
    "completion-menu.completion": "bg:#18181B #E4E4E7",
    "completion-menu.completion.current": "bg:#1D4ED8 #FFFFFF bold",
    "completion-menu.meta.completion": "bg:#18181B #71717A",
    "completion-menu.meta.completion.current": "bg:#1D4ED8 #DBEAFE",
    "scrollbar.background": "bg:#27272A",
    "scrollbar.button": "bg:#52525B",
    # Inline ghost auto-suggest
    "auto-suggestion": "#52525B italic",
})


def _safe_kg_stem(repl: Any) -> str:
    try:
        return Path(str(repl.config.db_path)).stem
    except Exception:
        return "kg"


def _safe_model_label(repl: Any) -> str:
    try:
        return str(repl._llm_label(repl._active_llm()))
    except Exception:
        return "gpt-6-luna"


def _safe_node_count(repl: Any) -> int:
    cached = getattr(repl, "_cached_node_count", None)
    if isinstance(cached, int):
        return cached
    try:
        if getattr(repl, "db_conn", None) is not None:
            cnt = int(repl.db_conn.execute("SELECT COUNT(*) FROM nodes").fetchone()[0])
            repl._cached_node_count = cnt
            return cnt
    except Exception:
        pass
    return 0


def _short_model_badge(repl: Any) -> str:
    """Return a compact, exact active model badge (never truncating NVIDIA/Local model names)."""
    try:
        llm = repl._active_llm()
        prov = str(getattr(llm, "PROVIDER", "") or "").lower()
        model = str(getattr(llm, "MODEL", "") or "").strip()
        if model:
            short = model.split("/")[-1]
            if prov in {"nvidia", "local", "openrouter", "claude"}:
                return f"{prov}:{short}"
            return short
    except Exception:
        pass
    return _safe_model_label(repl).split(" ")[0]


def build_prompt_fragments(repl: Any) -> List[Tuple[str, str]]:
    """Return styled left prompt fragments with always-visible active KG, model & effort."""
    mode = getattr(repl, "current_mode", "nai")
    kg = _safe_kg_stem(repl)
    model = _short_model_badge(repl)
    effort = str(getattr(repl, "_os_effort", "low") or "low")
    if mode == "cascade":
        return [
            ("class:prompt.mode", "◆ cascade"),
            ("class:prompt.sep", " · "),
            ("class:prompt.kg", kg),
            ("class:prompt.sep", " · "),
            ("class:prompt.model", model),
            ("class:prompt.arrow", " › "),
        ]
    if mode == "terminal":
        return [
            ("class:prompt.mode", "$ terminal"),
            ("class:prompt.arrow", " › "),
        ]
    return [
        ("class:prompt.mark", "◆ "),
        ("class:prompt.kg", kg),
        ("class:prompt.sep", " · "),
        ("class:prompt.model", model),
        ("class:prompt.effort", f" ({effort})"),
        ("class:prompt.arrow", " › "),
    ]


def build_rprompt_fragments(repl: Any) -> List[Tuple[str, str]]:
    """Return subtle right-aligned model + effort badge."""
    model = _short_model_badge(repl)
    effort = str(getattr(repl, "_os_effort", "low") or "low")
    return [
        ("class:rprompt.model", model),
        ("class:rprompt.sep", " · "),
        ("class:rprompt.effort", effort),
    ]


def build_bottom_toolbar(repl: Any) -> List[Tuple[str, str]]:
    """Return a clean pinned Swiss status toolbar for prompt_toolkit."""
    kg = _safe_kg_stem(repl)
    nodes = _safe_node_count(repl)
    nodes_txt = f" ({nodes:,}n)" if nodes > 0 else ""
    model = _short_model_badge(repl)
    effort = str(getattr(repl, "_os_effort", "low") or "low")
    agent_state = getattr(repl, "_running_step", None) or "idle"
    approval = getattr(repl, "_tier3_policy", "prompt")
    return [
        ("class:toolbar.brand", " NODE-AI V2 "),
        ("class:toolbar.sep", "│ "),
        ("class:toolbar.key", "KG "),
        ("class:toolbar.val", f"{kg}{nodes_txt} "),
        ("class:toolbar.sep", "│ "),
        ("class:toolbar.key", "MODEL "),
        ("class:toolbar.val", f"{model} ({effort}) "),
        ("class:toolbar.sep", "│ "),
        ("class:toolbar.hint", f"{Path.cwd().name} | {approval} | {agent_state} | @node "),
    ]


def render_boot_card(repl: Any) -> None:
    """Render a crisp, restrained Swiss boot card (replaces legacy 'Terminal mode active' lines)."""
    kg = _safe_kg_stem(repl)
    nodes = _safe_node_count(repl)
    model = _safe_model_label(repl)
    effort = str(getattr(repl, "_os_effort", "low") or "low")

    body = Text()
    body.append("KG       ", style="dim")
    body.append(kg, style="bold white")
    if nodes > 0:
        body.append(f"  ({nodes:,} nodes)\n", style="dim")
    else:
        body.append("\n")
    body.append("Model    ", style="dim")
    body.append(model, style="bold cyan")
    body.append(f"  (effort={effort})\n", style="dim")
    body.append("Shortcuts", style="dim")
    body.append("  chat naturally ", style="white")
    body.append("· ", style="dim")
    body.append("/tools /use /model /effort ", style="cyan")
    body.append("· ", style="dim")
    body.append("@node ", style="bright_blue")
    body.append("· ", style="dim")
    body.append("!shell ", style="yellow")
    body.append("· ", style="dim")
    body.append("exit", style="white")

    repl.console.print(
        Panel(
            body,
            title="[bold cyan]◆ Node-AI V2[/bold cyan] [dim]Unified KG-RAG OS Harness[/dim]",
            title_align="left",
            border_style="bright_black",
            padding=(0, 2),
        )
    )


def format_tool_trace_line(entry: Dict[str, Any]) -> str:
    """Format a compact left-rail tool trace line for Rich console output."""
    tier = entry.get("tier", "?")
    tool = entry.get("tool", "?")
    status = entry.get("status", "?")
    summary = entry.get("summary", "")
    color = {"ok": "green", "denied": "yellow", "error": "red"}.get(status, "cyan")
    return f"[dim]  ├─ [T{tier}] [/dim][cyan]{tool}[/cyan] [{color}]{status}[/{color}] [dim]{summary}[/dim]"


def render_section_rule(console: Any, title: str, subtitle: str = "") -> None:
    """Render an Antigravity/Claude-Code style horizontal rule header."""
    from rich.rule import Rule
    label = f"[bold cyan]◆ {title}[/bold cyan]" + (f" [dim]· {subtitle}[/dim]" if subtitle else "")
    console.print()
    console.print(Rule(label, align="left", style="bright_black"))


def render_question_card(console: Any, index: int, total: int, q: Dict[str, Any]) -> None:
    """Render one crisp A/B/C/D architectural interview question card."""
    title = str(q.get("question") or q.get("title") or f"Question {index}")
    why = str(q.get("why") or q.get("rationale") or "").strip()
    opts = q.get("options") if isinstance(q.get("options"), dict) else {}

    body = Text()
    body.append(title + "\n", style="bold white")
    if why:
        body.append(f"{why}\n", style="dim italic")
    body.append("\n")
    for letter, color in (("A", "cyan"), ("B", "bright_blue"), ("C", "magenta"), ("D", "yellow")):
        val = str(opts.get(letter) or ("Custom instructions (type your own direction)" if letter == "D" else "")).strip()
        if not val:
            continue
        body.append(f" [{letter}] ", style=f"bold black on {color}" if letter == "A" else f"bold {color}")
        body.append(f" {val}\n", style="white" if letter != "D" else "dim")

    console.print(
        Panel(
            body,
            title=f"[bold cyan]Q{index}/{total}[/bold cyan]",
            title_align="left",
            border_style="bright_black",
            padding=(0, 2),
        )
    )
