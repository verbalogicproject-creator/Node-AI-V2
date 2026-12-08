# `codex.db` user and operator manual

`codex.db` is Node AI's offline Codex knowledge core. It combines lossless installed-CLI capture, official documentation, runtime feature state, shell-completion evidence, source coverage, conflicts, and unresolved MDX fragments in one deterministic SQLite database. The interactive 2D graph explorer passed native Android Chrome Gate V1 on 2026-09-12. The owner approved and Node AI published the accepted database to the default KG root on 2026-09-12. Phase 1B.3A established the frozen deterministic lexical baseline. Phase 1B.3B published its byte-deterministic indexed candidate after the frozen performance contract and exact two-digest manual gate passed. Phase 1B.2B added and the owner accepted a mobile-first, strictly bounded 3D neighborhood renderer on 2026-09-13.

## Current qualification

The 2026-09-12 candidate targets installed Codex `0.153.3` and contains:

| Record | Count |
|---|---:|
| sources | 112 |
| nodes | 3,568 |
| edges | 3,527 |
| commands | 72 |
| options | 569 |
| arguments | 37 |
| runtime features | 135 |
| aliases | 853 |
| documentation examples | 1,204 |
| retrieval chunks | 2,176 |
| normalized chunk-term memberships in the performance candidate | 144,324 |
| unresolved fragments retained verbatim | 35 |
| cross-source conflicts | 1 |

The published Phase 1B.3B database is 24,764,416 bytes with file SHA-256 `122991cb4acdf90f2c1b805bb2ed3a717245364427921bd6de851c90e5daebbe`. Two independent canonical builds were byte-identical. Its logical digest is `b2df2c7ab2937f1e23618136e978edc9f1cc3cec0d5a66028c5e05ae952393e8` because the corpus is unchanged and the additional term/lookup indexes are deterministic derivatives. The previous 18,137,088-byte database remains available as the SHA-verified rollback file `codex.db.rollback-1f14b6ca71d6bad5`.

The ten builder-reviewed regression queries have Recall@5 `1.0`; they protect known behavior but do not establish general retrieval quality by themselves. Phase 1B.3A froze 28 independent operator-intent queries and four no-evidence queries before the first run. The old retrieval recipe failed that frozen cohort with Recall@5 `0.678571`, critical Recall@5 `0.75`, MRR `0.483333`, citation validity `1.0`, and no-evidence accuracy `0.75`. The field-aware v2 recipe then passed without changing the fixture: Recall@5 `1.0`, critical Recall@5 `1.0`, MRR `0.788690`, citation validity `1.0`, and no-evidence accuracy `1.0`. Quality is therefore `ESTABLISHED_FOR_FROZEN_LEXICAL_BASELINE`, limited to this fixture, database digest, recipe, and device run.

Phase 1B.3B froze device ceilings of 300 ms mean, 400 ms p95, and 500 ms maximum before implementation. Its canonical indexed candidate measured 35.981 ms mean, 50.482 ms p95, and 109.096 ms maximum, compared with the fresh 372.400/448.165/457.709 ms baseline. A second indexed run measured 29.339/40.147/81.296 ms. Every frozen result and quality metric remained identical. Performance is `QUALIFIED_FOR_FROZEN_DEVICE_BASELINE` for this published database, fixture, recipe, and device. The post-publication default-resolution run measured 36.642 ms mean, 54.277 ms p95, and 96.598 ms maximum with every gate check true.

The builder records repository-relative source locators with forward slashes on every host. To check a rebuild on Windows or Linux, install the test extra in a fresh environment with `python -m pip install -e ".[test]"` and run `python -m pytest tests_baseline/test_codex_db.py::test_build_is_byte_deterministic_and_integral`. This rebuilds twice, compares the logical digest with the frozen fixture, compares the two files byte for byte, and checks integrity and foreign keys.

## Database location and selection

Node AI resolves the database in this order:

1. global CLI `--db PATH`;
2. `NODE_AI_CODEX_DB`;
3. `<configured kg_root>/codex.db`.

