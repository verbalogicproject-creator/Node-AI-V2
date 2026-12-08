# Phase 2B natural-language router offline foundation

This candidate implements the provider-independent, fail-closed foundation for natural-language Node AI commands. `node_ai/command_router.py` derives 25 routes from the real argparse tree and requires an explicit policy for every route. It validates exact `invoke`, `clarify`, and `refuse` JSON objects; checks argument names, types, bounds, choices, and visualization cross-field rules; assigns effects; and emits deterministic argv without executing it.

Twenty read-only actions are eligible after validation. `codex visualize` is exposed as an approval-required local-file write and cannot choose an output path. Live generation, publication, rollback, and source update are exposed in the registry but disabled for routing. Global database/configuration paths, provider credentials/endpoints/input files, and publication controls are not model-settable.

The deterministic shortcut layer handles exact search, provider-status, and bounded 3D phrases while preserving argument case. It refuses history questions until a real typed history service exists. An injected executor seam accepts only validated read-only eligible plans; tests use a mock and no existing Node AI handler is connected.

The generated `docs/providers/command-router-registry-v1.json` is test-locked to the runtime registry. The full manual documents all commands, arguments, limits, effects, errors, shortcuts, APIs, and proof limits. The isolated and canonical focused suites each passed 60 offline tests. The complete canonical suite passed 249 tests, skipped two opt-in live tests, and passed 52 legacy subtests in 217.68 seconds. No model call, network request, real tool execution, REPL change, state write, or routing-default change occurred.

The next gate is a separate live translator cohort. Freeze its blind intent/slot/adversarial fixture and obtain owner approval for the exact model, model/backend identities, request count, and token budget. The first cohort must score proposals only and remain disconnected from command execution.

Before checkpointing this candidate, run the canonical focused and complete offline suites, stage only the reviewed phase files, run `tools/checkpoint_guard.py --allow-prefix extra/node-ai/`, run `git diff --cached --check`, and inspect the exact staged name/status and diff. Checkpoint permission is a separate manual pause.
