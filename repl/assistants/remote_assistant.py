"""Thin REPL assistant wrapping stdlib remote provider adapters (NVIDIA NIM, OpenRouter)."""
from __future__ import annotations

import importlib
import json
import os
from typing import Any, Callable, Dict, Optional
import urllib.request

from rich.console import Console

from node_ai.contracts import GenerationMessage, GenerationRequest, ServiceError
from node_ai.providers import common as provider_common

NVIDIA_MODEL_ALIASES: Dict[str, str] = {
    "kimi": "moonshotai/kimi-k3.1-pro",
    "kimi-k3.1": "moonshotai/kimi-k3.1-pro",
    "kimi-k3.1-pro": "moonshotai/kimi-k3.1-pro",
    "moonshotai/kimi-k3.1-pro": "moonshotai/kimi-k3.1-pro",
    "nemotron-ultra": "nvidia/nemotron-3-ultra-550b-a55b",
    "nemotron-550b": "nvidia/nemotron-3-ultra-550b-a55b",
    "nvidia/nemotron-3-ultra-550b-a55b": "nvidia/nemotron-3-ultra-550b-a55b",
    "nemotron-super": "nvidia/nemotron-3.5-super-vl-120b-a12b",
    "nemotron-120b": "nvidia/nemotron-3.5-super-vl-120b-a12b",
    "nvidia/nemotron-3.5-super-vl-120b-a12b": "nvidia/nemotron-3.5-super-vl-120b-a12b",
    "minimax": "minimaxai/minimax-m3.1-flash",
    "minimax-flash": "minimaxai/minimax-m3.1-flash",
    "minimaxai/minimax-m3.1-flash": "minimaxai/minimax-m3.1-flash",
}

_NVIDIA_THINKING_MODELS = frozenset({
    "nvidia/nemotron-3-ultra-550b-a55b",
    "nvidia/nemotron-3.5-super-vl-120b-a12b",
})
_NVIDIA_EFFORT_MODELS = frozenset({
    "moonshotai/kimi-k3.1-pro",
})

_PROVIDER_CONFIG = {
    "nvidia": {
        "module": "node_ai.providers.nvidia",
        "env_vars": ("NVIDIA_API_KEY",),
        "default_model": "moonshotai/kimi-k3.1-pro",
        "label": "NVIDIA NIM",
        "chat_url": "https://integrate.api.nvidia.com/v1/chat/completions",
    },
    "openrouter": {
        "module": "node_ai.providers.openrouter",
        "env_vars": ("OPENROUTER_API_KEY",),
        "default_model": "openai/gpt-4o-mini",
        "label": "OpenRouter",
        "chat_url": "https://openrouter.ai/api/v1/chat/completions",
    },
}


class RemoteProviderAssistant:
    """Zero-dependency REPL assistant backed by `node_ai.providers.{nvidia,openrouter}`."""

    MAX_TOKENS = 16384
    TIMEOUT_SECONDS = 180.0

    def __init__(
        self,
        provider_id: str,
        console: Console = None,
        silent: bool = True,
        model: Optional[str] = None,
        reasoning_effort: Optional[str] = None,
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
        raw_model = (model or cfg["default_model"]).strip()
        if provider_id == "nvidia":
            raw_model = NVIDIA_MODEL_ALIASES.get(raw_model.lower(), raw_model)
        self.MODEL = raw_model
        self.reasoning_effort = (reasoning_effort or "medium").lower()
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
        if self.PROVIDER == "nvidia":
            cleaned = NVIDIA_MODEL_ALIASES.get(cleaned.lower(), cleaned)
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
            temperature=0.6 if self.MODEL in _NVIDIA_THINKING_MODELS else 0.3,
            timeout_seconds=min(self.TIMEOUT_SECONDS, 120),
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

    def chat_stream(
        self,
        user_message: str,
        kg_context: str = "",
        mode: str = "chat",
        *,
        on_token: Optional[Callable[[str], None]] = None,
        on_reasoning: Optional[Callable[[str], None]] = None,
    ) -> str:
        """Stream Chat Completions over SSE (supports NVIDIA NIM `reasoning_content` & `enable_thinking`)."""
        if not self._ensure_initialized():
            return f"{self._cfg['label']} is not configured ({self.last_error})."
        api_key = next((os.environ.get(v) for v in self._cfg["env_vars"] if os.environ.get(v)), "")
        if not api_key:
            return f"{self._cfg['label']} is not configured (missing_credentials)."

        prompt_content = f"KG Context:\n{kg_context}\n\nUser Question: {user_message}" if kg_context else user_message
        messages = [{"role": "system", "content": self.get_system_prompt(mode)}]
        for turn in self.conversation_history[-8:]:
            messages.append({"role": turn["role"], "content": turn["content"]})
        messages.append({"role": "user", "content": prompt_content})

        payload: Dict[str, Any] = {
            "model": self.MODEL,
            "messages": messages,
            "max_tokens": min(self.MAX_TOKENS, 16384),
            "stream": True,
        }
        if self.MODEL in _NVIDIA_THINKING_MODELS:
            payload["temperature"] = 1.0
            payload["top_p"] = 0.95
            payload["chat_template_kwargs"] = {"enable_thinking": True}
        elif self.MODEL in _NVIDIA_EFFORT_MODELS:
            payload["reasoning_effort"] = self.reasoning_effort if self.reasoning_effort in {"low", "medium", "high"} else "low"
        else:
            payload["temperature"] = 0.6

        req = urllib.request.Request(
            self._cfg["chat_url"],
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "Accept": "text/event-stream",
            },
            method="POST",
        )
        opener = self._opener or provider_common.default_opener()
        chunks = []
        try:
            with opener.open(req, timeout=self.TIMEOUT_SECONDS) as resp:
                for raw_line in resp:
                    line = raw_line.decode("utf-8", errors="replace").strip()
                    if not line.startswith("data:"):
                        continue
                    data_str = line[5:].strip()
                    if data_str == "[DONE]":
                        break
                    try:
                        event = json.loads(data_str)
                    except ValueError:
                        continue
                    choices = event.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta") or {}
                    reasoning = delta.get("reasoning_content")
                    if reasoning and on_reasoning is not None:
                        on_reasoning(str(reasoning))
                    content = delta.get("content")
                    if content:
                        chunks.append(str(content))
                        if on_token is not None:
                            on_token(str(content))
            text = "".join(chunks).strip() or "(Empty provider response.)"
            self.live_verified = True
            self.last_error = None
            self.conversation_history.append({"role": "user", "content": prompt_content})
            self.conversation_history.append({"role": "assistant", "content": text})
            if len(self.conversation_history) > 20:
                self.conversation_history = self.conversation_history[-20:]
            return text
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