The durable default is `/root/reasoning-graph/kgs/codex.db`, now byte-identical to the qualified performance candidate `/tmp/codex-phase1b3b-canonical-a.db`. Querying opens SQLite with `mode=ro` and `PRAGMA query_only=ON`. The publication receipt is `/root/reasoning-graph/kgs/.node-ai-receipts/codex-db-publish-phase1b3b-122991cb.json`; the previous database is `/root/reasoning-graph/kgs/codex.db.rollback-1f14b6ca71d6bad5`.

Examples below run from canonical `extra/node-ai`:

```sh
.venv/bin/node-ai codex status --json
.venv/bin/node-ai codex query "approval policy" --limit 5 --json
# Optional override for a separately reviewed candidate:
NODE_AI_CODEX_DB=/tmp/codex-phase1b3b-canonical-a.db .venv/bin/node-ai codex status --json
```

## Complete CLI surface

The common flags `--kg-root`, `--db`, `--env-file`, `--state-dir`, and `--json` are accepted by the top-level and `codex` parsers. The examples place them before `codex` for consistency.

| Action | Command | Behavior |
|---|---|---|
| status | `node-ai --db DB codex status` | Schema, path, metadata, table counts including `chunk_terms`, active retrieval-acceleration profile, integrity, foreign-key state, and read-only status. |
| query | `node-ai --db DB codex query TEXT --limit N` | Exact ID/name/alias, FTS5 BM25 passages, then bounded typed one-hop graph expansion. `N` is 1–100. |
| show | `node-ai --db DB codex show IDENTIFIER` | One canonical record with aliases and up to 200 incident edges. Exact ID wins. |
| ask | `node-ai --db DB codex ask QUESTION --limit N` | Returns retrieved evidence and reports generator `not-invoked` until the model gate. |
| sources | `node-ai --db DB codex sources` | Source IDs, kinds, versions, locators, hashes, license status, and line counts. |
| conflicts | `node-ai --db DB codex conflicts` | Installed-versus-documented disagreements and their disposition. Installed runtime behavior wins for the installed version. |
| coverage | `node-ai --db DB codex coverage` | Installed/documented surface counts and unresolved-fragment count. |
| indexes | `node-ai --db DB codex indexes` | Ready lexical/graph profiles and declared dense/reranker profiles. Derived profiles bind to the core digest. |
| visualize | `node-ai --db DB codex visualize [TEXT] [OPTIONS]` | Offline interactive 2D overview/cluster/neighborhood or strictly bounded 3D neighborhood package with search, filters, evidence details, mobile gestures, and complete record fallback. |
| publish | `node-ai --kg-root ROOT --db CANDIDATE codex publish --expected-digest LOGICAL_SHA256 --expected-sha256 FILE_SHA256 [--receipt FILE]` | Validates the approved semantic digest and exact candidate bytes, then atomically copies to `ROOT/codex.db`. A different existing target is refused unless `--replace-existing` is explicit. |
| rollback | `node-ai --kg-root ROOT codex rollback --backup FILE --expected-sha256 SHA256 [--receipt FILE]` | Restores a digest-named backup from the same KG root after explicit file-digest validation. |
| update | `node-ai --db DB codex update --check` | Reports current status and the gated update policy. It does not capture, rebuild, or publish automatically. |

Useful retrieval examples:

```sh
.venv/bin/node-ai --db /tmp/codex-phase1b3b-canonical-a.db codex query "codex exec" --limit 5 --json
.venv/bin/node-ai --db /tmp/codex-phase1b3b-canonical-a.db codex show e --json
.venv/bin/node-ai --db /tmp/codex-phase1b3b-canonical-a.db codex query "multi_agent" --limit 5 --json
.venv/bin/node-ai --db /tmp/codex-phase1b3b-canonical-a.db codex query "--output-schema" --limit 5 --json
.venv/bin/node-ai --db /tmp/codex-phase1b3b-canonical-a.db codex conflicts --json
.venv/bin/node-ai --db /tmp/codex-phase1b3b-canonical-a.db codex coverage --json
.venv/bin/node-ai --db /tmp/codex-phase1b3b-canonical-a.db codex indexes --json
```

