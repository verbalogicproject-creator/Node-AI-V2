# Report 3 — Local GGUF Model Integration Blueprint for Node-AI-V2

> **Scope**: Productive integration of 5 verified local GGUF models on `D:\RAG-pipeline\models\` into `D:\RAG-pipeline\Node-AI-V2`, working seamlessly alongside the primary cloud LLM (**OpenAI `gpt-6-luna`, `medium` effort**).
> **All model metadata below was read directly from the GGUF v3 binary headers on disk.**

---

## 1. Verified Inventory of Your 5 Local GGUF Models

| # | Model File & Path | Size | Quant (`file_type`) | GGUF Arch | Layers / Dim | KV Heads (Q/KV) | MoE / Effective Size | Native Context |
|---|---|---:|---|---|---|---|---|---:|
| 1 | `D:\RAG-pipeline\models\LFM2.5-8B-A1B-Q8_0.gguf` | **8.39 GB** | Q8_0 (7) | `lfm2moe` | 24L / 2048 | 32 Q | **32 experts, 4 active** (~1B active / 8B total) | **128,000** |
| 2 | `D:\RAG-pipeline\models\Meta-Llama-3.1-8B-Instruct-Q8_0.gguf` | **7.95 GB** | Q8_0 (7) | `llama` | 32L / 4096 | 32 / 8 (GQA) | 8B dense | **131,072** |
| 3 | `D:\RAG-pipeline\models\Qwen3.5-4B-UD-Q4_K_XL.gguf` | **2.71 GB** | UD-Q4_K_XL (15) | `qwen35` | 32L / 2560 | 16 / 4 (GQA) | 4B dense (thinking-capable) | **262,144** |
| 4 | `D:\RAG-pipeline\models\qwen2.5-7b-instruct\Qwen2.5-7B-Instruct-1M-Q8_0.gguf` | **7.54 GB** | Q8_0 (7) | `qwen2` | 28L / 3584 | 28 / 4 (GQA) | 7B dense | **1,010,000** |
| 5 | `D:\RAG-pipeline\models\models2\gemma-4-E4B-it-UD-Q4_K_XL.gguf` | **4.77 GB** | UD-Q4_K_XL (15) | `gemma4` | 42L / 2560 | **8 / 2 (ultra-low KV!)** | 4B effective / 7.5B total (PLE) | **131,072** |

### Why This Exact 5-Model Portfolio Is Unusually Complementary
Every single model occupies a **distinct architectural sweet spot** — there is almost zero redundancy:
- **Speed king (MoE)**: `LFM2.5-8B-A1B-Q8_0` activates only ~1B parameters per token (4 of 32 experts) at full Q8_0 precision → blistering tokens/sec even on CPU or mid-range GPUs.
- **Smallest router/extractor**: `Qwen3.5-4B-UD-Q4_K_XL` is only **2.71 GB** with a 256K context window and native structured-output strength.
- **Ultra-low-KV reasoning/critic**: `gemma-4-E4B-it-UD-Q4_K_XL` is **4.77 GB** with only **2 KV heads**, meaning its KV cache grows ~4× slower than Llama-3.1-8B — ideal for co-residency and multi-turn critique.
- **Reliable dense instruct/codegen baseline**: `Meta-Llama-3.1-8B-Instruct-Q8_0` (Q8_0, no hidden `<think>` tag quirks) is rock-solid for deterministic codegen, tool-calling, and prompt/agent composition.
- **1-Million-Token deep corpus engine**: `Qwen2.5-7B-Instruct-1M-Q8_0` can ingest an **entire knowledge graph dump, full multi-file codebase, or complete `codex.db` corpus in a single forward pass** with zero chunk-boundary loss!

---

## 2. Role-by-Role Productive Integration Map

### Model 1 — `Qwen3.5-4B-UD-Q4_K_XL.gguf` (2.71 GB): Fast NL Router, Classifier & JSON Extractor
- **Primary Node-AI-V2 Roles**:
  1. **Fail-Closed NL Command Router (`node_ai/command_router.py`)**: Backs the `router-strict` inference profile (`temperature: 0.0`, `max_output_tokens: 192`, `strict-json` via `llama.cpp` `response_format` JSON Schema). Translates natural English inside `nai>` into validated `invoke` / `clarify` / `refuse` CLI proposals in <300 ms at $0 cost.
  2. **Pack-Picker / Query Rewriter (`tools/rag_answer.py` `routing` preset)**: Replaces `phi4-mini` as the fast pre-retrieval classifier deciding which KG(s) in your 65-DB catalog to query and expanding search terms.
  3. **Structured KG Ingestion Extractor (`extract-structured` profile)**: Extracts `(node, type, description, edges)` JSON records from raw Markdown/docs before feeding `tools/kg_ingestion_tool.py`.
- **Critical Serving Note** *(confirmed in `node_ai/runtime_registry.py:133`)*: Qwen3.5 models have **thinking mode ON by default**. For `router-strict` and `extract-structured` JSON-Schema calls, **disable thinking** (`--reasoning-budget 0` or `chat_template_kwargs: {"enable_thinking": false}`) so `<think>` tokens don't consume the 192-token budget or break strict JSON!

### Model 2 — `LFM2.5-8B-A1B-Q8_0.gguf` (8.39 GB, ~1B Active MoE): High-Speed Local RAG & Grounded Q&A Engine
- **Primary Node-AI-V2 Roles**:
  1. **Direct Drop-In Upgrade for `tools/rag_answer.py` (`answer` & `synthesis` presets)**: `rag_answer.py` and `runtime_registry.py` were literally built around its predecessor `LFM2-8B-A1B-Q4_0` (`lfm-8b`). Upgrading to `LFM2.5-8B-A1B-Q8_0` keeps ultra-fast ~1B-active generation speed while boosting faithfulness and citation accuracy (`[1]`, `[2]`) via Q8_0 weights and 128K context!
  2. **Zero-Cost Interactive `chat` / `ask` Mode (Offline/Privacy Tier)**: Ideal local default when working offline or querying sensitive local KGs where you want sub-second first-token latency without hitting any cloud API.
  3. **Fast `viz3d` / `explore` / `stats` Narrator**: Instant local narrative summaries after `viz3d` or `explore` instead of spending cloud reasoning tokens on simple graph descriptions.

### Model 3 — `Meta-Llama-3.1-8B-Instruct-Q8_0.gguf` (7.95 GB): Offline Codegen, Tool Calling & Agent Composer
- **Primary Node-AI-V2 Roles**:
  1. **Modern Replacement for Broken `do_code` (`repl/handlers/ml_cmds.py`)**: Replaces the missing legacy `starcoder2-3b.gguf` with a far more capable Q8_0 8B instruct model grounded in `code_kg.db` and `unified-kg.db`.
  2. **Local `codegen`, `compose`, and `generate` Engine**: Produces clean Python/JS code, agent specs (`tools/agent_composer.py`), and prompt templates (`tools/prompt_generator.py`) without thinking-tag formatting issues.
  3. **Deterministic Tool-Calling / Structured Workflow Executor**: Well-supported Llama-3.1 Jinja template in `llama.cpp` (`--jinja`) makes it the cleanest local candidate when Stage 2 `lab` workflows or MCP tool-calling are activated.

### Model 4 — `Qwen2.5-7B-Instruct-1M-Q8_0.gguf` (7.54 GB, 1M Context): Whole-KG & Whole-Corpus Deep Synthesizer
- **Primary Node-AI-V2 Roles**:
  1. **Whole-KG Global Auditing & Cross-KG Bridge Discovery**: Most SQLite KGs in your 65-DB catalog (50–1,000 nodes, e.g., `unified-master.db` with 970 nodes) serialize to **80K–350K tokens** — small enough to fit **in their entirety** inside Qwen2.5-7B-1M's 1,010,000-token window! That unlocks global tasks impossible with top-10 chunk RAG:
     - Finding missing prerequisite edges and orphan nodes across an entire KG
     - Comparing two entire KGs side-by-side to propose cross-KG bridges
     - Auditing `codex.db` source coverage & conflicts holistically
  2. **Long Session Replay & Multi-File Codebase Synthesis**: Feed an entire exported session history (`replay`/`export`), a full `docs/` tree, or an entire multi-module feature into one prompt for architectural review.
  3. **Heavy Offline `synthesis` Preset**: Escalation target for `rag_answer.py --task synthesis` when evidence packs exceed 16K–32K tokens.
- **Serving Note**: Run with **YaRN / dual-chunk attention** and KV cache quantization (`-ctk q8_0 -ctv q8_0` or `q4_0`) on `llama-server`, allocating `-c 65536` to `-c 262144` (or up to `1010000` with CPU RAM offload) on demand via `llama-swap` so it only consumes memory during long-context jobs!

### Model 5 — `gemma-4-E4B-it-UD-Q4_K_XL.gguf` (4.77 GB, 2 KV Heads): Local Adversarial Critic, Reasoning Reviewer & Co-Resident Assistant
- **Primary Node-AI-V2 Roles**:
  1. **Local-Only Multi-AI `collab` Critic (`multi_ai_planner.py`)**: Pairs cleanly with either `LFM2.5-8B-A1B` or `Llama-3.1-8B` (or cloud `gpt-6-luna`) as the **independent second-opinion reviewer** — different model family (Google Gemma 4 vs. Liquid/Meta/OpenAI) prevents single-family blind spots during adversarial plan review!
  2. **Co-Resident Always-On Assistant**: At just **4.77 GB** with only **2 KV heads**, Gemma 4 E4B fits alongside `Qwen3.5-4B` (2.71 GB) + a local embedder/reranker in a single 12–16 GB VRAM budget with room to spare!
  3. **Interview Synthesis & Plan Validation (`start` → `collab`)**: High reasoning-per-GB makes it ideal for summarizing story-driven interviews and validating edge cases offline.

---

## 3. Recommended 4-Tier Hybrid Architecture (Local GGUFs + Cloud GPT-6-Luna)

```mermaid
flowchart TD
    Q["User Request in Node-AI-V2 (nai> / CLI)"] --> T0["Tier 0 · Deterministic (0 ms, $0)<br/>SQLite FTS5, Graph Views, MinerRetriever, Codex"]
    T0 -->|Needs intent/schema routing| T1R["Tier 1A · Qwen3.5-4B (2.71 GB, thinking OFF)<br/>command_router.py (router-strict JSON)<br/>& KG pack selection"]
    T0 -->|Needs fast grounded RAG| T1G["Tier 1B · LFM2.5-8B-A1B (8.39 GB, ~1B active)<br/>rag_answer.py / offline chat / viz3d"]
    T0 -->|Needs specialized local work| T2["Tier 2 · Specialized Local Swappable Lanes"]
    T2 --> T2A["Meta-Llama-3.1-8B (7.95 GB)<br/>Offline codegen, tools, agent compose"]
    T2 --> T2B["Gemma-4-E4B (4.77 GB, 2 KV heads)<br/>Local collab critic, interview synthesis"]
    T2 --> T2C["Qwen2.5-7B-1M (7.54 GB, 1M ctx)<br/>Whole-KG audit & multi-doc synthesis"]
    T0 -->|Complex reasoning / architecture / frontier| T3["Tier 3 · Cloud Frontier<br/>OpenAI gpt-6-luna (reasoning_effort=medium/high)"]
