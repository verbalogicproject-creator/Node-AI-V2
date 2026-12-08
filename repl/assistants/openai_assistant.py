"""OpenAI GPT-6-Luna assistant integration for Node AI REPL.

Uses Node AI's stdlib-only bounded HTTPS transport (`node_ai.providers.common`)
targeting `https://api.openai.com/v1/chat/completions` with:
- Default model: `gpt-6-luna`
- Default reasoning effort: `medium`
- `"role": "developer"` for system instructions
- `max_completion_tokens` (covers both internal reasoning and visible output)
- `temperature` omitted whenever `reasoning_effort != "none"` (required by OpenAI
  reasoning models to avoid HTTP 400).
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
from typing import Any, Dict, Optional

from rich.console import Console

from node_ai.contracts import ServiceError
from node_ai.providers import common

ORIGIN = "https://api.openai.com"
CHAT_COMPLETIONS_URL = ORIGIN + "/v1/chat/completions"

VALID_REASONING_EFFORTS = ("none", "minimal", "low", "medium", "high", "xhigh", "max")

OPENAI_MODEL_ALIASES = {
    "luna": "gpt-6-luna",
    "gpt-6-luna": "gpt-6-luna",
    "astra": "gpt-6-astra",
    "gpt-6-astra": "gpt-6-astra",
    "terra": "gpt-5.6-terra",
    "gpt-5.6-terra": "gpt-5.6-terra",
    "sol": "gpt-5.6-sol",
    "gpt-5.6-sol": "gpt-5.6-sol",
    "luna-5.6": "gpt-5.6-luna",
    "gpt-5.6-luna": "gpt-5.6-luna",
}

_STATUS_CODE_MAP = {
    400: ("PROVIDER_BAD_REQUEST", "OpenAI rejected the request."),
    401: ("PROVIDER_AUTH_FAILED", "OpenAI rejected authentication."),
    403: ("PROVIDER_AUTH_FAILED", "OpenAI rejected authentication."),
    404: ("PROVIDER_MODEL_NOT_FOUND", "OpenAI has no such model."),
    429: ("PROVIDER_RATE_LIMITED", "OpenAI rate-limited the request."),
}

_ERROR_CODE_CATEGORY = {
    "PROVIDER_AUTH_FAILED": "authentication_failed",
    "PROVIDER_RATE_LIMITED": "rate_limited",
    "PROVIDER_MODEL_NOT_FOUND": "model_not_found",
    "PROVIDER_TIMEOUT": "network_failed",
    "PROVIDER_UNAVAILABLE": "network_failed",
    "PROVIDER_BAD_REQUEST": "bad_request",
}


class OpenAIAssistant:
    """
    OpenAI GPT-6-Luna conversational assistant for Node AI REPL.

    Capabilities:
    - KG-grounded natural language conversations (`chat`, `ask`)
    - Code generation (`codegen`)
    - 3D graph visualization explanation (`viz3d`)
    - Multi-AI collaborative planning (`collab`)
    - Runtime-configurable model & reasoning effort (`medium` by default)
    """

    PROVIDER = "openai"
    MODEL = "gpt-6-luna"
    REASONING_EFFORT = "medium"
    MAX_TOKENS = 8192
    TIMEOUT_SECONDS = 60.0

    def __init__(
        self,
        console: Console = None,
        silent: bool = True,
        model: Optional[str] = None,
        reasoning_effort: Optional[str] = None,
        opener: Any = None,
    ):
        self.console = console or Console()
        self.client = None
        self.conversation_history = []
        self.api_available = False
        self.last_error = None
        self.live_verified = False
        self.total_input_tokens = 0
        self.total_output_tokens = 0
        self.total_reasoning_tokens = 0
        self._initialized = False
        self._silent = silent
        self._api_key: Optional[str] = None
        self._opener = opener

        env_model = os.environ.get("NODE_AI_OPENAI_MODEL", "").strip()
        env_effort = os.environ.get("NODE_AI_REASONING_EFFORT", "").strip().lower()
        chosen_model = model or env_model or self.MODEL
        self.MODEL = OPENAI_MODEL_ALIASES.get(chosen_model.lower(), chosen_model)

        chosen_effort = (reasoning_effort or env_effort or self.REASONING_EFFORT).lower()
        if chosen_effort not in VALID_REASONING_EFFORTS:
            chosen_effort = self.REASONING_EFFORT
        self.reasoning_effort = chosen_effort

    @property
    def display_name(self) -> str:
        """Human-readable label for banners and prompts."""
        return f"{self.MODEL} ({self.reasoning_effort})"

    def set_model(self, model: str) -> str:
        """Switch OpenAI model (accepts friendly alias or literal model ID)."""
        cleaned = model.strip()
        if not cleaned:
            raise ValueError("Model name cannot be empty.")
        resolved = OPENAI_MODEL_ALIASES.get(cleaned.lower(), cleaned)
        self.MODEL = resolved
        return resolved

    def set_reasoning_effort(self, effort: str) -> str:
        """Set OpenAI reasoning effort level."""
        normalized = effort.strip().lower()
        if normalized not in VALID_REASONING_EFFORTS:
            raise ValueError(
                f"Invalid reasoning effort '{effort}'. Choose from: {', '.join(VALID_REASONING_EFFORTS)}"
            )
        self.reasoning_effort = normalized
        return normalized

    def _ensure_initialized(self) -> bool:
        """Lazy credential resolution; configuration failures remain retryable."""
        if self._initialized and self.api_available and self._api_key:
            return True
        self.last_error = None
        api_key = os.environ.get("OPENAI_API_KEY")
        if not api_key:
            try:
                key_file = Path.home() / ".node_ai" / "openai_api_key"
                if key_file.is_file():
                    api_key = key_file.read_text(encoding="utf-8").strip()
            except (OSError, RuntimeError):
                self.last_error = "credential_file_unreadable"
                return False
        if not api_key or not api_key.strip():
            self.last_error = "missing_credentials"
            return False
        stripped = api_key.strip()
        try:
            stripped.encode("ascii")
        except UnicodeEncodeError:
            self.last_error = "invalid_credentials"
            return False
        if any(ch.isspace() for ch in stripped):
            self.last_error = "invalid_credentials"
            return False
        self._api_key = stripped
        self.client = self  # Non-None marker compatible with _reset_provider_client
        self._initialized = True
        self.api_available = True
        return True

    def close(self):
        """Clear cached credential state."""
        self._api_key = None

    def get_system_prompt(self, mode: str = "chat") -> str:
        """Get developer instruction prompt based on mode."""
        base = (
            f"You are {self.MODEL}, an AI assistant integrated into Node AI REPL - "
            "a graph-based knowledge system.\n\n"
            "You have access to a knowledge graph with patterns about AI development, "
            "tools, and software engineering.\n"
            "When users ask questions, relevant KG context is provided for you to cite and reference.\n\n"
            "Be concise, technical, and helpful. Ground responses in the provided KG evidence."
        )

        if mode == "code":
            return base + (
                "\n\nCODE GENERATION MODE:\n"
                "- Generate clean, production-ready Python or JavaScript code\n"
                "- Include docstrings and type hints for Python\n"
                "- Reference KG patterns when relevant\n"
                "- Provide usage examples"
            )

        if mode == "visualize":
            return base + (
                "\n\nVISUALIZATION MODE:\n"
                "- Help users understand KG cluster visualizations\n"
                "- Explain node relationships and patterns\n"
                "- Suggest what to explore next based on the graph structure"
            )

        return base

    def _build_payload(self, mode: str) -> bytes:
        messages = [
            {"role": "developer", "content": self.get_system_prompt(mode)},
            *self.conversation_history,
        ]
        payload: Dict[str, Any] = {
            "model": self.MODEL,
            "messages": messages,
            "max_completion_tokens": self.MAX_TOKENS,
            "reasoning_effort": self.reasoning_effort,
        }
        # OpenAI reasoning models reject sampling parameters like temperature
        # whenever reasoning_effort is active (anything other than "none").
        return json.dumps(payload, ensure_ascii=True, separators=(",", ":")).encode("utf-8")

    def chat(self, user_message: str, kg_context: str = "", mode: str = "chat") -> str:
        """Send message to OpenAI GPT-6-Luna and return the response text."""
        self._ensure_initialized()

        if not self.api_available or not self._api_key:
            return f"OpenAI ({self.MODEL}) setup failed: {self.last_error}. Run --doctor for diagnostics."

        if kg_context:
            full_message = f"KG Context:\n{kg_context}\n\nUser Question: {user_message}"
        else:
            full_message = user_message

        self.conversation_history.append({
            "role": "user",
            "content": full_message,
        })

        if len(self.conversation_history) > 20:
            self.conversation_history = self.conversation_history[-20:]

        try:
            common.assert_exact_origin(CHAT_COMPLETIONS_URL, ORIGIN)
            body = self._build_payload(mode)
            result = common.execute_request(
                CHAT_COMPLETIONS_URL,
                headers={
                    "Accept": "application/json",
                    "Authorization": "Bearer " + self._api_key,
                    "Content-Type": "application/json",
                },
                body=body,
                timeout_seconds=self.TIMEOUT_SECONDS,
                status_code_map=_STATUS_CODE_MAP,
                opener=self._opener,
            )
            data = json.loads(result.raw.decode("utf-8"))
            choice = data["choices"][0]
            content = choice["message"].get("content")
            assistant_message = "" if content is None else str(content)

            usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
            prompt_tokens = usage.get("prompt_tokens")
            completion_tokens = usage.get("completion_tokens")
            details = usage.get("completion_tokens_details")
            reasoning_tokens = (
                details.get("reasoning_tokens")
                if isinstance(details, dict)
                else None
            )

            if type(prompt_tokens) is int and prompt_tokens >= 0:
                self.total_input_tokens += prompt_tokens
            if type(completion_tokens) is int and completion_tokens >= 0:
                self.total_output_tokens += completion_tokens
            if type(reasoning_tokens) is int and reasoning_tokens >= 0:
                self.total_reasoning_tokens += reasoning_tokens

            self.conversation_history.append({
                "role": "assistant",
                "content": assistant_message,
            })

            self.live_verified = True
            self.last_error = None
            return assistant_message

        except ServiceError as exc:
            self.last_error = _ERROR_CODE_CATEGORY.get(exc.code, "provider_failed")
            if self.conversation_history and self.conversation_history[-1]["role"] == "user":
                self.conversation_history.pop()
            return f"OpenAI ({self.MODEL}) request failed: {self.last_error}."
        except Exception:
            self.last_error = "provider_failed"
            if self.conversation_history and self.conversation_history[-1]["role"] == "user":
                self.conversation_history.pop()
            return f"OpenAI ({self.MODEL}) request failed: {self.last_error}."

    def clear_history(self):
        """Clear conversation history."""
        self.conversation_history = []

    def get_usage_stats(self) -> Dict[str, Any]:
        """Get token usage statistics including reasoning tokens."""
        estimate = None
        try:
            input_rate = float(os.environ["NODE_AI_OPENAI_INPUT_USD_PER_MILLION"])
            output_rate = float(os.environ["NODE_AI_OPENAI_OUTPUT_USD_PER_MILLION"])
            if all(math.isfinite(rate) and rate >= 0 for rate in (input_rate, output_rate)):
                estimate = (
                    self.total_input_tokens * input_rate
                    + self.total_output_tokens * output_rate
                ) / 1_000_000
        except (KeyError, ValueError):
            pass

        return {
            "provider": self.PROVIDER,
            "model": self.MODEL,
            "reasoning_effort": self.reasoning_effort,
            "input_tokens": self.total_input_tokens,
            "output_tokens": self.total_output_tokens,
            "reasoning_tokens": self.total_reasoning_tokens,
            "total_tokens": self.total_input_tokens + self.total_output_tokens,
            "estimated_cost_usd": estimate,
            "cost_basis": "explicit token rates; not a provider bill" if estimate is not None else "rates not configured",
            "live_verified": self.live_verified,
            "turns": len(self.conversation_history) // 2,
        }
