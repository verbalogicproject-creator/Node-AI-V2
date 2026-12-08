# Remote provider adapters

Status: five adapters are implemented and offline-tested — NVIDIA, Gemini, Anthropic, OpenAI,
OpenRouter (`node_ai/providers/{nvidia,gemini,anthropic,openai,openrouter}.py`) — and all five
are now wired into `providers status`/`providers generate` via a `--provider` flag. NVIDIA and
Gemini have each been exercised against the real API on the owner's explicit in-the-moment
request (see "Live-call findings" below) — that is not a formal Gate B run. Anthropic, OpenAI,
and OpenRouter have made zero live calls.

## Ownership and boundary

The adapter package itself is new, additive files only: `node_ai/providers/__init__.py`,
`common.py`, and one module per provider, plus
`tests_baseline/test_provider_{common,nvidia,gemini,anthropic,openai,openrouter}.py`.
`contracts.py` and `generation.py` are untouched — those belong to the parallel `router-gbnf`
branch (a sibling worktree at `extra/node-ai-gbnf`, currently adding schema-constrained
generation to the same `GenerationRequest`/`GenerationResult` contract these adapters build on).

`services.py` and `cli.py` **are** touched, narrowly and additively (see "CLI/services wiring"
below) — verified before touching them that `router-gbnf`'s current commit does not modify
either file, so this carries no git-conflict risk with that branch as of 2026-09-13. If
`router-gbnf` merges first and later touches these same two files, reconcile at merge time.

Each adapter maps the same shared, provider-neutral `node_ai.contracts.GenerationRequest`
onto one remote HTTP API and decodes the response into the same
`node_ai.generation.GenerationResult` the local adapter already uses — only the `provider`
field and the wire-mapping differ. No provider SDK is installed; every adapter is
stdlib-`urllib` only, following `generate_local`'s existing pattern.

## Shared design (`common.py`)

- **Transport**: `execute_request()` — injectable `opener` (for offline tests), a
  redirect-refusing handler, a 1 MiB response cap, and a per-provider `status_code_map` so
  each adapter can express which HTTP codes mean what in its own API.
- **Origin allowlist**: `assert_exact_origin()` refuses anything but an exact HTTPS
  scheme+host+port match — no cross-origin retries, no credentials embedded in a URL.
- **Secrets**: `read_env_secret()` reads a value only at call time (never at import or
  construction), from the *same* env-var names `services.provider_status()` already
  presence-checks, and validates it is non-empty, ASCII, and whitespace-free. Presence
  checking and value loading are deliberately two different code paths.
- **Capabilities**: `ProviderCapabilities` — every adapter exposes a `capabilities()` function
  returning one of these, distinguishing *declared* (`streaming_supported`, etc.),
  *configured* (`authentication_configured` — a key is present), *verified*
  (`authentication_verified` — always `False` here; no adapter probes a key), and
  *live-attempted/succeeded* (`live_request_attempted`/`live_request_succeeded` — always
  `False`/`None` from `capabilities()`, which never touches the network).
- **Errors**: the same `ServiceError` code vocabulary `generate_local` already uses —
  `PROVIDER_BAD_REQUEST`, `PROVIDER_AUTH_FAILED`, `PROVIDER_MODEL_NOT_FOUND`,
  `PROVIDER_RATE_LIMITED`, `PROVIDER_TIMEOUT`, `PROVIDER_UNAVAILABLE`,
  `PROVIDER_MALFORMED_RESPONSE`, `PROVIDER_RESPONSE_TOO_LARGE`, `PROVIDER_NOT_CONFIGURED`,
  `PROVIDER_KEY_UNSAFE`, `PROVIDER_ENDPOINT_REFUSED`. No adapter invents a new code; each
  maps its own provider's documented HTTP statuses onto this shared set.

## Configure

Each adapter reads the exact env-var names `services.provider_status()` already
presence-checks — nothing new to configure beyond what `providers status` already reports:

