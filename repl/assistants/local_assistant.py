"""Local GGUF assistant over loopback OpenAI-compatible HTTP (llama-swap / llama-server).

Zero external SDK dependencies — uses stdlib urllib + `node_ai.local_endpoint`
for loopback-only reachability checks and supports all 5 local GGUF presets plus
streaming SSE token output (`chat_stream`).
"""
from __future__ import annotations

import json
import os
from typing import Any, Dict, Iterator, Optional
import urllib.error
import urllib.parse
import urllib.request

from rich.console import Console

from node_ai import local_endpoint

DEFAULT_LOCAL_ENDPOINT = "http://127.0.0.1:8090"

LOCAL_MODEL_ALIASES: Dict[str, Dict[str, Any]] = {
    "llama31-8b-q4": {
        "model": "llama31-8b-q4",
        "file": "models2/Llama-3.1-8B-Instruct-UD-Q4_K_XL.gguf",
        "role": "4.65 GB zero-swap co-resident OS Harness tool-calling & local codegen (--jinja)",
        "max_tokens": 2048,
        "temperature": 0.2,
    },
    "minicpm5-15b": {
        "model": "minicpm5-15b",
        "file": "MiniCPM5-15B-A2.5B-Q4_K_M.gguf",
        "role": "8.49 GB 15B MoE (2.5B active, 2 KV heads, 512K ctx) flagship local reasoning & coding",
        "max_tokens": 2048,
        "temperature": 0.2,
    },
    "lfm25-8b": {
        "model": "lfm25-8b",
        "file": "LFM2.5-8B-A1B-Q8_0.gguf",
        "role": "Fast MoE (~1B active) daily chat & RAG synthesis",
        "max_tokens": 2048,
        "temperature": 0.25,
    },
    "llama31-8b": {
        "model": "llama31-8b",
        "file": "Meta-Llama-3.1-8B-Instruct-Q8_0.gguf",
        "role": "Dense 8B Q8_0 codegen, tool-calling & instruction following (--jinja)",
        "max_tokens": 2048,
        "temperature": 0.2,
    },
    "qwen25-1m": {
        "model": "qwen25-1m",
        "file": "Qwen2.5-7B-Instruct-1M-Q8_0.gguf",
        "role": "Long-context 64K-1M whole-KG auditing & doc synthesis (RTX 3060 q4_0 KV)",
        "max_tokens": 2048,
        "temperature": 0.2,
    },
    "qwen25-1m-ultra": {
        "model": "qwen25-1m-ultra",
        "file": "Qwen2.5-7B-Instruct-1M-Q8_0.gguf",
        "role": "Hybrid CPU+GPU 256K+ ultra-long context corpus synthesizer",
        "max_tokens": 2048,
        "temperature": 0.2,
    },
    "gemma4-e4b": {
        "model": "gemma4-e4b",
        "file": "gemma-4-E4B-it-UD-Q4_K_XL.gguf",
        "role": "Lightweight 4B-effective low-KV-cache chat, critic & planner",
        "max_tokens": 2048,
        "temperature": 0.3,
    },
    "gemma4-e2b": {
        "model": "gemma4-e2b",
        "file": "gemma-4-E2B-it-UD-Q4_K_XL.gguf",
        "role": "2.97 GB ultra-light 1-KV-head helper (co-loads with heavy models)",
        "max_tokens": 2048,
        "temperature": 0.3,
    },
    "qwen35-router": {
        "model": "qwen35-router",
        "file": "Qwen3.5-4B-UD-Q4_K_XL.gguf",
        "role": "2.71 GB strict JSON command router & classifier (reasoning-budget=0)",
        "max_tokens": 512,
        "temperature": 0.0,
    },
    "qwen35-4b-q8": {
        "model": "qwen35-4b-q8",
        "file": "qwen3.5-4b/Qwen_Qwen3.5-4B-Q8_0.gguf",
        "role": "4.30 GB high-precision Q8_0 JSON router & extractor (262K ctx)",
        "max_tokens": 1024,
        "temperature": 0.0,
    },
    "qwen3-embed": {
        "model": "qwen3-embed",
        "file": "Qwen3-Embedding-0.6B-Q8_0.gguf",
        "role": "0.60 GB always-resident 1024-D dense semantic embedder (--embedding --pooling last)",
        "max_tokens": 0,
        "temperature": 0.0,
    },
    "bge-m3-embed": {
        "model": "bge-m3-embed",
        "file": "bge-m3-Q4_K_M.gguf",
        "role": "0.41 GB multilingual 1024-D dense semantic embedder (--embedding --pooling cls)",
        "max_tokens": 0,
        "temperature": 0.0,
    },
}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _validated_loopback_base(endpoint: str) -> str:
    parsed = urllib.parse.urlsplit(endpoint.strip())
    if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("LocalAssistant only allows loopback HTTP endpoints (127.0.0.1 / localhost / ::1).")
    if parsed.username is not None or parsed.password is not None or parsed.query or parsed.fragment:
        raise ValueError("LocalAssistant refuses credential-bearing or query/fragment URLs.")
    return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, parsed.path.rstrip("/"), "", ""))


