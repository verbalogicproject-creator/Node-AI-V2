"""Role-based local GGUF model router over loopback OpenAI-compatible HTTP.

Maps high-level Node-AI-V2 workflow roles to the optimal verified local GGUF alias
without mutating the user's active REPL `self.llm` selection:
  - router      -> qwen35-router (2.71 GB, strict JSON, thinking OFF)
  - fast_rag    -> lfm25-8b      (8.39 GB MoE, ~1B active params)
  - codegen_viz -> llama31-8b    (7.95 GB dense Q8_0, --jinja tools)
  - long_ctx    -> qwen25-1m     (7.54 GB, 64K-1M context)
  - critic      -> gemma4-e4b    (4.77 GB, 2 KV heads, independent family)
"""
from __future__ import annotations

import os
from typing import Any, Dict, Optional

from rich.console import Console

from node_ai import local_endpoint
from .local_assistant import DEFAULT_LOCAL_ENDPOINT, LocalAssistant

ROLE_MODEL_MAP: Dict[str, str] = {
    "router": "qwen35-router",
    "fast_rag": "lfm25-8b",
    "codegen_viz": "llama31-8b",
    "coder_local": "llama31-8b-q4",
    "os_agent": "llama31-8b-q4",
    "moe_heavy": "minicpm5-15b",
    "long_ctx": "qwen25-1m",
    "critic": "gemma4-e4b",
    "helper_light": "gemma4-e2b",
    "embedder": "qwen3-embed",
    "embedder_multilingual": "bge-m3-embed",
}


class LocalModelRouter:
    """Provides role-bound LocalAssistant instances and clean offline detection."""

    def __init__(
        self,
        console: Optional[Console] = None,
        *,
        endpoint: Optional[str] = None,
        opener: Any = None,
    ):
        self.console = console or Console()
        self.endpoint = (endpoint or os.environ.get("NODE_AI_LOCAL_URL") or DEFAULT_LOCAL_ENDPOINT).rstrip("/")
        self._opener = opener
        self._cache: Dict[str, LocalAssistant] = {}

    def is_reachable(self, *, timeout_seconds: float = 1.5) -> bool:
        """Check whether a loopback OpenAI-compatible server is listening (never contacts remote hosts)."""
        if self._opener is not None:
            return True
        probe = local_endpoint.check_reachable(self.endpoint, timeout_seconds=timeout_seconds)
        return bool(probe.get("reachable"))

    def for_role(self, role: str, *, model_override: Optional[str] = None) -> LocalAssistant:
        alias = model_override or ROLE_MODEL_MAP.get(role, "lfm25-8b")
        key = f"{alias}@{self.endpoint}"
        if key not in self._cache:
            self._cache[key] = LocalAssistant(
                console=self.console,
                silent=True,
                model=alias,
                endpoint=self.endpoint,
                opener=self._opener,
            )
        return self._cache[key]
