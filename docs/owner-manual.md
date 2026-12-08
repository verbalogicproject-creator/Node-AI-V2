# Node AI owner manual — baseline and Stage 2 foundation

This manual describes source-backed boundaries and the baseline configuration interface. It is not a whole-system qualification certificate. Use the [Stage 1 delivery receipt](stage1-receipt.md) for final integration and live-provider test outcomes; historical documents describing “production ready” behavior are not substitute evidence.

## Find the owning boundary

| Boundary | Owner and source |
|---|---|
| Application startup and command dispatch | [node_ai_repl.py](../node_ai_repl.py), class `NodeAIREPL` |
| Early environment and diagnostics | [node_ai_runtime.py](../node_ai_runtime.py), `bootstrap`, `doctor_report` |
| Resolved KG locations | [shared_config.py](../shared_config.py), `get_kg_paths` |
| Read-only normalized graph access | [repl/graph_access.py](../repl/graph_access.py) and [universal adapter](../tools/universal_graph_adapter.py) |
| Baseline keyword/TF-IDF/hybrid retrieval | [query command](../repl/commands/query.py) |
| Derived-index retrieval | [miner retriever](../tools/miner_retriever.py) |
| External project integration | [project_graph_query.py](../tools/project_graph_query.py) |
| Guided multi-provider planning | [multi_ai_planner.py](../multi_ai_planner.py) |
| Session persistence | [session_manager.py](../repl/session_manager.py) |
| Research evidence | [research catalog](research-catalog.md), [machine-readable catalog](research-catalog.json) |

`node-ai` is the canonical application target; `node-ai-unified` is the consolidation donor. The `flags` and `eco-system` subdirectories have independent Git ownership. Changes in those repositories must not be flattened into the outer repository. The [consolidation receipt](consolidation.md) records which donor artifacts were preserved.

## Configure and inspect

Use `.venv/bin/node-ai` for the configured console entrypoint, including the optional Anthropic SDK. Use `.venv/bin/python` for application tests. Run these commands from the canonical application directory. The standalone runtime diagnostic is available independently of REPL startup:

```sh
python3 node_ai_runtime.py --doctor
python3 node_ai_runtime.py --doctor --json
python3 node_ai_runtime.py --doctor --kg-root /path/to/kgs --db /path/to/graph.db
python3 node_ai_runtime.py --doctor --env-file /path/to/project.env --state-dir /path/to/state
```

An absolute path to `node_ai_runtime.py` works from another working directory. Diagnostics do not import provider SDKs, contact servers, create state directories, or write into graph databases. Provider `configured` means a credential is present; it does not mean authentication or a live request succeeded.

Configuration precedence is CLI overrides, exported environment, selected/project-local dotenv, then defaults. `--env-file` selects exactly one dotenv file and errors if it does not exist. Without that flag, the canonical application’s `.env` is selected; if absent, the sibling donor’s `.env` is used with `donor-fallback` provenance. Credentials are read in place, never copied into documentation.

The builtin dotenv reader supports literal single-line assignments, optional `export`, quotes and comments. It does not execute shell expressions or expand variable references. Relative paths in dotenv configuration are resolved beside that file. CLI relative paths are resolved against the invocation directory.

| Setting | Default or purpose |
|---|---|
| `NLKE_KG_ROOT` / `--kg-root` | `~/reasoning-graph/kgs` in Ubuntu |
| `NLKE_NODE_AI_DB` / `--db` | `unified-kg.db` under the KG root |
| `NLKE_UNIFIED_DB` | Existing `unified-complete.db`, otherwise `unified-master.db` |
| `NLKE_CODE_KG_DB` | `code_kg.db` under the KG root |
| `NLKE_STATE_DIR` / `--state-dir` | `$XDG_STATE_HOME/node-ai`, otherwise `~/.local/state/node-ai` |
| `NLKE_ERROR_DB` | `error.db` under application state |
| `NLKE_DOC_EMBEDDINGS_DB` | `doc_embeddings.db` under the KG root |

Optional Anthropic dependencies are declared by `.[anthropic]` in [pyproject.toml](../pyproject.toml). Install them into the intended Ubuntu application environment. Model serving remains owned by Termux; a Python dependency installation is not a model-server migration.

The REPL entrypoint integrates the same flags, supports repeatable `--command` execution, and retains `--interactive` and `--session-file`. The delivery receipt determines final integration test status.

```sh
python3 node_ai_repl.py --doctor --json
python3 node_ai_repl.py --command 'current_kg' --command 'query caching'
```

