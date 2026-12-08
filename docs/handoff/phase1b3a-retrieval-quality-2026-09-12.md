# Phase 1B.3A - frozen Codex retrieval quality

## Boundaries

Phase 1B.3A evaluates the already published `codex.db` with a query set checkpointed before
its first retrieval run. It changes deterministic retrieval behavior and its tests. It does not
change accepted database bytes, official-source captures, the frozen fixture, provider behavior,
dense indexes, generated answers, or graph rendering.

Database logical digest:
`b2df2c7ab2937f1e23618136e978edc9f1cc3cec0d5a66028c5e05ae952393e8`.

Frozen fixture:
`docs/codex-db/blind-eval-v1.json`, SHA-256
`d3666f66fc568e31a10d94ebcea2a9587ce2a731274aa8d5929fa190b781debf`.
It contains 28 independent operator-intent queries and four no-evidence queries.

## First run: retained failure

The original `exact+fts5-bm25+bounded-graph-1hop/v1` recipe failed the frozen thresholds:

| Metric | Observed | Required |
|---|---:|---:|
| Recall@5 | 0.678571 | 0.85 |
| critical Recall@5 | 0.75 | 1.0 |
| MRR | 0.483333 | 0.70 |
| citation validity | 1.0 | 1.0 |
| no-evidence accuracy | 0.75 | 1.0 |

The tracked failure receipt is
`docs/codex-db/evaluations/phase1b3a-first-run-failed.json`, SHA-256
`a86a52a366ca8e8e934df9258194568c7d012b31b681d6e4ca9727763ff79074`.
It remains part of the evidence chain.

The failures showed that raw full-chunk BM25 overweights inherited command usage text and the
omnibus manual, repeats shared options, misses ordinary operator phrasing, and can return partial
matches for an unknown compound query.

## Field-aware v2 correction

`exact+field-aware-fts5-bm25+bounded-graph-1hop/v2` keeps exact lookup, FTS5 candidate
generation, citations, deterministic ordering, and bounded graph expansion. It adds deterministic
query normalization, command-own-field scoring, source-specificity balancing, repeated-option
collapse, source diversity, and unknown-term abstention. The evaluator also verifies the frozen
database digest and reports the observed runtime recipe.

The fixture was not edited. The complete canonical suite passed:

`137 passed, 2 skipped, 52 subtests passed in 71.33s`.

The authoritative v2 run passed:

| Metric | Observed | Required |
|---|---:|---:|
| Recall@5 | 1.0 | 0.85 |
| critical Recall@5 | 1.0 | 1.0 |
| MRR | 0.788690 | 0.70 |
| citation validity | 1.0 | 1.0 |
| no-evidence accuracy | 1.0 | 1.0 |

The tracked pass receipt is
`docs/codex-db/evaluations/phase1b3a-field-aware-pass.json`, SHA-256
`d0bb861f3ff6c88048e75fcd9a7166fb1d2118c269c4d01bce276ea73ace8041`.
The resulting qualification is `ESTABLISHED_FOR_FROZEN_LEXICAL_BASELINE`.

## Performance limitation

The passing run measured 697.917 ms mean, 836.201 ms p95, and 861.549 ms maximum latency on this
device. Phase 1B.3A intentionally had no latency threshold. Retrieval performance is therefore
measured but not qualified. Candidate-count reductions and a single-scan term-frequency experiment
in the isolated workspace preserved quality but did not materially improve latency, so neither
experiment was integrated. A future phase should profile connection/FTS setup and repeated-query
execution, then compare a long-lived read-only session/cache or immutable precomputed statistics.

## `/tmp` artifact disposition

The temporary directory was audited before closure:

| Artifact family | Disposition |
|---|---|
| first failed blind receipt | Integrated byte-for-byte and committed |
| authoritative v2 pass receipt | Integrated byte-for-byte in this checkpoint |
| installed-help corpus | Byte-identical to the tracked canonical capture |
| old source coverage and ledger | Superseded by the refined tracked canonical versions |
| build receipts and duplicate candidate databases | Superseded by the richer tracked candidate/publication receipts; durable database is already published |
| candidate-limit and single-scan evaluations | Retained as experiments only; no demonstrated latency benefit |
| prototype ranking scripts | Superseded by tested production implementation |
| graph HTML, packages, screenshots, and patch bundles | Reproducible or already represented by hash-bound tracked reports |
| isolated Phase 1B workspaces | Retained for review; never copied wholesale and never deleted without owner approval |

No additional `/tmp` artifact is required for the Node AI source checkpoint.

## Proof limit and next gate

This result establishes a deterministic lexical baseline for one immutable query cohort, one
database digest, one runtime recipe, and one device run. It does not establish broad external
generalization, dense or reranked superiority, generated-answer quality, sustained performance,
or update-drift correctness.

The next recommended bounded phase is Phase 1B.3B retrieval-performance reinforcement. It requires
fresh owner approval, an explicit device latency target, before/after receipts, the unchanged
frozen fixture, and preservation of every v2 quality threshold.
