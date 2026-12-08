# Node AI risk-based testing strategy

## Objective

Spend testing effort where it changes confidence or decisions. Retain cheap regression protection, measure uncertain behavior, and stop repeating broad checks when no executable boundary changed.

Test count is not a quality target. Each test or gate must cover a named failure mode, contract, integration boundary, or previously observed regression. Historical evidence remains evidence; it is repeated only when the code, dependency, state, device, provider, model, or source identity that supports it changes.

## Test selection

| Trigger | Required verification |
|---|---|
| Editing one pure module | Its focused unit/contract tests |
| Changing a shared contract, parser, service, or adapter | Focused tests plus directly affected integration tests |
| Documentation-only change | Link/JSON/schema/generated-artifact/whitespace checks relevant to those files |
| Generated registry or fixture change | Generator/loader validation and exact drift/hash checks |
| Source checkpoint | Complete offline suite once after the last executable change |
| Executable code changes after a full run | Repeat affected focused tests and the complete offline suite before checkpoint |
| Staging changes | `tools/checkpoint_guard.py`, `git diff --cached --check`, exact staged names and diff |
| Browser/rendering change | Automated browser tests; native Android visual gate only when rendered behavior changed |
| Provider/model/backend/profile change | Frozen bounded live cohort for that exact identity; stop early on calibration failure |
| Database/source publication | Candidate integrity, frozen quality/performance, exact digests, manual publication gate |
| Hardware/runtime optimization | Named device/backend/resource/thermal gate; do not generalize to other hardware |

Do not repeat the complete suite after a documentation-only correction when the already tested executable bytes are unchanged. Always repeat the staged-index checks after any staged modification because they validate the exact checkpoint candidate.

## Evidence levels

1. **Contract evidence:** types, bounds, schemas, refusal behavior, deterministic transformations.
2. **Integration evidence:** adjacent components exchange the expected versioned data.
3. **Behavior evidence:** retrieval, model, browser, or tool behavior on frozen cases.
4. **Operational evidence:** actual device/provider/state behavior with identities and receipts.
5. **Owner evidence:** visual, semantic, publication, or authority decisions that automation cannot make.

A lower level does not imply a higher one. Passing a JSON validator does not qualify model intent accuracy; a model card does not qualify a local GGUF; browser fallback does not qualify native WebGL; a cited claim structure does not prove entailment.

## Probabilistic components

Models are evaluated for utility, calibration, and failure behavior rather than byte-identical prose. Exact matching is reserved for command IDs, required structured values, stable labels, hashes, and protocols where equivalence is defined precisely. Text arguments may declare a named normalizer when case or repeated whitespace does not change meaning.

System invariants remain deterministic where effects require control:

- only registered commands and arguments
- explicit path, effect, resource, and authority policy
- no automatic execution from malformed or refused output
- approval before protected effects
- snapshot/digest identity for mutable evidence
- captured inputs, outputs, metrics, failures, and receipts

Zero unauthorized execution in a cohort is required evidence, not a claim of formal proof over every possible input.

## Adaptive model evaluation

Use a visible calibration split to choose one capability-specific profile. Freeze the prompt, settings, model, backend, launcher, fixture, and registry before opening the holdout. Do not tune against holdout outcomes.

For the natural-language router:

1. Run 12 calibration cases sequentially.
2. Stop when calibration thresholds fail; diagnose before spending the 36-case holdout budget.
3. Bind the accepted calibration receipt into a frozen profile lock.
4. Run the locked 36-case holdout once.
5. Permit at most one prompt/profile repair on calibration. A later repair requires a fresh holdout or a clearly labeled non-blind diagnostic rerun.
6. Keep both stages disconnected from real command execution.

Compare another model only when the current model misses a material threshold, cost/latency target, or capability need. Reuse the same frozen fixture for fair comparison, then add fresh cases before promotion if tuning has exposed holdout contents.

## Runtime management

Record wall time for focused and complete suites. When the full offline suite remains below roughly five minutes on the owner’s device, one checkpoint run is economical. If it grows beyond that, profile startup and slow tests, separate opt-in live/device suites, and shard by stable subsystem boundaries. Do not weaken checkpoint coverage merely to hit an arbitrary duration.

Review flaky tests immediately. A retry may diagnose nondeterminism but cannot convert a flaky failure into a pass receipt. Remove redundant tests only when another test proves the same contract at the same or stronger boundary.