| Provider  | Env vars checked (first configured wins) |
|-----------|-------------------------------------------|
| NVIDIA     | `NVIDIA_API_KEY` |
| Gemini     | `GEMINI_AI_KEY`, `GEMINI_API_KEY`, `GOOGLE_API_KEY` |
| Anthropic  | `ANTHROPIC_API_KEY` |
| OpenAI     | `OPENAI_API_KEY` |
| OpenRouter | `OPENROUTER_API_KEY` |

Note: `services.provider_status()` labels the Gemini row `"google"` (pre-existing, unchanged
here); this adapter's own `provider_id`, its result payload's `"provider"` field, and the
`--provider` CLI flag all use `"gemini"` instead, matching the module name. Two different,
intentional identifiers for the same underlying adapter — see "CLI/services wiring" below.

## Usage

### Python

```python
from node_ai.contracts import GenerationMessage, GenerationRequest
from node_ai.providers import nvidia  # or gemini, anthropic, openai, openrouter

request = GenerationRequest(
    messages=(
        GenerationMessage("system", "Be extremely concise."),
        GenerationMessage("user", "Reply with exactly: OK"),
    ),
    model="meta/llama-3.2-11b-vision-instruct",  # provider-specific model id
    max_output_tokens=16,
    temperature=0.0,
    timeout_seconds=30.0,
)
result = nvidia.generate(request)
print(result.to_dict())
```

`generate()` raises `ServiceError` (never a raw exception) on any failure; `capabilities()`
never touches the network and is safe to call for status reporting.

### CLI

```sh
printf '%s\n' 'Reply with exactly: OK' | .venv/bin/node-ai providers generate \
  --provider gemini --model gemini-3.5-flash \
  --max-output-tokens 256 --temperature 0 --timeout-seconds 30 --json
```

`--provider` defaults to `local` (the existing loopback adapter, unchanged); pass
`nvidia`/`gemini`/`anthropic`/`openai`/`openrouter` to select one of these five instead. See
"CLI/services wiring" below for exactly what changed and what didn't.

## CLI/services wiring

Two small, additive changes to the existing surface — no new files here, and `contracts.py`/
`generation.py` are untouched:

- **`services.py`**: `provider_status()`'s five API-transport rows (`anthropic`, `openai`,
  `openrouter`, `google`, `nvidia`) each gained a `remote_adapter_available` field —
  genuinely verified (an `importlib.import_module` attempt, not a static `True`), distinct
  from `configured` (env var presence) and from `authentication_verified`/
  `live_request_succeeded` (still `False`/`None` — status still makes no live/auth claim). A
  new `generate_remote(provider_id, request)` dispatches to the matching adapter's `generate()`
  by the adapter's own `provider_id` (`nvidia`/`gemini`/`anthropic`/`openai`/`openrouter` — note
  `gemini`, not the status row's `google`) and returns its `.to_dict()`.
- **`cli.py`**: `providers generate` gained `--provider {local,nvidia,gemini,anthropic,openai,
  openrouter}` (default `local`, unchanged behavior when omitted). Selecting a remote provider:
  requires `--model` explicitly (no `NODE_AI_LOCAL_MODEL` fallback, since that env var means
  nothing to a remote provider) and rejects `--endpoint`/`--api-key-file` (those apply only to
  `--provider local`) with `INVALID_ARGUMENT` rather than silently ignoring them.
- Verified live end-to-end through the CLI (not just offline tests): `providers status --json`
  reports `remote_adapter_available: true` for all five once each provider module imports
  cleanly, and `providers generate --provider gemini ...` reached the real Gemini API (see
  "Live-call findings" below) — this is what surfaced the `gemini.py` bug fixed there.

### Structured output is refused, not dropped

Added when this branch merged with `router-gbnf`, which introduced
`GenerationRequest.structured_output`. These adapters were written before that field existed and
would otherwise have accepted a request carrying a schema spec and silently ignored it, returning
unconstrained text to a caller who believed a schema was enforced. Neither branch could see this
alone — the gap only exists once both are on `main`.

No adapter maps the contract onto its provider's native schema format (OpenAI `response_format`,
Anthropic tool schemas, Gemini `responseSchema`), so both layers refuse using the existing
`INVALID_ARGUMENT` code rather than inventing a new one:

