# Local endpoint: keyless embed/rerank, and the keyless generation relaxation

`node_ai/local_endpoint.py` provides two loopback-only, keyless HTTP clients —
`rerank()` and `embed()` — plus `check_reachable()`, the reachability smoke gate every
network-touching expert checks before attempting a call. Alongside it, `generate_local()`
(`node_ai/generation.py`) and `generate_text()` (`node_ai/services.py`) gained a keyless mode:
`api_key_file` is now optional wherever it was previously mandatory.

## Why keyless, and why it's still safe

llama-swap and the RAG stack — the two local serving lanes `runtime_registry.py` declares —
issue no bearer token at all. Verified directly, not assumed: the BGE reranker answered a live
request on 2026-09-15 with no `Authorization` header present, and none of `~/models/*.sh`
generates or checks one. Requiring a key file for these endpoints was never enforcing anything
real; it only blocked a caller from reaching a service that was already open.

The actual safety boundary — for both the new functions and the relaxed existing ones — is
**loopback-only endpoint validation**, unchanged in spirit from what `generation.py` already
enforced: `http` scheme only, hostname restricted to `127.0.0.1`/`localhost`/`::1`, no
credentials/query/fragment in the URL. A remote provider fails this check regardless of what
credential argument is or isn't supplied, so "keyless" can never leak past loopback. Passing a
key file still works exactly as before (mode-`0600` regular file, `Authorization: Bearer ...`
header) for endpoints that do require one.

`local_endpoint.py` duplicates this validation (`_validated_loopback_url`) rather than importing
`generation.py`'s private `_validated_endpoint`, deliberately: that keeps this addition from
touching the already-tested chat-completion path at all, at the cost of ~15 lines of parallel
logic carrying the same invariants.

## `rerank()`

Wire shape verified against `tools/miner_retriever.py::_rerank`, the one proven, already-working
caller of this exact endpoint in this repository — not invented here:

```
POST {endpoint}/v1/rerank
{"query": "...", "documents": ["...", "..."], "top_n": N}
->
{"results": [{"index": 0, "relevance_score": 3.2}, ...]}
```

