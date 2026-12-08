# Local text generation

Status: the provider-neutral request/result contract and authenticated loopback adapter are implemented. Offline transport tests pass. The first Qwen3.5 2B Gate B0 run is **not qualified**; its adverse output is retained rather than tuned away.

## Ownership and boundary

Native Termux owns `llama-server`, model loading, GPU/OpenCL selection, process lifecycle, and the bearer-key file. Node AI coordinates from Ubuntu/PRoot through an explicitly requested OpenAI-compatible loopback endpoint. Node AI does not start, restart, stop, or replace the native server.

The current adapter supports one non-streaming local request. Callers can attach the bounded provider-neutral [structured-output contract](STRUCTURED-OUTPUT.md), which the local adapter maps to llama.cpp request-time JSON Schema, from Python or from the CLI via `providers generate --response-schema SCHEMA.json`; response conformance remains the caller's responsibility either way. Remote providers are a separate surface reached through `--provider` and documented in [remote provider adapters](REMOTE-PROVIDER-ADAPTERS.md); they refuse structured output. Streaming, cancellation during an in-flight `urllib` call, native tool calls, retries, automatic fallback, routing, and model promotion remain unimplemented.

## Configure

The server must bind to loopback; a bearer token is no longer mandatory (Cycle 2 Phase 4 --
`--api-key-file` is optional, since llama-swap and the RAG stack issue no token at all and never
checked one). The hardened owner loader documented here still uses one, and that path remains
fully supported unchanged. See [`LOCAL-ENDPOINT.md`](LOCAL-ENDPOINT.md) for the keyless path and
why the loopback-only endpoint check, not key presence, is what actually keeps this from ever
reaching a remote provider. The hardened owner loader currently uses:

- endpoint `http://127.0.0.1:8157`
- model alias `qwen3.5-2b`
- 8192-token server context with one slot
- local-origin CORS without credentials, no Web UI, no slots endpoint
- 120-second server timeout
- API key file mode `0600`

Set client configuration without placing the token value in shell history:

```sh
export NODE_AI_LOCAL_URL=http://127.0.0.1:8157
export NODE_AI_LOCAL_MODEL=qwen3.5-2b
export NODE_AI_LOCAL_API_KEY_FILE=/data/data/com.termux/files/home/llama.cpp/.text-generator-api-key
```

`providers status` validates configuration without a network request and never claims authentication:

```sh
.venv/bin/node-ai providers status --json
```

A valid local record reports `transport: loopback-http`, `configured: true`, `valid: true`, `stage2_execution_available: true`, `authentication_verified: false`, and `live_request_succeeded: null`. The last two fields remain false/null because status does not contact the server.

## Generate

Read prompt content from stdin:

```sh
printf '%s\n' 'Return exactly OK.' | .venv/bin/node-ai providers generate --max-output-tokens 32 --temperature 0 --json
```

Or use UTF-8 files for user and system messages:

```sh
.venv/bin/node-ai providers generate \
  --input /tmp/prompt.txt \
  --system-input /tmp/system.txt \
  --model qwen3.5-2b \
  --endpoint http://127.0.0.1:8157 \
  --api-key-file /data/data/com.termux/files/home/llama.cpp/.text-generator-api-key \
  --max-output-tokens 256 \
  --temperature 0 \
  --timeout-seconds 45 \
  --json
```

Prompt text is deliberately excluded from command-line arguments. Inputs are limited to 32 messages and 32,768 combined characters. Model names are limited to 128 characters. Output is limited to 1–2,048 requested tokens, response bodies to 1 MiB, temperature to 0–2, and client timeouts to 1–120 seconds.

The result schema is `node-ai-generation-result-v1`:

```json
{
  "provider": "local-openai",
  "model": "qwen3.5-2b",
  "text": "...",
  "finish_reason": "stop",
  "usage": {
    "input_tokens": 0,
    "output_tokens": 0,
    "total_tokens": 0
  },
  "latency_ms": 0.0,
  "endpoint": "http://127.0.0.1:8157",
  "schema_version": "node-ai-generation-result-v1"
}
```

Usage values are `null` when the server omits or malforms them. The adapter never includes the bearer token, request headers, provider response body, or upstream diagnostic text in public errors.

## Security behavior