Every query match includes a source ID, source lines, record ID when available, retrieval legs, and the database logical digest. A no-match query returns `no_evidence: true` and an empty list.

## Interactive 2D and bounded 3D graph explorers

The explorer separates deterministic graph projection from browser rendering through `node-ai-graph-view-v1`. It bundles AntV G6 5.1.1 for 2D and Three.js 0.170.0 for bounded 3D locally under their MIT licenses. Viewing and generation require no CDN, network, npm command, or Node.js runtime.

The three projection scopes are:

| Scope | Selection | Best use |
|---|---|---|
| `overview` | Highest graph degree, then stable type/name/ID ordering; edges induced by selected nodes. | A topology-ranked map of a large graph. |
| `clusters` | Node types collapse into aggregate nodes; typed relationships are counted and ranked. | Whole-corpus shape and large-graph orientation. |
| `neighborhood` | Exact ID/name/alias center, then bounded breadth-first expansion with degree tie breaks. | Inspecting one command, option, feature, or document and its local evidence. |

Visualization-only options are fully exposed here:

| Option | Range/default | Meaning |
|---|---|---|
| `--visual-limit N` | 2D: 1–5,000, default 1,500; 3D: 1–160, default/hard maximum 160 | Maximum projected nodes or cluster nodes. |
| `--edge-limit N` | 2D: 1–20,000, default 5,000; 3D: 1–320, default/hard maximum 320 | Maximum rendered edges or aggregate edge groups. |
| `--scope MODE` | `overview`, `clusters`, `neighborhood` | Projection recipe. |
| `--center VALUE` | exact ID, name, or alias | Center for `neighborhood`. A positional `TEXT` has the same effect and automatically selects that scope. |
| `--depth N` | 2D: 1–3; 3D: 1–2; default 1 | Neighborhood traversal depth. |
| `--layout PROFILE` | 2D: `semantic`, `radial`; default `semantic` | Deterministic server-side 2D coordinates. 3D always uses deterministic spherical hop shells and refuses another layout. |
| `--output FILE` | state path below | HTML output. A sibling `.assets` directory is required. |
| `--mode MODE` | `2d`, `3d`; default `2d` | 2D accepts every scope. 3D requires an exact centered neighborhood and enforces its smaller hard limits. |

Examples:

```sh
# Mobile-friendly topology overview
.venv/bin/node-ai --db /tmp/codex-phase1b3b-canonical-a.db codex visualize \
  --visual-limit 250 --edge-limit 500 --output /tmp/codex-overview.html --json

# Whole-database aggregate map
.venv/bin/node-ai --db /tmp/codex-phase1b3b-canonical-a.db codex visualize \
  --scope clusters --visual-limit 100 --edge-limit 300 \
  --output /tmp/codex-clusters.html --json

# Two-hop 2D neighborhood; alias e resolves to command:codex exec
.venv/bin/node-ai --db /root/reasoning-graph/kgs/codex.db codex visualize e \
  --depth 2 --visual-limit 250 --edge-limit 750 \
  --output /tmp/codex-exec.html --json

# Mobile-safe two-hop 3D neighborhood
.venv/bin/node-ai --db /root/reasoning-graph/kgs/codex.db codex visualize "codex exec" \
  --mode 3d --scope neighborhood --depth 2 \
  --visual-limit 120 --edge-limit 240 \
  --output /tmp/codex-exec-3d.html --json
```

The JSON response reports the HTML path, sibling asset directory, HTML and total package sizes, projection scope and recipe, layout profile, graph totals, included/represented/eligible/omitted counts, truncation state, proof limit, and a loopback server command and URL. In a cluster view, `included_edges` counts aggregate edge groups while `represented_edges` counts the underlying database relationships.

