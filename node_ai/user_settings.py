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
    # Core Agent & Session
    "default_model": "openai:gpt-6-luna",      # Persisted startup model
    "default_kg": "",                          # "" = catalog default, or stem/filename
    "os_effort": "low",                        # none | low | medium | high | xhigh
    "os_max_rounds": 8,                        # 4 | 8 | 12
    "stream_responses": True,                  # Live SSE streaming
    "show_thinking": False,                    # Show dim reasoning_content for NVIDIA thinking models
    "tier3_policy": "prompt",                  # prompt (safe [y/N]) | dry_run (preview only)
    # OpenAI Responses API & Context
    "show_cache_telemetry": True,              # Show | Cache: XX% in turn footer
    "prompt_cache_retention": "default",       # default | in_memory | 24h
    "compact_threshold": 0,                    # 0 (manual /compact) | 40000 | 60000 | 100000
    "background_mode": False,                  # False = SSE stream | True = background: true polling
    "cross_stage_cache": True,                 # Chain previous_response_id Stage 1 -> Stage 2
    # Retrieval & Local GPU
    "rerank_url": "",                          # e.g. http://127.0.0.1:8090 for bge-reranker-v2
    "retrieval_top_k": 10,                     # 6 | 10 | 15
    # Workflows (/plan & /design defaults)
    "design_interviewer_model": "gpt-6-luna",
    "design_interviewer_effort": "xhigh",
    "design_planner_model": "gpt-6.1-terra",
    "design_planner_effort": "high",
    "design_builder_model": "gpt-6-luna",
    "design_builder_effort": "medium",
}

_LEGACY_KEY_MAP = {
    "design_background_mode": "background_mode",
    "design_cross_stage_cache": "cross_stage_cache",
}


def settings_path(state_root: str | Path | None = None) -> Path:
    base = Path(state_root).expanduser().resolve() if state_root else default_state_dir()
    target = base / "settings.json"
    assert_safe_state_target(target, [])
    return target


def load_settings(state_root: str | Path | None = None) -> Dict[str, Any]:
    """Load persisted settings merged cleanly over DEFAULT_SETTINGS (with legacy key migration)."""
    merged = dict(DEFAULT_SETTINGS)
    path = settings_path(state_root)
    if not path.is_file():
        return merged
    try:
        raw = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        if isinstance(raw, dict):
            for legacy_k, new_k in _LEGACY_KEY_MAP.items():
                if legacy_k in raw and new_k not in raw:
                    merged[new_k] = raw[legacy_k]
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
    for legacy_k, new_k in _LEGACY_KEY_MAP.items():
        if legacy_k in settings and new_k not in settings:
            clean[new_k] = settings[legacy_k]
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


def parse_setting_value(key: str, raw_value: str) -> Any:
    """Coerce a CLI string value for `/settings set <key> <value>` into the expected type."""
    canonical = _LEGACY_KEY_MAP.get(key, key)
    if canonical not in DEFAULT_SETTINGS:
        raise KeyError(f"Unknown setting '{key}'.")
    default = DEFAULT_SETTINGS[canonical]
    val = raw_value.strip()
    if isinstance(default, bool):
        low = val.lower()
        if low in {"1", "true", "on", "yes"}:
            return True
        if low in {"0", "false", "off", "no"}:
            return False
        raise ValueError(f"Expected boolean (on/off/true/false) for '{canonical}'.")
    if isinstance(default, int):
        if val.lower() in {"off", "none"}:
            return 0
        return int(val)
    if canonical == "tier3_policy":
        low = val.lower()
        if low not in {"prompt", "dry_run"}:
            raise ValueError("tier3_policy must be 'prompt' or 'dry_run'.")
        return low
    if canonical == "os_effort":
        low = val.lower()
        if low not in {"none", "low", "medium", "high", "xhigh"}:
            raise ValueError("os_effort must be none|low|medium|high|xhigh.")
        return low
    if canonical == "prompt_cache_retention":
        low = val.lower()
        if low not in {"default", "in_memory", "24h"}:
            raise ValueError("prompt_cache_retention must be default|in_memory|24h.")
        return low
    if canonical in {"rerank_url", "default_kg"} and val.lower() in {"off", "none", "default"}:
        return ""
    return val


def apply_settings_to_runtime(
    settings: Dict[str, Any],
    *,
    repl: Any = None,
    apply_startup_targets: bool = False,
) -> None:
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

    top_k = max(3, min(30, int(settings.get("retrieval_top_k") or 10)))
    os.environ["NODE_AI_RETRIEVAL_TOP_K"] = str(top_k)

    if repl is not None:
        repl._user_settings = dict(settings)
        repl._os_effort = str(settings.get("os_effort") or "low")
        repl._os_max_rounds = max(1, min(12, int(settings.get("os_max_rounds") or 8)))
        repl._tier3_policy = str(settings.get("tier3_policy") or "prompt")
        repl._show_thinking = bool(settings.get("show_thinking", False))
        if hasattr(repl, "stream_responses"):
            repl.stream_responses = bool(settings.get("stream_responses", True))
        if getattr(repl, "_os_session", None) is not None:
            repl._os_session.tool_reasoning_effort = repl._os_effort
            repl._os_session.max_rounds = repl._os_max_rounds
            repl._os_session.show_thinking = repl._show_thinking

        if apply_startup_targets:
            def_model = str(settings.get("default_model") or "").strip()
            if def_model and def_model != "openai:gpt-6-luna":
                try:
                    from node_ai.model_resolver import apply_model_selection
                    apply_model_selection(repl, def_model)
                except Exception:
                    pass
            def_kg = str(settings.get("default_kg") or "").strip()
            if def_kg and not os.environ.get("NLKE_NODE_AI_DB") and hasattr(repl, "do_use"):
                try:
                    repl.do_use(def_kg)
                except Exception:
                    pass
