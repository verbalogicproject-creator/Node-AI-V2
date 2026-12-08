# CLAUDE.md — Node-AI-V2

Standalone, modularized Node AI REPL and governed `node_ai` workspace refactored out of the legacy `node-ai` monolith.

## Architecture Overview

- **`node_ai_repl.py`** (~145 lines) — Thin CLI entrypoint and compatibility facade re-exporting `NodeAIREPL`, `REPLConfig`, OAuth clients, assistants, persistence managers, and `main()`.
- **`node_ai_runtime.py` & `shared_config.py`** — Early dotenv/CLI bootstrap, `--doctor` diagnostics, and KG path resolution (defaults to `NLKE_KG_ROOT` in `.env`, auto-detecting `D:\RAG-pipeline\graph\reasoning-graph\kgs`).
- **`node_ai/`** — Governed, stdlib-first read-only workspace CLI (`query`, `studio`, `providers`, `playground`, `codex`, `atlas`, `doctor`). Never eagerly imports `node_ai_repl`, `rich`, `numpy`, or `anthropic`.
- **`repl/`** — Modular interactive REPL implementation:
  - `repl/config.py` — `REPLConfig`
  - `repl/shell.py` — Core `NodeAIREPL` shell (lifecycle, read-only DB binding/switching, state-path safety, autocomplete, `cmdloop`)
  - `repl/auth/` — Shared `BaseOAuth2Client` + `AnthropicOAuth` (port 8765) & `GoogleOAuth` (port 8766)
  - `repl/assistants/` — `OpenAIAssistant` (primary default: `gpt-6-luna`, `reasoning_effort="medium"`), `HaikuAssistant` (optional Claude fallback), `GeminiAssistant`, `MCPAssistant`
  - `repl/persistence/` — `InterviewPersistenceManager`, `PlanPersistenceManager`
  - `repl/interview/` — `IntentParser`, `DomainAnalyzer`, `MetaMenuGenerator`
  - `repl/handlers/` — 14 focused command handler mixins (`workspace_cmds`, `graph_cmds`, `viz_cmds`, `ml_cmds`, `pattern_cmds`, `perceptual_cmds`, `kg_mgmt_cmds`, `ai_cmds`, `auth_cmds`, `interview_cmds`, `collab_cmds`, `session_cmds`, `system_cmds`, `dispatch_mixin`)
  - `repl/commands/` — Pure command backend engines (`query`, `traverse`, `path`, `perceptual`, `ml_tools`)
  - `repl/graph_access.py` & `repl/state_safety.py` — Read-only `?mode=ro` + `PRAGMA query_only=ON` graph access and writable state isolation
  - `repl/utils/` — `InteractionLogger` and `ErrorLogger`
- **`tools/`** — Graph adapters (`universal_graph_adapter.py`), perceptual reasoner, TF-IDF indexer, session replayer, pattern miner, and hybrid retrieval miners.
- **`docs/`** — Runtime capability ledger (`docs/capabilities.json`), research catalog, Atlas, and Codex contracts.
- **`tests_baseline/`** — Regression test suite (`pytest`).

## Quick Commands

```powershell
# Interactive REPL
python node_ai_repl.py

# Diagnostics (offline, read-only)
python node_ai_repl.py --doctor

# One-shot commands
python node_ai_repl.py --command "stats" --command "query caching --keyword"

# Run test suite
python -m pytest tests_baseline/test_repl.py tests_baseline/test_configuration.py tests_baseline/test_commands.py tests_baseline/test_graph_access.py tests_baseline/test_safety_integration.py tests_baseline/test_replay_import_boundary.py tests_baseline/test_workspace.py tests_baseline/test_modular_architecture.py -v
```

## Safety Invariants
- Source KG SQLite databases are opened read-only (`?mode=ro` + `PRAGMA query_only=ON`) and never mutated.
- Writable operational state (`interactions-*.db`, `error.db`, `history`, `interviews/`, `plans/`) lives strictly inside `state_dir` and is verified not to alias any source DB.
- Never commit `.env` (gitignored); update `.env.example` for new configuration variables.
