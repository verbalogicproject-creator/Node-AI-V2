# Report 2 — Hidden, Undocumented & Under-Wired Capabilities in Node-AI-V2

> **Scope**: Deep code audit of `node_ai/` (29 modules), `repl/` (35+ modules), `tools/` (94 Python scripts), and `node_ai/assets/`.
> **Goal**: Surface every working-but-hidden subsystem, partially wired feature, and standalone utility that does not appear in top-level `help` or standard REPL usage.

---

## 1. Executive Summary

Roughly **60% of the engineering power inside `Node-AI-V2` is invisible from the standard `nai>` prompt**. Because the project evolved in three parallel waves (Interactive REPL → 15-Miner Hybrid RAG Toolkit → Governed `node_ai` Phase 1/2 Workspace), several complete, tested production subsystems sit quietly in `node_ai/` and `tools/` waiting to be called directly or wired into the REPL.

We categorize these discoveries into **three tiers**:
1. **Tier A — Fully Built & Tested, Hidden Inside `node_ai/`** (governed engines with full unit tests, not surfaced in standard REPL `help`)
2. **Tier B — Standalone Production Pipelines & Utilities Inside `tools/`** (94 Python scripts, including a 15-miner KG enrichment suite + 5-leg RRF retriever + local streaming RAG engine + 15+ AI engineering calculators/analyzers)
3. **Tier C — Dormant, Partially-Wired, or Easter-Egg Hooks Inside `repl/`**

---

## 2. Tier A — Fully Built Hidden Subsystems in `node_ai/`

### 2.1 Fail-Closed Natural-Language-to-CLI Command Router (`node_ai/command_router.py` + `node_ai/router_evaluation.py`)
- **Size**: **952 lines** across two tested modules (`test_command_router.py`, `test_router_evaluation.py`), plus `tools/router_evaluate.py` and frozen evaluation fixtures under `node_ai/assets/evaluations/` and `docs/providers/command-router-registry-v1.json`.
- **What it actually does**:
  - Dynamically inspects `node_ai/cli.py`'s real `argparse` subparsers to derive a typed `CommandRegistry` of 27 governed commands with explicit effect policies (`read-only`, `local-file-write`, `provider-request`, `database-change`, `source-update`).
  - Generates an exact **JSON Schema (`StructuredOutputSpec`)** constraining a small local LLM to output ONLY valid `invoke`, `clarify`, or `refuse` proposals (`prompt_catalog(command_ids)` + `structured_output(command_ids)`).
  - Enforces fail-closed policy: mutating commands (`codex.publish`, `codex.rollback`, `providers.generate`) can **never** be model-routed, and every proposal is validated before execution.
- **Why it's hidden**: The interactive REPL still uses the older regex/keyword `repl/nl_parser.py` in `default()`, never invoking `command_router.py`.

### 2.2 Policy-Clamped Inference Profiles (`node_ai/inference_profiles.py`)
- **What it actually does**: Defines **6 owner-governed inference profiles** (`router-strict`, `extract-structured`, `answer-grounded`, `plan`, `creative`, `chat`), each with strict min/max temperature bounds, max output token caps, timeout ceilings, output mode (`strict-json`, `evidence-claims`, `free-text`), and tool authority (`disabled`, `proposal-only`).
- **Hidden invariant**: Models cannot override their own profile or sampling bounds — `resolve_inference_settings()` raises `INFERENCE_SETTING_INVALID` on out-of-range overrides.
- **Why it's hidden**: Not exposed as a CLI flag or REPL command yet.