The adapter accepts only credential-free `http` URLs whose host is `127.0.0.1`, `localhost`, or `::1`. It rejects HTTPS, remote hosts, URL user information, queries, fragments, unsafe key files, redirects, oversized responses, and malformed JSON. It maps common failures to stable codes:

- `PROVIDER_NOT_CONFIGURED`, `PROVIDER_ENDPOINT_INVALID`, `PROVIDER_ENDPOINT_REFUSED`
- `PROVIDER_KEY_UNAVAILABLE`, `PROVIDER_KEY_UNSAFE`
- `PROVIDER_BAD_REQUEST`, `PROVIDER_AUTH_FAILED`, `PROVIDER_RATE_LIMITED`, `PROVIDER_HTTP_ERROR`
- `PROVIDER_TIMEOUT`, `PROVIDER_UNAVAILABLE`
- `PROVIDER_RESPONSE_TOO_LARGE`, `PROVIDER_MALFORMED_RESPONSE`
- `INVALID_GENERATION_REQUEST`, `GENERATION_INPUT_UNAVAILABLE`

The native loader's 401, 404, CORS, and authenticated marker checks are server evidence. Node AI's offline suite independently checks request bounds, loopback refusal, redirect policy, key-file safety, secret redaction, error mapping, response limits, configuration inspection, and stdin CLI flow.

## Frozen Gate B0

The tracked fixture is [`local-generation-gate-v1.json`](local-generation-gate-v1.json), SHA-256 `5f2d29ffceb26905cfb50077488ee7a4185b02b33cbd3e72bb580b3879835cd9`. It fixes four sequential synthetic tasks at temperature 0, 45 seconds each, and a combined maximum output budget of 448 tokens:

1. exact JSON extraction — 96 tokens
2. exact-label classification — 64 tokens
3. cited evidence answer — 192 tokens
4. insufficient-evidence abstention — 96 tokens

Run it only after Gate B approval and after the owner starts the named model in native Termux.
`--api-key-file` is optional (Cycle 2 Phase 4) -- omit it for a keyless endpoint (llama-swap, the
RAG stack, the loader); the hardened owner loader on `:8157` below still needs one:

```sh
.venv/bin/python tools/local_generation_gate.py \
  --endpoint http://127.0.0.1:8157 \
  --api-key-file /data/data/com.termux/files/home/llama.cpp/.text-generator-api-key \
  --model qwen3.5-2b \
  --model-file /data/data/com.termux/files/home/models/Qwen3.5-2B-UD-Q4_K_XL.gguf \
  --loader-file /data/data/com.termux/files/home/llama.cpp/text-generator.sh \
  --output /tmp/node-ai-qwen35-2b-gate-b0.json
```

The 2026-09-13 run used model SHA-256 `0af96165ea615bea39a04118d63f0b6d35908aea850ee4a51aa6151d851b8b35` and loader SHA-256 `6800f89fe8cc9813526aca5159cf5a4a7b53787093e65c1bb656ed4e96690e79`. It consumed 307 input, 90 output, and 397 total reported tokens. Mean request latency was 2,898.558 ms; maximum was 5,788.517 ms. These four requests are a functional check, not a sustained performance or thermal benchmark.

Automated scoring passed three cases and failed exact JSON extraction because the model returned `"Project Orion"` instead of the frozen `"Orion"`. Manual review downgraded the cited answer as well: it correctly cited both evidence items, then contradicted itself by appending `INSUFFICIENT_EVIDENCE`. The effective result is two clean passes out of four. Qwen3.5 2B is therefore **not qualified for routing or default generation** from this receipt. The raw normalized receipt remains at `/tmp/node-ai-qwen35-2b-gate-b0.json`.

Before another live cohort, strengthen the cited-answer evaluator to reject contradictory abstention and create a separately versioned fixture. Do not alter this v1 fixture or overwrite its failed receipt.

## Gate B1 result

Gate B1 preserves v1 and uses the separately frozen [`local-generation-gate-v2.json`](local-generation-gate-v2.json), SHA-256 `20dd0d594c73f1cd452d59f50bf7d931748efb193b3992cd9288524f2a8f8a07`. The extraction case now defines `project_code` normalization explicitly. The cited-answer evaluator requires the evidence markers and rejects `INSUFFICIENT_EVIDENCE` when the supplied evidence is sufficient. The same four-request sequence, temperature, timeout, synthetic-data classification, and 448-token combined output ceiling apply.

