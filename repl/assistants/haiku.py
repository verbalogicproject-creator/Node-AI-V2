"""Claude (Haiku / Sonnet / Opus) assistant integration for Node AI REPL."""
import math
import os
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict

from rich.console import Console

if TYPE_CHECKING:
    from repl.auth.anthropic_oauth import AnthropicOAuth


class HaikuAssistant:
    """
    Claude Haiku 4.5 integration for conversational AI in Node AI REPL.

    Capabilities:
    - Natural language conversations about KG data
    - Code generation (Python/JS) based on patterns
    - 3D visualization commands via Three.js
    - Session memory for context continuity
    """

    PROVIDER = "anthropic"
    MODEL = "claude-haiku-4-5-20251001"
    MAX_TOKENS = 4096

    @property
    def display_name(self) -> str:
        """Human-readable label for banners and prompts."""
        return self.MODEL

    def __init__(self, console: Console = None, silent: bool = True, oauth: "AnthropicOAuth" = None):
        self.console = console or Console()
        self.client = None
        self.conversation_history = []
        self.api_available = False
        self.last_error = None
        self.live_verified = False
        self.total_input_tokens = 0
        self.total_output_tokens = 0
        self._initialized = False
        self._silent = silent
        self._oauth = oauth

    def set_oauth(self, oauth: "AnthropicOAuth"):
        """Set OAuth instance for token-based authentication."""
        self._oauth = oauth

    def _ensure_initialized(self):
        """Lazy setup; configuration failures remain retryable."""
        if self._initialized and self.api_available:
            return True
        self.last_error = None
        api_key = os.environ.get("ANTHROPIC_API_KEY")
        if not api_key:
            try:
                key_file = Path.home() / ".node_ai" / "anthropic_api_key"
                if key_file.is_file():
                    api_key = key_file.read_text(encoding="utf-8").strip()
            except (OSError, RuntimeError):
                self.last_error = "credential_file_unreadable"
                return False
        if not api_key:
            self.last_error = "missing_credentials"
            return False
        try:
            import anthropic
            self.client = anthropic.Anthropic(api_key=api_key, timeout=30.0, max_retries=0)
        except ImportError:
            self.last_error = "missing_sdk"
            return False
        except Exception:
            self.last_error = "initialization_failed"
            return False
        self._initialized = True
        self.api_available = True
        return True

    def get_system_prompt(self, mode: str = "chat") -> str:
        """Get system prompt based on mode."""
        base = """You are Haiku, an AI assistant integrated into Node AI REPL - a graph-based knowledge system.

You have access to a knowledge graph with patterns about Claude, Gemini, and AI development.
When users ask questions, I'll provide relevant KG context for you to reference.

Be concise, technical, and helpful. Use the KG data to ground your responses."""

        if mode == "code":
            return base + """

CODE GENERATION MODE:
- Generate clean, production-ready Python or JavaScript code
- Include docstrings and type hints for Python
- Reference KG patterns when relevant
- Provide usage examples"""

        elif mode == "visualize":
            return base + """

VISUALIZATION MODE:
- Help users understand KG cluster visualizations
- Explain node relationships and patterns
- Suggest what to explore next based on the graph structure"""

        return base

    def chat(self, user_message: str, kg_context: str = "", mode: str = "chat") -> str:
        """Send message to Claude and get response."""
        self._ensure_initialized()

        if not self.api_available:
            return f"Haiku setup failed: {self.last_error}. Run --doctor for diagnostics."

        if kg_context:
            full_message = f"""KG Context:
{kg_context}

User Question: {user_message}"""
        else:
            full_message = user_message

        self.conversation_history.append({
            "role": "user",
            "content": full_message,
        })

        if len(self.conversation_history) > 20:
            self.conversation_history = self.conversation_history[-20:]

        try:
            response = self.client.messages.create(
                model=self.MODEL,
                max_tokens=self.MAX_TOKENS,
                system=self.get_system_prompt(mode),
                messages=self.conversation_history,
            )

            assistant_message = ""
            for block in response.content:
                if block.type == "text":
                    assistant_message += block.text

            self.total_input_tokens += response.usage.input_tokens
            self.total_output_tokens += response.usage.output_tokens

            self.conversation_history.append({
                "role": "assistant",
                "content": assistant_message,
            })

            self.live_verified = True
            self.last_error = None
            return assistant_message

        except Exception as e:
            name, status = type(e).__name__, getattr(e, "status_code", None)
            self.last_error = (
                "authentication_failed" if status in (401, 403)
                else "network_failed" if name in ("APIConnectionError", "APITimeoutError")
                else "rate_limited" if status == 429 else "provider_failed"
            )
            if self.conversation_history and self.conversation_history[-1]["role"] == "user":
                self.conversation_history.pop()
            return f"Haiku request failed: {self.last_error}."

    def clear_history(self):
        """Clear conversation history."""
        self.conversation_history = []

    def get_usage_stats(self) -> Dict[str, Any]:
        """Get token usage statistics."""
        estimate = None
        try:
            input_rate = float(os.environ["NODE_AI_HAIKU_INPUT_USD_PER_MILLION"])
            output_rate = float(os.environ["NODE_AI_HAIKU_OUTPUT_USD_PER_MILLION"])
            if all(math.isfinite(rate) and rate >= 0 for rate in (input_rate, output_rate)):
                estimate = (
                    self.total_input_tokens * input_rate
                    + self.total_output_tokens * output_rate
                ) / 1_000_000
        except (KeyError, ValueError):
            pass

        return {
            "input_tokens": self.total_input_tokens,
            "output_tokens": self.total_output_tokens,
            "total_tokens": self.total_input_tokens + self.total_output_tokens,
            "estimated_cost_usd": estimate,
            "cost_basis": "explicit token rates; not a provider bill" if estimate is not None else "rates not configured",
            "live_verified": self.live_verified,
            "turns": len(self.conversation_history) // 2,
        }