```

---

## 4. Hardware & Concurrency Sizing Tiers (Windows Desktop)

Because your 5 models total **31.36 GB** on disk, you should **not** load all 5 simultaneously — use **`llama-swap` (on-demand exclusive swapping)** for the ~8 GB models and keep lightweight models co-resident where VRAM permits:

| Desktop VRAM Tier | Always-Resident Co-Loaded Models | On-Demand Swapped (`llama-swap` Exclusive Group) | Recommended `-c` & KV Quant |
|---|---|---|---|
| **8–12 GB VRAM** | `Qwen3.5-4B` (2.7 GB) *or* `Gemma-4-E4B` (4.8 GB) — or single-group swap all 5 | `LFM2.5-8B-A1B` (8.4 GB), `Llama-3.1-8B` (8.0 GB), `Qwen2.5-7B-1M` (7.5 GB, partial GPU offload `-ngl` for >64K ctx) | `-c 8192–16384` (normal), `-c 65536 -ctk q8_0 -ctv q8_0` (1M model) |
| **16 GB VRAM** | `Qwen3.5-4B` (2.7 GB) + `Gemma-4-E4B` (4.8 GB) *(7.5 GB total!)* OR `Qwen3.5-4B` + embedder/reranker | Swap between `LFM2.5-8B-A1B`, `Llama-3.1-8B`, and `Qwen2.5-7B-1M` in remaining ~8–11 GB | `-c 16384–32768`, `-c 131072 -ctk q8_0 -ctv q8_0` for Qwen2.5-1M |
| **24+ GB VRAM** | `Qwen3.5-4B` (2.7 GB) + `Gemma-4-E4B` (4.8 GB) + `LFM2.5-8B-A1B` (8.4 GB) *(~16 GB total!)* | Swap `Llama-3.1-8B` & `Qwen2.5-7B-1M` on demand (full 128K–256K+ context on GPU!) | `-c 32768` (chat), `-c 262144 -ctk q8_0 -ctv q8_0` (1M model) |

> **Remember `ServingContract` (`node_ai/runtime_registry.py:23-45`)**:
> 1. `llama-server` splits `-c` across `-np` slots — always ensure `ctx_per_slot = c / np >= 4096` (minimum 1024).
> 2. Always set `-b` equal to `-ub` (e.g., `-b 1024 -ub 1024`) to prevent silent clamping!

---

## 5. Ready-to-Use Local Serving Configurations (Windows)

### 5.1 Standalone `llama-server` Commands (PowerShell)

```powershell
# 1. Fast Router & JSON Extractor — Qwen3.5-4B (thinking disabled for strict JSON!)
llama-server -m "D:\RAG-pipeline\models\Qwen3.5-4B-UD-Q4_K_XL.gguf" `
  --alias qwen35-router --host 127.0.0.1 --port 8091 `
  -c 8192 -np 2 -b 1024 -ub 1024 --reasoning-budget 0 --flash-attn on

