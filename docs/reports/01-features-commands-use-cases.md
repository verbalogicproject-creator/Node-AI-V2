# Report 1 — Node-AI-V2: Features, Commands, Capabilities & Use Cases

> **Scope**: `D:\RAG-pipeline\Node-AI-V2` (post-modularization + OpenAI `gpt-6-luna` `medium`-effort primary LLM)
> **Verified against**: `docs/capabilities.json` (46 REPL commands), `node_ai/cli.py` (10 governed CLI domains), `repl/`, `node_ai/`, and `shared_config.py`.

---

## 1. Executive Summary & Dual-Surface Architecture

**Node-AI-V2** is a local-first, privacy-preserving **Knowledge Graph (KG) reasoning workstation and CLI platform**. Rather than locking you into one workflow, it exposes **two complementary surfaces** behind a single entrypoint (`python node_ai_repl.py` or `python -m node_ai`):

1. **Interactive REPL (`node_ai_repl.py` → `repl/shell.py` + 14 `repl/handlers/` mixins)**
   - Rich terminal shell (`prompt_toolkit` autocomplete/history + `rich` tables/panels/markdown).
   - **46 registered `do_*` commands** covering graph search, multi-hop traversal, shortest paths, perceptual navigation, 65-database hot-switching, 2D/3D visualizations, KG-grounded AI chat/ask/codegen (powered by **OpenAI `gpt-6-luna` at `reasoning_effort="medium"`** by default, with optional Claude & Gemini), story-driven project interviews, multi-AI planning, and session replay/export.
   - **3 interactive prompt modes**:
     - `nai>` (default): full KG + AI command shell
     - `>` (Terminal mode, entered via `exit` from `nai>` or `run terminal`): shell-command pass-through (`run nai` to return)
     - `cascade>` (Cascade mode, entered via `run cascade`): shorthand free-text interface over the deterministic expert cascade (`experts`, `explain`, `ablate`, `bind`, or bare questions)
2. **Governed Workspace CLI (`node_ai/cli.py`)**
   - Stdlib-only, read-only-by-construction automation interface with strict JSON schemas (`--json`), deterministic exit codes, and zero eager UI/SDK imports (`rich`, `numpy`, `anthropic`, `repl.shell` are never imported on `node_ai.cli` calls).
   - **10 top-level domains**: `query`, `studio`, `train`, `lab`, `memory`, `providers`, `playground`, `doctor`, `atlas`, `codex`.
   - Reachable both directly (`python node_ai_repl.py <domain> ...`) and from inside the REPL (`workspace <domain> ...`).

```mermaid
flowchart LR
    CLI["python node_ai_repl.py"] -->|workspace args| Gov["node_ai/cli.py<br/>10 governed domains<br/>(stdlib-only, JSON)"]
    CLI -->|no args / --command| REPL["repl/shell.py<br/>NodeAIREPL (46 commands)"]
    REPL --> Graph["Read-only SQLite KGs<br/>(65 DBs via NLKE_KG_ROOT)"]
    REPL --> State["Isolated State Dir<br/>(interactions, error.db,<br/>history, interviews, plans)"]
    REPL --> LLM["Primary LLM: OpenAI<br/>gpt-6-luna (medium effort)<br/>+ Claude fallback + Gemini"]
    Gov --> Graph
    Gov --> Providers["Remote/Local Adapters<br/>(OpenAI, Anthropic, Gemini,<br/>NVIDIA, OpenRouter, Local)"]
```

---

## 2. Core Platform Features

### 2.1 Multi-KG Universal Graph Layer
- **Schema-agnostic adapter (`repl/graph_access.py` + `tools/universal_graph_adapter.py`)**: Automatically detects `nodes`/`edges`, `unified_nodes`/`unified_edges`, `entities`, `kg_nodes`, `kg_entities`, and `content_nodes` tables and projects normalized connection-local `TEMP VIEW nodes` and `TEMP VIEW edges` without modifying any source database.
- **Hot-swapping (`list_kgs`, `use`, `current_kg`)**: Switch cleanly across all 65 SQLite databases in `D:\RAG-pipeline\graph\reasoning-graph\kgs` at runtime. Switching is atomic — if a target database has an unsupported schema or fails preparation, the previous session and connections remain intact.
- **Auto-enhanced autocomplete**: On connect and on every `use <db>`, the top 200 node names are loaded into `prompt_toolkit`'s `WordCompleter`.