### 2.3 Deterministic Expert Cascade, Ablation Engine & Hidden `cascade>` Mode (`node_ai/cascade.py`, `experts.py`, `research_ledger.py`, `kg_domain_pack.py`, `miner_retrieval.py`)
- **What it actually does**:
  - Implements a multi-stage deterministic retrieval cascade over external evidence ledgers (`research_ledger.py`), external KG domain packs (`kg_domain_pack.py`), and `MinerRetriever` (`miner_retrieval.py`).
  - Supports **zero-I/O execution planning** (`explain`), deterministic **receipt emission** (`run`), and **scientific stage ablation** (`ablate --drop <expert_id>`) to measure the exact marginal value of any expert stage!
  - **Hidden REPL mode**: Typing `run cascade` inside `nai>` switches into a dedicated `cascade>` prompt (`repl/handlers/workspace_cmds.py:13-105`) where bare free-text questions run directly against the bound cascade without `workspace playground run --query` boilerplate, alongside shorthand verbs `experts`, `explain`, `ablate --drop <id> <q>`, `bind <cascade-id>`, and `!<shell_cmd>`.
- **Why it's hidden**: Barely mentioned in standard `help`; `run cascade` is easy to overlook.

### 2.4 Local Model Serving Registry & Cross-Lane Conflict Detector (`node_ai/runtime_registry.py` + `node_ai/local_endpoint.py`)
- **What it actually does**:
  - Declares local loopback serving lanes (`llama-swap`, `rag-stack`, etc.) with `ServingContract` invariants:
    - Detects when `ctx_per_slot < 1024` (because `llama-server` divides `-c` across `-np` slots!).
    - Detects `batch != ubatch` (which causes `llama-server` to silently clamp both down in embed/rerank modes!).
    - Computes SHA-256 drift between declared config files and live files on disk, plus cross-lane port/model collisions.
  - `local_endpoint.py` provides **keyless loopback-only** `/v1/models` liveness probes (`check_reachable`), `/v1/embeddings` (`embed`), and `/v1/rerank` (`rerank`) clients with strict origin checks (`127.0.0.1`/`localhost`/`::1`, `http`-only, no redirects).
- **Why it's hidden**: Accessible via `workspace playground runtime`, but currently declares legacy Termux paths (`/data/data/com.termux/files/home/...`) rather than your Windows models.

### 2.5 Bundled Offline 2D (AntV G6) & 3D (Three.js) Graph Explorers + Digest-Locked Codex Publisher
- **`node_ai/assets/`** ships complete offline JS libraries (no CDN required!):
  - `g6-5.1.1.min.js` + `graph-explorer-v1.js` (interactive 2D overview/cluster/neighborhood explorer with search, deterministic semantic/radial layouts)
  - `three-0.170.0.module.min.js` + `graph-explorer-3d-v1.js` + `graph-spatial-v1.json` (bounded 3D spatial neighborhood explorer, max 160 nodes / 320 edges)
- **`node_ai/codex_publication.py`** implements **atomic, SHA-256 logical-digest + file-digest locked publication and rollback** with receipt emission (`codex publish`, `codex rollback`).
- **`node_ai/evidence_answers.py`** enforces strict citation-backed answer validation (rejecting any claim citing a non-existent evidence ID).

### 2.6 Five Built-In Stdlib Remote Provider Adapters (`node_ai/providers/`)
Beyond OpenAI and Anthropic, `node_ai/providers/` already ships **zero-dependency stdlib HTTPS adapters** for:
- `openai.py` (`api.openai.com/v1/chat/completions`, now with `--reasoning-effort`)
- `anthropic.py` (`api.anthropic.com/v1/messages`)
- `gemini.py` (`generativelanguage.googleapis.com` REST v1beta — no `google-generativeai` SDK needed!)
- `nvidia.py` (`build.nvidia.com` NVIDIA NIM API — works with the `NVIDIA_API_KEY` already in your `.env`!)
- `openrouter.py` (`openrouter.ai/api/v1/chat/completions`)

Invoke any of them immediately:
```powershell
echo "Explain graph centrality" | python node_ai_repl.py providers generate --provider nvidia --model <nim-model>
echo "Explain graph centrality" | python node_ai_repl.py providers generate --provider gemini --model gemini-2.5-flash
```

### 2.7 Strict Freshness-Checking Project Atlas (`tools/atlas_context.py` + `node_ai/cli.py::atlas`)
- Refuses stale architectural context instead of silently serving outdated summaries; supports token-budgeted context packets (`atlas context --intent "..." --budget-tokens 1800`).

---

## 3. Tier B — Hidden Standalone Production Pipelines in `tools/` (94 Scripts)