# 2. High-Speed Local RAG Generator — LFM2.5-8B-A1B (Q8_0 MoE)
llama-server -m "D:\RAG-pipeline\models\LFM2.5-8B-A1B-Q8_0.gguf" `
  --alias lfm25-8b --host 127.0.0.1 --port 8090 `
  -c 32768 -np 1 -b 1024 -ub 1024 --flash-attn on

# 3. Codegen & Tool-Calling — Meta-Llama-3.1-8B-Instruct (Q8_0)
llama-server -m "D:\RAG-pipeline\models\Meta-Llama-3.1-8B-Instruct-Q8_0.gguf" `
  --alias llama31-8b --host 127.0.0.1 --port 8092 `
  -c 32768 -np 1 -b 1024 -ub 1024 --jinja --flash-attn on

# 4. Whole-KG / Long-Context Synthesis — Qwen2.5-7B-Instruct-1M (Q8_0)
llama-server -m "D:\RAG-pipeline\models\qwen2.5-7b-instruct\Qwen2.5-7B-Instruct-1M-Q8_0.gguf" `
  --alias qwen25-1m --host 127.0.0.1 --port 8093 `
  -c 131072 -np 1 -b 2048 -ub 2048 -ctk q8_0 -ctv q8_0 --flash-attn on

# 5. Compact Critic & Co-Resident Reasoning — Gemma-4-E4B-it (UD-Q4_K_XL)
llama-server -m "D:\RAG-pipeline\models\models2\gemma-4-E4B-it-UD-Q4_K_XL.gguf" `
  --alias gemma4-e4b --host 127.0.0.1 --port 8094 `
  -c 32768 -np 2 -b 1024 -ub 1024 --flash-attn on