### 2.2 Primary AI Backend: OpenAI GPT-6-Luna (`medium` effort)
- **`repl/assistants/openai_assistant.py`**: Uses Node-AI's built-in stdlib HTTPS transport (`node_ai/providers/common.py`) targeting `https://api.openai.com/v1/chat/completions`.
- **Defaults**: `model="gpt-6-luna"`, `reasoning_effort="medium"`, `max_completion_tokens=8192`, `"role": "developer"`, with `temperature` automatically omitted whenever reasoning effort is active (`!= "none"`).
- **KG-RAG grounding**: `chat`, `ask`, and `codegen` automatically query the active SQLite graph and inject bounded, citation-tagged `[node:<id>]` + `[edge]` evidence blocks (capped at 12,000 chars, explicitly marked `"Untrusted graph data"`).
- **Runtime model & effort controls**: Switch models (`model openai luna|astra|terra|sol`, `model claude haiku|sonnet|opus`, `model gemini 2.5-flash|2.5-pro|3-flash|3-pro`) and adjust reasoning depth live (`model effort none|minimal|low|medium|high|xhigh|max`).
- **Usage & reasoning token tracking**: `ai_stats` / `haiku_stats` displays input, output, **reasoning**, and total tokens plus optional explicit-rate cost estimates.

### 2.3 Safety & Privacy Invariants
- **Read-only source KGs**: Opened via SQLite URI `?mode=ro` plus `PRAGMA query_only=ON`. Attempting any `INSERT`, `UPDATE`, `DELETE`, or `CREATE TABLE` on a source KG raises `sqlite3.OperationalError`.
- **Isolated operational state**: `InteractionLogger` (`interactions-<graph_hash>.db`), `ErrorLogger` (`error.db`), `history`, `interviews/`, and `plans/` live strictly inside `state_dir` (default `~/.local/state/node-ai` or `--state-dir`). `repl/state_safety.py` blocks any state path that aliases a source KG.
- **No silent network traffic**: Diagnostics (`--doctor`), capability checks, and graph commands never open network sockets. API calls occur only on explicit user commands (`chat`, `ask`, `codegen`, `collab`, `viz3d`, `providers generate`).
- **Secret redaction**: API keys are loaded lazily from `.env` / environment / `~/.node_ai/*_api_key` and never echoed in `--doctor`, error messages, or logs.

---

## 3. Complete REPL Command Reference (All 46 Commands)

Status labels come directly from `docs/capabilities.json`:
- `working` — verified end-to-end offline against real SQLite graphs
- `conditional` — works when its optional dependency, KG table (e.g., `tfidf_index`), or API key is configured
- `unimplemented` — declared command surface whose backend is currently a stub/placeholder

### 3.1 Graph Search, Traversal & Analysis
| Command | Status | Syntax & Key Flags | Backing Module | Purpose |
|---|---|---|---|---|
| `query` | `working` | `query <terms> [--keyword\|--semantic\|--hybrid] [--top N] [--type T]` | `repl/handlers/graph_cmds.py` → `repl/commands/query.py` | Search nodes by keyword, TF-IDF semantic similarity (when `tfidf_index` exists), or hybrid fusion. |
| `explore` | `working` | `explore [term]` | `repl/handlers/kg_mgmt_cmds.py` | Schema-aware guided exploration across any KG schema; launches numbered context menus. |
| `traverse` | `working` | `traverse <node> [--via EDGE] [--depth N] [--incoming\|--outgoing]` | `repl/handlers/graph_cmds.py` → `repl/commands/traverse.py` | Multi-hop BFS/filtered traversal from a starting node. |
| `path` | `working` | `path <source> <target> [--algorithm dijkstra\|bfs] [--weighted]` | `repl/handlers/graph_cmds.py` → `repl/commands/path.py` | Shortest-path discovery between two nodes using `networkx`. |
| `stats` | `working` | `stats` | `repl/handlers/kg_mgmt_cmds.py` | Displays node/edge counts, average degree, dimensional distribution, and top node types. |
| `cluster` | `unimplemented` | `cluster` | `repl/handlers/graph_cmds.py` | Reserved stub for UMAP 2D cluster display (not yet implemented). |