The Stage 1 inventory utility emits a local JSON identity/index ledger without changing source graphs. The generated `docs/atlas` projection supplies bounded source-grounded context; these generated artifacts should be refreshed after implementation changes.

## Follow a query through the system

The REPL dispatches commands to graph operations and specialized helpers. Baseline query supports keyword, TF-IDF and weighted hybrid search. The legacy flag name `semantic` refers to TF-IDF here; it does not imply learned encoder inference.

Graph access normalizes supported schemas into connection-local `nodes` and `edges` views, preserving source data. Source connections use SQLite URI `mode=ro`; query-only protection is enabled after temporary views are created. Unsupported identifiers or relationship mappings raise a schema error. Temporary normalization is not an on-disk migration. Graph switching prepares a replacement normalized connection, reasoner and menu before swapping active services. Interaction histories use source-path-derived names under application state; this separates operational writes from read-only source graphs. State-file collision guards reject source aliases (including symlinks/hardlinks) before writable initialization. Consult the integration receipt for failed-switch and repeated-switch regression results.

The miner retriever is a distinct derived-index path. Do not infer that every REPL keyword query uses dense embeddings, graph propagation or a reranker. Index provenance must identify the source and its digest: same-named graph files can contain different data. A present index is not automatically compatible.

Production Studio sends a versioned JSON request to `tools/project_graph_query.py` over stdin and receives JSON over stdout. The current versions are `node-ai-project-graph-query-v1` and `node-ai-project-graph-results-v1`. The endpoint validates request size, queries and options, and reports graph/embedding identity. Keep this public process boundary; do not replace it with imports of private retriever internals. [Boundary contract](../PRODUCTION_STUDIO_BOUNDARY.md).

## Understand existing capabilities and limits

| Surface | Interpretation |
|---|---|
| Query, exploration, traversal, path, focus/show/follow/back | Graph discovery and navigation; supported schema and fixture tests define qualification |
| Compose, pattern, generate, predict | Pattern assistance and generated planning material; not automatically agent execution |
| Visualize, visualize_3d, viz3d | Optional visual surfaces with external assets/dependencies |
| Replay/export/errors/stats | Operational evidence and session tooling; consult final receipt for migrated state defaults |
| Chat/ask/codegen, model/auth, Haiku statistics | Provider-backed assistance; configured, initialized and live-tested are distinct states |
| Start/interviews/plans/collab | Guided planning workflow; not a general tool-executing multi-agent laboratory |
| MCP | Existing REPL implementation includes placeholder execution |
| Cluster | Existing command has no complete clustering implementation |
| Standalone orchestrator | Existing simulation does not establish safe real-tool execution |

These observations come from [REPL handlers](../node_ai_repl.py), [planning code](../multi_ai_planner.py), and [orchestrator](../tools/agent_orchestrator.py). The [Stage 1 capability ledger](capabilities.md) is the per-command status authority. Do not infer that all rows have passed live smoke tests from their presence in this manual.

## Verify and troubleshoot

```sh
python3 -m unittest discover -s tests_baseline -p 'test_configuration.py' -v
.venv/bin/python -m pytest -q -p no:cacheprovider
```

Configuration tests use synthetic files and SQLite fixtures, isolated environment variables and no network. They cover precedence, invocation-directory independence, missing explicit dotenv, donor fallback provenance, redaction, source preservation and import safety.

For a missing graph, inspect resolved paths before creating anything. For an unsupported schema, retain the source and inspect its identifier/edge mappings. For an unavailable index, distinguish missing artifacts from stale provenance. For provider trouble, separate missing SDK, absent credential, initialization, authentication and network failure. Never paste credential values into diagnostic reports.

The application’s Ubuntu process coordinates retrieval and experiments; Termux owns the serving environment chosen for lower overhead and GPU/NPU support. Hardware acceleration is backend-specific and must be measured. Do not infer CUDA support from the presence of an optimization in upstream Soup.

## Stage 2 design inputs

The next upgrade has four proposed sections: query/retrieval, KG-RAG engineering studio, training/fine-tuning, and multi-model agent orchestration lab. Reuse verified research components through explicit adapters and evaluation contracts. Keep graph embeddings, trained specialist encoders, deterministic projections, classifier/GraphAgent experiments and transformer fine-tuning distinct in inventory and UI.

