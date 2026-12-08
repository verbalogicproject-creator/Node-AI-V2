# Phase 2 Gate B1 — Qwen3.5 2B

## Frozen execution

The owner approved a second four-request Qwen3.5 2B cohort after v1 exposed extraction ambiguity and a contradictory cited answer. Gate B1 used fixture SHA-256 `20dd0d594c73f1cd452d59f50bf7d931748efb193b3992cd9288524f2a8f8a07`, runner SHA-256 `1a4e935ae204ad7ec4009570bf7d69d28d07f8b40877aa73dd9d4ca0a64cc85e`, model SHA-256 `0af96165ea615bea39a04118d63f0b6d35908aea850ee4a51aa6151d851b8b35`, and loader SHA-256 `6800f89fe8cc9813526aca5159cf5a4a7b53787093e65c1bb656ed4e96690e79`.

Four synthetic requests ran sequentially at temperature 0, 45-second timeout each, and 448 combined requested output tokens. The receipt reports 345 input, 123 output, and 468 total tokens; 3,462.419 ms mean latency and 9,180.226 ms maximum latency. Receipt: `/tmp/node-ai-qwen35-2b-gate-b1.json`, SHA-256 `5d5d7be3d40b86bcfd19918a401e79feda55ef557f18fb9aa0f787084eea441e`.

## Result and proof limit

All four automated rules passed. Manual review accepted the individual exact JSON extraction, classification, and abstention cases. The cited answer duplicated its factual claims: the first statement lacked citations and the repeated statements carried `[1]` and `[2]`. Cited RAG generation is therefore not accepted. One synthetic success per capability is preliminary evidence, not broad reliability qualification, and Node AI routing/defaults remain unchanged.

## Recommended next boundary

Replace prose substring scoring for evidence answers with a versioned structured claim envelope. Require a support status plus claim records with explicit citation IDs, validate every ID against the evidence pack, reject uncited supported claims, and render prose deterministically. Freeze multiple blind variations before another live request. Streaming, active cancellation, remote providers, fallback/routing, and sustained device profiling remain separate work.

## Verification and pause

Focused offline suite after the v2 evaluator: 31 passed. Run the complete offline suite after these documentation changes. Before any checkpoint, stage only the Gate B1 files, run `tools/checkpoint_guard.py`, inspect the exact staged diff, and obtain owner approval. No third live cohort is authorized by this handoff.
