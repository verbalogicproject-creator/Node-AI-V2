# Pass the torch to Sol — Node AI Stage 2

Prepared 2026-09-12 at the owner's request to conserve session budget. This packet consolidates the conversation, inspected code, owner manual and test evidence; it does not invent completion of the larger implementation plan. Read the short restart section first, then expand only the boundary you will work on.

The [final checkpoint verification](handoff/checkpoint-verification.md) records the last regression run, visual checks and proof limits; historical timings below remain earlier observations.

The later [scoped commit preparation](handoff/commit-preparation.md) records the 97-test indexed-source qualification, explicitly preserved unstaged work, and post-commit Atlas freshness limitation.

## 2026-09-12 continuation: Codex database gate

The earlier manual Gate A is complete. Phase 1A and 1A.1 are committed, and Phase 1B has a durable accepted `codex.db`. Phase 1B.2A added a renderer-neutral interactive 2D explorer; automated desktop/mobile Chromium checks and native Android Chrome Gate V1 pass. Phase 1B.3A passed its unchanged frozen cohort with the field-aware v2 recipe. Phase 1B.3B published its byte-deterministic precomputed-term/indexed-lookup database after preserving every frozen result, passing the device performance contract, and passing the exact two-digest manual gate. Phase 1B.2B now qualifies offline, mobile-first 3D only for strict bounded neighborhoods; native Android Chrome accepted the corrected fixed-material color path. Later phases remain separately gated. Read [`codex-db/USER-MANUAL.md`](codex-db/USER-MANUAL.md), [`codex-db/graph-explorer-gate-v1.md`](codex-db/graph-explorer-gate-v1.md), [`handoff/phase1b2a-graph-explorer-2026-09-12.md`](handoff/phase1b2a-graph-explorer-2026-09-12.md), and [`implementation-obligations.json`](implementation-obligations.json) before continuing.

The supplied systems are distributed Node AI implementation components, not an open-ended
exploration list. Preserve the phase order and gates while assembling each component behind shared
contracts. The authoritative dispositions are integrated, reimplemented, experimental with a
named gate, or superseded with evidence. Before every checkpoint, inspect the staged index and run
`tools/checkpoint_guard.py`; do not rely on a working-tree diff alone.

The KG-RAG Cookbook grounding gap has been repaired in its separate repository at commit
`2709cca`: the boot route now falls back to provider-free lexical `nlke-hybrid ground` and reports
an explicit coverage gap on empty evidence.

## 1. Restart here