Without `--output`, the package is written under:

```text
$NLKE_STATE_DIR/visualizations/codex/codex-graph-2d.html
$NLKE_STATE_DIR/visualizations/codex/codex-graph-2d.assets/
$NLKE_STATE_DIR/visualizations/codex/codex-graph-3d.html
$NLKE_STATE_DIR/visualizations/codex/codex-graph-3d.assets/
```

If `NLKE_STATE_DIR` is unset, it defaults to:

```text
~/.local/state/node-ai/visualizations/codex/
```

Do not move the HTML without its sibling asset directory. The package is offline after generation, but Android Chrome qualification uses a loopback server because `file://` module and asset behavior varies by browser. Use the returned `serve.argv`, or run:

```sh
python -m http.server 8765 --bind 127.0.0.1 --directory /tmp
```

Then open the returned URL, for example:

```text
http://127.0.0.1:8765/codex-overview.html
```

The 2D page supports one-finger/mouse pan, node drag, pinch/wheel zoom, and zoom/fit controls. The 3D page supports one-pointer orbit/select, two-pointer pinch zoom and pan, wheel/visible-button zoom, reset, keyboard navigation, and a record-list toggle. Both provide tap/click selection, combined search/type/group filters, Enter-to-focus, a desktop inspector, mobile bottom sheet, 44-pixel targets, safe-area handling, and reduced-motion behavior. The 3D fallback preserves every record in its bounded projection; the 2D no-JavaScript list preserves up to 100 projected records.

The graph is evidence-aware: details show type, canonical ID, description, group, degree, neighborhood distance or aggregate members, source ID, source lines, and visible relationships. Spatial proximity is a layout choice and is not evidence of semantic similarity or truth.

Whole-database 3D remains refused because the prior 43 MB export was not interactively usable on the target device. Phase 1B.2B qualifies only exact neighborhoods of at most 160 nodes, 320 edges, and depth two, with HTML capped at 350,000 bytes and the complete offline package capped at 1,100,000 bytes. Node colors use fixed type-material batches because Android Chrome rendered Three.js per-instance color attributes as black; selection and neighbor emphasis use separate fixed-color overlays. Mermaid remains a candidate for small command trees, schemas, and workflows.

## Retrieval and evidence behavior

The runtime default recipe is `exact+field-aware-fts5-bm25+bounded-graph-1hop/v2`:

1. resolve exact case-insensitive ID, name, and alias matches through deterministic `NOCASE` indexes when the candidate provides them;
2. normalize operator language with deterministic tokenization, stop-word removal, small stemming rules, and bounded phrase mappings such as `sign in` to `login`;
3. retrieve FTS5/BM25 candidates over lossless help and official-document chunks;
4. use the candidate's precomputed `chunk_terms` membership index to score normalized term coverage, rank lightweight rows, and load full text only for selected evidence; an older database without this table follows the quality-identical full-content compatibility path;
5. score command records from their own name and description rather than inherited usage/option blocks, prefer precise sources over omnibus manuals, collapse repeated shared-option variants, and preserve source diversity;
6. abstain when unknown query terms have insufficient corpus coverage instead of returning coincidental partial matches;
7. expand at most five seed nodes through ten typed neighbors per seed for one graph hop, then apply stable score/name/ID ordering and the requested result cap.

The accepted database metadata still records the build-time v1 recipe because publishing a new runtime ranker does not rewrite accepted database bytes. `codex status --json` exposes `runtime_retrieval_default`, the `chunk_terms` count, and `retrieval_acceleration`. The profile is `precomputed-terms+nocase-exact/v1` only when both accelerator classes are present; otherwise it reports `compatibility-full-content/v1`.

The core does not require an embedding model, reranker, generator, network, or API key. Declared future profiles are visible through `indexes`: local EmbeddingGemma, local Qwen3 embedding, Gemini Embedding 2, and local BGE reranking. They remain `declared-not-built` until evaluated against the same frozen corpus. Dense vectors live outside the core and must carry the exact core digest, model, dimension, formatting, normalization, and source receipt.