### 3.2 Perceptual Graph Navigation (Local Camera Model)
| Command | Status | Syntax | Backing Module | Purpose |
|---|---|---|---|---|
| `focus` | `working` | `focus <node_id_or_name>` | `repl/handlers/perceptual_cmds.py` → `repl/commands/perceptual.py` | Moves the perceptual focal point to a node (`PerceptualKGReasoner`). |
| `show` | `working` | `show [--depth N]` | `repl/handlers/perceptual_cmds.py` | Lists visible neighbors, edge types, and degree metadata around the current focus. |
| `follow` | `working` | `follow <edge_type_or_target>` | `repl/handlers/perceptual_cmds.py` | Navigates along an outgoing/incoming relationship from the current focus. |
| `back` | `working` | `back` | `repl/handlers/perceptual_cmds.py` | Pops navigation history to return to the previous focal node. |

### 3.3 Multi-KG Management
| Command | Status | Syntax | Backing Module | Purpose |
|---|---|---|---|---|
| `list_kgs` | `working` | `list_kgs [--ml] [--large]` | `repl/handlers/kg_mgmt_cmds.py` | Scans `NLKE_KG_ROOT`, reporting size, node/edge counts, schema type, and ML feature flags (`T`/`E`/`U`/`P`). |
| `use` | `working` | `use <db_name\|path\|default>` | `repl/handlers/kg_mgmt_cmds.py` | Atomically rebinds the REPL, perceptual reasoner, menu navigator, autocomplete, and interaction logger to another KG. |
| `current_kg` | `working` | `current_kg` | `repl/handlers/kg_mgmt_cmds.py` | Prints active KG path, schema capabilities, and table breakdown. |

### 3.4 AI Assistants, Auth & Model Controls (GPT-6-Luna Default)
| Command | Status | Syntax | Backing Module | Purpose |
|---|---|---|---|---|
| `chat` | `conditional` | `chat [clear\|stats]` | `repl/handlers/ai_cmds.py` | Multi-turn KG-context-injected chat loop with active LLM (default: `gpt-6-luna`, `medium` effort). |
| `ask` | `conditional` | `ask <question>` | `repl/handlers/ai_cmds.py` | One-shot KG-grounded Q&A without altering multi-turn chat history. |
| `codegen` | `conditional` | `codegen <description>` | `repl/handlers/ai_cmds.py` | Generates Python/JS code grounded in retrieved KG patterns. |
| `model` | `conditional` | `model [openai <m>\|effort <lvl>\|claude <m>\|gemini <m>]` | `repl/handlers/ai_cmds.py` | Inspects active models, switches provider/model, or adjusts GPT-6-Luna reasoning effort live. |
| `auth` | `conditional` | `auth [openai\|anthropic\|google\|status\|logout [provider]]` | `repl/handlers/auth_cmds.py` | Inspects, configures, or clears session/stored API keys across OpenAI, Anthropic, and Google. |
| `ai_stats` | `conditional` | `ai_stats` | `repl/handlers/ai_cmds.py` | Displays session provider, model, reasoning effort, input/output/reasoning tokens, and optional cost estimate. |
| `haiku_stats` | `conditional` | `haiku_stats` | `repl/handlers/ai_cmds.py` | Backward-compatible alias for `ai_stats`. |

### 3.5 Visualizations (2D TUI & 3D Three.js)
| Command | Status | Syntax | Backing Module | Purpose |
|---|---|---|---|---|
| `visualize` | `conditional` | `visualize` | `repl/handlers/viz_cmds.py` → `tools/textual_viewer.py` | Opens last `query` results in an interactive Textual TUI (requires `textual`). |
| `visualize_3d` | `conditional` | `visualize_3d [node] [--all] [--max N]` | `repl/handlers/viz_cmds.py` → `repl/threejs_graph_renderer.py` | Generates interactive Three.js 3D graph HTML and opens in browser. |
| `viz3d` | `conditional` | `viz3d <query>` | `repl/handlers/viz_cmds.py` | Builds a standalone Three.js cluster HTML for matching KG nodes + asks the active LLM (`gpt-6-luna`) to interpret the graph. |

