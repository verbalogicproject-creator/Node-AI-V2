# Node AI full testing report — 2026-09-12

This report combines the owner-supplied native Termux transcripts and screenshots with the
canonical offline suite, miner qualification, Codex source pipeline, and the new `codex.db`
candidate. It reports observed evidence and keeps live provider/model quality outside the claim.

## Supplied manual evidence

| Artifact | SHA-256 | Result |
|---|---|---|
| `/data/data/com.termux/files/home/openai/test-run.txt` | `718b74ab4c999695b98ac56f8a511806baea07924607a849b3a749274d33fb64` | 58,070-byte native transcript covering help, doctor, graph discovery, query, provider status, research catalog, legacy REPL, and 3D generation. |
| requested `test-run2.txt` | unavailable | No file exists at the requested path. This is recorded as missing, not silently skipped. |
| `/data/data/com.termux/files/home/openai/first-run2.txt` | `3adb19bb41bbbcfd3ad101dac75dbb9cc8e8cb9d78906762e8c9d5b93c8a5b13` | 3,344-byte likely intended second transcript. It proved workspace help, but the bare `use` command failed and the following query still used `unified-kg.db`. |
| `Screenshot_Termux_20260912_170318.jpg` | `4ef8efc20a18c0895b72e6c24c49c0bfa2a27ed728f1438bbe8b405e2486dac4` | 457,291-byte screenshot supporting top-level terminal/help behavior. |
| `Screenshot_Termux_20260912_171001.jpg` | `de2753f888826028e0ba92b36f2b2eb9d5d4495840e1d3a439490e950f4d41cb` | 754,545-byte screenshot supporting the legacy query/visualization flow. |

The missing active-graph proof was later supplied directly by the owner with
`use calculus_kg.db`, followed by two `workspace query` calls. Both responses cited
`file:///root/reasoning-graph/kgs/calculus_kg.db`, so manual Gate A passed. Empty results for
`caching` and `development` were honest query outcomes, not command failures.

## Manual behavior observed

- Modern CLI help exposed the offline query, studio, train, lab, memory, providers, doctor, and
  Atlas surfaces available at that checkpoint.
- `doctor --json` resolved the moved KG root and inspected graph candidates without mutation.
- Provider status was configuration detection; no authentication or provider request was claimed.
- Training and memory commands exposed honest unavailable boundaries.
- Legacy REPL query and menu navigation worked.
- A Three.js artifact was generated for 1,794 nodes and 283,385 edges. The owner reported the full
  HTML at about 43 MB and unusable interactively on the phone. Generation is therefore qualified,
  while whole-graph 3D rendering is not.

## Canonical automated evidence

The complete canonical suite after Phase 1B.2A interactive graph integration passed:

```text
128 passed, 2 skipped, 52 subtests passed in 43.53s
```

The two skipped cases are opt-in live tests. Earlier receipts show 95, 97, 107, and 122-test
checkpoints as the suite grew; those counts are historical phase evidence rather than conflicting
current results.

Miner qualification used a disposable four-node/four-edge graph and new result store. All 16
operational miners/embedders loaded and ran or returned an explicit schema-specific unsupported
result. SQLite integrity passed, 16 run records were present, and the source graph hash was
unchanged. Dense/graph/node2vec migration snapshots remain inactive unless generation-time
lineage and coverage are proven.

The installed Codex help/source pipeline separately established:

- 72 help documents with full physical-line accounting;
- raw stdout/stderr and invocation evidence retained before semantic parsing;
- 35 unresolved official-document fragments retained rather than discarded;
- 135 runtime feature records and multi-shell completion evidence;
- deterministic drift and cross-source conflict reporting;
- no provider-generated assertion promoted into the source corpus.

## `codex.db` build and publication evidence

Two independent builds produced byte-identical 18,137,088-byte databases:

```text
SHA-256:       1f14b6ca71d6bad57611564dd3e410b419f379d370eb0afc192b845e90aae223
logical digest b2df2c7ab2937f1e23618136e978edc9f1cc3cec0d5a66028c5e05ae952393e8
integrity:     ok
foreign keys:  0 violations
```

The publication checkpoint full canonical suite passed `134` tests and `52` subtests with two opt-in live tests skipped. Focused publication tests passed `6/6`, covering atomic/default publication, idempotency, receipts, replacement backup, rollback, digest and path refusal, symlink refusal, and required CLI approval arguments. The separate Phase 1B core and graph tests cover byte determinism, database integrity and graph compatibility, command/alias resolution, conflict visibility, no-evidence abstention, complete chunk provenance, the regression harness, renderer packaging, deterministic semantic/radial layouts, aggregate counts, exact neighborhoods, and bounded 2D output.

The ten builder-reviewed queries reached Recall@5 `1.0` and critical Recall@5 `1.0`. Mean measured
latency was 240.986 ms and maximum 295.551 ms for this candidate/run. Because all ten were authored
with the builder, this historical run protected known behavior but did not establish independent quality.

## Phase 1B.3A frozen retrieval-quality evidence

