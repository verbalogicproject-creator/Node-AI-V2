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
import time
from typing import Any, Callable, Dict, Iterator, List, Optional
import urllib.request

from rich.console import Console

from node_ai.contracts import ServiceError
from node_ai.providers import common

ORIGIN = "https://api.openai.com"
CHAT_COMPLETIONS_URL = ORIGIN + "/v1/chat/completions"
RESPONSES_URL = ORIGIN + "/v1/responses"

VALID_REASONING_EFFORTS = ("none", "minimal", "low", "medium", "high", "xhigh", "max")

OPENAI_MODEL_ALIASES = {
    "luna": "gpt-6-luna",
    "gpt-6-luna": "gpt-6-luna",
    "astra": "gpt-6-astra",
    "gpt-6-astra": "gpt-6-astra",
    "terra": "gpt-6.1-terra",
    "gpt-6.1-terra": "gpt-6.1-terra",
    "terra-5.6": "gpt-5.6-terra",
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
        self.total_cached_tokens = 0
        self.last_input_tokens = 0
        self.last_cached_tokens = 0
        self._initialized = False
        self._silent = silent
        self._api_key: Optional[str] = None
        self._opener = opener
        self.api_mode = os.environ.get("NODE_AI_OPENAI_API_MODE", "chat").strip().lower()
        if self.api_mode not in ("chat", "responses"):
            self.api_mode = "chat"
        self.last_response_id: Optional[str] = None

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

    def _build_payload(self, mode: str, *, stream: bool = False) -> bytes:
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
        if stream:
            payload["stream"] = True
            payload["stream_options"] = {"include_usage": True}
        # OpenAI reasoning models reject sampling parameters like temperature
        # whenever reasoning_effort is active (anything other than "none").
        return json.dumps(payload, ensure_ascii=True, separators=(",", ":")).encode("utf-8")

    def _build_responses_payload(
        self,
        input_data: Any,
        *,
        mode: str = "chat",
        instructions_override: Optional[str] = None,
        tools: Optional[List[Dict[str, Any]]] = None,
        previous_response_id: Optional[str] = None,
        text_format: Optional[Dict[str, Any]] = None,
        prompt_cache_key: Optional[str] = None,
        prompt_cache_retention: Optional[str] = None,
        context_management: Optional[List[Dict[str, Any]]] = None,
        background: bool = False,
        stream: bool = False,
    ) -> bytes:
        payload: Dict[str, Any] = {
            "model": self.MODEL,
            "instructions": instructions_override if instructions_override is not None else self.get_system_prompt(mode),
            "input": input_data,
            "max_output_tokens": self.MAX_TOKENS,
        }
        if self.reasoning_effort != "none":
            payload["reasoning"] = {"effort": self.reasoning_effort}
        if tools:
            payload["tools"] = tools
        if previous_response_id:
            payload["previous_response_id"] = previous_response_id
        if text_format:
            payload["text"] = {"format": text_format}
        if prompt_cache_key:
            payload["prompt_cache_key"] = prompt_cache_key
        retention = prompt_cache_retention or os.environ.get("NODE_AI_PROMPT_CACHE_RETENTION", "").strip()
        if retention:
            payload["prompt_cache_retention"] = retention
        cm = context_management
        if cm is None:
            raw_thresh = os.environ.get("NODE_AI_COMPACT_THRESHOLD", "").strip()
            if raw_thresh.isdigit() and int(raw_thresh) >= 4096:
                cm = [{"type": "compaction", "compact_threshold": int(raw_thresh)}]
        if cm:
            payload["context_management"] = cm
        if background:
            payload["background"] = True
            payload["store"] = True
        elif stream:
            payload["stream"] = True
        return json.dumps(payload, ensure_ascii=True, separators=(",", ":")).encode("utf-8")

    def _record_responses_usage(self, data: Dict[str, Any]) -> None:
        usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
        in_tok = usage.get("input_tokens")
        out_tok = usage.get("output_tokens")
        details = usage.get("output_tokens_details")
        reason_tok = details.get("reasoning_tokens") if isinstance(details, dict) else None
        in_details = usage.get("input_tokens_details")
        cached_tok = in_details.get("cached_tokens") if isinstance(in_details, dict) else None
        if type(in_tok) is int and in_tok >= 0:
            self.total_input_tokens += in_tok
            self.last_input_tokens = in_tok
        if type(out_tok) is int and out_tok >= 0:
            self.total_output_tokens += out_tok
        if type(reason_tok) is int and reason_tok >= 0:
            self.total_reasoning_tokens += reason_tok
        if type(cached_tok) is int and cached_tok >= 0:
            self.total_cached_tokens += cached_tok
            self.last_cached_tokens = cached_tok
        else:
            self.last_cached_tokens = 0

    @staticmethod
    def _extract_responses_output(data: Dict[str, Any]) -> tuple[str, List[Dict[str, Any]]]:
        text_parts: List[str] = []
        tool_calls: List[Dict[str, Any]] = []
        if isinstance(data.get("output_text"), str) and data["output_text"]:
            text_parts.append(data["output_text"])
        for item in data.get("output") or []:
            if not isinstance(item, dict):
                continue
            item_type = item.get("type")
            if item_type == "function_call":
                tool_calls.append(item)
            elif item_type == "message" and not text_parts:
                for content in item.get("content") or []:
                    if isinstance(content, dict) and isinstance(content.get("text"), str):
                        text_parts.append(content["text"])
        return "".join(text_parts), tool_calls

    def chat_responses(self, user_message: str, kg_context: str = "", mode: str = "chat") -> str:
        """Send one turn via OpenAI Responses API (`/v1/responses`) with reasoning effort & state chaining."""
        self._ensure_initialized()
        if not self.api_available or not self._api_key:
            return f"OpenAI ({self.MODEL}) setup failed: {self.last_error}. Run --doctor for diagnostics."

        full_message = f"KG Context:\n{kg_context}\n\nUser Question: {user_message}" if kg_context else user_message
        try:
            common.assert_exact_origin(RESPONSES_URL, ORIGIN)
            body = self._build_responses_payload(
                full_message, mode=mode, previous_response_id=self.last_response_id
            )
            result = common.execute_request(
                RESPONSES_URL,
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
            text, _ = self._extract_responses_output(data)
            self._record_responses_usage(data)
            if isinstance(data.get("id"), str):
                self.last_response_id = data["id"]
            self.conversation_history.append({"role": "user", "content": full_message})
            self.conversation_history.append({"role": "assistant", "content": text})
            if len(self.conversation_history) > 20:
                self.conversation_history = self.conversation_history[-20:]
            self.live_verified = True
            self.last_error = None
            return text
        except ServiceError as exc:
            self.last_error = _ERROR_CODE_CATEGORY.get(exc.code, "provider_failed")
            return f"OpenAI ({self.MODEL}) request failed: {self.last_error}."
        except Exception:
            self.last_error = "provider_failed"
            return f"OpenAI ({self.MODEL}) request failed: {self.last_error}."

    def chat_responses_stream(
        self,
        user_message: str,
        *,
        instructions: Optional[str] = None,
        text_format: Optional[Dict[str, Any]] = None,
        previous_response_id: Optional[str] = None,
        prompt_cache_key: Optional[str] = None,
        on_token: Optional[Any] = None,
    ) -> str:
        """Stream `/v1/responses` over SSE with optional `previous_response_id`, `json_schema`, and `prompt_cache_key`."""
        self._ensure_initialized()
        if not self.api_available or not self._api_key:
            return f"OpenAI ({self.MODEL}) setup failed: {self.last_error}. Run --doctor for diagnostics."

        try:
            common.assert_exact_origin(RESPONSES_URL, ORIGIN)
            body = self._build_responses_payload(
                user_message,
                instructions_override=instructions,
                previous_response_id=previous_response_id,
                text_format=text_format,
                prompt_cache_key=prompt_cache_key,
                stream=True,
            )
            req = urllib.request.Request(
                RESPONSES_URL,
                data=body,
                headers={
                    "Accept": "text/event-stream",
                    "Authorization": "Bearer " + self._api_key,
                    "Content-Type": "application/json",
                },
                method="POST",
            )
            opener = self._opener or common.default_opener()
            chunks: List[str] = []
            resp_id: Optional[str] = None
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
                    etype = event.get("type", "")
                    if etype == "response.output_text.delta":
                        delta = str(event.get("delta") or "")
                        if delta:
                            chunks.append(delta)
                            if on_token is not None:
                                on_token(delta)
                    elif etype in {"response.created", "response.completed"}:
                        r_obj = event.get("response") or {}
                        if isinstance(r_obj.get("id"), str):
                            resp_id = r_obj["id"]
                        if etype == "response.completed":
                            self._record_responses_usage(r_obj)
                            if not chunks:
                                fallback_text, _ = self._extract_responses_output(r_obj)
                                if fallback_text:
                                    chunks.append(fallback_text)
                                    if on_token is not None:
                                        on_token(fallback_text)
            if resp_id:
                self.last_response_id = resp_id
            text = "".join(chunks)
            self.live_verified = True
            self.last_error = None
            return text or "(No text returned by Responses API.)"
        except ServiceError as exc:
            self.last_error = _ERROR_CODE_CATEGORY.get(exc.code, "provider_failed")
            return f"OpenAI ({self.MODEL}) request failed: {self.last_error}."
        except Exception as exc:
            self.last_error = "network_failed" if "timed out" in str(exc).lower() else "provider_failed"
            return f"OpenAI ({self.MODEL}) request failed: {self.last_error}."

    def compact_response(self, previous_response_id: Optional[str] = None) -> Dict[str, Any]:
        """Call `POST /v1/responses/compact` to compact server-side conversation state cleanly."""
        self._ensure_initialized()
        if not self.api_available or not self._api_key:
            return {"ok": False, "error": f"OpenAI ({self.MODEL}) not configured ({self.last_error})."}
        target_id = previous_response_id or self.last_response_id
        if not target_id:
            return {"ok": False, "error": "No active Responses API chain to compact yet."}
        compact_url = RESPONSES_URL + "/compact"
        try:
            common.assert_exact_origin(compact_url, ORIGIN)
            body = json.dumps(
                {"model": self.MODEL, "previous_response_id": target_id},
                ensure_ascii=True,
                separators=(",", ":"),
            ).encode("utf-8")
            result = common.execute_request(
                compact_url,
                headers={
                    "Accept": "application/json",
                    "Authorization": "Bearer " + self._api_key,
                    "Content-Type": "application/json",
                },
                body=body,
                timeout_seconds=min(self.TIMEOUT_SECONDS, 90.0),
                status_code_map=_STATUS_CODE_MAP,
                opener=self._opener,
            )
            data = json.loads(result.raw.decode("utf-8"))
            new_id = data.get("id") if isinstance(data.get("id"), str) else target_id
            self.last_response_id = new_id
            self._record_responses_usage(data)
            return {"ok": True, "response_id": new_id, "usage": data.get("usage") or {}}
        except ServiceError as exc:
            self.last_error = _ERROR_CODE_CATEGORY.get(exc.code, "provider_failed")
            return {"ok": False, "error": f"Compaction failed: {self.last_error}."}
        except Exception as exc:
            return {"ok": False, "error": f"Compaction failed: {exc}"}

    def chat_responses_background(
        self,
        user_message: str,
        *,
        instructions: Optional[str] = None,
        previous_response_id: Optional[str] = None,
        prompt_cache_key: Optional[str] = None,
        poll_interval: float = 2.0,
        max_wait_seconds: float = 600.0,
        on_status: Optional[Callable[[str, float], None]] = None,
    ) -> str:
        """Submit `/v1/responses` with `background: true` and poll `GET /v1/responses/{id}` until complete."""
        self._ensure_initialized()
        if not self.api_available or not self._api_key:
            return f"OpenAI ({self.MODEL}) setup failed: {self.last_error}. Run --doctor for diagnostics."

        headers = {
            "Accept": "application/json",
            "Authorization": "Bearer " + self._api_key,
            "Content-Type": "application/json",
        }
        resp_id: Optional[str] = None
        started = time.monotonic()
        try:
            common.assert_exact_origin(RESPONSES_URL, ORIGIN)
            body = self._build_responses_payload(
                user_message,
                instructions_override=instructions,
                previous_response_id=previous_response_id,
                prompt_cache_key=prompt_cache_key,
                background=True,
                stream=False,
            )
            submit = common.execute_request(
                RESPONSES_URL,
                headers=headers,
                body=body,
                timeout_seconds=60.0,
                status_code_map=_STATUS_CODE_MAP,
                opener=self._opener,
            )
            data = json.loads(submit.raw.decode("utf-8"))
            resp_id = data.get("id") if isinstance(data.get("id"), str) else None
            status = str(data.get("status") or "queued")
            if on_status is not None:
                on_status(status, 0.0)

            opener = self._opener or common.default_opener()
            while resp_id and status in {"queued", "in_progress"}:
                elapsed = time.monotonic() - started
                if elapsed >= max_wait_seconds:
                    self.last_error = "network_failed"
                    return f"OpenAI ({self.MODEL}) request failed: network_failed (background timeout after {int(elapsed)}s)."
                if poll_interval > 0:
                    time.sleep(poll_interval)
                poll_url = f"{RESPONSES_URL}/{resp_id}"
                common.assert_exact_origin(poll_url, ORIGIN)
                req = urllib.request.Request(poll_url, headers=headers, method="GET")
                with opener.open(req, timeout=30.0) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                status = str(data.get("status") or "in_progress")
                if on_status is not None:
                    on_status(status, time.monotonic() - started)

            if status != "completed":
                self.last_error = "provider_failed"
                return f"OpenAI ({self.MODEL}) request failed: background status={status}."

            text, _ = self._extract_responses_output(data)
            self._record_responses_usage(data)
            if resp_id:
                self.last_response_id = resp_id
            self.live_verified = True
            self.last_error = None
            return text or "(No text returned by Background Responses API.)"
        except KeyboardInterrupt:
            if resp_id:
                try:
                    cancel_url = f"{RESPONSES_URL}/{resp_id}/cancel"
                    common.assert_exact_origin(cancel_url, ORIGIN)
                    common.execute_request(
                        cancel_url, headers=headers, body=b"{}", timeout_seconds=10.0,
                        status_code_map=_STATUS_CODE_MAP, opener=self._opener,
                    )
                except Exception:
                    pass
            raise
        except ServiceError as exc:
            self.last_error = _ERROR_CODE_CATEGORY.get(exc.code, "provider_failed")
            return f"OpenAI ({self.MODEL}) request failed: {self.last_error}."
        except Exception:
            self.last_error = "provider_failed"
            return f"OpenAI ({self.MODEL}) request failed: {self.last_error}."

    def chat_agentic(self, question: str, db_conn, db_path, *, max_rounds: int = 6) -> str:
        """Multi-hop read-only KG reasoning via OpenAI Responses API + active reasoning_effort."""
        from repl.utils.kg_tools import RESPONSES_KG_TOOLS, execute_readonly_kg_tool

        self._ensure_initialized()
        if not self.api_available or not self._api_key:
            return f"OpenAI ({self.MODEL}) setup failed: {self.last_error}. Run --doctor for diagnostics."

        prev_id: Optional[str] = None
        next_input: Any = (
            "Use the provided read-only Knowledge Graph tools (`kg_query`, `kg_neighbors`, `kg_path`, `kg_stats`) "
            "to inspect real graph nodes and relationships before answering. Cite node IDs in your final answer.\n\n"
            f"Question: {question}"
        )
        headers = {
            "Accept": "application/json",
            "Authorization": "Bearer " + self._api_key,
            "Content-Type": "application/json",
        }
        try:
            common.assert_exact_origin(RESPONSES_URL, ORIGIN)
            for _round in range(max(1, min(int(max_rounds), 8))):
                body = self._build_responses_payload(
                    next_input,
                    mode="chat",
                    tools=RESPONSES_KG_TOOLS,
                    previous_response_id=prev_id,
                )
                result = common.execute_request(
                    RESPONSES_URL,
                    headers=headers,
                    body=body,
                    timeout_seconds=self.TIMEOUT_SECONDS,
                    status_code_map=_STATUS_CODE_MAP,
                    opener=self._opener,
                )
                data = json.loads(result.raw.decode("utf-8"))
                self._record_responses_usage(data)
                prev_id = data.get("id") if isinstance(data.get("id"), str) else prev_id
                text, tool_calls = self._extract_responses_output(data)
                self.live_verified = True
                self.last_error = None
                if not tool_calls:
                    return text or "(No text returned by Responses API.)"

                tool_outputs = []
                for call in tool_calls:
                    call_id = str(call.get("call_id") or call.get("id") or "")
                    fn_name = str(call.get("name") or "")
                    raw_args = call.get("arguments") or "{}"
                    try:
                        parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
                    except (ValueError, TypeError):
                        parsed_args = {}
                    output_json = execute_readonly_kg_tool(fn_name, parsed_args, db_conn, db_path)
                    tool_outputs.append({
                        "type": "function_call_output",
                        "call_id": call_id,
                        "output": output_json,
                    })
                next_input = tool_outputs
            return "Reached maximum read-only KG tool rounds without a final summary."
        except ServiceError as exc:
            self.last_error = _ERROR_CODE_CATEGORY.get(exc.code, "provider_failed")
            return f"OpenAI ({self.MODEL}) agentic request failed: {self.last_error}."
        except Exception:
            self.last_error = "provider_failed"
            return f"OpenAI ({self.MODEL}) agentic request failed: {self.last_error}."

    def chat_stream(self, user_message: str, kg_context: str = "", mode: str = "chat") -> Iterator[str]:
        """Yield incremental text tokens via SSE (`stream=True`) over Chat Completions or Responses API."""
        self._ensure_initialized()
        if not self.api_available or not self._api_key:
            yield f"OpenAI ({self.MODEL}) setup failed: {self.last_error}."
            return

        full_message = f"KG Context:\n{kg_context}\n\nUser Question: {user_message}" if kg_context else user_message
        use_responses = self.api_mode == "responses"
        url = RESPONSES_URL if use_responses else CHAT_COMPLETIONS_URL
        common.assert_exact_origin(url, ORIGIN)

        if not use_responses:
            self.conversation_history.append({"role": "user", "content": full_message})
            if len(self.conversation_history) > 20:
                self.conversation_history = self.conversation_history[-20:]
            body = self._build_payload(mode, stream=True)
        else:
            body = self._build_responses_payload(
                full_message, mode=mode, previous_response_id=self.last_response_id, stream=True
            )

        req = urllib.request.Request(
            url,
            data=body,
            headers={
                "Accept": "text/event-stream",
                "Authorization": "Bearer " + self._api_key,
                "Content-Type": "application/json",
            },
            method="POST",
        )
        opener = self._opener or common.default_opener()
        chunks: List[str] = []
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
                    if use_responses:
                        if event.get("type") == "response.output_text.delta" and isinstance(event.get("delta"), str):
                            chunks.append(event["delta"])
                            yield event["delta"]
                        elif event.get("type") == "response.completed" and isinstance(event.get("response"), dict):
                            resp_obj = event["response"]
                            self._record_responses_usage(resp_obj)
                            if isinstance(resp_obj.get("id"), str):
                                self.last_response_id = resp_obj["id"]
                    else:
                        if isinstance(event.get("usage"), dict):
                            u = event["usage"]
                            if type(u.get("prompt_tokens")) is int:
                                self.total_input_tokens += u["prompt_tokens"]
                            if type(u.get("completion_tokens")) is int:
                                self.total_output_tokens += u["completion_tokens"]
                            det = u.get("completion_tokens_details")
                            if isinstance(det, dict) and type(det.get("reasoning_tokens")) is int:
                                self.total_reasoning_tokens += det["reasoning_tokens"]
                        choices = event.get("choices") or []
                        if choices:
                            delta = (choices[0].get("delta") or {}).get("content")
                            if delta:
                                chunks.append(delta)
                                yield delta
            full_text = "".join(chunks)
            if use_responses:
                self.conversation_history.append({"role": "user", "content": full_message})
            self.conversation_history.append({"role": "assistant", "content": full_text})
            self.live_verified = True
            self.last_error = None
        except Exception:
            if not use_responses and self.conversation_history and self.conversation_history[-1]["role"] == "user":
                self.conversation_history.pop()
            self.last_error = "provider_failed"
            yield f"\nOpenAI ({self.MODEL}) stream failed: {self.last_error}."

    def chat(self, user_message: str, kg_context: str = "", mode: str = "chat") -> str:
        """Send message to OpenAI GPT-6-Luna and return the response text."""
        if self.api_mode == "responses":
            return self.chat_responses(user_message, kg_context=kg_context, mode=mode)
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
        """Clear conversation history and Responses API state chain."""
        self.conversation_history = []
        self.last_response_id = None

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

        cache_hit_rate = (
            round(self.total_cached_tokens / self.total_input_tokens, 4)
            if self.total_input_tokens > 0
            else 0.0
        )
        return {
            "provider": self.PROVIDER,
            "model": self.MODEL,
            "reasoning_effort": self.reasoning_effort,
            "input_tokens": self.total_input_tokens,
            "cached_tokens": self.total_cached_tokens,
            "cache_hit_rate": cache_hit_rate,
            "output_tokens": self.total_output_tokens,
            "reasoning_tokens": self.total_reasoning_tokens,
            "total_tokens": self.total_input_tokens + self.total_output_tokens,
            "estimated_cost_usd": estimate,
            "cost_basis": "explicit token rates; not a provider bill" if estimate is not None else "rates not configured",
            "live_verified": self.live_verified,
            "turns": len(self.conversation_history) // 2,
        }
