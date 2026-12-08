# Phase 2C provider merge: remote adapters and schema-constrained generation

This checkpoint consolidates two parallel branches onto `main` and closes the one defect that only
became visible once they were combined. It adds no live provider capability and promotes no model.

`router-gbnf` merged first as `16d7caa`, `sonnet5-adapters` second as `a13a1f0`, both `--no-ff` so
the deliberate parallel-work record survives in history. The order follows
`sonnet-adapters-context.md`, which reserved the shared `GenerationRequest` contract for
reconciliation before adapter wiring.

## Merge mechanics

Both branches forked from `3cfeb06`, and `main` had not touched `extra/node-ai/` since, so neither
merge raced canonical code. Neither merge conflicted. `tests_baseline/test_generation.py` was the
only file both branches edited; the two edits sit roughly 190 lines apart and the three-way merge
resolved them without intervention, which `git merge-tree` had predicted before either merge ran.

The frozen `docs/providers/command-router-registry-v1.json` was **not** perturbed by either new
`providers generate` flag, and needed no regeneration. `build_command_registry`
(`node_ai/command_router.py:176-199`) enumerates only an explicit per-route allowlist, and
`providers.generate` is a disabled route declared with zero allowed arguments
(`command_router.py:106`), so its flags never appear in the registry. The drift check keys on the
set of routes, not on flags. This is worth recording because the opposite was assumed during
planning; a new *route* would still require regeneration.

## Shared files integration changed

Completion criterion 6 of `sonnet-adapters-context.md` requires this list.

- `node_ai/services.py` — `provider_status()` gained `remote_adapter_available` per API-transport
  row; `generate_remote()` added, then extended here with the structured-output refusal below. The
  `providers` capability row no longer lists `remote-adapters` as unsupported.
- `node_ai/cli.py` — `--provider` (from the adapter branch) and `--response-schema` (added here);
  both registered in the `option_positions` value list and in `generation_options` so
  `providers status` keeps rejecting generation-only options without reading input.
- `node_ai/contracts.py`, `node_ai/generation.py`, `node_ai/inference_profiles.py`,
  `node_ai/command_router.py` — structured-output contract and local mapping, from `router-gbnf`
  only; untouched by the adapter branch by design.
- `tests_baseline/test_generation.py` — the single shared test file, plus new coverage added here.

## The defect neither branch could see

`router-gbnf` added `GenerationRequest.structured_output`. The five remote adapters were written
before that field existed, so after the merge they would accept a request carrying a schema spec and
silently ignore it — returning unconstrained text to a caller who believed a schema was enforced.
This is exactly the class of unbacked capability claim `docs/testing-strategy.md` exists to prevent,
and it was unreachable on either branch alone.

Both layers now refuse with the existing `INVALID_ARGUMENT` code rather than inventing a new one:
`cli.py` rejects the argument combination before reading the schema file or the prompt, and
`services.generate_remote()` re-checks the contract so direct Python callers meet the same boundary.
Per-provider native schema support is not implemented and would require a live Gate B run per
provider to verify each wire format.

## CLI schema exposure

`providers generate --response-schema SCHEMA.json` builds `StructuredOutputSpec` from a bounded JSON
Schema file. `-` is refused because stdin carries the prompt. Parsing is strict — duplicate object
keys and non-standard JSON constants are rejected — and the schema is resolved before any input is
read, so a malformed schema never consumes the prompt. Violations raise `INVALID_STRUCTURED_OUTPUT`
with exit code 2.

That ordering was a real defect found by a test during implementation, not a design decision made in
advance: the prompt was originally read first, so a bad schema consumed stdin and surfaced a
misleading `GENERATION_INPUT_UNAVAILABLE`.

## Evidence and its limits

The complete offline suite passed **413 tests, 3 skipped, 52 subtests in 132.11s** from the canonical
application root after the last executable change. The progression was 265 passed on `main` before
the merges, 397 after both merges, 413 after the schema flag and the refusal guard. The skip count
stayed at 3 throughout; the two opt-in live tests were never enabled.

This is contract and integration evidence only. It is not behavior or operational evidence:

- No live provider call was made in this checkpoint. Live-call status is inherited unchanged from
  the adapter branch — NVIDIA and Gemini have each been exercised against a real API on explicit
  owner request, which is **not** a formal Gate B run, and Anthropic, OpenAI and OpenRouter have
  made zero live calls.
- `remote_adapter_available` reports only that an adapter module imports. It makes no claim about
  credentials, authentication, or reachability.
- No model has been qualified through the constrained-decoding path.

## Flagged for the owner

Commit `0709e32` made live Gemini calls and edited `services.py` and `cli.py` — both of which
`sonnet-adapters-context.md` had reserved for this controlled merge, and live calls were listed
there as owner-gated. The work is sound and the live call caught a genuine adapter bug, but the
sequence did not follow the boundary the handoff set. Recorded rather than silently absorbed.

Deliberate identifier split, retained: `provider_status()` labels the Gemini row `google`, while the
adapter's own `provider_id` and the `--provider` value are `gemini`. Both are load-bearing and
documented in `REMOTE-PROVIDER-ADAPTERS.md`.

## Discarded at merge

Three untracked directories in the `sonnet5-adapters` worktree were discarded with the worktree, none
referenced by tracked code: a partial copy of four donor JS files whose originals remain at
`/root/multi-app/providers/` (now recorded with digests in the donor ledger); a 611K verbatim scrape
of Google's Gemini API documentation, which is unlicensed third-party content and which demonstrably
lacked the failure mode a live call caught; and two misplaced tool-state directories,
`.context-keeper/` and `.vouch/`, already ignored one level down in `extra/node-ai/.gitignore` and
escaping only because the tools ran from the outer worktree root. That ignore rule was promoted to
the repository root to stop the recurrence.

## Deferred

Router-evaluator constrained collection remains unimplemented: `router_evaluation.py` has no
response-collection function, its response-set record would need a `node-ai-router-response-set-v2`
bump to carry a per-case `schema_sha256`, `make_profile_lock` has no constrained flag or schema-corpus
digest, and `evaluate_router_case` still reports a single validity verdict where JSON syntax, schema
conformance, proposal validity, and semantic accuracy must be scored separately. Model qualification
through the constrained path and any per-provider native schema mapping both remain owner-gated Gate B
effects.
