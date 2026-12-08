"""Thin REPL assistant wrapping stdlib remote provider adapters (NVIDIA NIM, OpenRouter)."""
from __future__ import annotations

import importlib
import os
from typing import Any, Dict, Optional

from rich.console import Console

from node_ai.contracts import GenerationMessage, GenerationRequest, ServiceError

_PROVIDER_CONFIG = {
    "nvidia": {
        "module": "node_ai.providers.nvidia",
        "env_vars": ("NVIDIA_API_KEY",),
        "default_model": "meta/llama-3.1-70b-instruct",
        "label": "NVIDIA NIM",
    },
    "openrouter": {
        "module": "node_ai.providers.openrouter",
        "env_vars": ("OPENROUTER_API_KEY",),
        "default_model": "openai/gpt-4o-mini",
        "label": "OpenRouter",
    },
}


class RemoteProviderAssistant:
    """Zero-dependency REPL assistant backed by `node_ai.providers.{nvidia,openrouter}`."""

    MAX_TOKENS = 2048
    TIMEOUT_SECONDS = 60.0

    def __init__(
        self,
        provider_id: str,
        console: Console = None,
        silent: bool = True,
        model: Optional[str] = None,
        opener: Any = None,
    ):
        if provider_id not in _PROVIDER_CONFIG:
            raise ValueError(f"Unsupported remote provider '{provider_id}'.")
        cfg = _PROVIDER_CONFIG[provider_id]
        self.PROVIDER = provider_id
        self._cfg = cfg
        self.console = console or Console()
        self._silent = silent
        self._opener = opener
        self.MODEL = (model or cfg["default_model"]).strip()
        self.conversation_history = []
        self.api_available = False
        self.last_error: Optional[str] = None
        self.live_verified = False
        self.total_input_tokens = 0
        self.total_output_tokens = 0
        self._initialized = False

    @property
    def display_name(self) -> str:
        return f"{self._cfg['label']} ({self.MODEL})"

    def set_model(self, model: str) -> str:
        cleaned = model.strip()
        if not cleaned:
            raise ValueError("Model name cannot be empty.")
        self.MODEL = cleaned
        return cleaned

    def _ensure_initialized(self) -> bool:
        if self._initialized and self.api_available:
            return True
        configured = any(bool(os.environ.get(var)) for var in self._cfg["env_vars"])
        if not configured:
            self.last_error = "missing_credentials"
            if not self._silent:
                env_list = "/".join(self._cfg["env_vars"])
                self.console.print(f"[yellow]⚠ Set {env_list} to use {self._cfg['label']}.[/yellow]")
            return False
        self._initialized = True
        self.api_available = True
        self.last_error = None
        return True

    def get_system_prompt(self, mode: str = "chat") -> str:
        base = (
            f"You are {self.MODEL} via {self._cfg['label']} inside Node AI V2. "
            "Ground responses in provided Knowledge Graph evidence and cite node IDs."
        )
        if mode == "code":
            return base + "\nGenerate clean, well-documented code."
        return base

    def chat(self, user_message: str, kg_context: str = "", mode: str = "chat") -> str:
        if not self._ensure_initialized():
            return f"{self._cfg['label']} is not configured ({self.last_error})."

        prompt_content = f"KG Context:\n{kg_context}\n\nUser Question: {user_message}" if kg_context else user_message
        messages = [GenerationMessage("system", self.get_system_prompt(mode))]
        for turn in self.conversation_history[-8:]:
            messages.append(GenerationMessage(turn["role"], turn["content"]))
        messages.append(GenerationMessage("user", prompt_content))

        request = GenerationRequest(
            messages=tuple(messages),
            model=self.MODEL,
            max_output_tokens=min(self.MAX_TOKENS, 2048),
            temperature=0.3,
            timeout_seconds=self.TIMEOUT_SECONDS,
        )
        adapter = importlib.import_module(self._cfg["module"])
        try:
            result = adapter.generate(request, opener=self._opener)
            text = result.text or "(Empty provider response.)"
            in_tok = result.usage.get("input_tokens")
            out_tok = result.usage.get("output_tokens")
            self.total_input_tokens += int(in_tok) if isinstance(in_tok, int) else 0
            self.total_output_tokens += int(out_tok) if isinstance(out_tok, int) else 0
            self.live_verified = True
            self.last_error = None
            self.conversation_history.append({"role": "user", "content": prompt_content})
            self.conversation_history.append({"role": "assistant", "content": text})
            if len(self.conversation_history) > 20:
                self.conversation_history = self.conversation_history[-20:]
            return text
        except ServiceError as exc:
            self.last_error = exc.code
            return f"{self._cfg['label']} error ({exc.code}): {exc}"
        except Exception as exc:
            self.last_error = type(exc).__name__
            return f"{self._cfg['label']} request failed: {exc}"

    def clear_history(self):
        self.conversation_history = []

    def get_usage_stats(self) -> Dict[str, Any]:
        return {
            "provider": self.PROVIDER,
            "model": self.MODEL,
            "input_tokens": self.total_input_tokens,
            "output_tokens": self.total_output_tokens,
            "total_tokens": self.total_input_tokens + self.total_output_tokens,
            "turns": len(self.conversation_history) // 2,
            "estimated_cost_usd": None,
            "live_verified": self.live_verified,
        }