### 3.6 ML, Pattern Mining & Local Codegen Tools
| Command | Status | Syntax | Backing Module | Purpose |
|---|---|---|---|---|
| `compose` | `conditional` | `compose <goal>` | `repl/handlers/ml_cmds.py` → `tools/agent_composer.py` | Composes an agent configuration from KG patterns matching a goal. |
| `generate` | `conditional` | `generate <goal>` | `repl/handlers/ml_cmds.py` → `tools/prompt_generator.py` | Synthesizes structured prompts from KG pattern nodes. |
| `predict` | `conditional` | `predict <node>` | `repl/handlers/ml_cmds.py` → `tools/hybrid_predictor.py` | Multi-level fallback next-node prediction (Markov interaction history → graph topology → keyword). |
| `pattern` | `conditional` | `pattern show\|update [--min-support N] [--days D]` | `repl/handlers/pattern_cmds.py` → `tools/simple_pattern_miner.py` | Mines frequent query/command patterns from the isolated interaction log DB. |
| `learn` | `working` | `learn [on\|off]` | `repl/handlers/ml_cmds.py` | Toggles in-session command history tracking for pattern learning. |
| `code` | `conditional` | `code <description>` | `repl/handlers/ml_cmds.py` | Legacy StarCoder2-3B local codegen hook (requires `starcoder2-3b.gguf` & `code_kg`). |

### 3.7 Story-Driven Interviews, Multi-AI Planning & MCP
| Command | Status | Syntax | Backing Module | Purpose |
|---|---|---|---|---|
| `start` | `conditional` | `start [project idea]` | `repl/handlers/interview_cmds.py` → `repl/interview/meta_menu.py` | Classifies user intent, generates dynamic 3-act interview questions, and auto-saves drafts after every answer. |
| `interviews` | `conditional` | `interviews [list\|show <id>\|resume]` | `repl/handlers/interview_cmds.py` → `repl/persistence/interviews.py` | Lists, views, or resumes saved/draft project interviews. |
| `collab` | `conditional` | `collab [rounds]` | `repl/handlers/collab_cmds.py` → `multi_ai_planner.py` | Multi-round collaborative planning between the active primary LLM (`gpt-6-luna`) and Gemini, saving consensus plans. |
| `plans` | `conditional` | `plans [list\|show <id>\|search <q>]` | `repl/handlers/collab_cmds.py` → `repl/persistence/plans.py` | Lists, inspects, and searches saved multi-AI Markdown plans. |
| `mcp` | `unimplemented` | `mcp [status\|servers\|tools\|call]` | `repl/handlers/collab_cmds.py` → `repl/assistants/mcp.py` | Reads `~/.node_ai/mcp_servers.json` metadata; tool execution transport is currently unimplemented. |

### 3.8 Session Replay, Errors, Workspace & Shell Utilities
| Command | Status | Syntax | Backing Module | Purpose |
|---|---|---|---|---|
| `replay` | `working` | `replay list\|load <id>\|<session_id>` | `repl/handlers/session_cmds.py` → `tools/session_replayer.py` | Inspects and replays past REPL sessions from the per-graph interaction DB. |
| `export` | `conditional` | `export <session_id> [format]` | `repl/handlers/session_cmds.py` → `tools/session_replayer.py` | Exports a recorded session into a reusable script/workflow artifact. |
| `errors` | `conditional` | `errors [show\|stats\|similar]` | `repl/handlers/session_cmds.py` → `repl/utils/error_logger.py` | Queries `error.db` for historical failures, patterns, and recovery strategies. |
| `workspace` | `working` | `workspace <subcommand> [args]` | `repl/handlers/workspace_cmds.py` | Runs any governed `node_ai` CLI command in a subprocess bound to the active KG & env. |
| `capabilities` / `cap` | `conditional` | `capabilities [goal\|--status\|--workflows]` | `repl/handlers/system_cmds.py` → `repl/capabilities_discovery.py` | Goal-oriented self-documentation and status ledger viewer. |
| `help` | `working` | `help [command]` | `repl/handlers/system_cmds.py` → `repl/help_system.py` | Rich categorized help with usage examples and flag docs. |
| `run` | `conditional` | `run nai\|cascade\|terminal\|<cmd>` | `repl/handlers/system_cmds.py` | Switches REPL modes (`nai>`, `cascade>`, `>`) or executes a shell command. |
| `benchmark` | `conditional` | `benchmark` | `repl/handlers/system_cmds.py` | Reports basic timing/benchmark info. |
| `clear` | `conditional` | `clear` | `repl/handlers/system_cmds.py` | Clears terminal output. |
| `exit` / `EOF` | `working` | `exit` / `Ctrl+D` | `repl/handlers/system_cmds.py` | Leaves `nai>`/`cascade>` back to terminal mode, or exits the REPL cleanly. |

---

## 4. Governed Workspace CLI Reference (`node_ai/cli.py`)

