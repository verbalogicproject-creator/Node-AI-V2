# Report 4 — Improvements, Modernizations, Additions & Gaps Roadmap

> **Scope**: Evidence-based engineering audit of `D:\RAG-pipeline\Node-AI-V2`. Every issue below was directly observed in source code or test runs during migration and verification.

---

## 1. Executive Summary & Priority Matrix

`Node-AI-V2` now has a clean modular structure (`repl/` + `node_ai/` + `tools/`), GPT-6-Luna (`medium`) as primary cloud LLM, and 99/99 core/provider/architecture tests passing. However, because the codebase was ported from Linux/Termux and built across multiple independent waves, **four concrete categories of technical debt and untapped leverage** remain:

| Priority | Theme | Estimated Effort | Impact |
|---|---|---:|---|
| **P0** | Windows compatibility bugs, hardcoded Linux/Termux paths, broken stubs | Small (1–2 hrs) | Fixes 13 failing `test_generation.py` tests + removes all dead/broken commands |
| **P1** | Connect already-built internal subsystems (`MinerRetriever`, `command_router`, local GGUFs) | Medium (half day) | Dramatically improves RAG quality, NL routing accuracy, and $0 offline workflows |
| **P2** | API & UX modernizations (OpenAI Responses API, streaming SSE, Gemini stdlib, `tools/` hygiene) | Medium (1 day) | Unlocks native tool-calling + reasoning on `gpt-6-luna`, live streaming, cleaner repo |
| **P3** | Strategic Stage-2 capabilities (persistent memory, live MCP, automated KG indexing, `lab`) | Larger (multi-day) | Completes the Phase 2 roadmap declared in `node_ai/services.py` |

---

## 2. P0 — Critical Gaps, Windows Bugs & Broken Stubs

### P0.1 Windows NTFS `0o600` Key-File Check (`node_ai/generation.py:87-88`)
- **Evidence**: Running `pytest tests_baseline/test_generation.py` on Windows fails **13/13** tests with:
  `ServiceError: The provider key file must be a private regular file (mode 0600).`
- **Root Cause**: On Windows NTFS, `os.fstat(fd).st_mode` always reports `0o666` for regular writable files — `stat.S_IMODE(info.st_mode) != 0o600` can never pass on Windows!
- **Fix**: Guard the POSIX `0o600` bitmask check with `if os.name != "nt":`, and on Windows verify regular file + non-symlink (and optionally ACL owner check). Also guard `key_file.chmod(0o600)` calls in `repl/handlers/auth_cmds.py:190` and `node_ai/codex_publication.py:115,143` cleanly.

### P0.2 Hardcoded Linux / Termux / Android Paths
The following active modules still carry Termux/Android/Linux hardcoded defaults that do not exist on Windows:
1. `node_ai/runtime_registry.py:19` — `_TERMUX_HOME = Path("/data/data/com.termux/files/home")`
2. `node_ai/miner_retrieval.py:38` — `KG_PATH = "/root/reasoning-graph/systems/eco-system/extra/kgs/unified-kg.db"`
3. `node_ai/kg_domain_pack.py:60,67` — `/storage/emulated/0/Download/claude-projects/...` and `/root/reasoning-graph/systems/eco-system`
4. `node_ai/research_ledger.py:88` — `Path("/root/micro-moe")` fallback
5. `repl/threejs_graph_renderer.py:664,678` — `/storage/emulated/0/Download/synthesis-rules/...`
6. `repl/context_menu_navigator.py:519` — `/storage/emulated/0/Download/77/KGs/unified-complete.db`
7. `tests_baseline/test_entrypoints.py:57` — `cwd="/tmp"` (fails on Windows; should use `tempfile.gettempdir()`).
- **Fix**: Replace every hardcoded path with environment-overridable `shared_config` / `node_ai_runtime` resolvers (e.g., `NLKE_MODELS_DIR`, `NLKE_MINER_RESULTS_DB`, `NLKE_RESEARCH_LEDGER_DIR`).

### P0.3 Unimplemented / Broken REPL Commands
1. **`do_cluster` (`repl/handlers/graph_cmds.py`)**: Currently a 16-line stub printing `"Not implemented"`. **Fix**: Wire it directly to `tools/community_miner.py` (Louvain communities) or `tools/embedding_cluster_miner.py` + `rich` table/cluster summary.
2. **`do_code` (`repl/handlers/ml_cmds.py:265-295`)**: Tries to load non-existent `~/models/starcoder2-3b.gguf` and `PROJECT_ROOT / "code_kg"`. **Fix**: Re-target to `LocalAssistant` (`Meta-Llama-3.1-8B-Instruct-Q8_0.gguf`) or `self.llm` (`gpt-6-luna`) grounded in `code_kg.db`.
3. **`do_mcp` / `MCPAssistant.call_tool` (`repl/assistants/mcp.py:106`)**: Returns `"status": "unimplemented"`. **Fix**: Implement real JSON-RPC 2.0 stdio transport (`subprocess.Popen` + newline-delimited JSON-RPC) or explicitly mark/gate behind a feature flag until ready.
4. **Hardcoded `list_kgs` docstring**: Still mentions `/77/KGs/` instead of `NLKE_KG_ROOT`.