`ask` currently retrieves only. When Phase 2 connects a real generator, answers must cite supplied passage IDs, refuse unknown citations, report model/settings/token usage, and preserve an insufficient-evidence outcome. The owner starts local llama.cpp services from native Termux.

## Schema and capability exposure

Core tables are:

- `metadata`, `sources`, `nodes`, `edges`;
- `commands`, `options`, `command_options`, `arguments`, `aliases`, `features`;
- `config_keys`, `capabilities`, `workflows`, `examples`, `constraints`, `releases`;
- `chunks`, `chunks_fts`, `chunk_terms`, `conflicts`, `unresolved_fragments`;
- `index_profiles`, `build_receipt`.

The performance candidate also creates `nodes_id_nocase`, `nodes_name_nocase`, `aliases_alias_nocase`. `chunk_terms` and these SQLite indexes are derived acceleration structures; the semantic logical digest excludes their bytes while publication binds the exact candidate through its separate file SHA-256. The typed workflow/config/constraint/release tables are reserved for later accepted projections. Their official text is already retained and searchable as cited nodes/chunks, so no source material is lost while ontology decisions remain gated.

## Build and evaluate a candidate

The official-document cache is local and ignored by Git. A build fails rather than silently omitting a required input.

```sh
.venv/bin/python tools/codex_db_build.py \
  --output /tmp/codex-candidate.db \
  --receipt /tmp/codex-candidate-receipt.json
.venv/bin/python tools/codex_db_build.py \
  --output /tmp/codex-candidate-2.db \
  --receipt /tmp/codex-candidate-2-receipt.json
sha256sum /tmp/codex-candidate.db /tmp/codex-candidate-2.db
cmp /tmp/codex-candidate.db /tmp/codex-candidate-2.db
```

An existing output is refused unless `--replace` is explicit. The builder writes a sibling temporary file, completes integrity and foreign-key checks, vacuums it, then atomically replaces the requested candidate. Its receipt always says `published: false`.

```sh
.venv/bin/python tools/codex_db_evaluate.py \
  --db /root/reasoning-graph/kgs/codex.db \
  --queries docs/codex-db/blind-eval-v1.json \
  --output /tmp/codex-db-blind-eval-v1.json
```

The frozen fixture SHA-256 is `d3666f66fc568e31a10d94ebcea2a9587ce2a731274aa8d5929fa190b781debf`. Tracked Phase 1B.3A receipts preserve both the first failed run and the passing v2 run under `docs/codex-db/evaluations/`; failures are evidence and are never replaced by a later pass.

Validate the Phase 1B.3B candidate against the frozen performance contract:

```sh
.venv/bin/python tools/codex_db_performance_gate.py \
  --before docs/codex-db/evaluations/phase1b3b-before.json \
  --after docs/codex-db/evaluations/phase1b3b-indexed-pass.json \
  --contract docs/codex-db/performance-gate-v1.json \
  --candidate-db /tmp/codex-phase1b3b-canonical-a.db \
  --fixture docs/codex-db/blind-eval-v1.json \
  --output /tmp/phase1b3b-performance-gate.json
```

The validator checks the candidate file SHA-256, fixture SHA-256, logical digest, retrieval recipe, exact result/source ordering, first relevant ranks, citation/no-evidence behavior, every frozen quality metric, latency ceilings, and measured improvement. It exits nonzero on any failed check.

## Publication and rollback

Publication is a separate mutation command. It never builds, edits, or silently selects a candidate. The operator must supply the candidate path, its reviewed 64-character logical digest, and the exact reviewed file SHA-256:

```sh
.venv/bin/node-ai --kg-root /root/reasoning-graph/kgs \
  --db /tmp/codex-phase1b3b-canonical-a.db codex publish \
  --expected-digest b2df2c7ab2937f1e23618136e978edc9f1cc3cec0d5a66028c5e05ae952393e8 \
  --expected-sha256 122991cb4acdf90f2c1b805bb2ed3a717245364427921bd6de851c90e5daebbe \
  --replace-existing \
  --receipt /root/reasoning-graph/kgs/.node-ai-receipts/codex-db-publish-phase1b3b-122991cb.json \
  --json
```