A model registry should eventually connect a source graph digest, tokenizer, checkpoint, runtime and evaluation receipt. This is a proposed interface, not a Stage 1 implementation claim. Retraining, ONNX export, ULTRA activation, and Opus’s loader are outside this baseline.


## Session cost and architectural context

`haiku_stats` distinguishes an initialized client from a successful live call. No billing estimate is shown unless both `NODE_AI_HAIKU_INPUT_USD_PER_MILLION` and `NODE_AI_HAIKU_OUTPUT_USD_PER_MILLION` contain finite, nonnegative explicit rates. Estimates apply only those rates to recorded tokens; they are not provider bills.

Use `python3 tools/atlas_context.py --check` to check owner-context freshness and `python3 tools/atlas_context.py --intent "retrieval graph switching" --budget-tokens 1800 --format json` for bounded source-cited context. See [Atlas refresh and proof limits](atlas/README.md). External research aliases are mapped privately in local application state, not embedded as machine-specific source paths in this manual.

## Stage 2 foundation checkpoint and manual gate A

Status: locally implemented and regression-tested first increment; awaiting the owner's manual acceptance. This is **not completion of Stage 2**, the whole Phase 1 service extraction, or the benchmark qualification portion of Phase 0. No model promotion, provider invocation, source-KG migration, commit or deployment occurred.

The approved direction is custom, phone-first engineering: current 0.1M–4M experiments aim toward approximately 100M-class capabilities on defined tasks. Parameter count is not capability proof. Model-only results and retrieval/tool-assisted system results must remain separate. The full benchmark manifest, comparison cohort and held-out task qualification are still pending; no equivalence is established.

### Implemented interface

`node_ai/cli.py` provides the new command surface, `node_ai/contracts.py` its versioned request/result contracts, and `node_ai/services.py` the read-only services. Provider SDKs, model backends and the legacy interactive UI are not imported for new-command startup. The console, `python -m node_ai`, canonical script and donor compatibility script reach this surface. No-argument startup and legacy `--command` usage are retained.

| Command | Available now | Explicitly not implemented here |
|---|---|---|
| `query TEXT --limit N` | Read-only literal graph search, normalized schemas, node citations | Learned embeddings, BM25, graph expansion, generated answers |
| `studio graphs` | Source catalog, supported/unsupported status | Recipes, graph writes, publication |
| `train catalog` | Existing research families and evidence limits | Training, new model validation, promotion |
| `providers status` | API-key/CLI detection plus local adapter configuration validation without a request | Authentication or entitlement checks |
| `providers generate` | Explicit bounded non-streaming generation through an authenticated loopback OpenAI-compatible endpoint | Remote providers, streaming, retries/fallback, routing, or model qualification |
| `memory status`, `lab status`, `studio status`, `train status` | Available/planned boundary inspection | New memory or agent execution |
| `doctor` | Existing offline diagnostics under a versioned envelope | Live runtime qualification |
| `atlas status/check/context` | Installed engine detection, official freshness checks/context | Silent refresh, new semantic indexing, installed-engine repair |

New `--json` output uses `node-ai-response-v1`; failures carry stable codes and nonzero exit status. The historical `--doctor --json` envelope remains unchanged. Literal search escapes SQL by binding values, ranks exact names first then name/ID, bounds result count/excerpts and uses a query deadline. Its SQLite ASCII case folding and live, non-snapshot-bound provenance are explicit. It is not the same algorithm as the legacy keyword/TF-IDF modes; those remain available via `--command`.

The local generation surface, all flags, environment variables, schemas, limits, stable error codes, Gate B0 fixture, and adverse first Qwen result are documented in [`providers/LOCAL-TEXT-GENERATION.md`](providers/LOCAL-TEXT-GENERATION.md). The structural citation contract is documented in [`providers/STRUCTURED-EVIDENCE-ANSWERS.md`](providers/STRUCTURED-EVIDENCE-ANSWERS.md). The [`natural-language router manual`](providers/NATURAL-LANGUAGE-COMMAND-ROUTER.md) and its [generated 30-route registry](providers/command-router-registry-v1.json) expose every current command, typed model-settable argument, bound, effect, disabled route, shortcut, error, and proof limit. The offline foundation is implemented and mock-tested, but it is not connected to `nai>`, a model, or real handlers. Five remote providers — NVIDIA, Gemini, Anthropic, OpenAI, and OpenRouter — now have offline-tested adapters reachable through `providers generate --provider`, documented in [`providers/REMOTE-PROVIDER-ADAPTERS.md`](providers/REMOTE-PROVIDER-ADAPTERS.md); `remote_adapter_available` in `providers status` reports only that the adapter module imports, never that a key works. Of the five, only NVIDIA and Gemini have ever made a live call, each on explicit owner request and neither under a formal Gate B run. Bounded schema-constrained generation is available for the local provider via `providers generate --response-schema` ([`providers/STRUCTURED-OUTPUT.md`](providers/STRUCTURED-OUTPUT.md)); remote providers refuse it. A valid `providers status` record means configuration passed local validation; it does not mean authentication or a live request was verified. Gate B0 produced two clean manual passes out of four. The clarified Gate B1 automated 4/4; manual review accepted the individual extraction, classification, and abstention cases but rejected cited RAG output for uncited duplicate claims. No model routing/default was promoted.

