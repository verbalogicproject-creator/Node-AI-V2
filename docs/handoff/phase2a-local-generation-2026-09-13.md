# Phase 2A local generation candidate — 2026-09-13

## Scope completed

Node AI now has immutable provider-neutral message/request and normalized result contracts, plus a stdlib local OpenAI-compatible adapter. The CLI exposes `providers status` and `providers generate`; prompts enter through stdin or UTF-8 files. The adapter is loopback-only, bearer-key-file authenticated, non-streaming, redirect-refusing, bounded, and secret-redacting.

The frozen Gate B0 fixture and runner are tracked. The owner started the hardened native Termux Qwen3.5 2B OpenCL server. Four approved synthetic requests ran sequentially with temperature 0, 45-second per-request timeout, and 448 combined maximum output tokens.

## Evidence

- Focused canonical suite: 61 passed before documentation updates.
- Fixture SHA-256: `5f2d29ffceb26905cfb50077488ee7a4185b02b33cbd3e72bb580b3879835cd9`.
- Model SHA-256: `0af96165ea615bea39a04118d63f0b6d35908aea850ee4a51aa6151d851b8b35`.
- Loader SHA-256: `6800f89fe8cc9813526aca5159cf5a4a7b53787093e65c1bb656ed4e96690e79`.
- Raw receipt: `/tmp/node-ai-qwen35-2b-gate-b0.json`.
- Reported usage: 307 input, 90 output, 397 total tokens.
- Latency: 2,898.558 ms mean, 5,788.517 ms maximum across four requests.

The automatic result was 3/4. Exact JSON failed because the model retained the phrase `Project Orion` rather than the expected entity value `Orion`. Manual review found that the cited response appended an unwarranted `INSUFFICIENT_EVIDENCE` after a correct cited answer, so only classification and strict abstention were clean passes. Model routing/default suitability is not established.

## Manual pause

The transport increment is implemented, but it has not been checkpointed. Before another live run, obtain approval for a v2 fixture/evaluator and a new request/token budget. Before committing this phase, run the complete offline suite, the staged-index guard, inspect the exact staged diff, and obtain the owner's checkpoint approval. Streaming, active cancellation, remote adapters, retries/fallback, structured-output enforcement, tool calls, routing, and sustained performance/thermal qualification remain later work.