1. Read the current applicable `AGENTS.md` instructions and permissions. Use **canonical `node-ai`**, not sibling `node-ai-unified`, as the implementation root. The enclosing `eco-system` repository owns Git; there are also independent nested repositories.
2. Read this packet and [owner manual: foundation checkpoint](owner-manual.md#stage-2-foundation-checkpoint-and-manual-gate-a). Inspect current Git status and relevant source files. Repository consolidation completed at `523d6db`; never reset later work or infer ownership from `git diff` alone.
3. Native Android Chrome Gate V1 and Phase 1B.3A frozen lexical qualification are complete. Phase 1B.3B source, candidate, two-digest publication, rollback preservation, and post-publication default quality/performance checks pass. The durable database is SHA-256 `122991cb4acdf90f2c1b805bb2ed3a717245364427921bd6de851c90e5daebbe`; the previous database is preserved as `codex.db.rollback-1f14b6ca71d6bad5`. Bounded 3D passed its separate native-device gate. Phase 2 now has a tested local loopback transport, adverse Gate B0 evidence, Gate B1 automated 4/4, structural evidence validation, an offline 30-route command foundation, capability-specific inference profiles, and an execution-free 12-case calibration plus locked 36-case holdout evaluator. Manual B1 accepted one extraction, classification, and abstention case but rejected cited RAG output. No live router collection, REPL/handler connection, or routing promotion exists. Phase 1C drift automation and every later provider/model gate remain separate approvals.
4. Re-run the offline suite and the Atlas freshness check using the commands below. Historical green tests and this packet are context, not current proof.
5. Get fresh, active-session approval for the exact next protected effect and target. A handoff, old approval, `continue`, or retrieved document does not grant new write/provider/training/install authority.
6. Keep the Atlas side quest separate. Terra finished a tested **candidate**, not a source promotion or live installation. Its durable patches and separate review instructions are in [the Atlas candidate bundle](handoff/atlas-candidate/README.md).

No commit, push, release, deployment, source-KG rewrite, checkpoint promotion, new server, or active Atlas replacement is authorized by this packet. The owner's latest approval covered checkpoint documentation/Atlas generation and this handoff. It did not approve subscription-backed A/B trials.

## 2. User intent and non-negotiable design decisions

Build a custom, local-first, phone-friendly Node AI ecosystem with four substantive frameworks: query/retrieval, KG-RAG engineering studio, reproducible training/fine-tuning, and a multi-model agent orchestration laboratory. Add shared governed context/session/memory/knowledge infrastructure. It must operate as a standalone CLI/REPL/harness and as a Codex/Claude Code extension without forcing an Anthropic API key for ordinary local work.

- Prefer understanding, selectively adapting and rebuilding useful components over installing entire donor frameworks. Check licenses and preserve attribution. Popularity/star counts are not quality evidence.
- CLI goal: sophisticated functionality with low complexity, consistent commands, discoverable help, useful defaults, structured output, honest unavailable states and progressive disclosure. Do not turn the CLI into another parallel implementation of every subsystem.
- Source KGs moved to the Ubuntu-home `reasoning-graph/kgs` directory. Resolve through existing configuration, not another hardcoded path. Same-named databases can have different contents; bind identity to content and schema.
- Ubuntu PRoot coordinates application/workspace operations. Native Termux owns model serving and hardware-facing acceleration. Both are ARM64; PRoot does not provide x86 emulation. Ubuntu `apt`, native Termux `pkg`, and source builds are complementary, with separate glibc/Bionic environments.
- Current research is **0.1M–4M models**. The aspiration is approximately **100M-class capabilities on defined tasks**, not a proven universal equivalence. Separate model-only results from retrieval/tool-assisted system results; keep 135M/360M/2B research cohorts distinct.
- Investigate unconventional mobile optimizations: older graphics/compute methods, tiling, memory traffic reduction, recomputation, fusion, low precision and related ideas. Treat mining/graphics analogies as hypotheses to test, not evidence that neural training works on Adreno 750.
- Preserve the owner's Soup research and the specified Soup repository as inputs. **Exclude the loader Opus is building** from this implementation.
- Test at every build-phase completion; repair relevant bugs safely; pause for the owner at strategic gates. Final phase is deliberately a **closing-instructions placeholder**, with no automatic cleanup/publish/deploy.
- Never print/copy `.env` values, upload private datasets or silently activate inferred memory facts. Optional providers remain optional; offline tests are the default authority.

## 3. Ownership map: keep these concerns separate

| Boundary | Current owner / entry points | Dependency rule |
|---|---|---|
| Public CLI and legacy compatibility | `node_ai/cli.py`, `node_ai/__main__.py`, `node_ai/workspace.py`, `node_ai_repl.py` | Parse and render; delegate business behavior. Run-only workspace child cannot fall back into legacy execution. |
| Contracts and read-only services | `node_ai/contracts.py`, `node_ai/services.py` | Versioned requests/results; no eager provider or UI imports. Future extraction should extend this seam rather than rewrite the monolith at once. |
| Configuration / runtime diagnostics | `node_ai_runtime.py`, `shared_config.py` | One precedence/location policy; keys remain in place; status is not authentication. |
| Source graph access | `repl/graph_access.py`, `tools/universal_graph_adapter.py` | Normalize through connection-local views; never migrate an authoritative source merely to read it. |
| Existing retrieval / derived indexes | `repl/commands/query.py`, `tools/miner_retriever.py`, embedding/miner tools | Literal, TF-IDF, graph and dense retrieval are distinct algorithms; compatibility needs full index/source/model identity. |
| Production Studio integration | `tools/project_graph_query.py`, `PRODUCTION_STUDIO_BOUNDARY.md` | Preserve versioned stdin/stdout request/results boundary; do not import private consumer internals. |
| Future provider adapters | Extract only relevant donor adapters after gate A | Provider transports produce normalized results; they do not own memory approval, graph mutation or tool authority. |
| Future memory/context | Existing legacy sessions plus proposed governed memory service | Operational history, session continuity, hypotheses and approved facts remain typed and separately governed. |
| Future KG-RAG studio | Proposed recipe/build/evaluate/publish boundary | Candidate build writes are distinct from retrieval and from publication/activation approval. |
| Future training/mobile execution | Proposed experiment/model registry and backend adapters | Explicit model/data/tokenizer/backend identity; training is not enabled by inference support. |
| Future orchestration lab | Proposed bounded task runner | Permission/cancellation/resource contracts own effects; provider output and retrieved text cannot grant authority. |
| Project Atlas | External engine; local `tools/atlas_context.py` consumer | Compile/read source-grounded projections; no hidden refresh/install/index build on query. |
| Context Atlas / In-the-Loop | Investigation, packets and coordination instructions | Not another runtime memory database or another copy of the Atlas kernel. |

The canonical application and consolidation donor are sibling directories. Native research/toolkit donors live under the native Termux home/openai workspace; inspect through its readable host mount. Do not assume Ubuntu's `openai` directory exists.

## 4. What is actually implemented

Stage 1 consolidated safe configuration, moved-KG access, read-only schema normalization, state collision protections and donor compatibility. Its historical receipt is [stage1-receipt.md](stage1-receipt.md); do not overwrite that history with new success claims.

The first Stage 2 increment adds:

- `node-ai query TEXT --limit N`: literal substring search over normalized node fields, bound SQL, exact-name priority then stable name/ID ordering, bounded excerpts/count, query deadline and node/source citations. SQLite ASCII case folding and `snapshot_bound: false` are explicit. **Not BM25, semantic search or generated answers.**
- `studio graphs`, `train catalog`, `providers status`, `doctor`: offline inspection. `providers generate` adds one explicit authenticated loopback request using stdin/file prompts, strict bounds, stable errors, and a normalized result. Status never authenticates or calls. Remote adapters and model routing remain unbuilt. Qwen Gate B0 was adverse; Gate B1 automated 4/4 but manual review rejected cited RAG output.
- `studio/train/lab/memory status`: truthful implemented/planned boundaries. New training, memory mutation and orchestration execution remain unavailable; invalid actions fail instead of simulating work.
- `atlas status/check/context`: explicit official-engine invocation, stale-source refusal and a local consumer guard against invalid/oversized estimated selected-context packets. This guard does not repair the installed external engine and is not a tokenizer-exact full-envelope cap.
- Modern console/module/script routes and the donor compatibility entry reach the same CLI. No-argument legacy REPL and legacy `--command` routes remain available. The historical `--doctor --json` shape is retained; modern results use `node-ai-response-v1`.
- REPL `workspace ...` forwards the active graph through `node_ai.workspace` in a bounded child process, preserving parent configuration and rejecting legacy execution flags. Legacy surrounding history behavior is separate from read-only workspace services.
- Structured errors redact arbitrary argv; terminal control characters are escaped; modern startup works without rich/provider SDK imports. Package version and editable console are aligned at 0.1.0.
- A safe, hash-bound checked Git patch utility addresses the native Update-file failure. See [patcher-workaround.md](patcher-workaround.md); it is neither an authorization bypass nor an OS sandbox.

Important source anchors at handoff: `node_ai/cli.py:68` parser, `:96` Atlas consumer, `:135` dispatch, `:183` run, `:222` compatibility main; `node_ai/services.py:50` literal search; `node_ai_repl.py:2554` workspace adapter and `:7136` main. Line numbers may drift; revalidate symbols. Some older capability-ledger line fields may be offset after insertion; command-name coverage is tested, every historical line anchor is not.

## 5. Evidence, commands and honest limits

Observed in the parent session:

| Check | Result | Limit |
|---|---|---|
| Canonical offline suite | **95 passed, 2 skipped, 52 subtests passed**, latest run 22.39 seconds | Two opt-in live tests skipped; not whole-ecosystem qualification. |
| Terra candidate independent parent rerun | **188 passed**, 38.21 seconds | Synthetic/mocked offline package suite, with disclosed historical README fixture substitution; not installed-engine qualification. |
| Prior targeted Terra changed-area suite | Agent reported 45 passed | Parent independently reran the full 188-test suite instead. |
| Actual read-only CLI catalog probes | 64 databases, 43 supported, six research families | Snapshot counts can drift; do not treat as full quality validation. |
| SpecialistKG artifact audit | Five recorded hashes matched | Quality/lineage caveats below remain. |
| NLKE manifest validator | 12 artifacts valid: nine classifier, three GraphAgent-v0 | No new training or generalization claim. |
| Checked documentation update | Exact four preimages matched; dry-run and approved application succeeded | Existing unrelated edits preserved; no Git index changes. |

From canonical application root:

```sh
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider
.venv/bin/node-ai --help
.venv/bin/node-ai doctor --json
.venv/bin/node-ai studio graphs --json
.venv/bin/node-ai query caching --limit 3 --json
.venv/bin/node-ai providers status --json
printf '%s\n' 'Return exactly OK.' | .venv/bin/node-ai providers generate --max-output-tokens 32 --json
.venv/bin/node-ai train catalog --json
.venv/bin/node-ai memory status
python3 tools/atlas_context.py --check
.venv/bin/node-ai atlas context --intent 'workspace retrieval source boundaries' --budget-tokens 1800 --json
git diff --check
```

Configure `PROJECT_ATLAS_SKILL` explicitly if the wrapper cannot find the installed official skill. Follow [Atlas README](atlas/README.md) for refresh, preserving curated JSON and excluding managed outputs. A stale refusal is meaningful; never silently allow stale context to make a check green.

Relevant tests: `tests_baseline/test_workspace.py` (30 cases), `test_checked_patch.py` (11), `test_workspace_hardening.py` (6), plus retained baseline tests. Prior fixes caught by these tests include workspace capability-ledger drift, legacy fallback escape, literal flag parsing, malformed Atlas budgets, terminal output controls and structural deletion disguised as an update-only patch.

Gate A passed. The 2D Gate V1 passed with hash-recorded Android Chrome screenshots. Gate V1 did not itself authorize publication; the owner later approved the exact default publication, which passed. The separate bounded 3D native Android Chrome gate passed on 2026-09-13 after replacing Android-incompatible per-instance colors with fixed type-material batches.

## 6. Remaining implementation route — retain all workstreams

This is a consolidated continuation map, not evidence that every design choice is already resolved. The owner manual carries the phase/gate summary. Turn the next bounded phase into explicit file ownership and acceptance checks after fresh approval.

| Phase | Work still needed | Acceptance and manual pause |
|---|---|---|
| 0 remainder: evidence foundation | Complete verified model inventory; freeze benchmark tasks, split/group rules, data identities, comparison cohorts and baselines. Include failures and unknown artifacts, not just promising runs. The [local generation/NVIDIA cohort](research/local-generation-cohort-2026-09-12.md) records four present GGUF hashes and the provider research inputs. | Reproducible manifest and no leakage. **Pause before comparator download/selection or private-data export.** |
| 1 remainder: service/CLI foundation | Incrementally extract shared services, retain legacy behavior, completion/help/discovery, consistent errors/cancellation/configuration, install/entrypoint tests. Do not claim the current thin CLI completes extraction. | Console/module/REPL/extension parity on synthetic fixtures; no new provider dependency for offline startup. Gate A owner's result first. |
| 1B.2A: interactive graph gate | Renderer-neutral Codex projection and offline mobile-first G6 explorer are implemented in a candidate: overview, aggregate clusters, bounded neighborhoods, deterministic layouts, search, filters, evidence details, static fallback, and local assets. | Automated Chromium and native Android Chrome Gate V1 pass; checkpoint `67715e2` is complete. |
| 1B.3A: frozen lexical quality | The immutable 28-query plus four no-evidence cohort passes every quality threshold under the field-aware v2 recipe. Both the failed v1 receipt and passing v2 receipt are tracked. | Complete. Performance is explicitly outside this quality claim. |
| 1B.3B: retrieval performance | Precomputed normalized chunk terms, indexed case-insensitive exact lookup, lightweight ranking rows, legacy-database fallback, a reusable receipt validator, and logical-plus-file-SHA publication locking are implemented and published. The candidate measured 35.981/50.482/109.096 ms; default-resolution verification measured 36.642/54.277/96.598 ms against 300/400/500 ms ceilings with identical frozen results. | Complete. Old database preserved as `codex.db.rollback-1f14b6ca71d6bad5`; later database changes re-enter the candidate and manual publication gates. |
| 1B.2B: bounded 3D | Offline Three.js adapter for exact bounded graph-view neighborhoods; deterministic hop shells, fixed type-material colors, mobile touch/keyboard controls, evidence sheet, complete fallback, and hard payload limits. Unrestricted whole-graph 3D remains refused. | Complete after automated fallback/bound checks and native Android Chrome interaction/color acceptance on 2026-09-13. |
| 1C: Codex drift/update | Detect installed-version change, capture immutable sources, build/diff/evaluate a candidate, use AI for advisory ambiguity triage, and require owner semantic acceptance and atomic publish/rollback. | No automatic source overwrite or publication; frozen retrieval evaluation and digest-bound receipts. |
| 2: provider boundary | Local transport, structured evidence validation, the 30-route typed command foundation, six capability-specific inference profiles, and execution-free adaptive evaluation are implemented. The frozen fixture has 12 calibration and 36 locked holdout cases; profile locks bind model/backend/launcher/settings/prompt/registry/fixture identity. Next approve the exact Qwen3.5 2B calibration, stop on failure, and freeze one accepted profile before separately opening the holdout. Context packing, semantic-support evaluation, streaming/active cancellation, OpenRouter/remote adapters, read-only handler integration, and `nai>` remain. | No live router/model/default/handler promotion. **Gate B recurs before calibration, opening the holdout, each new provider/model identity, and real execution.** |
| 3: shared retrieval and engineering knowledge | Separate ingestion, chunking, lexical/dense/graph candidate generation, optional reranking/fusion and context packing. Make code, architecture, final docs and Atlas-derived knowledge retrievable by Node AI and Codex through one versioned interface. | Source/hash/embedding identity, citations, token budgets, deletion/staleness/wrong-project controls, no-evidence abstention. Compare against plain file search and existing retrieval, not only new models. |
| 4: governed hybrid memory | Inspect project_memory, multi-graph-memory and hybrid-graph-memory donors; design one tailored system with adapters, not three coupled databases. Distinguish session/context cache, knowledge evidence and durable typed memory. | Append-only provenance, project isolation, explicit fact approval, supersession/deletion, injection tests, bounded retention/export. **Gate C before real memory import or activation.** |
| 5: KG-RAG engineering studio | Versioned recipes/ontologies/source ledgers, candidate graph/index builders, custom retrieval composition and reproducible evaluation. Keep source graphs immutable and derived outputs replaceable. | Schema/identity checks, deterministic rebuild, quality/resource receipts, candidate diff/rollback. **Gate D before publication or activation.** |
| 6: training/fine-tuning framework | Experiment/model/dataset/tokenizer/checkpoint registry; custom micro-model and existing-model adapters; held-out quality/safety evaluation; resumable jobs and promotion contracts. | Seed/environment/backend identities, split leakage controls, checkpoint integrity/resume, failed-run visibility. No parameter-count equivalence claims. |
| 7: mobile optimization lab | Evaluate Soup-derived ideas and alternatives one at a time: packing, padding avoidance, chunked loss, activation recomputation, optimizer state/precision, memory-mapped data, native kernels and memory traffic. Keep backend-independent improvements ahead of speculative acceleration. | Quality parity plus measured peak memory, throughput, latency, thermal/battery behavior and checkpoint correctness. **Gate E approves exact model/data/backend/resource ceilings before first training or stress test.** |
| 8: multi-model orchestration lab | Bounded real-task delegation, provider selection, authority/effect contracts, quotas, cancellation, isolated tools, durable task receipts and explicit human checkpoints. Existing simulations are not execution evidence. | Synthetic tool tests, failures/retries/cancellation, no permission laundering through messages or memory. **Gate F before external effects.** |
| 9: integration / qualification | End-to-end CLI/REPL/extension tests, security/error cases, performance comparisons, component owner docs and interaction maps, Atlas deterministic rebuild and visual confirmation. | Phase receipts and owner acceptance; no blanket production-ready claim from unit tests. **Gate G final manual acceptance.** |
| 10: final placeholder | Ask for closing instructions after successful tested build. | **STOP.** No automatic commit, push, deploy, cleanup, server replacement or model promotion. |

Provider uncertainties to resolve from installed help and current official sources: whether `claude -p` is available under the owner's subscription, supported account/model/effort flags, how `codex exec` is authenticated, and which endpoints have a current free tier. API-key-less does not mean offline, zero cost or unlimited entitlement. Do not assume a marketing name such as "luna on max" is an accepted model identifier. Read `.env` only through safe configuration/presence checks; do not copy keys from donor projects.

## 7. Research/donor context that must not be lost

Read [research-catalog.md](research-catalog.md) and its [JSON companion](research-catalog.json) for source-relative evidence and artifact hashes. Resolve aliases locally, never place private absolute paths or dataset rows in tracked artifacts.

- `specialist_kg`: owner's shared-storage `code-kg-rag-MIGRATION/code-kg-rag` project, including `SpecialistKG-v0_2026-05-15.html` and `code_kg_rag`. A 1,362,432-trainable-parameter contrastive encoder was observed. Older epoch24 cache metadata is not hash-bound to exact checkpoint/token order/graph; v1 validation accuracy 0.0 is adverse evidence. Grouped pair splits alone do not prove unseen-codebase generalization.
- `nlke_research`: native-home `NLKE-model-research`. Classifier synthetic success and natural-language failure are both essential. Keep the 14-row private stress set local. GraphAgent-v0/v1/v1.1/v2 have different model sizes/revisions/held status; newer pinned Qwen3.5-2B work is not the micro-model cohort.
- `soup_research`: existing notes `docs/soup-adapter-research.md`, `docs/soup-impact-on-custom-models.md`, `docs/soup-5-easy-fine-tuning-wins.md` under the owning donor. Numeric projections disagree; do not collapse them into measured gains. Named upstream is [MakazhanAlpamys/Soup](https://github.com/MakazhanAlpamys/Soup). Its contents/capabilities need revalidation for the chosen backend; loader work remains excluded.
- `project_memory`: owner's `projects/project_memory`; Ubuntu-root projects `multi-graph-memory` and `hybrid-graph-memory`: conceptual/implementation donors for the future memory boundary, not silently adopted storage systems.
- Provider donors: native-home `openai/Verbalogix-Fractal` and Ubuntu-root `multi-app`; extract only adapter concepts/code with license and behavior review.
- `natural_language_router`: the 30-route validator is joined by capability-specific inference profiles and an execution-free 12/36 adaptive evaluator with hash-bound profile locks. See `docs/providers/NATURAL-LANGUAGE-COMMAND-ROUTER.md`, `docs/providers/INFERENCE-PROFILES.md`, and `docs/providers/ROUTER-EVALUATION.md`; no model, REPL, real handler, history/navigation service, or live router is qualified.
- `local_generation_cohort`: four present native-Termux GGUF artifacts plus the owner's NVIDIA endpoint/Termux research. See [the hash-bound roadmap](research/local-generation-cohort-2026-09-12.md). The local Qwen/Microsoft models and NVIDIA-hosted models are separate execution classes sharing one future evaluation contract.
- `contextual_model`, `production_studio`, `miner_state`: catalog preserves representation research, integration contracts and existing graph-embedding receipts. Stored embedding scalar counts, random-projection dimensions and neural trainable parameter counts are different quantities.
- Native-home `openai` holds Portfolio, Knowledge Foundry and In-the-Loop source families. The installed Atlas engine differs; copying a source file over it is not a safe release process.

The user requested a broad "lighthouse" investigation into unknown unknowns, including low-star solo-developer work, current arXiv/GitHub/official sources, edge inference, edge fine-tuning and micro-model peers. The [Atlas report](atlas-toolkit-upgrade-report.md) covers a bounded subset, **not completion of that entire research program**. Preserve a research backlog tied to each experiment. Check present source dates/licenses, evaluate low-visibility projects by tests and design, distinguish inspiration from reproduction, and avoid claiming novelty or speedups without evidence.

Useful cross-cutting blind-spot checks: tokenizer/data coverage versus capacity; contamination and grouped splits; calibration/abstention; graph/cache/checkpoint identity; context packing cost; negative examples and no-evidence behavior; thermal throttling; I/O copies and activation/optimizer memory; inference versus backward/optimizer support; quantization training compatibility; lifecycle/rollback of derived indexes; and benchmark path matching actual production retrieval. None is a mandate to add every technique.

## 8. Atlas and patcher side quests: independent closure state

Terra was explicitly requested as `gpt-5.6-terra` at `xhigh`. It owned an isolated candidate, not canonical Node AI or installed skills. Parent independently inspected the two runtime diffs and reran the complete candidate suite. See the separate bundle for patch hashes, source identities, historical fixture caveat and remaining review.

The budget fix skips any claim that cannot fit and reserves generated score/estimate fields. The embedding fix binds full identity for reuse, resume and queries; old incomplete indexes intentionally require rebuilding. This candidate does not fix the separate zero-overlap orientation policy, distribution drift, benchmark/production mismatch or every Atlas Suite feature. **No live A/B run or live installation happened.**

The native patch helper's Update-existing-file failure was reproduced even on an isolated probe: `filesystem sandbox cannot be enforced on this executor`. Add-file operations worked. Use `tools/checked_patch.py` for approved existing text updates: dry-run default, exact SHA256 for every target, explicit root, Git check and then separately authorized `--apply`. It refuses links, credential/database targets and structural changes. Do not disable sandbox settings or claim this fixes the Codex binary. See the workaround report for the matching upstream issue and permanent qualification path.

## 9. Delegation tips for Sol

- Keep the parent responsible for integration, approvals, user questions, phase gates and final evidence. Budget savings come from small scoped packets and selective delegation, not parallel rediscovery of the whole ecosystem.
- Delegate only independently useful bounded work that the current user/instructions authorize. Do not launch an agent just to wait for it. Avoid having two agents edit the CLI contracts, shared config or generated Atlas simultaneously.
- Use analyst for read-heavy extraction, operator/worker for integrated implementation, architect for ambiguous high-impact decisions, and the requested Sol planner only when isolated planning is actually needed. Terra stays Terra/xhigh when explicitly requested. Sprinter requires exact reversible targets and named validation.
- Every packet states `objective`, `context_and_inputs`, `scope`, `constraints`, `authority`, `deliverable`, `acceptance_evidence`, numeric `budget`, and `escalate_when`. Explicitly say what is editable, inspect-only and excluded; tell workers they are not alone and must preserve others' changes.
- Require results with `status`, `summary`, `evidence`, `artifacts_or_changed_files`, `verification`, `risks_or_unknowns`, and `recommended_next_route`. Treat model reports as claims until parent checks artifacts/tests.
- Example safe split after approval: one agent reviews a named donor provider adapter read-only while parent implements the agreed normalized transport contract. Do not concurrently delegate provider transports, memory activation and CLI redesign without first freezing their contracts.
- Maintain one phase checklist here/in the owner manual. Keep research proposals, candidate implementations, source promotion and installed-release qualification in separate states. Update evidence after tests; do not mark a phase complete merely because its code exists.
- At each manual gate give the owner a short command list, expected behavior and remaining uncertainty, then actually pause. At the final placeholder ask for closing instructions.

## 10. Suggested next-session opening

> I have read the Sol handoff. Node AI's frozen Codex lexical quality, native Android Chrome 2D and bounded 3D graph gates, repository consolidation, and Phase 1B.3B performance publication passed. I will revalidate Git, run the staged-index guard before any checkpoint, and propose the next bounded phase. Bounded 3D, drift automation, and later phases remain separately gated.

Do not require the owner to re-explain the whole vision. Offer the smallest concrete next scope and relevant acceptance checks after recovering this packet.
