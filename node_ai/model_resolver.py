"""Universal model alias resolver across OpenAI, NVIDIA NIM, OpenRouter, Local GGUF & Claude."""
from __future__ import annotations

from typing import Any, Optional, Tuple

from repl.assistants.local_assistant import LOCAL_MODEL_ALIASES
from repl.assistants.openai_assistant import OPENAI_MODEL_ALIASES
from repl.assistants.remote_assistant import NVIDIA_MODEL_ALIASES

CLAUDE_MODEL_ALIASES = {
    "haiku": "claude-haiku-4-5-20251001",
    "sonnet": "claude-sonnet-4-20250514",
    "opus": "claude-opus-4-5-20251101",
}


def resolve_model_spec(spec: str) -> Optional[Tuple[str, str]]:
    """Resolve a shorthand alias or `provider:model` spec into `(provider, model_id)`.

    Examples:
        "luna"                -> ("openai", "gpt-6-luna")
        "terra"               -> ("openai", "gpt-6.1-terra")
        "kimi"                -> ("nvidia", "moonshotai/kimi-k3.1-pro")
        "nemotron-super"      -> ("nvidia", "nvidia/nemotron-3.5-super-vl-120b-a12b")
        "minicpm5-15b"        -> ("local", "minicpm5-15b")
        "nvidia:kimi"         -> ("nvidia", "moonshotai/kimi-k3.1-pro")
        "openai:gpt-6-astra"  -> ("openai", "gpt-6-astra")
    """
    raw = (spec or "").strip()
    if not raw:
        return None

    if ":" in raw:
        prov_raw, model_raw = raw.split(":", 1)
        prov = prov_raw.strip().lower()
        val = model_raw.strip()
        if not val:
            return None
        if prov == "openai":
            return ("openai", OPENAI_MODEL_ALIASES.get(val.lower(), val))
        if prov == "nvidia":
            return ("nvidia", NVIDIA_MODEL_ALIASES.get(val.lower(), val))
        if prov == "local":
            return ("local", val)
        if prov == "openrouter":
            return ("openrouter", val)
        if prov == "claude":
            return ("claude", CLAUDE_MODEL_ALIASES.get(val.lower(), val))
        return None

    low = raw.lower()
    if low in OPENAI_MODEL_ALIASES:
        return ("openai", OPENAI_MODEL_ALIASES[low])
    if low in NVIDIA_MODEL_ALIASES:
        return ("nvidia", NVIDIA_MODEL_ALIASES[low])
    if low in LOCAL_MODEL_ALIASES:
        return ("local", low)
    if low in CLAUDE_MODEL_ALIASES:
        return ("claude", CLAUDE_MODEL_ALIASES[low])
    if low.startswith(("gpt-", "o1", "o3", "o4")):
        return ("openai", raw)
    if "/" in raw:
        return ("nvidia", raw)
    return None


def persist_active_model(repl: Any, provider: str, model_id: str) -> None:
    """Persist `default_model` to `state_dir/settings.json` so model selection survives restarts."""
    try:
        from node_ai.user_settings import load_settings, save_settings
        state_root = getattr(getattr(repl, "config", None), "state_dir", None)
        settings = load_settings(state_root)
        settings["default_model"] = f"{provider}:{model_id}"
        save_settings(settings, state_root=state_root)
        if hasattr(repl, "_user_settings") and isinstance(repl._user_settings, dict):
            repl._user_settings["default_model"] = settings["default_model"]
    except Exception:
        pass


def apply_model_selection(repl: Any, spec: str, *, persist: bool = False) -> Optional[Tuple[str, str]]:
    """Switch `repl.llm` to the provider+model resolved from `spec`. Returns `(provider, model)` or None."""
    resolved = resolve_model_spec(spec)
    if resolved is None:
        return None
    provider, model_id = resolved

    if provider == "openai" and hasattr(repl, "openai") and repl.openai is not None:
        new_model = repl.openai.set_model(model_id)
        repl.llm = repl.openai
    elif provider == "nvidia" and hasattr(repl, "nvidia") and repl.nvidia is not None:
        new_model = repl.nvidia.set_model(model_id)
        repl.llm = repl.nvidia
    elif provider == "openrouter" and hasattr(repl, "openrouter") and repl.openrouter is not None:
        new_model = repl.openrouter.set_model(model_id)
        repl.llm = repl.openrouter
    elif provider == "local" and hasattr(repl, "local_llm") and repl.local_llm is not None:
        new_model = repl.local_llm.set_model(model_id)
        repl.llm = repl.local_llm
    elif provider == "claude" and hasattr(repl, "haiku") and repl.haiku is not None:
        repl.haiku.MODEL = model_id
        new_model = model_id
        repl.llm = repl.haiku
    else:
        return None

    if getattr(repl, "multi_ai_planner", None) is not None:
        repl.multi_ai_planner.claude = repl.llm
    if hasattr(repl, "_os_session"):
        repl._os_session = None
    if persist:
        persist_active_model(repl, provider, new_model)
    return (provider, new_model)