- `cli.py` rejects `--response-schema` with a non-local `--provider` on the argument combination
  alone, before the schema file or the prompt is read.
- `services.generate_remote()` re-checks `request.structured_output is not None`, so a direct
  Python caller that bypasses the CLI meets the same boundary.

Implementing real per-provider schema support would need a live Gate B run per provider to verify
each wire format, and is deliberately out of scope here.
- Offline tests: `tests_baseline/test_workspace.py` gained 8 tests covering
  `remote_adapter_available` reporting, `generate_remote`'s dispatch/unknown-provider/
  real-not-configured-error paths, and the CLI's `--provider` flag threading, endpoint-flag
  rejection, and required-model check — all via mocking each adapter's `generate()`, never
  touching a real socket.

## Per-provider notes

### NVIDIA — `node_ai/providers/nvidia.py`

- Endpoint: `https://integrate.api.nvidia.com/v1/chat/completions` — OpenAI-compatible Chat
  Completions, the closest of the five to `generate_local`'s own shape.
- Auth: `Authorization: Bearer <key>` header.
- Quirk (documented behavior, not copied code — reference:
  `/root/multi-app/providers/nvidia.js` and `effort.js`, live-tested there previously):
  reasoning-capable free models emit `reasoning_content` before `content`, so a tight
  `max_output_tokens` can let reasoning consume the whole budget and leave `text` empty. This
  adapter decodes that as a valid, non-error result rather than retrying or padding tokens.
- Structured output and tool calling are declared `unsupported` — the free endpoint has no
  schema-constrained decoding, and the shared contract doesn't carry tool/schema fields yet.

### Gemini — `node_ai/providers/gemini.py`

- Endpoint: `https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent`
  — the model is part of the URL path (percent-encoded before insertion, so an unexpected
  model string can't corrupt the path).
- Auth: `x-goog-api-key` **header** — confirmed live via the Gemini API reference
  (`gemini-api-reference/index.md#authentication`, accessed 2026-09-13 through the
  `gemini-api-docs-mcp` server); not a URL query parameter, so there is no credential to redact
  from a logged URL.
- `GenerationMessage` role `"system"` has no slot in Gemini's `contents[]`; all system-role
  messages are joined (blank-line separated) into one top-level `systemInstruction`. Role
  `"assistant"` maps to Gemini's `"model"` content role.
- A response with **no** `candidates` array means, per Gemini's own documented contract,
  something was wrong with the prompt (see `promptFeedback.blockReason`) — a safety-blocked
  prompt, not a malformed response. This adapter decodes that as a valid result with empty
  `text` and the block reason in `finish_reason`.
- A candidate can also come back with `"content": {}` — present, but with **no** `parts` key
  at all — when thinking consumes the whole `max_output_tokens` budget (verified live, see
  "Live-call findings" below). This was originally mishandled as `PROVIDER_MALFORMED_RESPONSE`
  until the live smoke test caught it; fixed to decode as the same valid, empty-text result as
  the no-candidates case, matching NVIDIA's reasoning-budget quirk.
- Sources (accessed 2026-09-13, `gemini-api-docs-mcp`):
  `gemini-api-reference/generate-content.md` (`Content`, `GenerationConfig`,
  `GenerateContentResponse`, `UsageMetadata`, `Candidate`, `FinishReason`),
  `gemini-api-guides/generate-content/api-errors.md` (HTTP error codes and error-body shape).

### Anthropic — `node_ai/providers/anthropic.py`

- Endpoint: `https://api.anthropic.com/v1/messages`.
- Auth: `x-api-key` header plus a required, pinned `anthropic-version: 2023-06-01` header
  (dated version scheme).
- The system prompt is a top-level `system` string field, not a message in the `messages`
  array (confirmed live: "System instructions normally live in the top-level system field,
  ahead of every message in the conversation" — `mid-conversation-system-messages`, accessed
  2026-09-13). All system-role messages are joined into that one field.
- Response text is `content`, an array of typed blocks (`{"type": "text", "text": ...}` for
  plain replies). A response made only of non-text blocks (e.g. `tool_use`) decodes as a
  valid, empty-text result.
- Anthropic's `usage` object reports only `input_tokens`/`output_tokens` — `total_tokens` is
  derived as their sum to satisfy the shared usage-accounting contract.
- Sources (accessed 2026-09-13, `anthropicDocs` MCP): `docs/en/api/errors` (HTTP status
  codes, error-body shape), `docs/en/build-with-claude/handling-stop-reasons` (`stop_reason`
  values and example response shape), `docs/en/build-with-claude/mid-conversation-system-messages`
  (top-level `system` field).

### OpenAI — `node_ai/providers/openai.py`

- Endpoint: `https://api.openai.com/v1/chat/completions` — Chat Completions, not the newer
  Responses API; out of scope for this checkpoint's text-only contract per the approved plan.
- Auth: `Authorization: Bearer <key>` header.
- Uses `max_completion_tokens`, **not** `max_tokens` — the live OpenAPI reference documents
  `max_tokens` as "deprecated in favor of max_completion_tokens, and is not compatible with
  o-series models" (accessed 2026-09-13, `openaiDeveloperDocs` MCP,
  `api/reference/resources/chat/subresources/completions/methods/create`).
