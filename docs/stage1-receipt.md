# Stage 1 delivery and verification receipt

Observed: 2026-09-12. Scope: safe baseline, consolidation, graph/configuration repairs, research inventory and owner context. This is not completion of the proposed four-subsystem Stage 2 upgrade.

Later clarification: the original browser-unavailable statement below was too broad. Stage 2 discovery found installed Chromium outside PATH and performed bounded wide/narrow/no-JavaScript/print-media checks. This historical receipt is retained; current Stage 2 implementation and manual gates are recorded in the owner manual.

## Implemented boundary

- Canonical `node-ai` runtime, isolated application virtual environment, declared optional Anthropic dependency, and donor compatibility launcher.
- Early CLI/environment/dotenv configuration; new default KG root `~/reasoning-graph/kgs`; secret-redacted, offline doctor.
- Read-only source-schema normalization, supported catalog filtering and prepare-before-swap graph switching.
- Separate history/error/interaction state. State targets are rejected if they alias a source by path, symlink or hardlink, or contain graph tables. Session-file overrides are guarded before loading/saving; export and visualization paths receive source-collision guards.
- Correct canonical package imports, prediction cold-state handling and logging, local replay/pattern state, truthful provider/MCP status and retryable Haiku initialization.
- Haiku logout discards live clients and conversation state. Logout does not revoke provider keys or edit dotenv; a later launch may load dotenv again. Cost estimates require explicit token rates; no obsolete built-in tariff is presented.
- Complete 44-handler capability ledger, six-family research catalog, owner manual, curated self-contained Atlas and stale-refusing budgeted context wrapper.

## Build-phase checks

| Phase / boundary | Observed result |
|---|---|
| Final canonical offline baseline | 48 tests passed, 52 subtests passed; 2 opt-in live tests skipped in this offline invocation |
| Live Haiku minimal assistance | Passed; 7 output tokens |
| Live Haiku synthetic KG answer with node citation | Passed; 95 output tokens |
| Actual KG access | Three representative source schemas exercised through query/traverse/path; source hashes unchanged |
| Catalog inspection | 64 databases: 43 supported graphs, 21 explicitly unsupported/utility databases; no unexpected adapter failures |
| Source/index inventory | 108 source/index/WAL files compared without changes; 346 shared and 11 Studio runs inventoried separately |
| Existing query-factory / flags tests | 69 tests passed |
| Production Studio consumer contract | 3 tests passed using native Node type transformation |
| Project query v1 subprocess | Synthetic request/response contract passed, expected result returned, graph/results hashes unchanged |
| Enclosing reasoning-graph suite | 92 tests passed; one existing Starlette deprecation warning |
| Root graph checks | Schema integrity passed; P2 fixture runner 20/20 and canonical assertions 3/3 |
| Root repair verification | Repair output directed to a temporary copy; 660 nodes, 853 edges, integrity OK, source hash unchanged |
| Compatibility launchers | Canonical console, canonical Python and donor Python work outside source directories; legacy import resolves canonical |
| Safety-review regressions | Source/state direct/symlink/hardlink collisions, failed-switch retention, interactive session override and logout invalidation passed |
| Diff whitespace check | Passed for Stage 1 tracked code changes |

Reproduce the offline baseline from canonical:

```sh
.venv/bin/python -m pytest -q -p no:cacheprovider
.venv/bin/node-ai --doctor --json
```

Provider tests are opt-in through `NODE_AI_LIVE_HAIKU=1`; they send synthetic fixtures only, cap each response at 128 output tokens and incur provider usage. Three live calls were made in total: the first context fixture used a passcode-like phrase and was refused; replacing it with an ordinary display-color fixture produced the passing cited answer. Do not infer private-KG answer quality from these small connectivity/context checks.

The Studio project's usual tsx runner encountered an existing Android/Linux esbuild binary mismatch. Its consumer-contract tests passed via `node --experimental-transform-types --test tests/kg-context.test.ts`. This workaround does not certify the entire Studio toolchain.

The new offline tests were rerun after review-driven fixes. The enclosing root, nested query-factory and Studio checks concern unchanged boundaries and were not rerun unnecessarily after documentation-only updates.

## Evidence limits and remaining gaps

- Historical miner runs lack build-time source digests. 345 candidate relocated mappings remain freshness-unverified; one federation run is unmatched. Studio state stays independently namespaced. No basename-only migration or implicit index rebuild was performed.
- TF-IDF under the legacy `semantic` flag is lexical retrieval, not learned semantic inference.
- Every command is inventoried, but not every historical backend, output path or input shape is tested. Visualization rendering, Gemini live integration, legacy OAuth flows, clustering, real MCP tools and agent execution remain conditional or unimplemented as labeled.
- Atlas integrity, stale refusal and bounded lexical context are validated independently through its official engine. Browser screenshots/narrow-wide/print/interactive rendering remain unverified because no browser is installed. Static HTML inspection is not visual qualification.
- State collision checks prevent observed configuration mistakes and existing aliases; they are not an OS sandbox against concurrent malicious filesystem replacement. Explicit shell commands retain the user's process authority.
- SpecialistKG has a 1,362,432-trainable-parameter encoder and distinct checkpoint/cache evidence; newer checkpoint retrieval quality and exact cache hash lineage remain unqualified. NLKE historical metrics are not newly reproduced evaluations.
- Soup optimizations are research inputs, not verified Ubuntu/Termux acceleration. HTP/NPU inference support does not imply gradient-training support. No training, model promotion, checkpoint rewriting or serving changes occurred.

## Next planning boundary

Stage 2 remains a separate architecture and implementation decision: query/retrieval, KG-RAG engineering studio, training/fine-tuning and real-tool multi-model orchestration lab. Use the [research catalog](research-catalog.md), [owner manual](owner-manual.md), [capability ledger](capabilities.md), and [Atlas instructions](atlas/README.md) as evidence inputs. Keep Opus's loader implementation excluded.

## Final placeholder implementation phase — closing instructions

Prerequisite: the approved build is complete, phase-boundary tests pass, final regression and owner-context checks are recorded, and known limitations are disclosed.

Status: pending user closing instructions after successful verification. This phase deliberately contains no automatic implementation work. At handoff, ask the user for closing instructions and wait. Do not infer authority to commit, push, deploy, clean up recovery files, change model servers, expand scope, or begin Stage 2 from this placeholder.