Only ~11 of the 94 Python files in `tools/` are imported by the REPL or `node_ai/`. The other **80+ scripts** contain major standalone systems:

### 3.1 The 15-Miner KG Enrichment & 5-Leg Hybrid RAG Stack
Built on `tools/base_miner.py` + `tools/universal_graph_adapter.py`, writing precomputed signals into `miner_results.db`:

| Script | Capability |
|---|---|
| `structural_embedding_miner.py` | Computes 50-D structural contextual embeddings per node |
| `node2vec_embedding_miner.py` | Computes 128-D random-walk neighborhood embeddings |
| `topology_miner.py` | Computes 12-D structural metrics (PageRank, gravity wells, bridge weight, tension zones) |
| `community_miner.py` | Louvain community detection across any SQLite KG |
| `cross_kg_bridge_miner.py` | Discovers high-value federation bridge nodes across *N* KGs |
| `anomaly_miner.py` | Universal KG health & structural anomaly diagnostics |
| `graph_motif_miner.py` | Small-subgraph motif/pattern discovery |
| `fts_topic_miner.py` | TF-IDF + co-occurrence topic mining over SQLite FTS5 |
| `semantic_dimension_miner.py` | Computes ~57 named interpretable semantic dimensions per node |
| `embedding_cluster_miner.py` | Cluster, outlier, and near-duplicate discovery over embeddings |
| `code_structure_miner.py` | Domain-specific miner for code KGs |
| `session_entity_miner.py` | Session-window entity co-occurrence & lifecycle mining |
| `usage_pattern_miner.py` | Upgraded interaction-history pattern miner |
| `miner_retriever.py` (1,011L) | **5-leg weighted RRF (k=60) hybrid retriever** fusing BM25 FTS5 + 50-D dense structural + 128-D node2vec + topology metrics + local BGE cross-encoder rerank (`:8144/v1/rerank`), returning deterministic `Evidence` trails |
| `rag_answer.py` (423L) | **Streaming local RAG generator** (`routing`, `answer`, `synthesis` presets) on top of `MinerRetriever` using SSE over stdlib `urllib` |

### 3.2 Interpretable Domain Embedders & Spatial Indexing
- `named_attribute_70d.py` (360L) — 70-dimension interpretable attribute embedder
- `tool_signature_embed_24d.py` (229L) — 24-dimension embedder for `tool` nodes
- `design_token_embed_16d.py` (151L) — 16-dimension embedder for UI `design_token` nodes
- `graph_embedder.py` (334L) — Pure-Python graph embedder
- `kdtree_spatial_index.py` (443L) — KD-Tree nearest-neighbor spatial index for KG embeddings
- `similarity_search_cli.py` (407L) & `embedding_generator_cli.py` (470L)

### 3.3 Codex Knowledge Engineering & Drift-Detection Pipeline (11 Scripts)
- `codex_help_capture.py`, `codex_help_parse.py`, `codex_help_contract.py` (769L), `codex_help_drift.py`, `codex_runtime_capture.py`
- `codex_source_fetch.py`, `codex_source_record.py`, `codex_source_build.py`, `codex_source_contract.py` (538L)
- `codex_db_build.py`, `codex_db_evaluate.py`, `codex_db_performance_gate.py`
- Together these form a **complete lossless CLI/doc capture → drift diff → deterministic SQLite DB build → blind evaluation → performance gate** pipeline.