`relevance_score` is a raw BGE logit; this module does not apply `miner_retriever.py`'s sigmoid
calibration (that's a display/fusion decision for a caller, not a transport concern).
Malformed result rows — out-of-range index, duplicate index, non-finite score — are skipped
rather than raised, mirroring `miner_retriever.py`'s own resilience to a reranker that returns
one bad row alongside otherwise-good ones, a real observed failure mode there.

## `embed()` — proof limit, stated plainly

Standard OpenAI-compatible shape (`POST {endpoint}/v1/embeddings`, `{"model", "input"}` ->
`{"data": [{"embedding", "index"}, ...]}`), which llama-server implements. Unlike `rerank()`,
**this repository has no existing first-party caller of this endpoint to verify the wire shape
against.**

More importantly: `runtime_registry.py` declares the endpoint's model (EmbeddingGemma) with
`client_prefix_required=True`. Only the query-side prefix is documented anywhere on this device
(`"task: search result | query: "`, per `~/models/CLAUDE.md`); no first-party source here states
the document-side prefix. `embed()` sends `texts` exactly as given — it injects nothing — so
correct embedding quality is the caller's responsibility, not something this transport layer
silently gets right.

**Consequence: `ledger-embed` is not registered as a cascade expert.** Building the transport
function was straightforward and worth doing regardless (real, reusable, well-tested
infrastructure); wiring it into `research-ledger` as a semantic-candidate-generation stage was
not, given the unresolved document-prefix question would make any measured recall claim
unbacked. This is a scope decision, not an oversight — revisit once the document-side prefix is
verified (live experimentation, or finding it in first-party docs this survey didn't locate).

## `check_reachable()`

`GET {endpoint}/v1/models`, treating any 2xx response as reachable and every failure mode
(unreachable, timeout, malformed endpoint) as `False` — never raises. The loader's own launch
output names this exact endpoint as its test command ("Test with: curl -s
http://127.0.0.1:PORT/v1/models"), and it was verified reachable live on 2026-09-15. Every
network-touching expert (`ledger-rerank` today) probes this before attempting a real call, and
abstains rather than errors when it fails.

## `ledger-rerank`: the first live E-expert

Registered in `node_ai/experts.py`, wired into the `research-ledger` cascade
(`node_ai/cascade.py`) as a fifth stage, between evidence-link expansion and the verdict:

```
ledger-exact -> ledger-lexical -> ledger-evidence-link -> ledger-rerank -> ledger-verdict
```

`_apply_rerank()` probes reachability first; on any failure (unreachable, timeout, malformed
response, empty hit list) it falls back to the existing candidate pool **unchanged** — an
unreliable reranker must never be the reason a cascade run fails or silently drops a candidate.
`stages_run` reports honestly whether reranking actually happened, not merely whether it was
declared: a query overridden by the superlative/quantitative-prediction check (`cascade.py`'s
`_unanswerable_by_query_shape`) skips the rerank call entirely, since paying for a network round
trip before a guaranteed-discard branch would be pure waste.

A genuine side benefit, not just a new capability: every candidate the reranker returns carries
**one comparable score** (its own `relevance_score`), sidestepping the exact class of bug Phase 3
found and fixed in `_merge_candidates` — raw scores from `ledger-exact` and `ledger-lexical` were
never on the same scale to begin with. Reranking the whole pool onto one scale is a more robust
fix than any per-stage score calibration could be.

`memory_mb=497.0` on the card is the measured live RSS from Phase 1's probe
(`docs/providers/LOCAL-SERVING-LANES.md`), not an estimate.

## What is and isn't measured

Everything through Gate B readiness is contract and integration evidence, earned fully offline
via the `opener=`/`check_reachable=`/`rerank_fn=` test seams (mirroring the `ledger=`/`runner=`
seams `research_ledger.py`/`kg_domain_pack.py` already use) — no offline test here has ever
needed a real reranker running, and the cascade degrades to its pre-Phase-4 behavior
automatically whenever the endpoint isn't reachable.

## Gate B result (2026-09-16)

The owner started the RAG stack (`rag-loader.sh`) and authorized a live run. Script:
[`tools/rerank_gate_dev_split.py`](../../tools/rerank_gate_dev_split.py), following the same
standalone-live-script convention as the Qwen3.5 2B generation gate
(`tools/local_generation_gate.py`) — a live network call stays out of the offline pytest suite,
per this project's own testing convention. Raw receipt (schema
`node-ai-rerank-gate-dev-split-v1`): `/tmp/node-ai-rerank-gate-dev-split.json`.

The reranker at `http://127.0.0.1:8144` answered its reachability probe. The full 36-case
development split was scored twice against the identical live ledger and query set: once with
`ledger-rerank` live, once with it dropped via `cascade.ablate`.

| | correct | abstain (of 6) | rerank fired |
|---|---|---|---|
| With `ledger-rerank` live | 32/36 | 6/6 | 30/36 (mean 172.8 ms/case) |
| Without `ledger-rerank` (ablated) | 32/36 | 6/6 | — |
| Phase 3 recorded baseline | 32/36 | 6/6 | — |

**Marginal gain on the graded accuracy metric: 0.** No case's verdict or correctness flipped
either direction; `flipped_cases` in the receipt is empty. This is the plan's own "negative
result" outcome for this exit gate, not a partial or inconclusive one — both runs, and the
Phase 3 pre-rerank baseline, land on exactly 32/36 with the same 6/6 correct abstentions.

Reranking is not inert, though: it fired (endpoint reachable, non-empty pool, query not
shape-overridden) on 30 of the 36 cases, and in 22 of the 36 answerable cases it changed which
items land in the top-8 citation cutoff — evidence rotated in and out, not merely reordered
within an unchanged set. None of those rotations happened to cross a verdict boundary on this
particular 36-case corpus. The most likely reading: `ledger-exact` + `ledger-lexical` + evidence-
link expansion already surface *sufficient* evidence for this corpus's `_verdict()` classifier
before rerank ever runs, so reranking improves which specific items get cited, not whether the
cascade answers, contradicts, or abstains correctly. That's real, if narrower, value (better
citations, same verdicts) that a binary accuracy metric alone doesn't credit.

**Owner decision (2026-09-16): keep.** The plan's own phrasing ("measurably move dev-split
recall... or are recorded as a negative result and dropped") framed keeping `ledger-rerank`
wired as contingent on a positive recall delta on this graded metric, which this run did not
show. The owner chose to keep the stage wired anyway, on the strength of the other evidence
above: it never regresses (worst case, an unreachable endpoint is a pure no-op), it costs
latency only when it actually fires (~173 ms/case), and it measurably improves which evidence
gets cited even though it didn't flip any verdict on this particular 36-case corpus.