Invoked via `python node_ai_repl.py <domain> ...` (or `python -m node_ai <domain> ...`), supporting `--json`, `--kg-root`, `--db`, `--env-file`, `--state-dir`:

| Domain | Actions | Description |
|---|---|---|
| `query` | `<text> [--limit N]` | Deterministic literal substring search (`literal-v1`) with URI + node ID citations. |
| `studio` | `status`, `graphs` | Inspects KG catalog support & node tables across `NLKE_KG_ROOT` (read-only). |
| `codex` | `status`, `query`, `show`, `ask`, `sources`, `conflicts`, `coverage`, `indexes`, `visualize`, `publish`, `rollback`, `update` | Deterministic retrieval, 2D AntV G6 / 3D Three.js offline visualization, and digest-locked atomic publication/rollback for `codex.db`. |
| `providers` | `status`, `generate [--provider local\|openai\|anthropic\|gemini\|nvidia\|openrouter] [--model M] [--reasoning-effort E] [--response-schema F]` | Inspects provider configuration (no network) or runs one bounded, non-streaming generation request (supports `--reasoning-effort` on OpenAI and JSON-Schema constrained output on local). |
| `playground` | `runtime`, `experts`, `explain`, `run --query Q`, `ablate --query Q --drop E` | Inspects declared local serving lanes/conflicts, lists expert cards, and runs or ablates deterministic expert cascades. |
| `atlas` | `status`, `check`, `context --intent I [--budget-tokens N]` | Interfaces with the offline freshness-checking Project Atlas engine (refuses stale context). |
| `doctor` | *(default)* (`--doctor` alias) | Offline configuration, provenance, dependency, DB schema, and provider diagnostics. |
| `train` | `status`, `catalog` | Inspects historical research catalog (`docs/research-catalog.json`); live training not enabled. |
| `lab` | `status` | Reports Stage 2 agent-lab boundary (not yet enabled). |
| `memory` | `status` | Reports Stage 2 persistent memory boundary (not yet enabled). |

---

## 5. High-Value End-to-End Use Cases

### Use Case 1: KG-Grounded Technical Research with GPT-6-Luna
```powershell
cd D:\RAG-pipeline\Node-AI-V2
python node_ai_repl.py
# Inside nai>:
list_kgs
use unified-master.db
query caching --keyword
ask How should I combine prompt caching with batching based on our KG?
ai_stats
```

### Use Case 2: Interactive Perceptual Graph Exploration
```text
nai> query agent --keyword
nai> focus <node_id_from_results>
nai> show
nai> follow requires
nai> back
nai> path <node_a> <node_b> --algorithm dijkstra
```

### Use Case 3: Deep Reasoning vs. Fast Answers (Dynamic Effort Switching)
```text
nai> model effort low
nai> ask Give a 2-sentence summary of tool composition patterns
nai> model effort high
nai> codegen Build a thread-safe SQLite read-only KG connection pool in Python
```

### Use Case 4: Story-Driven Project Scoping → Multi-AI Consensus Plan
```text
nai> start Build a local RAG evaluation CLI in Python
# Complete the 3-act interview (auto-saved to state_dir/interviews/drafts/current.json after each answer)
nai> collab
nai> plans list
```

### Use Case 5: Offline 2D/3D Graph Exploration (Codex or Active KG)
```powershell
# Offline bundled AntV G6 2D HTML:
python node_ai_repl.py codex visualize --mode 2d --scope overview --visual-limit 500
# Offline bounded Three.js 3D neighborhood HTML:
python node_ai_repl.py codex visualize --mode 3d --center <node_id> --depth 2
# Inside REPL:
# nai> viz3d prompt caching
```

### Use Case 6: Deterministic Automation & CI/Script Integration
```powershell
python node_ai_repl.py query "prompt caching" --limit 5 --json
python node_ai_repl.py studio graphs --json
python node_ai_repl.py doctor --json
```

### Use Case 7: Expert Cascade Investigation & Ablation
```text
nai> run cascade
cascade> experts
cascade> explain
cascade> Where is Luna's identifier tokenizer implemented?
cascade> ablate --drop kg_domain_pack Where is Luna's identifier tokenizer implemented?
cascade> exit
```

### Use Case 8: Session Recording → Reusable Workflow Export
```text
nai> query caching --keyword
nai> traverse prompt_caching --depth 2
nai> replay list
nai> export <session_id>
```
