# Phase 1B.3B — deterministic Codex retrieval performance

## Scope and gate

The owner approved Phase 1B.3B after repository consolidation. This phase preserves the accepted
Codex corpus, logical digest, frozen 28-positive plus four-no-evidence fixture, field-aware v2
ranking behavior, citations, and one-hop graph bounds. It does not add dense retrieval, reranking,
generation, automatic updates, or 3D rendering.

The device-local target was frozen before implementation:

| Metric | Ceiling |
|---|---:|
| mean latency | 300 ms |
| p95 latency | 400 ms |
| maximum latency | 500 ms |

The gate also requires byte-deterministic candidate builds, identical returned IDs/source IDs and
ordering, identical first relevant ranks, identical quality metrics, unchanged no-evidence
behavior, the accepted logical digest, and the frozen fixture SHA-256.

## Profile and chosen design

Profiling rejected connection/session caching as the primary repair. Opening the read-only SQLite
database consumed only a few milliseconds, while the runtime repeatedly scanned and stemmed
hundreds of full chunk bodies and a `lower(...)` exact lookup forced a node/alias scan on every
natural-language query.

The accepted candidate therefore:

1. builds a deterministic `chunk_terms` membership index with 144,324 unique normalized
   chunk-term rows;
2. builds `NOCASE` indexes for node IDs, node names, and aliases;
3. executes exact ID/name/alias matching through an indexable union;
4. retrieves matching normalized terms directly instead of tokenizing every candidate body;
5. ranks lightweight candidate rows and hydrates full content only for selected results; and
6. retains the original full-content path when an older database has no `chunk_terms` table.

This improves one-shot CLI and long-running REPL queries. A process cache would improve only
repeated queries in one process and would leave cold CLI behavior unresolved.

## Proven results

The unchanged pre-implementation runtime/database baseline was:

| Metric | Baseline | Indexed candidate | Target |
|---|---:|---:|---:|
| mean | 372.400 ms | 35.981 ms | ≤300 ms |
| p95 | 448.165 ms | 50.482 ms | ≤400 ms |
| maximum | 457.709 ms | 109.096 ms | ≤500 ms |

A second indexed run measured 29.339 ms mean, 40.147 ms p95, and 81.296 ms maximum. The tracked
gate uses the first canonical passing run rather than selecting the faster repeat.

Every Phase 1B.3A quality value stayed identical: Recall@5 `1.0`, critical Recall@5 `1.0`, MRR
`0.7886904761904762`, citation validity `1.0`, and no-evidence accuracy `1.0`. Returned IDs,
returned source IDs, ordering, first relevant ranks, citations, retrieval recipe, and database
logical digest are identical. The performance gate reports every check `true`.

The compatibility path against the previously published 18,137,088-byte pre-index database also
preserved every result and quality metric, measuring 140.634 ms mean, 215.111 ms p95, and 230.422
ms maximum in its tracked run.

Two canonical candidate builds are byte-identical:

- candidate path: `/tmp/codex-phase1b3b-canonical-a.db`
- bytes: `24,764,416`
- logical digest: `b2df2c7ab2937f1e23618136e978edc9f1cc3cec0d5a66028c5e05ae952393e8`
- file SHA-256: `122991cb4acdf90f2c1b805bb2ed3a717245364427921bd6de851c90e5daebbe`
- SQLite integrity: `ok`
- foreign-key violations: `0`

The logical digest remains unchanged because `chunk_terms` and SQLite indexes are deterministic
derivatives of the unchanged semantic corpus. Their exact bytes are protected separately by the
candidate file SHA-256.

## Publication reinforcement

`codex publish` now requires both `--expected-digest` and `--expected-sha256`. The logical digest
binds the semantic database; the file SHA-256 binds the exact tested candidate including derived
indexes. Publication refuses a mismatch before copying. Atomic copy, backup, post-copy SHA-256,
integrity, foreign-key, build-receipt, ready-index, and rollback checks remain in force.

The focused Codex database/publication/performance suite passed `14` tests. The complete canonical
offline suite passed `139` tests with two live tests skipped and `52` legacy subtests passed in
116.06 seconds.

The source implementation was checkpointed as `8f611a3`. The owner then approved the exact
candidate path, logical digest, file SHA-256, durable target, rollback preservation, and
`--replace-existing`. Atomic publication succeeded. The durable target is mode `0600`, singly
linked, 24,764,416 bytes, and SHA-256-identical to the candidate. The previous database is preserved
as `/root/reasoning-graph/kgs/codex.db.rollback-1f14b6ca71d6bad5`.

Fresh default `status`, `show e`, and `query "approval policy"` calls passed. The post-publication
frozen run preserved every quality/equivalence result and measured 36.642 ms mean, 54.277 ms p95,
and 96.598 ms maximum; the performance validator again reported every check `true`. The local
receipt is `/root/reasoning-graph/kgs/.node-ai-receipts/codex-db-publish-phase1b3b-122991cb.json`.

## Reproduction commands

```sh
.venv/bin/python tools/codex_db_build.py \
  --output /tmp/codex-phase1b3b-canonical-a.db \
  --receipt /tmp/codex-phase1b3b-canonical-build-a.json

.venv/bin/python tools/codex_db_evaluate.py \
  --db /tmp/codex-phase1b3b-canonical-a.db \
  --queries docs/codex-db/blind-eval-v1.json \
  --output /tmp/phase1b3b-after.json

.venv/bin/python tools/codex_db_performance_gate.py \
  --before docs/codex-db/evaluations/phase1b3b-before.json \
  --after /tmp/phase1b3b-after.json \
  --contract docs/codex-db/performance-gate-v1.json \
  --candidate-db /tmp/codex-phase1b3b-canonical-a.db \
  --fixture docs/codex-db/blind-eval-v1.json \
  --output /tmp/phase1b3b-performance-gate.json
```

## Evidence

- `docs/codex-db/performance-gate-v1.json`
- `docs/codex-db/evaluations/phase1b3b-before.json`
- `docs/codex-db/evaluations/phase1b3b-legacy-fallback-pass.json`
- `docs/codex-db/evaluations/phase1b3b-indexed-pass.json`
- `docs/codex-db/evaluations/phase1b3b-performance-pass.json`
- `docs/codex-db/evaluations/phase1b3b-build-receipt.json`
- `docs/codex-db/evaluations/phase1b3b-publication-receipt.json`
- `docs/codex-db/evaluations/phase1b3b-published-pass.json`
- `docs/codex-db/evaluations/phase1b3b-published-performance-pass.json`

## Proof limit

This establishes deterministic lexical retrieval performance for the named database digest,
frozen fixture, runtime recipe, and this device run. It does not establish performance on other
hardware, larger future corpora, dense/reranked profiles, generated answers, or concurrent load.
