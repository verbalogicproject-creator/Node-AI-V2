# Phase 2B.2 adaptive router evaluation and inference profiles

This offline candidate implements the owner-approved correction to Node AI’s verification and inference strategy.

Testing is now risk-based: focused tests during implementation, affected integration checks at phase closure, one complete offline suite after the final executable change before checkpoint, boundary-specific browser/provider/device gates only when those boundaries change, and the staged-index guard after every staged modification. Test count is not a target.

Inference is now capability-specific. `router-strict`, `extract-structured`, `answer-grounded`, `plan`, `creative`, and `chat` profiles have separate output/tool modes, temperature ranges, token ceilings, and timeouts. The owner or Node AI policy selects settings; model output cannot widen them. These are starting policies, not model-specific optimality claims.

The execution-free router evaluator freezes 12 visible calibration cases and 36 locked holdout cases. It builds prompts without expected outcomes, normalizes only explicitly declared text arguments, rejects unrequested arguments, records invalid outputs, and measures case/route/argument/clarification accuracy, inappropriate eligibility, latency, and tokens. Profile locks bind the fixture, registry, prompt, settings, model, backend, launcher, and calibration receipt. Holdout scoring refuses an unfrozen lock.

The fixture is canonical package data under `node_ai/assets/evaluations/`, so the installed wheel and source checkout share one copy. This avoids the broken alternative of a tool whose default fixture exists only in source documentation.

The original isolated candidate passed 76 affected tests; the isolated ZIP-resource repair passed 13 focused tests; and canonical focused verification passed 77 affected tests. A synthetic end-to-end CLI lock and calibration-score run passed with all metrics at 1.0 and no provider or command execution. After the final executable change, the complete canonical suite passed **266 tests, skipped two opt-in live tests, and passed 52 subtests in 116.90 seconds**. JSON and Python syntax checks passed.

The final isolated wheel is 1,169,530 bytes with SHA-256 `b0dec9ed6b4e9ffd1b23e6df1d7610ed77cce032ea6d5ef47ee74d5c072437be`; all 144 entries include the new modules, tool, fixture, and retained graph assets. A clean target installation loaded all 48 cases and exposed the evaluator CLI. Direct import from the `.whl` ZIP also loaded all cases and created a valid profile lock through `importlib.resources`. Staging, checkpoint, live calibration, and holdout opening remain separate gates.