### 3.4 AI Engineering, Cost, Thinking & Dev-Workflow Analyzers
| Script | Lines | Hidden Capability |
|---|---:|---|
| `thinking_budget_optimizer.py` | 947 | Optimizes extended-thinking token budgets by task complexity |
| `thinking_quality_validator.py` | 753 | Evaluates reasoning output quality & accuracy |
| `thinking_roi_estimator.py` | 742 | Estimates ROI of reasoning depth vs. cost |
| `task_classifier.py` | 963 | Classifies task complexity to recommend thinking effort |
| `cache_roi_calculator.py` | 648 | Calculates prompt caching savings & breakeven points |
| `batch_optimizer.py` | 677 | Optimizes Batch API grouping & cost reduction |
| `cost_analyzer.py` | 777 | Analyzes API cost opportunities |
| `agent_orchestrator.py` | 901 | Multi-agent orchestration prototype |
| `agent_pattern_analyzer.py` | 787 | Analyzes agent architecture patterns |
| `composition_validator.py` | 1,070 | Validates composed agent graphs against constraints |
| `workflow_analyzer.py` | 967 | Multi-step workflow bottleneck analyzer |
| `code_review_generator.py` | 937 | Automated structured code reviewer |
| `refactoring_analyzer.py` | 1,099 | Code complexity & refactoring recommendation engine |
| `tdd_assistant.py` | 959 | Automated TDD test-scaffolding assistant |
| `documentation_auditor.py` / `documentation_generator.py` / `readme_generator_swarm.py` / `doc_tracker_agent.py` | 2,374 total | Documentation auditing, parallel doc generation, and drift tracking |
| `parser_adapters.py` (1,343L) & `universal_parser.py` (1,010L) & `coder_blueprints_parser.py` & `kg_ingestion_tool.py` (899L) | 3,634 total | Multi-format ingestion parsers for turning Markdown/code/wiki-links/JSON into SQLite KGs |
| `checked_patch.py` & `checkpoint_guard.py` & `local_generation_gate.py` & `rerank_gate_dev_split.py` & `evaluate_project_graph.py` | 827 total | Hash-bound Git patch verification, checkpoint guards, and model evaluation gates |
| `ascii_graph_viz.py` | 389 | Terminal ASCII graph visualizer (unused by REPL!) |

---

## 4. Tier C — Dormant & Partially-Wired Hooks Inside `repl/`

1. **Inline Shell Execution (`!<command>`) & Natural-Language Auto-Dispatch (`repl/handlers/dispatch_mixin.py` + `repl/nl_parser.py`)**:
   - In `nai>` or `cascade>`, prefixing any line with `!` runs a shell command (`!dir`, `!git status`, 30s timeout).
   - Typing natural English (e.g., `"find everything about caching"`, `"show me paths from A to B"`, `"how do I use visualize?"`) triggers `NaturalLanguageParser` + `DocumentationSearcher` automatically when no exact command matches.
2. **Interactive Numbered Context Menus (`repl/context_menu_navigator.py`, 542 lines)**:
   - After `explore`, `query`, or `focus`, typing a bare number (`1`, `2`, `3`) selects from an active guided context menu (`self.menu_mode`) without retyping node IDs.
3. **Persistent Interactive Sessions (`--interactive` & `--session-file`)**:
   - Passing `python node_ai_repl.py --interactive` enables `SessionManager` (`repl/session_manager.py`), saving and restoring command counts, focus node, and session state to `state_dir/session.json` across restarts.
4. **Error-ML Recovery Database (`repl/utils/error_logger.py`, 515 lines)**:
   - Every command error writes structured feature vectors and hashes into `error.db` (`error_log`, `error_patterns`, `recovery_strategies`) to suggest past working recoveries via `errors similar`.
5. **Dormant Feature Flags & Stubs**:
   - `REPLConfig.enable_220d_scoring = False` (`repl/config.py:34`) — reserved flag for cross-domain 220-D scoring (`unified_db_path`).
   - `do_code` (`repl/handlers/ml_cmds.py`) — lazy-loads a `StarCoder2REPL` against `~/models/starcoder2-3b.gguf` and a `code_kg/` module (not present on disk, easily re-targetable to local Llama-3.1-8B / Qwen3.5!).
   - `MCPAssistant` (`repl/assistants/mcp.py`) — already reads `~/.node_ai/mcp_servers.json` and defines server metadata for `nlke-unified`, `nlke-ml`, `nlke-intent`; only the stdio/HTTP transport inside `call_tool()` is unimplemented.
   - `do_cluster` (`repl/handlers/graph_cmds.py`) — command registered, waiting on a UMAP/community visualization backend (which `tools/community_miner.py` and `tools/embedding_cluster_miner.py` already compute!).
