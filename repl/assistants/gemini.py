"""Google Gemini assistant integration for Node AI REPL."""
import os
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict

from rich.console import Console

if TYPE_CHECKING:
    from repl.auth.google_oauth import GoogleOAuth


class GeminiAssistant:
    """
    Google Gemini integration for conversational AI and multi-AI collaboration.

    Default: gemini-2.5-flash (stable, production-ready).
    """

    MODEL = "gemini-2.5-flash"
    MAX_TOKENS = 65536

    def __init__(self, console: Console = None, silent: bool = True, oauth: "GoogleOAuth" = None, model: str = None):
        self.console = console or Console()
        self.client = None
        self.conversation_history = []
        self.api_available = False
        self.total_input_tokens = 0
        self.total_output_tokens = 0
        self._initialized = False
        self._silent = silent
        self._oauth = oauth
        self.current_model = model or self.MODEL

    def set_oauth(self, oauth: "GoogleOAuth"):
        """Set OAuth instance for token-based authentication."""
        self._oauth = oauth

    def set_model(self, model: str):
        """Switch Gemini model."""
        valid_models = [
            "gemini-2.5-flash",
            "gemini-2.5-pro",
            "gemini-2.5-flash-lite",
            "gemini-3-flash-preview",
            "gemini-3-pro-preview",
        ]
        if model not in valid_models:
            raise ValueError(f"Invalid model. Choose from: {', '.join(valid_models)}")

        self.current_model = model
        if self._initialized:
            self._initialized = False
            self._ensure_initialized()

    def _ensure_initialized(self):
        """Lazy initialization of Gemini client."""
        if self._initialized:
            return self.api_available

        self._initialized = True

        api_key = None
        try:
            key_file = Path.home() / ".node_ai" / "gemini_api_key"
            if key_file.exists():
                api_key = key_file.read_text().strip()
                os.environ["GEMINI_API_KEY"] = api_key
        except (OSError, RuntimeError):
            pass

        if not api_key:
            api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")

        if not api_key:
            if not self._silent:
                self.console.print("[yellow]⚠ No API key found - run 'auth google' or set GEMINI_API_KEY[/yellow]")
            return False

        try:
            import google.generativeai as genai
            genai.configure(api_key=api_key)
            self.client = genai.GenerativeModel(self.current_model)
            self.api_available = True
            return True
        except ImportError:
            if not self._silent:
                self.console.print("[yellow]⚠ google-generativeai package not installed - run: pip install google-generativeai[/yellow]")
        except Exception as e:
            if not self._silent:
                self.console.print(f"[red]Error initializing Gemini client: {e}[/red]")
        return False

    def get_system_prompt(self, mode: str = "chat") -> str:
        """Get system prompt based on mode."""
        base = """You are Gemini, an AI assistant integrated into Node AI REPL - a graph-based knowledge system for multi-AI collaboration.

You work alongside Claude to provide diverse perspectives and collaborative planning.
When users ask questions, you'll receive relevant KG context for reference.

Be insightful, consider alternative approaches, and constructively build on ideas."""

        if mode == "code":
            return base + """

CODE GENERATION MODE:
- Generate clean, production-ready code
- Consider multiple implementation approaches
- Highlight trade-offs and alternatives
- Provide examples and best practices"""

        elif mode == "review":
            return base + """

PLAN REVIEW MODE:
- Review Claude's plan constructively
- Identify potential issues or gaps
- Suggest improvements or alternatives
- Consider edge cases and scalability
- Be specific and actionable in feedback"""

        return base

    def chat(self, user_message: str, kg_context: str = "", mode: str = "chat") -> str:
        """Send message to Gemini and get response."""
        self._ensure_initialized()

        if not self.api_available:
            return "Gemini is not available. Please set GOOGLE_API_KEY or use 'auth google' command."

        if kg_context:
            full_message = f"""System: {self.get_system_prompt(mode)}

KG Context:
{kg_context}

User: {user_message}"""
        else:
            full_message = f"""System: {self.get_system_prompt(mode)}

User: {user_message}"""

        try:
            response = self.client.generate_content(full_message)
            assistant_message = response.text

            self.total_input_tokens += len(full_message.split())
            self.total_output_tokens += len(assistant_message.split())

            self.conversation_history.append({
                "user": user_message,
                "assistant": assistant_message,
            })

            if len(self.conversation_history) > 10:
                self.conversation_history = self.conversation_history[-10:]

            return assistant_message

        except Exception as e:
            return f"Error calling Gemini: {e}"

    def clear_history(self):
        """Clear conversation history."""
        self.conversation_history = []

    def get_usage_stats(self) -> Dict[str, Any]:
        """Get token usage statistics (approximate for Gemini)."""
        return {
            "input_tokens": self.total_input_tokens,
            "output_tokens": self.total_output_tokens,
            "total_tokens": self.total_input_tokens + self.total_output_tokens,
            "turns": len(self.conversation_history),
        }
