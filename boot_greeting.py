#!/usr/bin/env python3
"""
Boot Greeting for Node AI REPL

This greeting displays when the REPL starts, explaining the system
and acknowledging the collaborative nature of its creation.
"""

from rich.console import Console
from rich.panel import Panel
from rich.text import Text


def display_boot_greeting(session_state=None):
    """Display the boot greeting when REPL starts

    Args:
        session_state: Optional session state dict with user info and session context
    """
    console = Console()

    greeting_text = Text()

    # Personalized title
    user_name = session_state.get('user_name', 'Eyal Nof') if session_state else 'Eyal Nof'
    greeting_text.append(f"Welcome back, {user_name}\n", style="bold cyan")
    greeting_text.append("Node AI REPL ", style="bold cyan")

    # Session continuity indicator
    if session_state and session_state.get('session_count', 0) > 0:
        greeting_text.append(f"(Session #{session_state['session_count']})\n\n", style="dim cyan")
    else:
        greeting_text.append("(First Session)\n\n", style="dim cyan")

    # System explanation
    greeting_text.append("An interactive graph reasoning system built through ", style="white")
    greeting_text.append("collaborative intelligence", style="bold green")
    greeting_text.append(" — not as developer and tool, but as ", style="white")
    greeting_text.append("co-creators learning together", style="bold yellow")
    greeting_text.append(".\n\n", style="white")

    # What it is + capabilities
    greeting_text.append("Primary LLM: ", style="dim white")
    greeting_text.append("GPT-6-Luna (medium)", style="bold green")
    greeting_text.append(" | Local GGUFs | 15-Miner Hybrid RAG | Governed Workspace\n", style="dim white")
    greeting_text.append("Explore KGs with ", style="dim white")
    greeting_text.append("query, rag, mine, index_kg, cluster, cascade, codex, atlas, analyze", style="cyan")
    greeting_text.append(".\n\n", style="dim white")

    # Session context (if available)
    if session_state and session_state.get('last_session'):
        last_session = session_state['last_session']
        greeting_text.append(f"Last session: {last_session.get('date', 'unknown')} ", style="dim yellow")
        greeting_text.append(f"({last_session.get('commands_executed', 0)} commands)\n", style="dim yellow")
        if last_session.get('last_focus'):
            greeting_text.append(f"Resuming from: ", style="dim white")
            greeting_text.append(f"{last_session['last_focus']}\n\n", style="italic dim cyan")
        else:
            greeting_text.append("\n", style="white")

    # Success rate explanation
    greeting_text.append("Built with ", style="white")
    greeting_text.append("100% success rate", style="bold green")
    greeting_text.append(" through ", style="white")
    greeting_text.append("NLMLM methodology", style="bold cyan")
    greeting_text.append(" (Natural Language Machine Learning): ", style="white")
    greeting_text.append("Week N implementation documents Week N+1 design, ", style="dim white")
    greeting_text.append("evidence trumps assumptions, ", style="dim white")
    greeting_text.append("usage data drives optimization.\n\n", style="dim white")

    # The beauty
    greeting_text.append("The beauty of closing the loop: ", style="italic white")
    greeting_text.append("we won't know what the next project is until we finish this one — ", style="italic dim white")
    greeting_text.append("but this project will help us achieve it.\n\n", style="italic dim white")

    # Getting started
    greeting_text.append("Type ", style="white")
    greeting_text.append("help", style="bold cyan")
    greeting_text.append(" for commands or ", style="white")
    greeting_text.append("query <term>", style="bold cyan")
    greeting_text.append(" to begin exploring.", style="white")

    # Display in panel
    panel = Panel(
        greeting_text,
        title="[bold cyan]Node AI V2[/bold cyan]",
        subtitle="[dim]Modular Graph Reasoning & Multi-Model Intelligence[/dim]",
        border_style="cyan",
        padding=(1, 2)
    )

    console.print()
    console.print(panel)
    console.print()


def get_version_info():
    """Return version information for the REPL"""
    return {
        "version": "1.0.0",
        "methodology": "NLMLM (Natural Language Machine Learning Methodology)",
        "graph_nodes": "2,500+",
        "graph_edges": "284,000+",
        "sessions_captured": "53",
        "commands_logged": "203",
        "implementation_weeks": "10",
        "collaboration_type": "Co-created through collaborative intelligence"
    }


if __name__ == "__main__":
    # Demo the greeting
    display_boot_greeting()

    print("\n" + "="*60)
    print("Version Info:")
    print("="*60)

    info = get_version_info()
    for key, value in info.items():
        print(f"{key:25s}: {value}")
