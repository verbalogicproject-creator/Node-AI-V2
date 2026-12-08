# The expert cascade: research-ledger, kg-lookup, and miner-lookup

`node-ai playground {experts, explain, run, ablate}` implements the "expert cascade" concept from
the micro-model ecosystem cycle roadmap's Cycle 2. Four cascades are registered, over seven
experts total: `research-ledger` (five stages, four in-process plus one live reachability-gated
rerank, over an external research-evidence ledger — see
[`LOCAL-ENDPOINT.md`](LOCAL-ENDPOINT.md) for the rerank stage specifically), two
`kg-lookup-*` cascades (one shared expert, over two structurally different external graph
systems) — see "kg-lookup: a structurally different corpus" below — and
`miner-lookup-unified-kg` (one expert wrapping the pre-existing MinerRetriever pipeline over a
real project KG) — see "miner-lookup: a third corpus family" below.

```
node-ai playground experts --json                                      # all seven expert cards
node-ai playground explain --json                                      # stages + predicted cost, no I/O
node-ai playground run --query "Where is Luna's identifier tokenizer implemented?" --json
node-ai playground ablate --drop ledger-lexical --query "..." --json   # run with one stage removed
node-ai playground run --cascade kg-lookup-eco-corpus-kg --query "embed text into vectors" --json
node-ai playground run --cascade miner-lookup-unified-kg --query "prompt caching" --json
```

## What it targets, and what it does not

The corpus is `NODE_AI_RESEARCH_LEDGER_ROOT` (default `/root/micro-moe`)'s
`SOURCE-LEDGER.jsonl` and `CLAIM-LEDGER.jsonl` — 89 and 26 entries respectively, as of
2026-09-15. This is deliberate, not a placeholder: it is what the frozen acceptance gate
(`evaluation/PILOT-60-CASES.jsonl` + its dev/heldout qrels) actually measures. An earlier design
for this phase assumed the eval scored a cascade querying `flags/domain_packs/{eco_corpus_kg,
full_original_system}` via `query_factory` — verified false before writing any cascade code: every
one of the 60 cases' `relevant_ids` resolves as `source:*`/`claim:*` against these two ledgers,
never as a `subsystem:`/`code:`/`ctx:`/`pb:` id from either domain pack. See the "Correction —
Phase 2 substrate" section of the working plan for the full claim table.

The ledger lives outside this repository, is never copied in, and is treated exactly like
`runtime_registry.py`'s Termux serving lanes: declared, not vendored, and every function degrades
to an honest `None`/abstain when the root is absent rather than raising. A host with no
`/root/micro-moe` checkout runs the full offline test suite unaffected; only the one integration
test scoring the real development split skips.

## The three baselines, one deterministic verdict

`SPLIT-MANIFEST.json` names exactly three `baseline_comparisons`: `exact`, `lexical`,
`evidence_link_expansion`. Each is one expert (`node_ai/experts.py`, `node_ai/research_ledger.py`):

1. **`ledger-exact`** — every content token of an entry's own title/statement must be a literal
   subset of the query's tokens. Deliberately weak; the point of comparison, not the primary
   mechanism. Measured: 0 of 60 development/heldout-shaped queries were answered by this stage
   alone in practice — everything real came from lexical retrieval or its expansion.