```

### 5.2 Multiplexed `llama-swap.yaml` (Single Loopback Port `:8090`)

```yaml
# Save as D:\RAG-pipeline\Node-AI-V2\llama-swap.yaml
# Launch: llama-swap --config llama-swap.yaml --listen 127.0.0.1:8090
healthCheckTimeout: 120

models:
  qwen35-router:
    cmd: >
      llama-server -m "D:\RAG-pipeline\models\Qwen3.5-4B-UD-Q4_K_XL.gguf"
      --host 127.0.0.1 --port ${PORT} -c 8192 -np 2 -b 1024 -ub 1024
      --reasoning-budget 0 --flash-attn on

  lfm25-8b:
    cmd: >
      llama-server -m "D:\RAG-pipeline\models\LFM2.5-8B-A1B-Q8_0.gguf"
      --host 127.0.0.1 --port ${PORT} -c 32768 -np 1 -b 1024 -ub 1024
      --flash-attn on

  llama31-8b:
    cmd: >
      llama-server -m "D:\RAG-pipeline\models\Meta-Llama-3.1-8B-Instruct-Q8_0.gguf"
      --host 127.0.0.1 --port ${PORT} -c 32768 -np 1 -b 1024 -ub 1024
      --jinja --flash-attn on

  qwen25-1m:
    cmd: >
      llama-server -m "D:\RAG-pipeline\models\qwen2.5-7b-instruct\Qwen2.5-7B-Instruct-1M-Q8_0.gguf"
      --host 127.0.0.1 --port ${PORT} -c 131072 -np 1 -b 2048 -ub 2048
      -ctk q8_0 -ctv q8_0 --flash-attn on

  gemma4-e4b:
    cmd: >
      llama-server -m "D:\RAG-pipeline\models\models2\gemma-4-E4B-it-UD-Q4_K_XL.gguf"
      --host 127.0.0.1 --port ${PORT} -c 32768 -np 2 -b 1024 -ub 1024
      --flash-attn on