### P0.4 `node_ai/services.py` Missing `openai` in `node_ai_runtime.py` Dependency Check & `pyproject.toml`
- `pyproject.toml` still pins `anthropic>=0.40,<1` even though `anthropic 2.18.0` is installed and OpenAI (`gpt-6-luna`) is now primary.
- **Fix**: Relax `anthropic>=0.40` (or remove `<1` upper cap), add optional `[local]` / `[rag]` extras (`faiss-cpu`, `textual`, `scikit-learn`), and ensure `pip install -e .` registers the `node-ai` console script cleanly in `Node-AI-V2`.

---

## 3. P1 — High-Leverage Internal Wiring (Connect What Is Already Built!)

### P1.1 Upgrade KG-RAG Context Retrieval (`repl/handlers/ai_cmds.py::_get_kg_context_for_llm`)
- **Current gap**: `_get_kg_context_for_llm()` currently splits the prompt by whitespace and runs raw SQL `WHERE (name LIKE ? OR description LIKE ?) ORDER BY id LIMIT 10`. That misses synonyms, ranks by arbitrary `id` instead of relevance, and ignores graph centrality!
- **Already-built solution in repo**: `tools/miner_retriever.py` (**5-leg weighted RRF** fusing SQLite FTS5 BM25 + 50-D structural embeddings + 128-D node2vec + topology PageRank/gravity + optional BGE rerank).
- **Recommended upgrade**: Use **SQLite FTS5 BM25 (with `MinerRetriever` legs when `miner_results.db` has rows for the active KG)** as primary context retriever for `chat`, `ask`, and `codegen`, falling back cleanly to `LIKE` only when FTS5 cannot be built. Expect dramatically better grounding and citations from `gpt-6-luna`!

### P1.2 Wire `node_ai/command_router.py` into REPL `default()`
- **Current gap**: `repl/handlers/dispatch_mixin.py::default()` uses legacy regex patterns in `repl/nl_parser.py`.
- **Already-built solution in repo**: `node_ai/command_router.py` + `inference_profiles.py` (`router-strict`) — fail-closed, JSON-Schema-validated NL routing!
- **Recommended upgrade**: Allow optional `--smart-router` (backed by your 2.71 GB `Qwen3.5-4B-UD-Q4_K_XL` local model at `reasoning-budget 0`!) to propose validated `workspace` / REPL commands with user confirmation before any side effect.

### P1.3 Add `LocalAssistant` (`repl/assistants/local_assistant.py`) + `model local <alias>`
- **Current gap**: Interactive REPL commands (`chat`, `ask`, `codegen`, `viz3d`, `collab`) can currently use cloud `OpenAI` (`gpt-6-luna`), `Claude`, or `Gemini` — but **cannot** select your 5 local GGUFs even though `node_ai/generation.py` already speaks local OpenAI-compatible HTTP!
- **Recommended upgrade**: Add a ~180-line `LocalAssistant` targeting `http://127.0.0.1:8090/v1/chat/completions` (`llama-swap`) with `check_reachable()` preflight and `model local lfm25-8b|llama31-8b|qwen25-1m|gemma4-e4b|qwen35-router`.

### P1.4 Surface `tools/ascii_graph_viz.py` & `node_ai/graph_visualization.py` Inside REPL
- `do_visualize` fails if optional `textual` isn't installed; falling back automatically to `tools/ascii_graph_viz.py` (zero extra deps!) makes `visualize` work everywhere in PowerShell/terminal!
- Unify `do_visualize_3d` / `do_viz3d` to reuse `node_ai/graph_visualization.py` (offline bundled AntV G6 2D) and `node_ai/graph_visualization_3d.py` (offline bundled Three.js 0.170.0) so 3D graphs never depend on external CDNs!

---

## 4. P2 — Modernizations

### P2.1 Add OpenAI Responses API (`/v1/responses`) Mode for `gpt-6-luna`
- **Why**: As verified during the GPT-6-Luna migration, OpenAI's `/v1/chat/completions` blocks combining **function/tool calling** with active `reasoning_effort="medium"`. OpenAI's **Responses API (`/v1/responses`)** supports **native tool calling + active reasoning (`reasoning: {"effort": "medium"}`) + server-side state (`previous_response_id`) + structured outputs** simultaneously!
- **Value for Node-AI-V2**: Lets `gpt-6-luna` autonomously invoke read-only KG tools (`query`, `traverse`, `path`, `focus`, `show`) mid-reasoning turn (agentic KG exploration!), turning `ask` / `chat` from single-shot RAG into multi-hop graph reasoning!

### P2.2 Streaming Token Output (SSE) for `chat`, `ask`, and `codegen`
- **Current gap**: `OpenAIAssistant.chat()` blocks until the entire response (including medium-effort reasoning tokens) completes.
- **Upgrade**: Add optional streaming SSE rendering via `rich.live.Live` (reusing the stdlib SSE parser pattern already proven in `tools/rag_answer.py`) so answers render progressively with a live thinking/elapsed spinner.