2. **`ledger-lexical`** — Okapi BM25 (k1=1.5, b=0.75) over stopword-filtered, normalized text.
   "Corrected" relative to naive name-only matching, the same class of bug this codebase already
   hit once (`query-full-original-system.py`'s documented `--want-to` name-only limitation).
3. **`ledger-evidence-link`** — one hop along a candidate's `supports`/`contradicts` edges. A
   claim seed pulls in what it cites; a source seed pulls in claims that cite it back. Handles
   three reference forms found in the schema: `source:*`, `claim:*` (unused in the ledger as
   observed, but the schema does not forbid it), and the separate, unresolved `cite:N` attachment
   namespace, which this stage does not follow.
4. **`ledger-verdict`** (a verifier, not a fourth baseline) — classifies `answerable` /
   `contradictory` / `knowledge_incomplete` from candidate shape alone. Two mechanisms, both
   found necessary by measuring against the real 36 development cases, not designed in advance:
   - Only the single top-ranked candidate is checked for a non-empty `contradicts` field.
     Checking the whole candidate pool was tried first and reliably misfired: retrieval noise
     several ranks down routinely contradicts something unrelated to the query, flipping a
     correct `answerable` verdict.
   - A superlative ("best", "highest-quality") or quantitative-prediction ("what percentage",
     "how much will X improve", "quantify", "predict") query shape forces
     `knowledge_incomplete` regardless of what was retrieved. Retrieval strength does not
     separate these from answerable queries — the top BM25 score for
     `insufficient-01a` ("Which observed local model is best for research evidence
     synthesis?") was 8.2, higher than several correctly-answered cases. Citing
     topically-related content for a query this shape cannot resolve is exactly the
     `unsupported_claim` failure the eval's own qrels forbid.

## Measured, on the real development split (2026-09-15, `/root/micro-moe`)

| | |
|---|---|
| Overall accuracy | 32/36 (89%) |
| Abstention precision on `insufficient-*` cases | 6/6 (100%) — the phase's stated exit gate |
| `implementation_location`, `claim_support`, `benchmark_interpretation`, `lineage` | 6/6 each |
| `contradictions` | 2/6 |

The `contradictions` category is the known, accepted gap: most of its cases need recognizing that
two claims *semantically* differ ("Atlas ranker training collapses typed edges and omits relation
type" vs. a typed-graph description) with no `contradicts` edge recorded between them. No
keyword heuristic was added for this — an enumerable, honest fix was not found, and forcing one
risks exactly the "the check exists, passes, and was never looking at the real case" failure mode.
This is squarely the deferred work: `07-EVALUATION-AND-EXPERIMENT-DESIGN.md` itself stages
"semantic candidate generation, reranking, routing, and synthesis" as later experiments tied to
labeled failure classes, which is what a later phase's L-experts are for.

`tests_baseline/test_cascade.py::test_cascade_scores_the_real_development_split` pins a floor of
28/36 (measured 32, with headroom) and requires 6/6 abstention exactly — a regression fails the
test rather than silently lowering the bar. The held-out 24 cases are never read by any test or
tool in this repository.

### A real bug the ablation tool found in its own first real use (2026-09-15)

`playground ablate` exists to measure each stage's marginal contribution
(`docs/providers/RESEARCH-LEDGER-CASCADE.md`'s own earlier draft promised this "instrument" before
it was built). Its first real run found a genuine defect: dropping `ledger-exact` *improved*
accuracy (31/36 → 32/36) rather than hurting it — exactly the "component that appears useful only
because another is broken" failure `07-EVALUATION-AND-EXPERIMENT-DESIGN.md`'s own ablation
discipline warns against surviving a reverse ablation undetected.

Root cause: `cascade._merge_candidates` deduplicated by keeping the *first-seen* occurrence of an
id, in stage-priority order (exact, then lexical, then evidence-link) — on the false assumption
that stage priority tracked signal strength. `ledger-exact`'s score is a raw matched-token count;
`ledger-lexical`'s is Okapi BM25; the two are not on the same scale. Measured case
(`lineage-03a`, "Which two local tfidf_indexer.py copies share the observed candidate digest?"):
`source:local:tfidf-candidate` scored 2.0 from exact and 9.76 from lexical for the *same id* —
keeping the first-seen (exact's weaker) score silently starved that candidate's rank, letting an
unrelated claim take the top position and flip the verdict to `contradictory`. Fixed by keeping
whichever occurrence has the higher score, regardless of which stage found it. Verified across
the full 36-case split: accuracy 31→32, `ledger-exact`'s marginal gain 32→32 (was net negative,
now a true no-op), zero new regressions.

`tests_baseline/test_cascade.py::test_ablation_reports_a_nonnegative_marginal_gain_per_retrieval_stage`
guards against this exact failure shape recurring: every registered stage's marginal gain must be
`>= 0`, computed against the real dev split, not a synthetic fixture — the bug only showed up
against real data.

Measured marginal gain per stage (accuracy points lost when dropped, full 36-case split):

| Stage | Marginal gain | Note |
|---|---|---|
| `ledger-lexical` | 25 points | Overwhelmingly dominant; the cascade collapses to 7/36 without it |
| `ledger-exact` | 0 points | True no-op after the fix above — never uniquely finds anything lexical doesn't also find, by construction (exact's match set is a literal subset of what BM25 scores) |
| `ledger-evidence-link` | 0 points on this metric | Still adds citation completeness beyond the top candidate (its own expanded ids appear in `receipt.citations`); contributes nothing to verdict *accuracy* specifically because expanded candidates always score 0.0 and rank below every direct hit |

## kg-lookup: a structurally different corpus, same shared plumbing

`kg-lookup-full-original-system` and `kg-lookup-eco-corpus-kg` both register one expert,
`kg-find`, wired to the same `cascade._run_kg_lookup` runner — only the bound domain pack id
differs (`node_ai/cascade.py`'s `_KG_LOOKUP_PACK_BINDING`). This is Phase 3's corpus-neutrality
proof, and it is deliberately *not* a second instance of the ledger's own experts: the frozen
36-case eval's qrels are bound to the ledger and cannot grade a run against either domain pack (no
`subsystem:`/`code:`/`ctx:`/`pb:` id appears in any `relevant_ids` list), so neutrality is
demonstrated structurally — same card, same runner, same CLI surface — rather than via a graded
score. See `node_ai/kg_domain_pack.py`.

The two packs are genuinely different systems, not one wrapper with two `--domain-pack` args:

| Pack | Tool | Output contract | Location |
|---|---|---|---|
| `full_original_system` | `query-full-original-system.py` (`flags/query_factory`) | `query-result/v1` envelope | `/storage/emulated/0` (FUSE) |
| `eco_corpus_kg` | `eco-query.py --want-to` (the eco-system's own Phase D corpus KG) | bare JSON array | sibling repo, one level up |

`kg_domain_pack.py` normalizes both into one `GraphHit` shape via subprocess (`runner=` is the
offline test seam), consistent with `runtime_registry.py`'s "declared, not vendored" treatment of
external systems. Every failure mode — unreachable tool, timeout, non-zero exit, oversized or
malformed output — degrades to an empty result rather than raising.

**`eco-query.py` has a second query mode, `-q`/hybrid auto-query, deliberately not used here.**
Verified live 2026-09-15: it attempts to lazily spawn a local embedding model server bound to
`:8090` — the same port `runtime_registry.py`'s `llama-swap` lane declares — and crashes with an
unhandled traceback when that spawn fails. `--want-to` (the NLKE structural-match primitive) was
verified side-effect-free and is what this pack uses.

This cascade family reports only `answerable`/`knowledge_incomplete`, never `contradictory` — a
bare graph-node match has no `contradicts[]` edge to check, unlike the ledger's claim records.

## miner-lookup: a third corpus family, real project KGs (added 2026-09-17)

`miner-lookup-unified-kg` registers one expert, `miner-retrieve`, wrapping the pre-existing
`tools/miner_retriever.py::MinerRetriever` — a weighted-RRF fusion of up to 5 signals (BM25/FTS5,
structural-embedding cosine, node2vec neighborhood similarity, graph-metric boosting, and an
optional live cross-encoder rerank) that was already fully built and used by hand, but wired into
neither the REPL nor this cascade until an owner-directed project alignment review (2026-09-17)
flagged the gap. Added via `node_ai/miner_retrieval.py`, a bounded wrapper matching
`kg_domain_pack.query_pack`'s discipline: every failure this wrapper can observe (missing KG
file, `faiss`/`numpy` unavailable, any construction/query error) degrades to an empty tuple
rather than raising — on top of `MinerRetriever`'s own internal per-leg reachability/missing-data
handling, which this wrapper does not duplicate.

Like the `kg-lookup-*` cascades, this has **no frozen answer key** — the 36-case eval's qrels are
bound to the research-evidence ledger and cannot grade a run against a real project KG either.
Corpus-neutrality-by-construction now has a third proof point: same `CascadeDefinition`/
`CascadePlan`/`CascadeReceipt`/CLI surface, a fourth genuinely different corpus family, zero
changes to that shared plumbing.

**Bound to one fixed KG, with a recorded, unresolved data-integrity finding.**
`tools/miner_retriever.py`'s own `DEFAULT_KGS_DIR` points at `extra/kgs/`, and
`extra/kgs/unified-kg.db` is the only KG on this device with populated `structural_embed`/
`node2vec_embed` rows in `miner_results.db` (verified: 2,086 nodes, `miner_runs` keyed to this
exact path) — so the binding follows the tool's own documented default, not an arbitrary choice.
While verifying this, found that a byte-divergent file also named `unified-kg.db` exists at two
other locations on this device:

| Path | Nodes | Edges | Bytes | Has miner_results.db rows? |
|---|---|---|---|---|
| `extra/kgs/unified-kg.db` (bound here) | 2,086 | 7,163 | 4,059,136 | Yes |
| `extra/node-ai/flags/KGs/unified-kg.db` | 2,086 | 284,202 | 76,476,416 | Yes (separate rows) |
| `/root/reasoning-graph/kgs/unified-kg.db` (the REPL's own default DB) | 2,086 | 284,202 | 76,476,416 | **No** |

Same node count, two different edge sets under the same filename; which is current/correct was
not investigated — this is recorded as a known, open finding, not resolved by this change. A
caller should not assume this cascade's KG describes the same graph the REPL's `chat`/`ask`/
`predict` commands see live.

## Ablation: `playground ablate`

`ablate(cascade_id, query, *, drop=<expert_id>)` runs a cascade with exactly one non-terminal
stage's contribution removed and returns the same `CascadeReceipt` shape, with `stages_run`
reflecting what actually ran. `run()`'s dispatcher refuses to drop a verifier-class stage
(`ledger-verdict`) — with none, nothing would emit a receipt — raising
`CASCADE_EXPERT_NOT_ABLATABLE` rather than silently doing nothing. A single-stage cascade
(`kg-lookup-*`, `miner-lookup-unified-kg`) dropping its only stage abstains honestly instead of
crashing.

Per-query ablation is the CLI verb; the *aggregate* marginal-gain measurement (every stage's
delta against the full 36-case dev split) lives in
`test_cascade.py::test_ablation_reports_a_nonnegative_marginal_gain_per_retrieval_stage`, per this
project's own testing convention — an evaluation-shaped computation belongs in the test runner,
not a bespoke CLI batch-eval feature.

## Contracts

- `node_ai/experts.py` — `ExpertCard`, schema `node-ai-expert-card-v1`. Mirrors the micro-model
  ecosystem roadmap's "expert card" concept (id, class, capabilities, accepts/emits,
  abstains_when, proof_limit). Seven cards: four ledger experts, `ledger-rerank`, `kg-find`, and
  `miner-retrieve`.
- `node_ai/cascade.py` — `CascadePlan` (`node-ai-cascade-plan-v1`) and `CascadeReceipt`
  (`node-ai-cascade-receipt-v1`). Both are new, sibling schemas — neither widens
  `GenerationResult`, because `router_evaluation.load_profile_lock`'s `expected_keys` check is
  exact set equality and an added field would break it rather than extend it. `run()` dispatches
  to a per-cascade runner by id (`_RUNNERS`); each runner declares its own test seam under its own
  keyword (`ledger=` for `research-ledger`, `runner=` for the `kg-lookup-*` family,
  `retriever_factory=` for `miner-lookup-unified-kg`) rather than one shared, loosely-typed kwarg.
- `node_ai/research_ledger.py` — `SourceRecord`, `ClaimRecord`, `Candidate`. No network, no
  filesystem write, no model call.
- `node_ai/kg_domain_pack.py` — `DomainPack`, `GraphHit`. Subprocess only, no filesystem write, no
  model call.
- `node_ai/miner_retrieval.py` — `MinerHit`. Wraps `tools/miner_retriever.py::MinerRetriever`
  in-process; no subprocess, no network call of its own (the wrapped tool's optional rerank leg
  makes its own HTTP call and handles its own reachability failures internally).

## Why the four in-process stages run unconditionally, and rerank doesn't

The original four ledger experts are free (in-process, deterministic, no server, no swap cost),
and the eval specifically measures each stage's individual contribution — skipping one on a
heuristic would make that measurement meaningless. `ledger-rerank` (Phase 4) is the first
genuinely costed expert this cascade has, and it gets its own gate rather than running
unconditionally: a reachability probe first, and it is skipped entirely (not merely degraded)
for a query the superlative/quantitative-prediction check is about to override regardless — see
[`LOCAL-ENDPOINT.md`](LOCAL-ENDPOINT.md). Early exit as a general mechanism is still not built
for the four free stages; nothing here should be read as that.

## Proof limits

- Deterministic retrieval and classification only, over the ledger's own structured fields. Does
  not read the files a `source` entry merely cites (most `SOURCE-LEDGER` entries — papers,
  official docs, upstream repos — have no local content at all; only ~20 of 89 are `local-*`
  kinds with a resolvable filesystem path).
- Does not call a generative model, and does not independently verify a claim's statement is
  true — only that the ledger's own `contradicts` field is non-empty.
- `kg-lookup-*` delegates matching entirely to the bound external tool; Node AI does not re-rank,
  re-score, or verify what the subprocess returns.
- `miner-lookup-unified-kg` delegates matching entirely to `tools/miner_retriever.py`'s own
  fusion; Node AI does not independently verify a hit's relevance. Bound KG has a byte-divergent
  same-named copy elsewhere on this device with a different edge count -- see the "miner-lookup"
  section above. Not measured against any accuracy metric; no answer key exists.
- `ledger-rerank` applies the bound reranker's own relevance scoring. **Gate B ran live on
  2026-09-16** (`tools/rerank_gate_dev_split.py`, receipt `node-ai-rerank-gate-dev-split-v1`):
  against the real BGE reranker at `127.0.0.1:8144`, the 36-case development split scored
  **32/36, 6/6 abstention with reranking live, identical to 32/36, 6/6 with `ledger-rerank`
  dropped** -- a measured zero marginal gain on the graded accuracy metric. Reranking still did
  something real: it fired on 30/36 cases (mean 172.8 ms/case) and changed the top-8 citation
  set in 22/36 answerable cases (evidence rotated in and out of the cutoff), but none of those
  reorderings flipped a verdict. See `LOCAL-ENDPOINT.md`'s closing section for the full result
  and what it does and doesn't mean for keeping the stage.
- `predicted_swaps` in `playground explain` is structurally zero -- there is no server to swap,
  including for `ledger-rerank` (no model load, an already-resident endpoint or none at all).
  `memory_envelope_mb` is no longer purely near-zero: it now sums `ledger-rerank`'s measured
  497 MB (Phase 1's live probe) with the other stages' free in-process footprint.
- No live Gate B evidence is claimed for the four original stages; they remain
  contract/integration-level, earned fully offline. `ledger-rerank` now carries live Gate B
  evidence too (see the bullet above) -- a measured negative result on this 36-case split, not
  an unstarted action.