The 28 operator-intent and four no-evidence cases in `docs/codex-db/blind-eval-v1.json` were
checkpointed before their first retrieval run. The frozen fixture SHA-256 is
`d3666f66fc568e31a10d94ebcea2a9587ce2a731274aa8d5929fa190b781debf`.

The original v1 recipe failed honestly: Recall@5 `0.678571`, critical Recall@5 `0.75`,
MRR `0.483333`, citation validity `1.0`, and no-evidence accuracy `0.75`. Its tracked
receipt is `docs/codex-db/evaluations/phase1b3a-first-run-failed.json` with SHA-256
`a86a52a366ca8e8e934df9258194568c7d012b31b681d6e4ca9727763ff79074`.

The field-aware v2 recipe passed the unchanged fixture: Recall@5 `1.0`, critical Recall@5
`1.0`, MRR `0.788690`, citation validity `1.0`, and no-evidence accuracy `1.0`.
Its tracked receipt is `docs/codex-db/evaluations/phase1b3a-field-aware-pass.json` with
SHA-256 `d0bb861f3ff6c88048e75fcd9a7166fb1d2118c269c4d01bce276ea73ace8041`.
The qualification is `ESTABLISHED_FOR_FROZEN_LEXICAL_BASELINE`, limited to this frozen
fixture, database digest, runtime recipe, and device run.

The passing run measured 697.917 ms mean, 836.201 ms p95, and 861.549 ms maximum latency. The
quality gate did not define a latency threshold, so performance is measured but not qualified.
The complete canonical suite after v2 integration passed `137` tests and `52` subtests with
two opt-in live tests skipped.

CLI and browser smoke tests confirmed:

- alias `e` resolves to `command:codex exec`;
- `codex exec` ranks the command first with source lines;
- an impossible query returns no evidence;
- the canonical interactive 250-node overview contains 209 induced edges, with a 225,722-byte HTML file and a 1,619,717-byte complete offline package;
- the wheel contains the pinned G6 runtime, Node AI renderer, and MIT license;
- Playwright Core 1.57.0 and cached ARM64 Chromium revision 1243 rendered desktop 1440×900 and mobile/touch 390×844 with no console, page, request, or overflow failures;
- exact search/focus, filters, empty state, evidence sheet, zoom, fit, 44×44 controls, and the no-JavaScript fallback passed;
- a whole-graph 3D request is intentionally refused.

The reusable browser checker is `tools/graph_visualization_browser_check.js`. Automated screenshots were visually inspected, and native Android Chrome Gate V1 passed.

The owner-approved database was atomically published to `/root/reasoning-graph/kgs/codex.db`. Fresh default `status`, `show e`, and `query "approval policy"` calls passed without `--db`. The durable file is mode `0600`, singly linked, 18,137,088 bytes, and has the same file SHA-256 and logical digest shown above. The local receipt is `/root/reasoning-graph/kgs/.node-ai-receipts/codex-db-publish-b2df2c7a.json`; this first publication had no prior target, so its rollback path is null.

## Phase 1B.3B retrieval-performance evidence

The owner approved a frozen device target of 300 ms mean, 400 ms p95, and 500 ms maximum while
preserving the unchanged Phase 1B.3A fixture and all retrieval outputs. Profiling showed that
connection creation was negligible. Full-body normalization and an unindexed case-insensitive
exact lookup dominated the runtime.

The canonical candidate adds 144,324 deterministic normalized chunk-term memberships, `NOCASE`
node/name/alias indexes, an indexable exact union, lightweight ranking rows, selected-content
hydration, and a quality-identical fallback for the previously published database. It is
24,764,416 bytes with logical digest `b2df2c7ab2937f1e23618136e978edc9f1cc3cec0d5a66028c5e05ae952393e8`
and file SHA-256 `122991cb4acdf90f2c1b805bb2ed3a717245364427921bd6de851c90e5daebbe`.
Two canonical builds are byte-identical.

The tracked baseline measured 372.400 ms mean, 448.165 ms p95, and 457.709 ms maximum. The first
canonical indexed pass measured 35.981/50.482/109.096 ms; a second run measured
29.339/40.147/81.296 ms. Recall@5, critical Recall@5, MRR, citation validity, no-evidence
accuracy, returned IDs/source IDs and ordering, and first relevant ranks are identical. The
reusable gate reports every check `true`. The legacy-database fallback also preserves every result
and measured 140.634/215.111/230.422 ms.

Publication now requires both the semantic logical digest and exact candidate file SHA-256. This
binds the tested derived indexes even though they do not change the semantic corpus digest.
The owner approved the exact replacement. The durable default is now SHA-256-identical to the candidate, and the previous database is preserved as `codex.db.rollback-1f14b6ca71d6bad5`.

The focused Codex database/publication/performance suite passed `14` tests. The complete canonical
offline suite passed `139 passed, 2 skipped, 52 subtests passed in 116.06s`.

Tracked evidence SHA-256 values:

