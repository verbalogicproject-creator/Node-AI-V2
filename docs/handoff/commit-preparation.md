# Scoped checkpoint commit preparation — 2026-09-12

The owner approved committing the completed Node AI checkpoint while preserving unrelated prior work. They separately approved inclusion of two pre-existing Haiku model-ID corrections and the existing universal graph adapter required by the tested baseline.

## Ownership and qualification

The pre-session recovery archive was compared with Git HEAD and live files. Most tracked repairs were session-owned. Two files mixed prior work with session repairs; candidate versions were reconstructed against HEAD rather than staging their whole live contents:

- `node_ai_repl.py`: retains session changes and the two approved Haiku corrections. Earlier replay/export sys.path insertions remain unstaged. A bounded new repair uses `tools.session_replayer` explicitly at both callsites, with two regression tests, so the committed checkpoint does not depend on those path edits.
- `tools/miner_retriever.py`: commits read-only dense/graph index access and honest diagnostics. Earlier FAISS/node2vec functionality remains unstaged. Session safety changes inside the uncommitted node2vec method necessarily remain with that feature; do not discard them or assume the entire live miner is represented by this commit.
- `tools/graph_embedder.py` was wholly pre-existing and remains unstaged, as do unrelated outer-repository changes and other independently owned files.

The exact proposed indexed Node AI files, plus its donor launcher, were exported to an isolated directory and tested using the existing Python environment: **97 passed, 2 skipped, 52 subtests passed in 22.93 seconds**. This qualifies the staged source subset against offline fixtures, not only the larger dirty live checkout. The two extra tests assert the package-qualified replay/export imports. Historical 95-test receipts remain valid observations of the earlier checkpoint.

Redundant trailing blank lines in newly tracked files were normalized. Hash-bound Atlas patch artifacts retain exact bytes; a narrowly scoped .gitattributes rule exempts their significant patch-context spaces from ordinary source whitespace checks. No source graphs, dotenv files, virtual environments, model weights, independent nested repositories or runtime stores were staged.

## Important next-session limits

The Git commit is a local checkpoint, not a release. It cannot contain its own final revision in its generated Atlas fingerprint: committing changes the enclosing revision, so the earlier Atlas projection will require an explicit refresh before fresh-context use. Do not use `--allow-stale` to hide that state. Refresh remains a generated-artifact operation with normal current-session authority.

The owner also approved separate native Termux `openai/Meta-Planner` and `openai/atlas` context repositories for future Sol-led release planning. They contain evidence packets, not new installed tools or remotely published projects. They are outside this Node AI commit and have separate source/authority boundaries.

Manual gate A and all remaining implementation phases remain in force. No provider A/B trial, training run, source-KG migration, Atlas promotion or deployment was performed as part of commit preparation. Use the actual Git log to obtain the checkpoint revision; this document intentionally does not embed a self-referential commit hash.

## Later Phase 1B.3B checkpoint — 2026-09-12

Repository consolidation completed before this phase, and the enclosing Git worktree and staged
index were clean at Phase 1B.3B start. The owner approved the retrieval-performance phase, then
approved the measured alternative: deterministic normalized term membership, indexed exact
lookup, delayed evidence hydration, and exact-file-SHA publication locking.

The checkpoint contains only canonical Node AI runtime/build/publication code, focused tests, the
frozen performance contract and validator, before/after/build/gate receipts, and full-exposure
manual/capability/roadmap/handoff updates. It does not contain either 24,764,416-byte candidate
database, the durable default database, rollback files, local publication receipts, provider
activity, 3D work, or later phase work.

Two canonical candidate builds are byte-identical at file SHA-256
`122991cb4acdf90f2c1b805bb2ed3a717245364427921bd6de851c90e5daebbe`; their semantic logical
digest remains `b2df2c7ab2937f1e23618136e978edc9f1cc3cec0d5a66028c5e05ae952393e8`. The unchanged frozen
quality/equivalence gate passes, and candidate latency is 35.981 ms mean, 50.482 ms p95, and
109.096 ms maximum against 300/400/500 ms ceilings. The compatibility path for the currently
published pre-index database also preserves every frozen result.

The focused suite passed `14` tests. The complete canonical offline suite passed **139 tests, two
skipped live tests, and 52 legacy subtests in 116.06 seconds**. The parent staged the explicit 23-file
Phase 1B.3B path set. `tools/checkpoint_guard.py` passed with no unexpected paths, and both
`git diff --cached --check` and the exact name/status inspection passed. Publication remains a
separate manual gate requiring the exact candidate path, logical digest, file SHA-256, durable
target, and `--replace-existing`.

## Phase 1B.3B publication closure

