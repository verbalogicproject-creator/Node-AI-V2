# Node-AI-V2 Reports Index

Comprehensive, code-verified audit and architecture reports for **`D:\RAG-pipeline\Node-AI-V2`** (mirrored to `D:\RAG-pipeline\Node-AI-V2-reports-backup\`).

| # | Report | Focus |
|---|---|---|
| 1 | [01-features-commands-use-cases.md](./01-features-commands-use-cases.md) | Dual-surface architecture, all **46 REPL commands**, all **10 governed Workspace CLI domains**, GPT-6-Luna (`medium`) integration, safety invariants, and **8 end-to-end use cases**. |
| 2 | [02-hidden-and-undocumented-capabilities.md](./02-hidden-and-undocumented-capabilities.md) | Deep audit of hidden/under-wired systems: fail-closed `command_router.py`, 6 `inference_profiles`, `cascade>` mode + ablation engine, `runtime_registry` conflict detector, offline G6/Three.js explorers, 5 stdlib provider adapters, **15-miner hybrid RAG stack**, and 80+ standalone scripts in `tools/`. |
| 3 | [03-local-gguf-model-integration-blueprint.md](./03-local-gguf-model-integration-blueprint.md) | Productive integration blueprint for all **5 verified local GGUF models** (`LFM2.5-8B-A1B-Q8_0`, `Meta-Llama-3.1-8B-Instruct-Q8_0`, `Qwen3.5-4B-UD-Q4_K_XL`, `Qwen2.5-7B-Instruct-1M-Q8_0`, `gemma-4-E4B-it-UD-Q4_K_XL`), VRAM concurrency tiers, copy-paste `llama-server` commands, `llama-swap.yaml`, and Node-AI-V2 wiring. |
| 4 | [04-improvements-modernizations-and-gaps.md](./04-improvements-modernizations-and-gaps.md) | Prioritized **P0–P3** roadmap: Windows `0o600` fix, hardcoded path cleanup, stub completions (`cluster`, `code`, `mcp`), FTS5/`MinerRetriever` RAG wiring, OpenAI Responses API upgrade, streaming SSE, Gemini stdlib migration, and Stage-2 `memory`/`lab`. |