The command accepts only a singly linked regular candidate and an existing non-symlink KG root. It rejects either approval-digest mismatch before copying, then validates the schema, logical digest, SQLite integrity, foreign keys, build receipt, ready-index digests, and file SHA-256. It copies through a mode-`0600` temporary file in the target directory, fsyncs it, verifies the copied SHA-256, atomically replaces `codex.db`, fsyncs the directory, and validates the published database again. Repeating the same publication is idempotent.

If `codex.db` already contains different valid bytes, publication stops with `CODEX_PUBLISH_TARGET_EXISTS`. After review, `--replace-existing` preserves the old file as `codex.db.rollback-<first-16-file-sha256>` before replacement. The JSON receipt reports the candidate, target, previous database, and rollback path. Rollback requires both that path and the complete approved file SHA-256:

```sh
.venv/bin/node-ai --kg-root /root/reasoning-graph/kgs codex rollback \
  --backup /root/reasoning-graph/kgs/codex.db.rollback-0123456789abcdef \
  --expected-sha256 0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef \
  --receipt /root/reasoning-graph/kgs/.node-ai-receipts/codex-db-rollback.json \
  --json
```

Rollback accepts only a regular digest-named backup inside the configured KG root. When it replaces a different current database, it first preserves that current file as its own digest-named forward rollback point. Receipts are local operational evidence and are not a retrieval-quality result.

## Update and drift lifecycle

An installed Codex update follows separate stages:

1. capture installed help, completion, version, and runtime feature state without overwriting the accepted capture;
2. fetch/cache official sources under their recorded license and source URL;
3. parse into raw/CST/semantic layers while retaining every unknown line;
4. generate deterministic source, semantic, coverage, conflict, and unresolved-fragment diffs;
5. let AI classify ambiguity and propose mappings, keeping its output advisory;
6. obtain human acceptance for semantic changes;
7. build a new candidate and verify byte determinism, integrity, provenance, aliases, and queries;
8. run builder regression, then the independent blind set and profile comparisons;
9. inspect the staged index before the source checkpoint;
10. publish by atomic replacement only after the manual graph/index gate; preserve the previous database for rollback.

This sequence lets AI and the owner manage drift together without allowing a model to rewrite the accepted ontology or database silently.

## Checkpoint and troubleshooting rules

Before every source checkpoint:

```sh
git diff --cached --check
git diff --cached --name-status
git status --short
```

- `CODEX_DB_MISSING`: verify `--kg-root`/`NODE_AI_CODEX_DB`; rebuild and publish only through a reviewed digest-locked candidate.
- `CODEX_DB_UNSUPPORTED`: rebuild with the matching Node AI schema; never mutate an old DB in place.
- `CODEX_DB_UNREADABLE`: verify file permissions/integrity and keep the failed artifact for review.
- no matches: rephrase once, query an exact command/feature/option ID, then record a coverage gap.
- correct but slow queries: run the frozen performance evaluator and gate against the exact database and candidate SHA. Inspect exact-lookup query plans and `chunk_terms` availability before considering caches; never weaken relevance or abstention thresholds to improve timing.
- alias resolves incorrectly: query the canonical ID and fail the alias regression before publish.
- graph page lacks styling or interaction: verify the sibling `.assets` directory and use the returned loopback server URL.
- graph is crowded: use `clusters`, reduce both limits, or generate a neighborhood around an exact record.
- graph says renderer unavailable: confirm both pinned JavaScript assets exist; no network fallback is attempted.
- 3D is refused: supply an exact neighborhood center and stay within 160 nodes, 320 edges, and depth two. Use 2D for overview, clusters, larger limits, or deeper traversal.
- generated answer is null: expected until the provider/local-model gate passes.
