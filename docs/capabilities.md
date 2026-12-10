# Node AI capability ledger

All 45 current REPL handlers are listed (44 Stage 1 plus the Stage 2 workspace adapter). `working` means source/fixture coverage, not qualification of every backend or input. `conditional` requires the indicated dependencies or further tests. Historical results are in [the Stage 1 receipt](stage1-receipt.md); the current build gate is in [the owner manual](owner-manual.md).

| Command | Status | Meaning and proof limit |
|---|---|---|
| `workspace` | working | Shared read-only CLI with active graph forwarding, literal queries and offline status. Rejects legacy execution flags. No Stage 2 provider, training or agent execution. |
| `query` | working | Keyword mode qualified across three schemas. TF-IDF requires a compatible stored index; it is lexical, not a learned semantic encoder. |
| `visualize` | conditional | Optional terminal visualization dependencies; no visual qualification in this stage. |
| `visualize_3d` | conditional | Generated HTML/browser path conditional; no browser rendering qualification. |
| `traverse` | working | Baseline source/fixture coverage; scope depends on configured graph and state. |
| `compose` | conditional | Produces an agent configuration; does not execute agents. |
| `pattern` | conditional | Mines and reads patterns in separate interaction state. |
| `path` | working | Baseline source/fixture coverage; scope depends on configured graph and state. |
| `cluster` | unimplemented | Handler is unimplemented. |
| `generate` | conditional | Produces a prompt from source patterns; does not train a model. |
| `learn` | working | Enables command-history tracking; does not train neural weights. |
| `code` | conditional | Legacy StarCoder integration depends on external assets/runtime and has not been qualified. |
| `predict` | conditional | Graph fallback plus isolated interaction history; scores are rankings, not calibrated probabilities. |
| `focus` | working | Baseline source/fixture coverage; scope depends on configured graph and state. |
| `show` | working | Baseline source/fixture coverage; scope depends on configured graph and state. |
| `follow` | working | Baseline source/fixture coverage; scope depends on configured graph and state. |
| `back` | working | Baseline source/fixture coverage; scope depends on configured graph and state. |
| `errors` | conditional | Retained implementation; broad output/error-history behavior has not been qualified. Source graph output collisions are rejected. |
| `replay` | working | Baseline source/fixture coverage; scope depends on configured graph and state. |
| `export` | conditional | Retained implementation; broad output/error-history behavior has not been qualified. Source graph output collisions are rejected. |
| `help` | working | Baseline source/fixture coverage; scope depends on configured graph and state. |
| `capabilities` | conditional | Implemented surface; optional dependencies, provider or interaction require separate qualification. |
| `cap` | conditional | Implemented surface; optional dependencies, provider or interaction require separate qualification. |
| `stats` | working | Baseline source/fixture coverage; scope depends on configured graph and state. |
| `list_kgs` | working | Baseline source/fixture coverage; scope depends on configured graph and state. |
| `use` | working | Baseline source/fixture coverage; scope depends on configured graph and state. |
| `current_kg` | working | Baseline source/fixture coverage; scope depends on configured graph and state. |
| `explore` | working | Baseline source/fixture coverage; scope depends on configured graph and state. |
| `chat` | conditional | Shares the tested Haiku client; interactive multi-turn behavior has offline-only coverage. |
| `ask` | conditional | Direct Haiku and synthetic cited KG answer live-tested; private data excluded. |
| `codegen` | conditional | Shares the tested Haiku client; generated code is not automatically executed or verified. |
| `viz3d` | conditional | Visualization generation with optional provider explanation; browser rendering not qualified. |
| `haiku_stats` | conditional | Implemented surface; optional dependencies, provider or interaction require separate qualification. |
| `auth` | conditional | Credential setup/status. Anthropic live-tested; Google/OAuth not qualified. |
| `model` | conditional | Implemented surface; optional dependencies, provider or interaction require separate qualification. |
| `run` | conditional | Explicit local shell execution/mode switch; not a sandboxed agent tool interface. |
| `start` | conditional | Implemented surface; optional dependencies, provider or interaction require separate qualification. |
| `collab` | conditional | Fixed Claude/Gemini planning rounds; no general tool delegation. Gemini not live-qualified. |
| `interviews` | conditional | Implemented surface; optional dependencies, provider or interaction require separate qualification. |
| `plans` | conditional | Implemented surface; optional dependencies, provider or interaction require separate qualification. |
| `mcp` | unimplemented | Transport calls explicitly report unimplemented and executed=false; configured tool lists are not runtime discovery. |
| `benchmark` | conditional | Performance values require a named runtime, graph and measured run; legacy benchmark harness remains conditional. |
| `clear` | conditional | Retained implementation; broad output/error-history behavior has not been qualified. Source graph output collisions are rejected. |
| `exit` | working | Baseline source/fixture coverage; scope depends on configured graph and state. |
| `EOF` | working | Baseline source/fixture coverage; scope depends on configured graph and state. |

