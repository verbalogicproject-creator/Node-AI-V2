# Node-AI-V2 — Current State Snapshot (Cold-Start AI/LLM Handoff)

> **Purpose:** Self-contained architectural, operational, safety, and testing handoff so any cold-started AI/LLM or developer can immediately resume work on **Node-AI-V2** without re-discovering the codebase.
> **Snapshot Date:** 2026-12-10
> **Repository Root:** `D:\RAG-pipeline\Node-AI-V2` (branch `master`, head at `30d3ecb` before this snapshot commit)
> **Platform:** Windows 11 · Python 3.14 · SQLite 3.50.4 (FTS5 built-in) · RTX 3060 12 GB

---

## Engineering workflow update

The working tree extends the snapshot baseline with evidence-backed plans, Python and TypeScript impact analysis, context inspection, reviewed cross-KG bridges, and resumable builds. Workspace and graph root options enable two additional read-only MCP tools. The original MCP registry contains five tools. Use the engineering workflow manual for installation, command examples, evaluation receipts, and current limits. [Engineering workflows](docs/engineering-workflows.md)

## 1. Mission & System Overview

**Node-AI-V2** is a **KG-RAG-native AI agent harness** (Antigravity / Claude-Code / Codex style) built around:
1. **Unified Single-Prompt Swiss Minimalist REPL (`node_ai_repl.py`)** — Plain English chats directly with the autonomous OS Harness; `/slash` commands invoke harness controls & workflows; `@node` / `@file` provides fuzzy inline mentions; `!cmd` runs shell commands; `exit` exits immediately.
2. **22-Tool, 3-Tier Permissioned OS Harness (`node_ai/os_harness.py`)** — Works autonomously across **OpenAI `/v1/responses`**, **NVIDIA NIM**, **OpenRouter**, and **Local RTX 3060 GGUF (`--jinja`)**.
3. **Structured 3-Stage Planning & Scaffolding Pipelines**:
   - **`/plan <goal>`** — Universal Antigravity/Claude-Code Plan Mode on **any active KG + Atlas workspace context** (4-Q A/B/C/D structured cards → KG-grounded implementation plan → 22-tool build).
   - **`/design <idea>`** — Frontend-design specialist preset auto-grounded in `frontend_design_kg_v2.db` (`design_brief_pack`) + automatic `frontend_gate_check` anti-slop audit.
4. **Categorized Persistent `/settings` Control Center** — Stored atomically in `state_dir/settings.json` (19 keys across 4 categories), with automatic model & effort persistence and an **always-visible active model badge** in the left prompt, right badge, and pinned bottom toolbar.
5. **Read-Only KG-RAG & Governed Memory** — Isolated SQLite FTS5 BM25 index (`state_dir/indexes/`), intent-adaptive type boosting, RRF dense fusion (`qwen3-embed`), optional local cross-encoder reranking (`bge-reranker-v2`), and SQLite WAL episodic memory with anti-convergence governance (`state_dir/memory.db`).

---

## 2. Hard Workspace & Safety Boundaries

