"""Google Gemini assistant integration for Node AI REPL (zero-dependency stdlib REST v1beta).

Uses `node_ai.providers.gemini` directly instead of the deprecated `google.generativeai` SDK,
unlocking `collab` (`gpt-6-luna` + `Gemini`) and `model gemini <name>` with zero extra packages.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, Optional

from rich.console import Console

from node_ai.contracts import GenerationMessage, GenerationRequest, ServiceError
from node_ai.providers import gemini as gemini_provider

if TYPE_CHECKING:
    from repl.auth.google_oauth import GoogleOAuth

VALID_GEMINI_MODELS = (
    "gemini-2.5-flash",
    "gemini-2.5-pro",
    "gemini-2.5-flash-lite",
    "gemini-2.0-flash",
    "gemini-3-flash-preview",
    "gemini-3-pro-preview",
)


class GeminiAssistant:
    """
    Google Gemini integration for conversational AI and multi-AI collaboration.

    Default: gemini-2.5-flash (stdlib REST v1beta via `node_ai.providers.gemini`).
    """

    PROVIDER = "gemini"
    MODEL = "gemini-2.5-flash"
    MAX_TOKENS = 4096
    TIMEOUT_SECONDS = 60.0

    def __init__(
        self,
        console: Console = None,
        silent: bool = True,
        oauth: "GoogleOAuth" = None,
        model: Optional[str] = None,
        opener: Any = None,
    ):
        self.console = console or Console()
        self.client = None
        self.conversation_history = []
        self.api_available = False
        self.last_error: Optional[str] = None
        self.live_verified = False
        self.total_input_tokens = 0
        self.total_output_tokens = 0
        self._initialized = False
        self._silent = silent
        self._oauth = oauth
        self._opener = opener
        self.current_model = model or self.MODEL
        self.MODEL = self.current_model

    @property
    def display_name(self) -> str:
        return f"Gemini ({self.current_model})"

    def set_oauth(self, oauth: "GoogleOAuth"):
        """Set OAuth instance for token-based authentication."""
        self._oauth = oauth

    def set_model(self, model: str):
        """Switch Gemini model."""
        if model not in VALID_GEMINI_MODELS:
            raise ValueError(f"Invalid model. Choose from: {', '.join(VALID_GEMINI_MODELS)}")
        self.current_model = model
        self.MODEL = model

    def _ensure_initialized(self) -> bool:
        """Lazy credential check; remains retryable if key is added later."""
        if self._initialized and self.api_available:
            return True

        self.last_error = None
        api_key = (
            os.environ.get("GEMINI_AI_KEY")
            or os.environ.get("GEMINI_API_KEY")
            or os.environ.get("GOOGLE_API_KEY")
        )
        if not api_key:
            try:
                key_file = Path.home() / ".node_ai" / "gemini_api_key"
                if key_file.is_file():
                    api_key = key_file.read_text(encoding="utf-8").strip()
                    if api_key:
                        os.environ["GEMINI_API_KEY"] = api_key
            except (OSError, RuntimeError):
                self.last_error = "credential_file_unreadable"
                return False

        if not api_key or not api_key.strip():
            self.last_error = "missing_credentials"
            if not self._silent:
                self.console.print("[yellow]⚠ No Gemini API key found - set GEMINI_API_KEY or run 'auth google'[/yellow]")
            return False

        self.client = gemini_provider
        self._initialized = True
        self.api_available = True
        return True

    def get_system_prompt(self, mode: str = "chat") -> str:
        """Get system prompt based on mode."""
        base = (
            "You are Gemini, an AI assistant integrated into Node AI REPL - "
            "a graph-based knowledge system for multi-AI collaboration.\n\n"
            "You work alongside GPT-6-Luna to provide diverse perspectives and collaborative planning.\n"
            "When users ask questions, you'll receive relevant KG context for reference.\n\n"
            "Be insightful, consider alternative approaches, and constructively build on ideas."
        )
        if mode == "code":
            return base + (
                "\n\nCODE GENERATION MODE:\n"
                "- Generate clean, production-ready code\n"
                "- Consider multiple implementation approaches\n"
                "- Highlight trade-offs and alternatives\n"
                "- Provide examples and best practices"
            )
        if mode == "review":
            return base + (
                "\n\nPLAN REVIEW MODE:\n"
                "- Review the primary plan constructively\n"
                "- Identify potential issues or gaps\n"
                "- Suggest improvements or alternatives\n"
                "- Consider edge cases and scalability\n"
                "- Be specific and actionable in feedback"
            )
        return base

    def chat(self, user_message: str, kg_context: str = "", mode: str = "chat") -> str:
        """Send message to Gemini via stdlib REST v1beta (`node_ai.providers.gemini`)."""
        if not self._ensure_initialized():
            return "Gemini is not available. Please set GEMINI_API_KEY or use 'auth google' command."

        if kg_context:
            prompt_content = f"KG Context:\n{kg_context}\n\nUser: {user_message}"
        else:
            prompt_content = user_message

        messages = [GenerationMessage("system", self.get_system_prompt(mode))]
        for turn in self.conversation_history[-6:]:
            messages.append(GenerationMessage("user", turn["user"]))
            messages.append(GenerationMessage("assistant", turn["assistant"]))
        messages.append(GenerationMessage("user", prompt_content))

        request = GenerationRequest(
            messages=tuple(messages),
            model=self.current_model,
            max_output_tokens=min(self.MAX_TOKENS, 2048),
            temperature=0.3,
            timeout_seconds=self.TIMEOUT_SECONDS,
        )
        try:
            result = gemini_provider.generate(request, opener=self._opener)
            assistant_message = result.text or "(Gemini returned an empty response.)"
            in_tok = result.usage.get("input_tokens")
            out_tok = result.usage.get("output_tokens")
            self.total_input_tokens += int(in_tok) if isinstance(in_tok, int) else len(prompt_content.split())
            self.total_output_tokens += int(out_tok) if isinstance(out_tok, int) else len(assistant_message.split())
            self.live_verified = True
            self.last_error = None

            self.conversation_history.append({
                "user": user_message,
                "assistant": assistant_message,
            })
            if len(self.conversation_history) > 10:
                self.conversation_history = self.conversation_history[-10:]
            return assistant_message
        except ServiceError as exc:
            self.last_error = exc.code
            return f"Gemini error ({exc.code}): {exc}"
        except Exception as exc:
            self.last_error = type(exc).__name__
            return f"Error calling Gemini: {exc}"

    def clear_history(self):
        """Clear conversation history."""
        self.conversation_history = []

    def get_usage_stats(self) -> Dict[str, Any]:
        """Get token usage statistics."""
        return {
            "provider": self.PROVIDER,
            "model": self.current_model,
            "input_tokens": self.total_input_tokens,
            "output_tokens": self.total_output_tokens,
            "total_tokens": self.total_input_tokens + self.total_output_tokens,
            "turns": len(self.conversation_history),
            "estimated_cost_usd": None,
            "live_verified": self.live_verified,
        }