Source checkpoint `8f611a3` was clean before the protected effect. The owner approved the exact
replacement of `/root/reasoning-graph/kgs/codex.db` from
`/tmp/codex-phase1b3b-canonical-a.db`, logical digest
`b2df2c7ab2937f1e23618136e978edc9f1cc3cec0d5a66028c5e05ae952393e8`, and file SHA-256
`122991cb4acdf90f2c1b805bb2ed3a717245364427921bd6de851c90e5daebbe`. Publication succeeded
through the committed two-digest path. The previous database is preserved as
`/root/reasoning-graph/kgs/codex.db.rollback-1f14b6ca71d6bad5`.

Default-resolution status, alias lookup, cited retrieval, frozen quality evaluation, and the
performance gate passed after publication. The durable run measured 36.642 ms mean, 54.277 ms
p95, and 96.598 ms maximum. This 14-file closure checkpoint contains only the three post-publication receipts and
documentation/ledger state changes; it does not contain database or rollback bytes. The required
staged-index guard passed with no unexpected paths, and the cached diff check was clean.

## Phase 1B.2B bounded 3D checkpoint

The owner approved this bounded checkpoint after native Android Chrome accepted functional interaction and the fixed-material semantic node colors. `build/` was verified as a setuptools-generated stale wheel workspace and removed; it is not authored source. The checkpoint contains only the 3D service/CLI projection path, offline pinned renderer/runtime/license, spatial and design contracts, browser checker, focused tests, and full-exposure documentation/evidence.

Final automated results: `140 passed, 2 skipped, and 52 subtests passed in 108.61 seconds; final 3D fallback/accessibility and 2D desktop/mobile/no-JavaScript browser contracts passed; the 1,143,240-byte wheel contains every pinned 3D asset and license (SHA-256 5c47e0e9ec3a338a414d503401f91b957743ba8c7368ed50bd61f360aa8dc87e)`. The exact 28-file Phase 1B.2B staged list, staged-index guard, and cached whitespace check passed with no unexpected paths. No database, rollback, local output package, provider activity, drift automation, or whole-graph 3D is included.

## Phase 2B natural-language router offline candidate

The owner approved a provider-independent, offline router foundation before any additional model
cohort. The candidate derives all 25 routes from the real argparse tree, fails when explicit policy
drifts, validates exact typed proposals, classifies effects, refuses protected routes, excludes
model-selected configuration/path/secret controls, and enforces the existing bounded 3D limits.
Only eligible read-only plans can reach an injected executor; the tests use a mock.

The generated registry is tracked and compared byte-semantically with the runtime registry so CLI
features cannot silently disappear from router documentation. The isolated and canonical focused suites each passed
60 tests. The complete canonical suite passed 249 tests, skipped two opt-in live tests, and
passed 52 legacy subtests in 217.68 seconds. No live model/provider request, existing handler execution, `nai>` integration, history
service, navigation service, state output, or routing-default change is part of this candidate. A
complete canonical run passed, and exact staged-index review found only the approved 11 files.

The next manual pause precedes a live translator cohort: freeze its blind intent/slot/adversarial
fixture and approve the exact local model/backend identities, request count, and token budget. The
first live cohort scores JSON proposals only and remains disconnected from real command execution.

## Phase 2B.2 adaptive evaluation candidate

The owner approved risk-based test selection and capability-specific inference rather than imposing one deterministic generation policy globally. The isolated candidate adds six bounded inference profiles and an execution-free router evaluator with 12 calibration and 36 locked holdout cases. Hash-bound profile locks cover model, backend, launcher, settings, prompt, registry, fixture, and calibration receipt. No model output can select or widen its own profile.

The frozen fixture is package data, not a docs-only runtime dependency. The source checkout, installed wheel, and directly imported wheel ZIP therefore use one canonical artifact through `importlib.resources`. The original isolated candidate passed 76 affected tests, the isolated ZIP-resource repair passed 13 focused tests, and canonical focused verification passed 77 affected tests. A synthetic CLI lock/score path passed without a provider call or command execution. After the final executable change, the complete canonical suite passed **266 tests, skipped two opt-in live tests, and passed 52 subtests in 116.90 seconds**. The 1,169,530-byte wheel has SHA-256 `b0dec9ed6b4e9ffd1b23e6df1d7610ed77cce032ea6d5ef47ee74d5c072437be`; its 144 entries contain the fixture, modules, tool, and existing graph assets. Both clean target installation and direct `.whl` ZIP import loaded all 48 cases; direct ZIP execution also created a valid profile lock. Staged-index and exact-diff evidence remain required before checkpoint.

Live calibration is excluded. It requires an exact model/backend/launcher identity, fixture and profile candidates, request/input/output/timeout budget, loopback endpoint, and a fresh owner Gate B. Calibration failure stops the cohort; opening the 36-case holdout is a later manual decision.
