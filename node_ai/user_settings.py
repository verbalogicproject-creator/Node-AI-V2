"""Persistent user settings store (`state_dir/settings.json`) for Node-AI-V2.

Strict safety invariants:
- Stored strictly under `state_dir/settings.json` (checked via `assert_safe_state_target`).
- Never reads or modifies `.env` or any source KG `.db` file.
- Applies live settings cleanly to runtime env vars and the active REPL session.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, Optional

from node_ai_runtime import state_dir as default_state_dir
from repl.state_safety import assert_safe_state_target

DEFAULT_SETTINGS: Dict[str, Any] = {
    "show_cache_telemetry": True,
    "prompt_cache_retention": "default",       # default | in_memory | 24h
    "compact_threshold": 0,                    # 0 (manual /compact) | 40000 | 60000 | 100000
    "design_background_mode": False,           # False = SSE stream | True = background: true polling
    "design_cross_stage_cache": True,          # Chain previous_response_id across Stage 1 -> Stage 2
    "os_effort": "low",                        # none | low | medium | high
    "stream_responses": True,
    "design_interviewer_model": "gpt-6-luna",
    "design_interviewer_effort": "xhigh",
    "design_planner_model": "gpt-6.1-terra",
    "design_planner_effort": "high",
    "design_builder_model": "gpt-6-luna",
    "design_builder_effort": "medium",
    "rerank_url": "",                          # e.g. http://127.0.0.1:8090 for bge-reranker-v2
}


def settings_path(state_root: str | Path | None = None) -> Path:
    base = Path(state_root).expanduser().resolve() if state_root else default_state_dir()
    target = base / "settings.json"
    assert_safe_state_target(target, [])
    return target


def load_settings(state_root: str | Path | None = None) -> Dict[str, Any]:
    """Load persisted settings merged cleanly over DEFAULT_SETTINGS."""
    merged = dict(DEFAULT_SETTINGS)
    path = settings_path(state_root)
    if not path.is_file():
        return merged
    try:
        raw = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        if isinstance(raw, dict):
            for k in DEFAULT_SETTINGS:
                if k in raw:
                    merged[k] = raw[k]
    except Exception:
        pass
    return merged


def save_settings(settings: Dict[str, Any], state_root: str | Path | None = None) -> Path:
    """Persist settings atomically as UTF-8 JSON inside `state_dir/settings.json`."""
    path = settings_path(state_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    clean = dict(DEFAULT_SETTINGS)
    for k in DEFAULT_SETTINGS:
        if k in settings:
            clean[k] = settings[k]
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(clean, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)
    return path


def reset_settings(state_root: str | Path | None = None) -> Dict[str, Any]:
    fresh = dict(DEFAULT_SETTINGS)
    save_settings(fresh, state_root=state_root)
    return fresh


def apply_settings_to_runtime(settings: Dict[str, Any], *, repl: Any = None) -> None:
    """Sync active user settings to process env vars and REPL session state."""
    retention = str(settings.get("prompt_cache_retention") or "default").strip()
    if retention and retention != "default":
        os.environ["NODE_AI_PROMPT_CACHE_RETENTION"] = retention
    else:
        os.environ.pop("NODE_AI_PROMPT_CACHE_RETENTION", None)

    thresh = int(settings.get("compact_threshold") or 0)
    if thresh >= 4096:
        os.environ["NODE_AI_COMPACT_THRESHOLD"] = str(thresh)
    else:
        os.environ.pop("NODE_AI_COMPACT_THRESHOLD", None)

    rerank_url = str(settings.get("rerank_url") or "").strip()
    if rerank_url:
        os.environ["NODE_AI_RERANK_URL"] = rerank_url
    else:
        os.environ.pop("NODE_AI_RERANK_URL", None)

    if repl is not None:
        repl._user_settings = dict(settings)
        repl._os_effort = str(settings.get("os_effort") or "low")
        if hasattr(repl, "stream_responses"):
            repl.stream_responses = bool(settings.get("stream_responses", True))
        if getattr(repl, "_os_session", None) is not None:
            repl._os_session.tool_reasoning_effort = repl._os_effort