- baseline receipt: `fe04832fb66773f881835bef7362ffe3bf55462145d31360b3583fcb10f9a8d9`
- legacy fallback receipt: `2321066179aa10ab616202141412ef16835f5916a8e8f4c561491beaebc81bce`
- indexed pass receipt: `b5f4e365cb51031846e031476424944126d33ae6f5010fd8188151559ef75115`
- performance-gate receipt: `e93171add095d3a88619a31e42cd4d89eabfe73b3f674c172826050067a47141`
- build receipt: `8be7f1be0c8f6a07a0cce3481424c8e685c8bb6a3bca31bb7808aa042caf41fe`
- frozen performance contract: `094dd942af30a134a47d80e6497b863d2a2b84302d03b12fcae039942b00cab6`
- publication receipt: `b9742932ebe2679f690da6b5c09eedc5a16d07efb9ee51a899580d4857f46abe`
- post-publication quality receipt: `d599c590f707094d6cc5ab1ba22b21a0045f5cf732a1aed591081437d010c6ff`
- post-publication performance receipt: `08c7ec4452f589f02d6caf5d3513e436010e3b13da94c1abe24a2708e4bc9ba5`

Fresh default-resolution verification measured 36.642 ms mean, 54.277 ms p95, and 96.598 ms
maximum. `status` reports 144,324 chunk-term memberships and
`precomputed-terms+nocase-exact/v1`; `show e` and `query "approval policy"` passed without `--db`.
The durable file is mode `0600`, singly linked, and integrity-clean.

## Remaining test gates

1. Native Android Chrome Gate V1, the current default publication, and Phase 1B.3A frozen lexical quality passed.
2. Phase 1B.3B source, candidate, two-digest publication, rollback preservation, and post-publication default performance verification passed.
3. Dense and reranking profiles require a frozen-corpus comparison against the lexical baseline.
4. Generated answers require a real provider/local model, citation enforcement, and the manual
   provider/resource gate.
5. The Codex cluster/collapse view is implemented; adapters for other Node AI graph schemas remain a later integration obligation.
6. Every checkpoint requires staged-index inspection before commit.

## Gate B0 owner transcript

The owner supplied a successful candidate run after the automated report. All six commands returned
`ok: true`. The two retrieval probes were relevant and correctly cited, alias resolution was
correct, and the conflict remained visible. The 250-node 2D artifact was generated twice at 47,122
bytes with 210 visible edges. That static proof was superseded by the Phase 1B.2A interactive package and automated browser checks; native Android Chrome acceptance later passed.

## Gate V1 native Android Chrome evidence

The owner accepted the canonical 250-node/209-edge loopback-served explorer and supplied four screenshots. SHA-256 values are `3e8654bf437206179bad9049e4c026ecb5666cc922972c8089bb3d54ae8065c7`, `ad7941719b95ef35f81b3e7359b2ae41ac5bd8664244d9c223c2b792606e4a47`, `12cb0584b4a79ddaeedcb976b9b7114bbadd2c8917eedc579bfa1bc39b4d9f44`, and `580a30e21897244f904f0b7b8af6a17bc28f14cae5d46fe8bdbbf436595c017f`. The images show the mobile overview, type filters, selected records, evidence/provenance fields, current visible counts, and viewport containment. This passes Gate V1 but does not publish `codex.db`, qualify bounded 3D, or establish sustained device performance.

The Atlas freshness check correctly refused the pre-Phase-1B.2A projection because the repository manifest changed. Atlas regeneration was not performed because it is outside this bounded Node AI phase; the stale refusal is preserved as evidence.

The owner then reported that nodes looked faded at the phone fit scale. The final renderer increased degree-scaled sizes, forced full-opacity fills, added light outlines, and enabled a small halo only through 500 nodes. The focused suite and automated desktop/mobile/no-JavaScript browser check passed again; the complete offline package became 1,619,717 bytes. The owner opened the cache-busted canonical URL and confirmed the final brightness as “perfect.”

Phase 1B.2A was checkpointed as `67715e2` after the staged-index guard reported no unexpected paths and `git diff --cached --check` passed.

## Phase 1B.2B bounded 3D evidence

The accepted 3D artifact contains 120 nodes and 119 edges, with 139,448 HTML bytes and 855,026 total offline package bytes. The service deterministically refuses non-neighborhood scope, more than 160 nodes, more than 320 edges, and depth above two. ES-module syntax, local asset identity, complete fallback, reduced motion, context-loss handling, mobile containment, and no-JavaScript behavior were checked.

ARM64 headless Chromium could not sustain WebGL and is reported only as fallback evidence. Native Android Chrome proved real touch interaction and exposed black per-instance node colors. Fixed type-material batches plus fixed-color selection/neighbor overlays corrected the device issue, and the owner accepted the final view.

Final automated results: `140 passed, 2 skipped, and 52 subtests passed in 108.61 seconds; final 3D fallback/accessibility and 2D desktop/mobile/no-JavaScript browser contracts passed; the 1,143,240-byte wheel contains every pinned 3D asset and license (SHA-256 5c47e0e9ec3a338a414d503401f91b957743ba8c7368ed50bd61f360aa8dc87e)`. See `docs/codex-db/graph-3d-gate-v1.md` and `docs/codex-db/evaluations/phase1b2b-3d-browser-fallback-pass.json`.