| Boundary | Exact Path / Rule |
|---|---|
| **Active Repo (Edit Here Only)** | `D:\RAG-pipeline\Node-AI-V2` |
| **Legacy Source (NEVER TOUCH)** | `D:\RAG-pipeline\graph\reasoning-graph\systems\eco-system\extra\node-ai` |
| **Runtime State Directory** | `C:\Users\eyaln\.local\state\node-ai\` (`settings.json`, `built_kgs/`, `indexes/`, `memory.db`, `interviews/`, `plans/`, `visualizations/`, `proposals/`) |
| **Source KGs (STRICTLY READ-ONLY)** | Opened exclusively via `?mode=ro` (`repl/graph_access.py`). Never write to any `.db` outside `state_dir/`. |
| **Frontend Skill Corpus (READ-ONLY)** | `D:\fronend-design\` (`impeccable-main`, `taste-skill-main`, `ui-ux-pro-max-skill-main`) |
| **Local GGUF Models** | `D:\RAG-pipeline\models\` |
| **Secrets** | `.env` is strictly gitignored and never read/written by tools (`FORBIDDEN_BASENAMES = {".env"}`, `FORBIDDEN_EXTENSIONS = {".db", ".sqlite", ".sqlite3"}`). |
| **Generated Scaffolds** | `scaffold_*/` and `node_modules/` are gitignored (e.g., user's `scaffold_dev_blog_portfolio_...`). |

---

## 3. Architecture & Module Map

```text
D:\RAG-pipeline\Node-AI-V2\
├── node_ai_repl.py                  # Entry point facade (<= 175 lines invariant)
├── node_ai_runtime.py               # PROJECT_ROOT & state_dir() resolution
├── llama-swap.yaml                  # RTX 3060 12 GB local model router config (SHA-256 synced)
├── scripts/start-local-models.ps1   # Local llama-swap launcher
├── node_ai/
│   ├── os_harness.py                # 22-tool 3-tier OS Harness (OpenAI Responses, NVIDIA/OpenRouter, Local)
│   ├── model_resolver.py            # Universal 1-arg alias resolver + settings.json model persistence
│   ├── user_settings.py             # Atomic state_dir/settings.json store + env/REPL runtime sync
│   ├── memory_store.py              # SQLite WAL governed memory + anti-convergence guard (>1500 char HTML reject)
│   ├── atlas_bridge.py              # Read-only .atlas/context & docs/atlas/*.md bridge
│   ├── runtime_registry.py          # Registry with declared_sha256 for llama-swap.yaml
│   ├── mcp_server.py                # Minimal MCP server (5 base tools plus 2 root-scoped tools)
│   ├── providers/                   # Stdlib HTTP adapters (common.py KeepAliveOpener, openai, nvidia, openrouter, gemini)
│   └── workflows/
│       ├── plan_workflow.py         # Universal /plan (GeneralPlanRunner) for ANY active KG + Atlas context
│       ├── design_interview.py      # /design Luna (xhigh) -> Terra (high) -> Luna (medium) 4-Q card pipeline
│       ├── frontend_kg_builder.py   # Deterministic builder for frontend_design_kg_v2.db (3 skill repos + 5 browser runtimes)
│       ├── frontend_gate.py         # Anti-slop, a11y, focus & reduced-motion quality gate
│       ├── kg_builder.py            # General repo -> SQLite KG builder (wired to ts_extractor.py)
│       ├── ts_extractor.py          # Optional Tree-sitter AST + multi-lang regex + CLI command-surface extractor
│       ├── cross_kg_auditor.py      # Cross-KG bridge discovery & compact serialization
│       ├── kg_enrichment.py         # Missing description proposal drafter
│       ├── multi_kg_search.py       # Federated search across KG catalog
│       └── viz_generator.py         # Obsidian-grade 2D dashboard, 3D Three.js, SVG, Mermaid, DOT
├── repl/
│   ├── shell.py                     # NodeAIREPL core composition & boot settings restoration
│   ├── graph_access.py              # Strict ?mode=ro SQLite opener
│   ├── state_safety.py              # assert_safe_state_target() write-isolation guard
│   ├── handlers/                    # Command mixins (INVARIANT: EVERY file <= 550 lines!)
│   │   ├── os_cmds.py               # /plan, /design, /settings, /compact, /effort, /tools, /trace, /gate (523 lines)
│   │   ├── ai_cmds.py               # do_model (1-arg shorthand + persistence), do_ask, do_chat (502 lines)
│   │   ├── dispatch_mixin.py        # Unified `/` slash, `!shell`, and plain-English OS Harness routing
│   │   └── ...                      # graph_cmds, viz_cmds, kg_mgmt_cmds, system_cmds, etc.
│   ├── assistants/
│   │   ├── openai_assistant.py      # /v1/responses + /v1/chat/completions, SSE, background polling, /compact, cached_tokens
│   │   ├── remote_assistant.py      # NVIDIA NIM (4 flagship aliases) & OpenRouter with SSE chat_stream()
│   │   ├── local_assistant.py       # Local GGUF assistant & aliases (zero StarCoder2)
│   │   └── local_router.py          # Role-based local model router
│   ├── ui/
│   │   ├── theme.py                 # Swiss dark-neutral palette, always-visible model prompt/toolbar, 4-Q cards
│   │   ├── settings_menu.py         # 16-row categorized /settings Rich UI + `/settings set <k> <v>`
│   │   └── smart_completer.py       # Context-aware fuzzy completer (`/slash`, KGs, models, flags, `@node`, `@file`)
│   └── utils/
│       ├── kg_retriever.py          # Isolated FTS5 BM25 + intent-adaptive boost + RRF dense + bge-reranker-v2
│       └── kg_tools.py              # Read-only KG tools + 1-call `design_brief_pack` + schema-miss fallback
└── tests_baseline/                  # Comprehensive unit, integration, and architectural invariant test suite
```

---

## 4. 22-Tool OS Harness Bus & Multi-Provider Matrix

### 22 Permissioned Tools (`node_ai/os_harness.py`)
- **Tier 1 (15 Auto Read-Only):** `kg_query`, `design_brief_pack`, `kg_neighbors`, `kg_path`, `kg_stats`, `list_kgs`, `use_kg`, `search_all_kgs`, `cluster_kg`, `audit_kg`, `codex_query`, `atlas_context`, `memory_recall`, `read_workspace_file`, `frontend_gate_check`.
- **Tier 2 (5 Auto `state_dir/`):** `viz_generate`, `kg_build`, `bridge_kgs`, `enrich_kg`, `memory_record`.
- **Tier 3 (2 Approval-Gated / `dry_run`):** `scaffold_write_files` (refuses `.db`/`.env`), `run_shell_command` (`<= 30s`).
- Independent Tier-1/Tier-2 calls in a multi-tool batch execute **in parallel** (`ThreadPoolExecutor`, max 4 workers); `use_kg`, `scaffold_write_files`, and `run_shell_command` stay sequential.

### Provider Matrix
| Provider | Models / Aliases | OS Harness 22-Tool Loop | Streaming / Optimizations |
|---|---|---|---|
| **OpenAI** | `luna` (`gpt-6-luna`), `terra` (`gpt-6.1-terra`), `sol` (`gpt-5.6-sol`), `astra` (`gpt-6-astra`) | `/v1/responses` (default `api_mode="responses"` in OS Harness) | SSE streaming, `previous_response_id`, `prompt_cache_key`, `cached_tokens` footer (`\| Cache: XX%`), `/compact` + auto-compaction, `background: true` polling, strict `json_schema` |
| **NVIDIA NIM** | `kimi` (`moonshotai/kimi-k3.1-pro`), `nemotron-ultra` (`nvidia/nemotron-3-ultra-550b-a55b`), `nemotron-super` (`nvidia/nemotron-3.5-super-vl-120b-a12b`), `minimax` (`minimaxai/minimax-m3.1-flash`) | Full 22-tool `/v1/chat/completions` loop (`_run_remote_chat_turn`) | `reasoning_effort` (Kimi), `chat_template_kwargs.enable_thinking` + `parallel_tool_calls` (Nemotron), optional `show_thinking`, 16K `max_tokens` |
| **OpenRouter** | `openrouter:<model>` | Full 22-tool `/v1/chat/completions` loop | Stdlib keep-alive opener |
| **Local GGUF (RTX 3060 12 GB)** | `llama31-8b-q4` (4.65 GB), `qwen35-router` (2.71 GB), `qwen3-embed` (0.60 GB), `bge-reranker-v2` (0.59 GB) = **8.55 GB zero-swap compact group**; also `minicpm5-15b`, `gemma4-e4b`, `gemma4-e2b`, `lfm25-8b`, `qwen25-1m` | `--jinja` Chat Completions 22-tool loop | Configured in `llama-swap.yaml` on `127.0.0.1:8090` (note: `llama-swap.exe` not yet on PATH; `llama-server.exe` is under Ollama) |

---

## 5. Knowledge Graphs, Retrieval & Settings

- **Live Frontend-Design KG:** `C:\Users\eyaln\.local\state\node-ai\built_kgs\frontend_design_kg_v2.db` — **2,405 nodes, 8,516 edges** (405 `design_rule`, 258 `color_palette`, 113 `font_pairing`, 19 `ui_component`, 10 `quality_script`, 5 `browser_runtime` CLI nodes: PyScript, Pyodide+Xterm, WebContainers, esbuild-wasm, Xterm+FastAPI PTY).
- **Isolated FTS5 BM25 Index:** `state_dir/indexes/fts5-<hash>.db` (finalized with `PRAGMA wal_checkpoint(TRUNCATE); PRAGMA journal_mode=DELETE;` so Windows `?mode=ro` queries require zero sidecar write access).
- **Persistent Settings (`state_dir/settings.json`):** 19 keys managed via `/settings` (16-row categorized Rich UI) or `/settings set <key> <value>`:
  - *Core Agent:* `default_model`, `default_kg`, `os_effort` (`none|low|medium|high|xhigh`), `os_max_rounds` (`4|8|12`), `stream_responses`, `show_thinking`, `tier3_policy` (`prompt|dry_run`).
  - *Responses API & Context:* `show_cache_telemetry`, `prompt_cache_retention` (`default|in_memory|24h`), `compact_threshold` (`0|40000|60000|100000`), `background_mode`, `cross_stage_cache`.
  - *Retrieval & Local GPU:* `rerank_url`, `retrieval_top_k` (`6|10|15`).
  - *Workflows (`/plan` & `/design`):* `design_interviewer_model/effort`, `design_planner_model/effort`, `design_builder_model/effort`.
- **Saved User Interview Transcript:** `C:\Users\eyaln\.local\state\node-ai\interviews\rag_portfolio_termux_interview.md` (usable via `/design --from-transcript ...` or `/plan --from-transcript ...`).

---

## 6. Critical Invariants & Windows Quirks (DO NOT BREAK)

1. **`test_modular_architecture.py`:** `node_ai_repl.py <= 175` lines; **EVERY file in `repl/handlers/*.py <= 550` lines** (`os_cmds.py` is 523 lines, `ai_cmds.py` is 502 lines — put new logic in `node_ai/` or `repl/ui/`).
2. **`test_local_endpoint.py:70`:** Asserts exact `rerank` payload keys `{"query", "documents", "top_n"}` — do not add extra keys to `local_endpoint.rerank()`.
3. **`test_openai_assistant.py:113`:** Default `OpenAIAssistant().chat()` must hit `/v1/chat/completions` (`api_mode="chat"` default; set `api_mode="responses"` explicitly in `OSHarnessSession` / workflows).
4. **`test_runtime_registry.py`:** `windows-llama-swap` `declared_sha256` in `node_ai/runtime_registry.py` must match `llama-swap.yaml`.
5. **`test_windows_utf8_viz3d.py`:** Explicit `encoding="utf-8"` on all text I/O in `repl/` and root `.py` files.
6. **`test_os_harness_and_workflows.py`:** Zero-StarCoder2 guard + exact 22-tool count (`15 T1, 5 T2, 2 T3`).
7. **Windows SQLite `?mode=ro`:** Never leave read-only index DBs in WAL mode; always finalize with `PRAGMA wal_checkpoint(TRUNCATE); PRAGMA journal_mode=DELETE;`.
8. **Windows Pytest Temp Dir:** Run pytest with `--basetemp=.pytest_tmp_run` and remove `.pytest_tmp_run` afterward to avoid `WinError 5` on `pytest-current`.

---

## 7. Quick Verification Command

```powershell
cd D:\RAG-pipeline\Node-AI-V2
pytest --basetemp=.pytest_tmp_run -q tests_baseline/test_node_ai_wide_expansion.py tests_baseline/test_user_settings_menu.py tests_baseline/test_openai_responses_optimizations.py tests_baseline/test_design_interview.py tests_baseline/test_unified_repl_ui.py tests_baseline/test_os_harness_and_workflows.py tests_baseline/test_modular_architecture.py tests_baseline/test_windows_utf8_viz3d.py
Remove-Item -Recurse -Force -ErrorAction SilentlyContinue .pytest_tmp_run
```
*(Last verified: **38 passed, 0 failed in 1.18s**; full `tests_baseline/` suite previously verified at **604+ passed, 0 failed**.)*

---

## 8. Original snapshot proposals (historical)

1. **Live Smoke Test** of `/settings`, `/model kimi` (22-tool NVIDIA NIM), `/plan <goal>` on `unified-kg.db`, and `--background` with `gpt-6.1-terra`.
2. **Expand `node_ai/mcp_server.py`** from 4 tools to the full 22-tool OS Harness bus so external clients (Claude Code / Codex / Antigravity) can invoke `design_brief_pack`, `frontend_gate_check`, `memory_recall`, and `viz_generate`.
3. **Install `llama-swap.exe`** on Windows PATH to run the 8.55 GB zero-swap RTX 3060 compact group (`llama31-8b-q4` + `qwen35-router` + `qwen3-embed` + `bge-reranker-v2`) live on `127.0.0.1:8090`.
4. **Iterate on User's Scaffolded Site** in `D:\RAG-pipeline\Node-AI-V2\scaffold_dev_blog_portfolio_for_a_rag_kg_rag_python_ts_sq\`.


## Home graph, reviewed changes, and local diffusion

The generated home graph is published by `node-ai self build` and queried
independently with `/self`. It indexes command policies, settings menus, OS
tools, model profiles, observed installation state and verification receipts.
`/diff` and `/undo` use durable change records. `/timeline`, `/workspace`,
`/steer` and `/cancel` expose durable build state and controls.

`node-ai image add GGUF` registers a local checkpoint by reference. Select
a compatible recipe and companions to render. The built-in Klein and Qwen
profiles carry candidate preview/final settings and prompt examples. On December 10, 2026 both built-in models rendered a 256 x 256 image natively on
the Windows RTX 3060 workstation with sd-cli commit 1f84309 and seed 42. Klein used
4 steps at CFG 1 and Qwen used 20 steps at CFG 6. Both models subsequently produced 768-square previews and 1024-square finals on the same GPU.
Reference editing still needs separate qualification.
See [engineering workflows](docs/engineering-workflows.md) for command examples.