- `GenerationMessage` role `"system"` is mapped to `"developer"` on the wire — the current
  default request example in OpenAI's own docs uses `"role": "developer"` for the leading
  instruction message; `"system"` is a legacy alias. `"user"`/`"assistant"` pass through
  unchanged.
- A response whose `message.content` is `null` (a tool-call-only turn) decodes as a valid,
  empty-text result.
- Sources (accessed 2026-09-13, `openaiDeveloperDocs` MCP):
  `GET /v1/chat/completions` OpenAPI operation (`createChatCompletion`, request/response
  examples), `api/docs/guides/error-codes` (HTTP status table).

### OpenRouter — `node_ai/providers/openrouter.py`

- Endpoint: `https://openrouter.ai/api/v1/chat/completions` — OpenAI-compatible Chat
  Completions, closest of the five to `nvidia.py`'s shape. No reference implementation exists
  anywhere in this estate (verified: no hits in `/root/multi-app` or this worktree) and no MCP
  doc server exists for OpenRouter, so every fact here came from fetching OpenRouter's own
  live API reference directly (its docs page embeds the full OpenAPI schema as JSON; the
  visible page text alone wasn't enough to confirm exact field names).
- Auth: `Authorization: Bearer <key>` header — confirmed via OpenRouter's own declared
  security scheme, `"API key as bearer token in Authorization header"`.
- Request field is `max_tokens` (not `max_completion_tokens`), and the leading instruction
  message keeps role `"system"` directly — OpenRouter's own request example uses
  `"role": "system"`, unlike `openai.py`'s current `"developer"` convention. No role
  remapping is needed here.
- Documents a materially larger status-code surface on this specific endpoint than the other
  four: 400/401/402/403/404/408/413/422/429/500/502/503/524/529. 408 (`Request Timeout`) and
  524 (`Infrastructure Timeout` — an edge-network timeout waiting on a provider) are both
  genuinely documented as timeouts and are mapped to the existing `PROVIDER_TIMEOUT` code.
  402 (insufficient credits), 500, 502, 503, and 529 (`Provider Overloaded`) are left unmapped
  and fall through to the generic `PROVIDER_HTTP_ERROR`.
- Does not send the optional `HTTP-Referer`/`X-Title` attribution headers OpenRouter's
  leaderboard uses — the shared `GenerationRequest` contract has no app-name/URL field to
  source them from honestly, and OpenRouter documents them as optional.
- Sources (accessed 2026-09-13, fetched directly — no MCP server covers OpenRouter):
  `openrouter.ai/docs/api-reference/chat-completion` (embedded OpenAPI operation: request
  schema, response schema, per-status error examples), `openrouter.ai/docs/api-reference/errors`
  (general `ErrorResponse` shape and the base error-code list).

## Shared result schema

Every adapter returns the same `node-ai-generation-result-v1` shape `generate_local` already
produces — only `provider` and, for Anthropic/OpenAI/Gemini, the `endpoint` differ:

```json
{
  "provider": "nvidia",
  "model": "nvidia/nemotron-3.5-lightning-30b-a3b",
  "text": "42",
  "finish_reason": "stop",
  "usage": {
    "input_tokens": 30,
    "output_tokens": 117,
    "total_tokens": 147
  },
  "latency_ms": 19314.122,
  "endpoint": "https://integrate.api.nvidia.com",
  "schema_version": "node-ai-generation-result-v1"
}
```

(This is a real, live NVIDIA response from the smoke test below, not a synthetic example.)

## Error code mapping

Every adapter maps its own provider's documented HTTP status codes onto the shared
vocabulary; a status not explicitly listed falls back to the generic `PROVIDER_HTTP_ERROR`
(from `common.execute_request`'s default), rather than each adapter re-declaring every
possible code:

| HTTP status | NVIDIA | Gemini | Anthropic | OpenAI | OpenRouter |
|---|---|---|---|---|---|
| 400 | `PROVIDER_BAD_REQUEST` | `PROVIDER_BAD_REQUEST` | `PROVIDER_BAD_REQUEST` | `PROVIDER_BAD_REQUEST` | `PROVIDER_BAD_REQUEST` |
| 401 | `PROVIDER_AUTH_FAILED` | *(not used by Gemini)* | `PROVIDER_AUTH_FAILED` | `PROVIDER_AUTH_FAILED` | `PROVIDER_AUTH_FAILED` |
| 403 | `PROVIDER_AUTH_FAILED` | `PROVIDER_AUTH_FAILED` | `PROVIDER_AUTH_FAILED` | `PROVIDER_AUTH_FAILED` | `PROVIDER_AUTH_FAILED` |
| 404 | `PROVIDER_MODEL_NOT_FOUND` | `PROVIDER_MODEL_NOT_FOUND` | `PROVIDER_MODEL_NOT_FOUND` | `PROVIDER_MODEL_NOT_FOUND` | `PROVIDER_MODEL_NOT_FOUND` |
| 408 | *(n/a)* | *(n/a)* | *(n/a)* | *(n/a)* | `PROVIDER_TIMEOUT` |
| 413 | *(n/a)* | *(n/a)* | *(n/a)* | *(n/a)* | `PROVIDER_BAD_REQUEST` |
| 422 | *(n/a)* | *(n/a)* | *(n/a)* | *(n/a)* | `PROVIDER_BAD_REQUEST` |
| 429 | `PROVIDER_RATE_LIMITED` | `PROVIDER_RATE_LIMITED` | `PROVIDER_RATE_LIMITED` | `PROVIDER_RATE_LIMITED` | `PROVIDER_RATE_LIMITED` |
| 524 | *(n/a)* | *(n/a)* | *(n/a)* | *(n/a)* | `PROVIDER_TIMEOUT` |
| other (402/500/502/503/529/…) | generic `PROVIDER_HTTP_ERROR` | generic | generic | generic | generic |

Gemini's own error table documents invalid-API-key failures as HTTP 400 (`INVALID_ARGUMENT`,
reason `API_KEY_INVALID`) rather than 401 — its adapter has no 401 entry for that reason, not
by oversight. OpenRouter is the only one of the five whose docs explicitly describe HTTP-level
timeouts (408 client-facing, 524 edge-to-provider); the other four only ever produce
`PROVIDER_TIMEOUT` from this adapter's own client-side socket timeout, never from a documented
provider status code.

## Live-call findings

All real calls below are small, bounded smoke tests made on the owner's direct, in-the-moment
request — **not** a formal, owner-approved Gate B packet per `sonnet-adapters-context.md`'s
manual-gate policy. Anthropic and OpenAI have made zero live calls.

### NVIDIA

Two real (non-mocked) calls were made through `nvidia.generate()`, on the owner's request for
"a few actual responses just to make sure":

1. `meta/llama-3.2-11b-vision-instruct`, trivial prompt, `max_output_tokens=16` — succeeded,
   returned `"OK"`.
2. `nvidia/nemotron-3.5-lightning-30b-a3b`, trivial prompt, `max_output_tokens=16` — did
   **not** reproduce the documented "empty content" quirk exactly; instead it raised the
   adapter's own `PROVIDER_TIMEOUT` (45 s client timeout) — the model was apparently still
   emitting `reasoning_content` when the timeout fired. This is a related but distinct
   real-world manifestation of the same underlying risk: a tight token budget plus a
   reasoning-capable free model is trouble, whether it surfaces as empty text or a timeout.
3. Same model, a normal budget — succeeded (`"42"`), but took **19,314 ms**. Free-tier NVIDIA
   reasoning models can be slow even for a two-character answer; callers should not assume
   NVIDIA is uniformly fast just because a model is small.

### Gemini

Two real calls were made through the CLI (`providers generate --provider gemini`), which is
also what proved the CLI/services wiring genuinely reaches a real adapter end-to-end:

1. `gemini-3.5-flash`, trivial prompt, `max_output_tokens=16` — first attempt returned
   `PROVIDER_MALFORMED_RESPONSE`. The real response was
   `{"candidates": [{"content": {}, "finishReason": "MAX_TOKENS"}], "usageMetadata": {...,
   "thoughtsTokenCount": 13}}` — thinking consumed the entire 16-token budget, leaving
   `content` present but with no `parts` key. This was a genuine adapter bug (see the Gemini
   per-provider note above for the fix), caught only by live testing — the offline test suite
   had no fixture for this exact shape until this finding produced one.
2. Same model, `max_output_tokens=256` — succeeded (`"OK"`, `finish_reason: "STOP"`), but took
   **18,189 ms** for a 1-token visible answer (`output_tokens: 1`, `total_tokens: 68` — roughly
   60 tokens of invisible thinking). Gemini 3.5 Flash appears to think by default even for a
   trivial prompt at temperature 0, the same "small model, not necessarily fast" lesson NVIDIA
   already taught.

A live call to any of the five providers beyond these smoke tests requires a formal Gate B
packet (exact provider/endpoint/model/commit hash/prompt fixture hash/request count/budgets/
timeout/retry ceiling/cost/credential source/data classification/receipt path/stop
conditions), approved by the owner, per `sonnet-adapters-context.md`.

## Testing

```sh
pytest tests_baseline/test_provider_common.py \
       tests_baseline/test_provider_nvidia.py \
       tests_baseline/test_provider_gemini.py \
       tests_baseline/test_provider_anthropic.py \
       tests_baseline/test_provider_openai.py \
       tests_baseline/test_provider_openrouter.py -v
```

93 provider-adapter tests total (common 23, NVIDIA 15, Gemini 19, Anthropic 18, OpenAI 16,
OpenRouter 22), all offline — every test uses an injectable fake `opener`, never touching a
real socket. Each provider's suite includes a dedicated test that patches `socket.socket` to
raise and then calls `capabilities()`, proving capability inspection makes zero network
contact. Every test that exercises a failure path also asserts the sentinel secret value never
appears in the decoded result or the raised error's string representation. A further 8 tests
in `tests_baseline/test_workspace.py` cover the `services.py`/`cli.py` wiring (see
"CLI/services wiring" above), also all offline via mocked adapter `generate()` calls.

## Explicitly not done here

- **No streaming, tool calling, or structured-output enforcement** — the shared
  `GenerationRequest`/`GenerationResult` contract doesn't carry those fields yet; every
  adapter declares them `unsupported` rather than silently ignoring a caller's expectation.
- **No live calls beyond the NVIDIA and Gemini smoke tests** — Anthropic, OpenAI, and
  OpenRouter remain offline-mocked only; any live call requires a formal, owner-approved
  Gate B packet per `sonnet-adapters-context.md`.
- **No live-auth verification or streaming probe** — `capabilities()` and `provider_status()`
  both still report `authentication_verified: false` and `live_request_succeeded: null`
  unconditionally; nothing in this pass adds a way to actually verify a key without spending a
  real request.
