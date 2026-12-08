# Natural-language command router

## Purpose and current state

The owner can eventually speak naturally at `nai>` while Node AI continues to execute typed commands:

- “Can you find caching?” becomes a proposal for `query` with `text=caching`.
- “Export a 3D graph around approval policy.” becomes a bounded `codex visualize` proposal.
- “Take me to the RAG pipeline.” will require a registered documentation/navigation command.
- “What did I do last?” will require a typed history-read service and stored receipts.

The offline foundation is implemented in `node_ai/command_router.py`. It generates a registry from the real argparse surface, builds an immutable per-catalog structured-output schema, validates exact JSON proposals, classifies effects, produces deterministic argument vectors with a `--` boundary before positional text, and can pass only eligible read-only plans to an injected executor. It is not connected to `nai>` and does not execute a real command. Cycle 2 Phase 5 added the one piece that does call a model -- `node_ai/router_evaluation.py`'s `generate_router_responses()` (CLI: `tools/router_evaluate.py collect`) -- but only against the frozen evaluation fixture's 48 cases for calibration/holdout measurement, never as a live `nai>` translator; see [`ROUTER-EVALUATION.md`](ROUTER-EVALUATION.md).

The generated full registry is [`command-router-registry-v1.json`](command-router-registry-v1.json). A regression test requires that file and the live CLI registry remain exactly equal.

## Boundary

```text
natural-language turn
  -> deterministic shortcut when the phrase is exact
  -> bounded relevant command catalog
  -> provider returns exactly one typed JSON proposal
  -> registry, schema, type, range, path and cross-field checks
  -> effect policy
  -> clarification, refusal, execution preview, or eligible read-only plan
  -> existing command handler only after a separately qualified integration
  -> normalized result and receipt
```

The model is an intent and argument translator. It cannot grant authority, construct shell commands, select arbitrary paths, or bypass a manual gate. Node AI owns validation and execution.

## Public Python surface

```python
from node_ai.command_router import (
    build_command_registry,
    deterministic_shortcut,
    execute_eligible_route,
    validate_router_proposal,
)

registry = build_command_registry()
catalog = registry.prompt_catalog(("query", "codex.visualize"))
structured_output = registry.structured_output(("query", "codex.visualize"))
plan = validate_router_proposal(
    '{"action":"invoke","command":"query","arguments":{"text":"caching","limit":3}}',
    registry,
)
assert plan.argv == ("query", "--limit", "3", "--json", "--", "caching")
```

`build_command_registry()` introspects the current parser and fails with `ROUTER_REGISTRY_DRIFT` unless every discovered route has one explicit policy. `prompt_catalog()` accepts 1–12 unique enabled route IDs; it refuses unknown or disabled routes. `structured_output()` applies that same catalog validation and returns an immutable `node-ai-structured-output-v1` contract. `validate_router_proposal()` returns a `node-ai-route-decision-v1` plan and never executes it. `execute_eligible_route()` accepts an injected callable only for a validated `read-only`/`eligible` plan.

`deterministic_shortcut()` currently recognizes these bounded cases without a model:

- `find`, `search for`, or `look up` followed by query text
- `export`, `make`, or `create` a 3D graph around/for/of an exact center
- provider-status phrases
- history phrases, which return `CAPABILITY_UNAVAILABLE` until a typed history service exists

Unrecognized or ambiguous phrases return `None` for a future translator or clarification layer. Shortcut matching is case-insensitive while preserving the exact query or center text.

## Proposal schemas

Exactly one JSON object is accepted. Markdown fences, duplicate or extra keys, non-standard JSON constants, NUL, empty content, and payloads above 16,384 characters fail closed.

Invoke:

```json
{
  "action": "invoke",
  "command": "codex.query",
  "arguments": {
    "text": "approval policy",
    "limit": 5
  }
}
```

Clarify:

```json
{
  "action": "clarify",
  "question": "Which graph or knowledge source should I search?"
}
```

Refuse:

```json
{
  "action": "refuse",
  "reason": "The requested capability is unavailable."
}
```

Clarification and refusal messages are limited to 512 characters. Invoke accepts at most 16 argument entries. Unknown commands return a refused decision with no argument vector. A registered but disabled command also returns a refused decision.

For constrained decoding, each prompt catalog produces disjoint `anyOf` branches: one exact invoke envelope per catalog command plus clarify and refuse. Invoke branches require the `arguments` object even when it is empty. Argument types, choices, required fields, numeric bounds, and text lengths come from the same `ArgumentSpec` records used by deterministic validation. See the [structured-output manual](STRUCTURED-OUTPUT.md).

## Registered effects and commands

| Effect | Routing behavior | Commands |
|---|---|---|
| `read-only` | Eligible after validation | `query`; `studio status/graphs`; `train status/catalog`; `lab status`; `memory status`; `providers status`; `doctor`; `atlas status/check/context`; `codex status/query/show/ask/sources/conflicts/coverage/indexes` |
| `local-file-write` | Valid proposal requires approval and cannot reach the offline executor | `codex visualize` |
| `provider-request` | Registered for exposure, disabled | `providers generate` |
| `database-change` | Registered for exposure, disabled | `codex publish`, `codex rollback` |
| `source-update` | Registered for exposure, disabled | `codex update` |