`playground experts/explain/run/ablate` implements a deterministic expert cascade, documented in
[`providers/RESEARCH-LEDGER-CASCADE.md`](providers/RESEARCH-LEDGER-CASCADE.md). Four cascades
are registered over seven experts: `research-ledger` (five stages — four in-process plus one live
reachability-gated cross-encoder rerank, over an external, non-vendored research-evidence
ledger — see [`providers/LOCAL-ENDPOINT.md`](providers/LOCAL-ENDPOINT.md)),
`kg-lookup-full-original-system`/`kg-lookup-eco-corpus-kg` (one shared expert, over two
structurally different external graph systems — `query-full-original-system.py`'s
`query-result/v1` envelope and `eco-query.py`'s bare node array — proving the cascade/registry
plumbing is corpus-neutral by construction), and `miner-lookup-unified-kg` (one expert wrapping
the pre-existing `tools/miner_retriever.py` 5-signal hybrid retrieval over a real project KG,
added post-Phase-5 per a 2026-09-17 alignment review; no answer key exists to grade it either).
`ablate` runs a cascade with one non-terminal stage
removed, for per-expert marginal-gain measurement; its first real use found and fixed two genuine
bugs — a scoring bug in how candidates from different stages were merged (Phase 3), and,
building the rerank stage (Phase 4), that `providers generate --provider local` and
`generate_text` required a bearer-key file even against llama-swap/the RAG stack, which issue
none at all; `api_key_file` is now optional, gated purely by the existing loopback-only endpoint
check rather than key presence. `runtime` declares the three local model-serving lanes discovered
on this device and their conflicts (`providers/LOCAL-SERVING-LANES.md`); `ledger-rerank` targets
one of those same lanes (`:8144`) but is a separate code path from `runtime`'s own declaration —
it probes reachability itself before every attempt and falls back to the pre-Phase-4 pipeline,
unchanged, whenever the endpoint doesn't answer. Measured on the real frozen 36-case development
split: 89% overall, 100% correct abstention on insufficient-evidence cases -- this figure predates
`ledger-rerank`, which has made no live call anywhere in this codebase; its actual effect on
recall remains an explicit, unstarted Gate B action. No live model call, no Gate B evidence, and
no routing/default promotion is claimed here.

Inside the REPL use `workspace query caching --json`, `workspace studio graphs`, or `workspace --help`. This invokes the same CLI in a run-only child, forwards the active graph and preserves parent configuration. Legacy execution flags are rejected by that child. The surrounding legacy REPL can still write its ordinary operational history; workspace inspection itself does not create a new state store.

Node AI independently rejects oversized/invalid estimated Atlas selected-context budgets. This estimate is not a tokenizer-exact bound on the entire transport envelope. The external Atlas correctness work is isolated; see the [Atlas upgrade report](atlas-toolkit-upgrade-report.md).

### Observed verification

On 2026-09-12 the canonical offline suite passed **95 tests and 52 subtests**, with two opt-in live tests skipped. It covers the retained baseline plus new workspace contracts, three graph schemas, literal SQL/flag inputs, source preservation, no-state inspection, offline provider redaction, run-only rejection of legacy execution, active-graph forwarding, cancellation, and checked-patch safety. The local editable console was refreshed without dependency downloads.

Actual read-only CLI checks found 64 databases, 43 supported graphs, and six research families. The separate research audit matched all five inspected SpecialistKG artifact hashes and validated 12 NLKE manifest artifacts. These are artifact checks, not reproduced model quality. A separate pinned 2B GraphAgent experiment is not counted as a micro-model or approximately 100M comparator. SpecialistKG cache/checkpoint lineage and classifier natural-language coverage remain research gaps.

### Manual test now — stop before provider work