class LocalAssistant:
    """Loopback OpenAI-compatible local GGUF assistant for Node AI REPL."""

    PROVIDER = "local"
    MODEL = "lfm25-8b"
    MAX_TOKENS = 2048
    TIMEOUT_SECONDS = 90.0

    def __init__(
        self,
        console: Console = None,
        silent: bool = True,
        model: Optional[str] = None,
        endpoint: Optional[str] = None,
        opener: Any = None,
    ):
        self.console = console or Console()
        self._silent = silent
        self._opener = opener
        self.endpoint = _validated_loopback_base(
            endpoint or os.environ.get("NODE_AI_LOCAL_URL") or DEFAULT_LOCAL_ENDPOINT
        )
        chosen = (model or os.environ.get("NODE_AI_LOCAL_MODEL") or self.MODEL).strip()
        self.MODEL = LOCAL_MODEL_ALIASES.get(chosen.lower(), {}).get("model", chosen)
        self.conversation_history = []
        self.api_available = False
        self.last_error: Optional[str] = None
        self.live_verified = False
        self.total_input_tokens = 0
        self.total_output_tokens = 0
        self._initialized = False

    @property
    def display_name(self) -> str:
        return f"local:{self.MODEL} ({self.endpoint})"

    def set_model(self, alias_or_id: str) -> str:
        cleaned = alias_or_id.strip()
        if not cleaned:
            raise ValueError("Local model name cannot be empty.")
        preset = LOCAL_MODEL_ALIASES.get(cleaned.lower())
        self.MODEL = preset["model"] if preset else cleaned
        if preset:
            self.MAX_TOKENS = int(preset["max_tokens"])
        return self.MODEL

    def _chat_url(self) -> str:
        if self.endpoint.endswith("/v1"):
            return self.endpoint + "/chat/completions"
        if self.endpoint.endswith("/v1/chat/completions"):
            return self.endpoint
        return self.endpoint + "/v1/chat/completions"

    def _ensure_initialized(self) -> bool:
        """Check loopback reachability via local_endpoint.check_reachable (never contacts external network)."""
        if self._opener is not None:
            self._initialized = True
            self.api_available = True
            return True
        probe = local_endpoint.check_reachable(self.endpoint, timeout_seconds=2.0)
        self._initialized = True
        self.api_available = bool(probe.get("reachable"))
        if not self.api_available:
            self.last_error = f"local_endpoint_unreachable ({self.endpoint})"
            if not self._silent:
                self.console.print(
                    f"[yellow]⚠ Local GGUF server unreachable at {self.endpoint}. "
                    "Start llama-swap with llama-swap.yaml or switch with 'model openai luna'.[/yellow]"
                )
        else:
            self.last_error = None
        return self.api_available

    def get_system_prompt(self, mode: str = "chat") -> str:
        base = (
            f"You are {self.MODEL} running locally inside Node AI V2. "
            "Ground responses in provided Knowledge Graph evidence and cite node IDs when relevant. "
            "Be concise and accurate."
        )
        if mode == "code":
            return base + "\nGenerate clean, well-typed code with brief usage examples."
        if mode == "visualize":
            return base + "\nExplain KG cluster structure and suggest next exploration hops."
        return base

    def _build_payload(self, mode: str, *, stream: bool = False) -> bytes:
        preset = LOCAL_MODEL_ALIASES.get(self.MODEL.lower(), {})
        messages = [
            {"role": "system", "content": self.get_system_prompt(mode)},
            *self.conversation_history,
        ]
        payload: Dict[str, Any] = {
            "model": self.MODEL,
            "messages": messages,
            "max_tokens": self.MAX_TOKENS,
            "temperature": preset.get("temperature", 0.2),
            "stream": stream,
        }
        return json.dumps(payload, ensure_ascii=True, separators=(",", ":")).encode("utf-8")

    def _open(self, request: urllib.request.Request):
        opener = self._opener or urllib.request.build_opener(_NoRedirect())
        return opener.open(request, timeout=self.TIMEOUT_SECONDS)

    def chat(self, user_message: str, kg_context: str = "", mode: str = "chat") -> str:
        """Non-streaming chat completion against the local loopback server."""
        if not self._ensure_initialized():
            return f"Local model ({self.MODEL}) unreachable at {self.endpoint}. Start llama-swap or switch via 'model openai luna'."

        full_message = f"KG Context:\n{kg_context}\n\nUser Question: {user_message}" if kg_context else user_message
        self.conversation_history.append({"role": "user", "content": full_message})
        if len(self.conversation_history) > 20:
            self.conversation_history = self.conversation_history[-20:]

        req = urllib.request.Request(
            self._chat_url(),
            data=self._build_payload(mode, stream=False),
            headers={"Accept": "application/json", "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with self._open(req) as resp:
                raw = resp.read(2_097_152)
            data = json.loads(raw.decode("utf-8"))
            text = data["choices"][0]["message"].get("content") or ""
            usage = data.get("usage") or {}
            self.total_input_tokens += int(usage.get("prompt_tokens") or 0)
            self.total_output_tokens += int(usage.get("completion_tokens") or 0)
            self.live_verified = True
            self.last_error = None
            self.conversation_history.append({"role": "assistant", "content": text})
            return text
        except Exception as exc:
            self.conversation_history.pop()
            self.last_error = type(exc).__name__
            return f"Local model request failed ({self.endpoint}): {exc}"

    def chat_stream(self, user_message: str, kg_context: str = "", mode: str = "chat") -> Iterator[str]:
        """Yield incremental text tokens from SSE `/v1/chat/completions` (`stream=True`)."""
        if not self._ensure_initialized():
            yield f"Local model ({self.MODEL}) unreachable at {self.endpoint}."
            return

        full_message = f"KG Context:\n{kg_context}\n\nUser Question: {user_message}" if kg_context else user_message
        self.conversation_history.append({"role": "user", "content": full_message})
        if len(self.conversation_history) > 20:
            self.conversation_history = self.conversation_history[-20:]

        req = urllib.request.Request(
            self._chat_url(),
            data=self._build_payload(mode, stream=True),
            headers={"Accept": "text/event-stream", "Content-Type": "application/json"},
            method="POST",
        )
        chunks = []
        try:
            with self._open(req) as resp:
                for raw_line in resp:
                    line = raw_line.decode("utf-8", errors="replace").strip()
                    if not line.startswith("data:"):
                        continue
                    payload_str = line[5:].strip()
                    if payload_str == "[DONE]":
                        break
                    try:
                        event = json.loads(payload_str)
                        delta = event["choices"][0].get("delta", {}).get("content")
                    except (ValueError, KeyError, IndexError, TypeError):
                        continue
                    if delta:
                        chunks.append(delta)
                        yield delta
            full_text = "".join(chunks)
            self.live_verified = True
            self.last_error = None
            self.conversation_history.append({"role": "assistant", "content": full_text})
        except Exception as exc:
            self.conversation_history.pop()
            self.last_error = type(exc).__name__
            yield f"\n[Local stream error: {exc}]"

    def clear_history(self):
        self.conversation_history = []

    def chat_json(
        self,
        prompt: str,
        schema: Dict[str, Any],
        *,
        system_prompt: Optional[str] = None,
        max_tokens: int = 1024,
    ) -> Optional[Dict[str, Any]]:
        """Request strict JSON conforming to `schema` via llama.cpp `response_format`."""
        if not self._ensure_initialized():
            return None
        messages = [
            {
                "role": "system",
                "content": system_prompt or (
                    "Return ONLY a valid JSON object matching the requested schema. "
                    "Do not wrap in markdown fences or include prose."
                ),
            },
            {"role": "user", "content": prompt},
        ]
        payload: Dict[str, Any] = {
            "model": self.MODEL,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": 0.0,
            "stream": False,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "node_ai_schema", "schema": schema},
            },
        }
        req = urllib.request.Request(
            self._chat_url(),
            data=json.dumps(payload, ensure_ascii=True, separators=(",", ":")).encode("utf-8"),
            headers={"Accept": "application/json", "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with self._open(req) as resp:
                raw = resp.read(2_097_152)
            data = json.loads(raw.decode("utf-8"))
            content = (data["choices"][0]["message"].get("content") or "").strip()
            usage = data.get("usage") or {}
            self.total_input_tokens += int(usage.get("prompt_tokens") or 0)
            self.total_output_tokens += int(usage.get("completion_tokens") or 0)
            self.live_verified = True
            self.last_error = None
            return self._parse_json_object(content)
        except Exception as exc:
            self.last_error = type(exc).__name__
            return None

    @staticmethod
    def _parse_json_object(text: str) -> Optional[Dict[str, Any]]:
        cleaned = (text or "").strip()
        if cleaned.startswith("```"):
            lines = cleaned.splitlines()
            if len(lines) >= 3:
                cleaned = "\n".join(lines[1:-1]).strip()
        try:
            parsed = json.loads(cleaned)
            return parsed if isinstance(parsed, dict) else None
        except ValueError:
            start = cleaned.find("{")
            end = cleaned.rfind("}")
            if start >= 0 and end > start:
                try:
                    parsed = json.loads(cleaned[start : end + 1])
                    return parsed if isinstance(parsed, dict) else None
                except ValueError:
                    return None
            return None

    def chat_agentic(self, question: str, db_conn, db_path, *, max_rounds: int = 6) -> str:
        """Offline multi-hop read-only KG exploration via OpenAI-compatible Chat Completions tools (--jinja)."""
        from repl.utils.kg_tools import RESPONSES_KG_TOOLS, execute_readonly_kg_tool

        if not self._ensure_initialized():
            return f"Local model ({self.MODEL}) unreachable at {self.endpoint}. Start llama-swap or switch to 'model openai luna'."

        chat_tools = [
            {
                "type": "function",
                "function": {
                    "name": t["name"],
                    "description": t["description"],
                    "parameters": t["parameters"],
                },
            }
            for t in RESPONSES_KG_TOOLS
        ]
        messages: list[Dict[str, Any]] = [
            {
                "role": "system",
                "content": (
                    f"You are {self.MODEL} running locally inside Node AI V2. "
                    "Use the read-only KG tools (`kg_query`, `kg_neighbors`, `kg_path`, `kg_stats`) "
                    "to inspect real graph nodes and relationships before answering. Cite node IDs."
                ),
            },
            {"role": "user", "content": question},
        ]
        try:
            for _ in range(max(1, min(int(max_rounds), 8))):
                payload: Dict[str, Any] = {
                    "model": self.MODEL,
                    "messages": messages,
                    "tools": chat_tools,
                    "tool_choice": "auto",
                    "max_tokens": self.MAX_TOKENS,
                    "temperature": 0.1,
                    "stream": False,
                }
                req = urllib.request.Request(
                    self._chat_url(),
                    data=json.dumps(payload, ensure_ascii=True, separators=(",", ":")).encode("utf-8"),
                    headers={"Accept": "application/json", "Content-Type": "application/json"},
                    method="POST",
                )
                with self._open(req) as resp:
                    raw = resp.read(2_097_152)
                data = json.loads(raw.decode("utf-8"))
                usage = data.get("usage") or {}
                self.total_input_tokens += int(usage.get("prompt_tokens") or 0)
                self.total_output_tokens += int(usage.get("completion_tokens") or 0)
                self.live_verified = True
                self.last_error = None

                msg = data["choices"][0]["message"]
                tool_calls = msg.get("tool_calls") or []
                if not tool_calls:
                    return str(msg.get("content") or "(No content returned by local model.)")

                messages.append({
                    "role": "assistant",
                    "content": msg.get("content") or "",
                    "tool_calls": tool_calls,
                })
                for call in tool_calls:
                    call_id = str(call.get("id") or "call_0")
                    fn = call.get("function") or {}
                    fn_name = str(fn.get("name") or "")
                    raw_args = fn.get("arguments") or "{}"
                    try:
                        parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
                    except (ValueError, TypeError):
                        parsed_args = {}
                    out_json = execute_readonly_kg_tool(fn_name, parsed_args, db_conn, db_path)
                    messages.append({
                        "role": "tool",
                        "tool_call_id": call_id,
                        "name": fn_name,
                        "content": out_json,
                    })
            return "Reached maximum local read-only KG tool rounds without a final summary."
        except Exception as exc:
            self.last_error = type(exc).__name__
            return f"Local agentic request failed ({self.endpoint}): {exc}"

    def get_usage_stats(self) -> Dict[str, Any]:
        return {
            "provider": self.PROVIDER,
            "model": self.MODEL,
            "endpoint": self.endpoint,
            "input_tokens": self.total_input_tokens,
            "output_tokens": self.total_output_tokens,
            "total_tokens": self.total_input_tokens + self.total_output_tokens,
            "turns": len(self.conversation_history) // 2,
            "estimated_cost_usd": 0.0,
            "live_verified": self.live_verified,
        }
