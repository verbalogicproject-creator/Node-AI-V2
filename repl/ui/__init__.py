"""Swiss minimalist terminal UI theme and context-aware fuzzy completer for Node-AI-V2."""
from .smart_completer import NodeAISmartCompleter, SLASH_COMMANDS
from .theme import (
    SWISS_PROMPT_STYLE,
    build_bottom_toolbar,
    build_prompt_fragments,
    build_rprompt_fragments,
    format_tool_trace_line,
    render_boot_card,
    render_question_card,
    render_section_rule,
)

__all__ = [
    "NodeAISmartCompleter",
    "SLASH_COMMANDS",
    "SWISS_PROMPT_STYLE",
    "build_bottom_toolbar",
    "build_prompt_fragments",
    "build_rprompt_fragments",
    "format_tool_trace_line",
    "render_boot_card",
    "render_question_card",
    "render_section_rule",
]