The registry deliberately excludes global location/configuration arguments such as `--kg-root`, `--db`, `--env-file`, and `--state-dir`. It also excludes visualization `--output`, provider endpoint/model/key/input controls, publication digests/backups/receipts, and update flags. A proposal containing any excluded argument fails with `ROUTER_ARGUMENT_INVALID`.

## Typed argument limits

| Argument | Type and accepted range |
|---|---|
| `text`, `intent`, `center` | Non-empty UTF-8 text without NUL, at most 512 characters |
| `limit` | Integer 1–100 |
| `budget_tokens` | Integer 256–8000 |
| `visual_limit` | Integer 1–5000 generally; hard maximum 160 in 3D |
| `edge_limit` | Integer 1–20000 generally; hard maximum 320 in 3D |
| `depth` | Integer 1–3 generally; hard maximum 2 in 3D |
| `mode` | `2d` or `3d` |
| `scope` | `overview`, `clusters`, or `neighborhood`; 3D requires `neighborhood` |
| `layout` | `semantic` or `radial` |

A 3D proposal requires `text` or `center`, cannot contain both, and always remains an approval-required local-file write. The output path stays under Node AI’s existing default state-directory policy because the router cannot provide `--output`.

## Stable router errors and reason codes

| Code | Meaning |
|---|---|
| `ROUTER_REGISTRY_DRIFT` | argparse routes and explicit router policies differ |
| `ROUTER_CATALOG_INVALID` | prompt catalog is empty, too large, duplicated, unknown, or disabled |
| `ROUTER_PROPOSAL_INVALID` | JSON envelope, action shape, size, or message is invalid |
| `ROUTER_ARGUMENT_INVALID` | argument name, type, value, choice, limit, or cross-field rule is invalid |
| `ROUTER_EXECUTION_BLOCKED` | a non-read-only, unapproved, refused, or clarification plan reached the executor seam |
| `ROUTER_EXECUTOR_INVALID` | injected offline executor is not callable |
| `COMMAND_UNKNOWN` | refused decision for an unregistered command ID |
| `COMMAND_UNAVAILABLE` | refused decision for a registered route disabled for natural language |
| `CAPABILITY_UNAVAILABLE` | requested typed service, currently history, does not exist |
| `MODEL_REFUSAL` | translator explicitly returned the refusal schema |

## Model and tool role

Qwen3.5 2B and 4B, Phi-4-mini-instruct, and Qwen2.5-3B-Instruct are candidates for emitting the proposal JSON. Their upstream model cards/templates describe tool calling or structured JSON, but that does not qualify the owner’s GGUF quantization, llama.cpp template, backend parser, or Node AI roster.

The measured unconstrained calibration exposed malformed and incomplete envelopes. The current repair keeps provider-independent JSON proposals and adds per-request JSON Schema constraints for llama.cpp. Constrained decoding can remove syntax and shape failures; it cannot turn a wrong route or argument into a correct one. Python and TypeScript tools can eventually be registered with typed schemas and explicit effect, path, time, output, cancellation, and secret rules. The model must not receive unrestricted shell, Python, Node.js, or filesystem execution.

Useful bounded model roles remain intent/slot extraction, query rewriting, structured extraction/classification, insufficient-evidence detection, evidence-pack compression, grounded help, receipt-backed history summarization, provider/tool recommendation, and unexecuted workflow proposals.

## Verification and proof limits

The offline suite covers all 30 current routes, parser acceptance for every enabled read-only route, registry drift, catalog bounds, exact proposal shapes, missing/invalid arguments, unregistered paths and secrets, injection-like text as one opaque argument, protected effects, mobile-safe 3D bounds, shortcuts, and a mock executor. The generated registry comparison prevents undocumented command drift.

This proves deterministic offline proposal validation and effect gating. It does not prove natural-language accuracy, model JSON reliability, semantic argument correctness, real handler integration, REPL behavior, live provider behavior, or safe execution of future Python/TypeScript tools.

The execution-free evaluation foundation is now implemented. Its [evaluation manual](ROUTER-EVALUATION.md) and frozen [`router-evaluation-v1.json`](../../node_ai/assets/evaluations/router-evaluation-v1.json) define 12 visible calibration cases followed by a locked 36-case holdout. The scorer measures exact decisions, routes, required arguments, semantic text normalization, clarification/refusal behavior, invalid output, inappropriate eligibility, latency, and tokens. It never calls an executor.

Capability-specific sampling is separate from authority. [`INFERENCE-PROFILES.md`](INFERENCE-PROFILES.md) defines structured routing/extraction, grounded answering, planning, creative, and chat profiles. Free-text and higher-temperature work remain available for their intended tasks; only the command proposal crosses the strict validator and effect gate. Profile settings are owner/policy selected and cannot be widened by model output.

Before live calibration, approve the exact model, model/backend/launcher hashes, two candidate temperatures, request and token budget, timeout, endpoint, and fixture hash. Stop if the 12 calibration cases miss their thresholds. Bind the accepted calibration receipt into the profile lock before separately approving the 36-case holdout. Neither stage connects command execution.

The cross-project verification policy is in [`../testing-strategy.md`](../testing-strategy.md). The frozen upstream evidence and interpretation are in [`../research/local-model-command-routing-2026-09-13.md`](../research/local-model-command-routing-2026-09-13.md).