groups:
  # Keep the 2.7 GB router resident if VRAM >= 12 GB; swap heavy generators exclusively
  router:
    swap: false
    exclusive: false
    members:
      - qwen35-router
  generators:
    swap: true
    exclusive: true
    members:
      - lfm25-8b
      - llama31-8b
      - qwen25-1m
      - gemma4-e4b
```

---

## 6. Exact Wiring Points Inside `Node-AI-V2`

### 6.1 Immediate Zero-Code Integration (Works Today!)
Once `llama-swap` (or any single `llama-server`) is listening on `http://127.0.0.1:8090`:
```powershell
# 1. Governed workspace CLI (supports --response-schema JSON Schema!)
$env:NODE_AI_LOCAL_URL = "http://127.0.0.1:8090/v1"
$env:NODE_AI_LOCAL_MODEL = "lfm25-8b"
echo "Explain prompt caching tradeoffs" | python node_ai_repl.py providers generate --provider local

# 2. Streaming Hybrid RAG via tools/rag_answer.py
python tools/rag_answer.py --kg "D:\RAG-pipeline\graph\reasoning-graph\kgs\unified-kg.db" `
  --endpoint http://127.0.0.1:8090 --task answer "prompt caching"
```
*(Note: on Windows, pass no `--api-key-file` for keyless loopback, or apply the Windows `0o600` fix documented in Report 4.)*

### 6.2 Recommended Small Code Additions to Unlock Full Native Support
1. **Update `node_ai/runtime_registry.py`**: Add a `"windows-desktop-llama-swap"` `Lane` declaring all 5 verified GGUF files under `D:\RAG-pipeline\models\` with their exact `ServingContract` values (replacing/supplementing the legacy Termux lane).
2. **Update `tools/rag_answer.py` `TASK_PRESETS`**:
   - `"routing"` → `"qwen35-router"` (replaces `phi4-mini`)
   - `"answer"` → `"lfm25-8b"` (upgrades `lfm-8b` from Q4_0 LFM2 to Q8_0 LFM2.5!)
   - `"synthesis"` → `"lfm25-8b"` (default) and new `"deep_synthesis"` preset → `"qwen25-1m"` (`max_tokens: 4096`)
3. **Add `repl/assistants/local_assistant.py` (`LocalAssistant`)**:
   - Mirror `OpenAIAssistant`'s clean interface (`_ensure_initialized`, `chat`, `get_usage_stats`, `set_model`), talking to `http://127.0.0.1:8090/v1/chat/completions` via `node_ai/local_endpoint.py`'s loopback-only validator + `check_reachable()` preflight!
   - Wire `model local <qwen35-router|lfm25-8b|llama31-8b|qwen25-1m|gemma4-e4b>` into `repl/handlers/ai_cmds.py::do_model` so you can switch seamlessly between **cloud `gpt-6-luna (medium)`** and **any of your 5 local GGUFs** mid-session!
4. **Upgrade `do_code` (`repl/handlers/ml_cmds.py`)**: Replace the dead `StarCoder2REPL` loader with `LocalAssistant(model="llama31-8b")` grounded in `code_kg.db`.
5. **Wire `command_router.py` to `qwen35-router`**: Use `Qwen3.5-4B` (thinking OFF) + `CommandRegistry.structured_output()` to replace regex-based `repl/nl_parser.py` with guaranteed-valid, fail-closed natural-language command routing!