### P2.3 Replace Deprecated `google.generativeai` SDK in `repl/assistants/gemini.py`
- **Current gap**: `repl/assistants/gemini.py:80` imports `google.generativeai` (deprecated by Google and not installed in your Python 3.14 env), even though **`node_ai/providers/gemini.py` ALREADY implements a zero-dependency stdlib REST v1beta Gemini client!**
- **Fix**: Point `GeminiAssistant` at `node_ai/providers/gemini.py` (using `GEMINI_API_KEY` already in `.env`), making `collab` (`gpt-6-luna` + `Gemini`) work immediately with zero new packages!

### P2.4 Add `nvidia` / `openrouter` Providers to REPL `model` Selector
- You already have `NVIDIA_API_KEY` in `.env` and tested stdlib adapters in `node_ai/providers/nvidia.py` and `openrouter.py` — exposing them via a thin `RemoteProviderAssistant` gives instant access to NVIDIA NIM and OpenRouter models inside `chat`/`ask`/`collab`.

### P2.5 Reorganize `tools/` (94 Files) & Trim Redundant Legacy Scripts
- `tools/` currently mixes 15 core miners + 11 Codex pipeline scripts + 8 active REPL backends + ~60 historical one-off analyzers/prototypes in a flat folder.
- **Upgrade**: Group into `tools/core/`, `tools/miners/`, `tools/codex/`, and `tools/experimental/` (keeping thin re-export shims if any tests import top-level `tools.*`), making the codebase far easier to navigate.

### P2.6 Standardize `.gitattributes` Line Endings on Windows
- Git currently emits CRLF/LF warnings on commits. Adding a clean `.gitattributes` (`* text=auto eol=lf`, `*.ps1 text eol=crlf`) eliminates noisy git diffs across tools.

---

## 5. P3 — Strategic Additions (Next-Generation Roadmap)

### P3.1 One-Command KG Indexing Pipeline (`index_kg` REPL Command)
- Right now, running `query <term> --semantic` on `unified-kg.db` fails because `tfidf_index` is missing, and running `MinerRetriever` requires manually invoking 3 separate miner scripts.
- **Addition**: Add an explicit, user-triggered `index_kg [--tfidf] [--miners] [--out state_dir]` command that builds TF-IDF + structural/topology/community signals into `state_dir/indexes/<graph_hash>.db` (keeping source KGs strictly read-only!).

### P3.2 Whole-KG Auditor Command (`audit_kg`) Powered by `Qwen2.5-7B-Instruct-1M`
- Leverage your 1M-context local model to serialize an entire KG (nodes + edges + anomaly miner report) into one pass and output structured proposals for:
  - Missing bridge edges & orphan nodes
  - Duplicate / conflicting node definitions
  - Coverage gaps compared to `codex.db` or another KG

### P3.3 Stage 2 `memory` & `lab` Implementations (`node_ai/services.py`)
- **`memory`**: Build an isolated, user-auditable `state_dir/memory.db` (inspect / record / recall / propose / forget) so insights learned across sessions carry forward without polluting source KGs.
- **`lab`**: Approval-gated agentic multi-step KG workflows combining `gpt-6-luna` (Responses API) + local `Qwen3.5-4B` (routing) + read-only KG tools + `tools/checked_patch.py` hash-bound verification.

### P3.4 Opt-In Live Diagnostics (`--doctor --live`)
- Keep `--doctor` strictly offline by default, and add `--doctor --live` to explicitly test `OPENAI_API_KEY` (`gpt-6-luna`), `GEMINI_API_KEY`, `NVIDIA_API_KEY`, and loopback `:8090` (`llama-swap`) reachability on demand with latency reporting.

### P3.5 Real MCP Stdio Client (`repl/assistants/mcp.py`)
- Implement JSON-RPC 2.0 over stdio so `mcp servers`, `mcp tools`, and `mcp call` can actually invoke external MCP servers configured in `~/.node_ai/mcp_servers.json` — and optionally expose `Node-AI-V2` itself as a read-only MCP server (`python -m node_ai.mcp_server`) for IDE/agent clients!

---

## 6. Suggested Next Execution Sprint (Highest ROI First)

If you want to act on this report right away, here is the highest-impact 4-item sequence:
1. **Fix Windows `0o600` in `node_ai/generation.py`** → gets `test_generation.py` to 100% green and unlocks local GGUF `--api-key-file` on Windows.
2. **Add `repl/assistants/local_assistant.py` + Windows `llama-swap.yaml` + `runtime_registry.py` lane** → brings all 5 local GGUFs live inside `nai>` alongside `gpt-6-luna`.
3. **Wire `GeminiAssistant` to `node_ai/providers/gemini.py`** → unlocks `collab` (`gpt-6-luna` + Gemini) with zero extra dependencies.
4. **Upgrade `_get_kg_context_for_llm` to FTS5 / `MinerRetriever` hybrid retrieval + Responses API for `gpt-6-luna`** → transforms `ask`/`chat`/`codegen` into true multi-hop, citation-verified KG reasoning!