From the canonical application root:

```sh
.venv/bin/node-ai --help
.venv/bin/node-ai doctor --json
.venv/bin/node-ai studio graphs --json
.venv/bin/node-ai query caching --limit 3 --json
.venv/bin/node-ai providers status --json
.venv/bin/node-ai train catalog --json
.venv/bin/node-ai memory status
```

Expected: paths point to the intended KG root; query output contains node citations (or an honest empty list); provider status performs zero network requests and does not claim verified authentication; training/memory/lab clearly show the unbuilt actions. `train run` must fail with an invalid-argument error rather than simulate training. Check the REPL's `workspace --help` and a workspace query after `use` selects another graph. No keys or private dataset examples should be pasted into feedback.

Wait for the owner to confirm or report problems at this gate. A successful automated test run does not waive the manual pause.

### Codex knowledge candidate and complete assembly ledger

Phase 1B now has a tested, deterministic `codex.db`. Its full CLI, schema, source, retrieval,
visualization, update, and troubleshooting surface is in
[`docs/codex-db/USER-MANUAL.md`](codex-db/USER-MANUAL.md). The original manual-test artifact was
`/tmp/codex-a.db`; the accepted Phase 1B.3B database is published at the configured KG root and
available through default resolution.

The owner clarified that the supplied systems, frameworks, tools, pipelines, playbooks, and model
experiments are distributed natural parts of Node AI. The
[`implementation obligations`](implementation-obligations.json) are the authoritative completion
ledger. Each item must become integrated, reimplemented behind a shared contract, retained as a
named experimental track with a gate, or superseded with evidence. Inventory alone is not
completion. [`dirty-repository-ledger.md`](dirty-repository-ledger.md) records the current
outer/sibling state, and [`donor-integration-ledger.md`](donor-integration-ledger.md) records the
assembly route.

Every checkpoint begins with staged-index inspection. Use
`python tools/checkpoint_guard.py --allow-prefix extra/node-ai/` from the enclosing repository, then
review `git diff --cached --name-status` before committing.

The [risk-based testing strategy](testing-strategy.md) selects focused tests during implementation, affected integration checks at phase closure, and one complete offline run after the final executable change before checkpoint. Documentation-only corrections do not repeat unchanged executable evidence; every staged modification still repeats the staged-index guard and cached diff inspection.

### Remaining implementation sequence and pause points

| Phase | Next work / dependency | Manual stop |
|---|---|---|
| 0 remainder | Freeze task manifest, verified model inventory and comparators, including the [four-model local generation/NVIDIA research cohort](research/local-generation-cohort-2026-09-12.md); keep private datasets local | Before downloading/selecting a new comparison model |
| 1 remainder / 2 | Local transport, structured evidence validation, typed command routing, six capability-specific inference profiles, and an execution-free 12-calibration/36-holdout evaluator are implemented offline. Next approve exact Qwen3.5 2B identities and calibration budget; stop early on failure, freeze one profile, then separately approve the holdout. Read-only handler and `nai>` integration, streaming/cancellation, remote adapters, and per-capability comparison remain. | Gate B: approve each exact provider/model/backend/launcher, fixture/profile/request budget, opening of a locked holdout, and any move from proposal scoring to real execution |
| 3 / 4 | Shared retrieval, code/docs ingestion, bounded context and governed memory | Gate C: inspect citations, stale/deleted data, project isolation and fact promotion before real memory import |
| 5 | KG-RAG recipe/build/evaluation studio | Gate D: review candidate graph/index diff before publication or activation |
| 6 / 7 | Reproducible training framework and mobile optimization experiments | Gate E: approve exact model/data/backend/resource limits before first training or hardware stress run |
| 8 | Bounded real-tool orchestration | Gate F: verify permissions/cancellation in fixtures before enabling external effects |
| 9 | Integrated qualification, owner docs and Atlas visual checks | Gate G: owner acceptance after final automated and manual verification |
| 10 | Final placeholder | Ask for closing instructions; no automatic commit, push, deploy, cleanup or server replacement |

Ubuntu `apt`, native Termux `pkg`, and source builds are complementary options. Keep ARM64 architecture and glibc/Bionic ABI distinctions explicit; PRoot is not x86 emulation. Coordinate from Ubuntu and execute hardware-facing backends in their qualified native environment. No extra system packages were required by this increment.

The [checked patch workflow](patcher-workaround.md) addresses the current native helper failure without disabling sandbox settings. Existing source edits and all donor repositories are preserved.
