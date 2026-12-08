# Capability-specific inference profiles

`node_ai/inference_profiles.py` keeps sampling freedom separate from execution authority. The owner or Node AI policy selects a profile and optional values inside its bounds. Model output cannot select or widen its own profile.

| Profile | Output | Tool mode | Default temperature | Allowed temperature | Default/max output tokens |
|---|---|---|---:|---:|---:|
| `router-strict` | strict JSON | proposal only | 0.0 | 0.0–0.2 | 192/256 |
| `extract-structured` | strict JSON | disabled | 0.0 | 0.0–0.3 | 384/512 |
| `answer-grounded` | evidence claims | disabled | 0.1 | 0.0–0.7 | 768/1024 |
| `plan` | free text | proposal only | 0.4 | 0.0–1.2 | 1536/2048 |
| `creative` | free text | disabled | 0.8 | 0.0–2.0 | 1024/2048 |
| `chat` | free text | disabled | 0.4 | 0.0–2.0 | 1024/2048 |

These are bounded starting policies, not universal optimal settings or proof of model quality. Each model/backend combination needs its own calibration. Reasoning modes and provider-specific sampling controls may require later profile extensions.

```python
from node_ai.contracts import GenerationMessage
from node_ai.inference_profiles import resolve_inference_settings

settings = resolve_inference_settings(
    "router-strict",
    temperature=0.1,
    max_output_tokens=128,
    timeout_seconds=30,
)
request = settings.generation_request(
    (GenerationMessage("user", "find caching"),),
    model="qwen3.5-2b",
)
```

`resolve_inference_settings()` returns `node-ai-inference-settings-v1` or fails with:

- `INFERENCE_PROFILE_UNKNOWN` for an unregistered profile
- `INFERENCE_SETTING_INVALID` for a temperature, output limit, or timeout outside policy

The existing generation request still performs its own message, model, token, temperature, and timeout validation. `generation_request()` also accepts an optional, policy-selected `StructuredOutputSpec`; model output cannot select or modify it. The [structured-output manual](STRUCTURED-OUTPUT.md) documents the supported JSON Schema dialect and llama.cpp mapping. This layer does not call a provider, enable tools, or change the current generation defaults.