Related modern provider surface: `node-ai providers status` performs offline configuration inspection, and `node-ai providers generate` performs one explicit, bounded, non-streaming request to an authenticated loopback OpenAI-compatible endpoint. Prompts use stdin/files; remote endpoints and redirects are refused. Gate B0 exposed two failures. The clarified Gate B1 automated 4/4; manual review accepted one exact extraction, classification, and abstention case but rejected cited RAG output for uncited duplicate claims. No routing or default model is qualified. See the [local text-generation manual](providers/LOCAL-TEXT-GENERATION.md).

Related modern surfaces: `node-ai codex` exposes `status`, `query`, `show`, `ask`, `sources`, `conflicts`, `coverage`, `indexes`, `visualize`, `publish`, `rollback`, and `update`. Its deterministic read-only core is tested. The `visualize` action exposes topology-ranked 2D overviews, aggregate clusters, exact centered 2D neighborhoods, and strictly bounded 3D neighborhoods through a renderer-neutral contract. The offline G6 and Three.js packages provide search, filters, evidence inspection, deterministic layouts, mobile touch controls, and non-spatial fallbacks. Automated desktop/mobile Chromium checks pass; native Android Chrome accepted 2D Gate V1 and the 3D Phase 1B.2B gate. Publication locks both the semantic logical digest and exact candidate file SHA-256; rollback remains file-digest locked. The accepted database is durable at the default KG-root path. Phase 1B.3A established the `exact+field-aware-fts5-bm25+bounded-graph-1hop/v2` frozen lexical baseline across 28 operator-intent and four no-evidence queries. The published Phase 1B.3B database adds deterministic normalized-term and case-insensitive lookup indexes, preserves every frozen result, and passes the device contract at 35.981 ms candidate mean and 36.642 ms post-publication default-resolution mean. Dense/reranked retrieval, generated answers, and automatic updates remain separately gated. See the [complete `codex.db` manual](codex-db/USER-MANUAL.md).

`tools/agent_orchestrator.py` simulates execution; it is not a qualified real-tool agent laboratory. The legacy `semantic` query flag refers to TF-IDF, not trained encoder inference.
The offline `node-ai-evidence-answer-v1` contract validates bounded claim objects and supplied citation IDs, then renders citation markers deterministically; it does not prove entailment. The [natural-language command router](providers/NATURAL-LANGUAGE-COMMAND-ROUTER.md) exposes all 25 argparse routes through a generated registry and validates typed proposals, effects, and mobile-safe 3D limits. Its [execution-free evaluator](providers/ROUTER-EVALUATION.md) adds a 12-case calibration plus locked 36-case holdout, hash-bound profile identities, semantic argument scoring, early stopping, and latency/token metrics. [Inference profiles](providers/INFERENCE-PROFILES.md) preserve separate structured, grounded, planning, creative, and chat behavior instead of applying one deterministic generation mode globally. No live router collection, `nai>` connection, or real handler execution exists. OpenRouter has configuration detection only; no adapter or request is implemented.

The engineering workflow adds `impact`, `bridges`, interactive context controls, and resumable plan and design builds. See the [engineering workflow manual and evaluation receipts](engineering-workflows.md).