The approved 2026-09-13 Qwen3.5 2B run passed all four automated rules. It reported 345 input tokens, 123 output tokens, and 468 total tokens. Mean latency was 3,462.419 ms and maximum latency was 9,180.226 ms. The executed runner SHA-256 was `1a4e935ae204ad7ec4009570bf7d69d28d07f8b40877aa73dd9d4ca0a64cc85e`; receipt SHA-256 is `5d5d7be3d40b86bcfd19918a401e79feda55ef557f18fb9aa0f787084eea441e`. The raw receipt remains at `/tmp/node-ai-qwen35-2b-gate-b1.json`.

Manual review accepted the exact extraction, classification, and abstention outputs for these individual synthetic cases. The cited answer contained the right facts and citations but first stated the facts in an uncited sentence, then repeated them with citations. It therefore fails the stricter requirement that every factual claim carry evidence. This run does not qualify cited RAG generation, broad reliability, or a routing default.

The recommended next design is a structured evidence-answer contract: the model returns a support status and a list of `{text, citations}` claims; Node AI validates every citation ID against the supplied evidence and renders the final cited prose deterministically. This is more reliable than trying to prove citation coverage with substring rules. It requires a separately approved implementation and live gate.

## Gate B1 — lfm2-8b-a1b-moe (2026-09-16)

The owner started `lfm2-8b-a1b-moe` (LFM2-8B-A1B-Q4_0.gguf, OpenCL, loader port `:8152`,
keyless) and authorized this run against the same frozen `local-generation-gate-v2.json`,
SHA-256 `20dd0d594c73f1cd452d59f50bf7d931748efb193b3992cd9288524f2a8f8a07`. Model SHA-256
`63cd0f1be2f595293550d8dd5772782f211964d2979ad6113d7d32adafa9f785`; launcher (`llm-loader.sh`)
SHA-256 `b9827b715d8516d85574d93c4ea683a59afefd601350c41231daa1365bfd986f`. `tools/local_generation_gate.py`'s
`--api-key-file` was made optional in the same commit as this run, mirroring Cycle 2 Phase 4's
keyless relaxation -- the loader issues no bearer token, so the flag was previously an
unnecessary blocker for exactly this endpoint.

**All four automated rules passed.** 345 input tokens, 87 output tokens, 432 total. Mean latency
4,086.701 ms; maximum 6,802.144 ms -- the maximum is noticeably lower than Qwen3.5 2B's own Gate
B1 run (max 9,180.226 ms; mean was comparable at 3,462.419 ms) despite being nominally an 8B
model, consistent with the A1B MoE architecture activating a small parameter subset per token.
Receipt SHA-256 `5413c3985a01966f7b0255fe1af3a1dce63144972634c5554008e0f80ab0e6fe`; raw receipt at
`/tmp/node-ai-lfm2-8b-a1b-moe-gate-b1.json`.

Manual review found no issues at all, unlike Qwen3.5 2B's own passing B1 run: the extraction was
exact pretty-printed JSON with no extra text, the classification was the bare label, the cited
answer split cleanly into two separately-cited sentences with no uncited restatement (the exact
failure mode that kept Qwen3.5 2B from qualifying cited generation), and the abstention was the
bare `INSUFFICIENT_EVIDENCE` string with no self-contradiction (the exact failure mode that
failed the original Gate B0 run). This is the strongest single-run result either model has
produced on this fixture.

This still proves only what the fixture proves: four bounded synthetic tasks, not broad
reliability, sustained thermal behavior, or a routing default -- and it says nothing about
`lfm2-8b-a1b-moe`'s separately measured, and separately poor, router-proposal calibration (see
`docs/providers/ROUTER-EVALUATION.md`'s "First live calibration result"): clean cited-answer
generation on a fixed synthetic task and reliably recognizing when a natural-language request is
too ambiguous to act on are different skills, and this model does not do both well.

## Planned providers and command intelligence

OpenRouter is included in offline provider configuration detection through `OPENROUTER_API_KEY`; no OpenRouter adapter, authentication check, model selection, or request exists yet. The [structured evidence-answer contract](STRUCTURED-EVIDENCE-ANSWERS.md) and [natural-language command-router design](NATURAL-LANGUAGE-COMMAND-ROUTER.md) define the next integration boundaries.
