# Structured generation output

Status: provider-neutral JSON Schema requests and the local llama.cpp request mapping are implemented, and the command-line interface accepts a schema file via `providers generate --response-schema`. The router evaluator does not yet collect constrained responses, and no model has been qualified through this path. Remote providers refuse structured output rather than silently dropping it.

## Purpose

`node_ai.contracts.StructuredOutputSpec` carries one immutable, canonical JSON Schema without tying the request to llama.cpp, Gemini, Anthropic, NVIDIA, or another provider. A provider adapter may map the contract only when it declares support.

The local OpenAI-compatible adapter maps it to llama.cpp request-time constrained decoding:

```json
{
  "response_format": {
    "type": "json_schema",
    "json_schema": {
      "schema": {}
    }
  }
}
```

llama.cpp compiles this request schema to a grammar for that request. Node AI does not use a server-global `--grammar-file` because different requests expose different commands and argument shapes.

Structured decoding constrains serialization and shape. It does not establish that a selected command is appropriate, an argument is semantically correct, an effect is authorized, or execution is safe.

## Public Python contract

```python
from node_ai.contracts import GenerationMessage, StructuredOutputSpec
from node_ai.inference_profiles import resolve_inference_settings

output = StructuredOutputSpec.from_json_schema({
    "type": "object",
    "properties": {
        "answer": {"type": "string", "minLength": 1, "maxLength": 256}
    },
    "required": ["answer"],
    "additionalProperties": False,
})

settings = resolve_inference_settings("extract-structured")
request = settings.generation_request(
    (GenerationMessage("user", "Return one bounded answer."),),
    model="local-model",
    structured_output=output,
)
```

The factory validates and canonicalizes the schema, stores it as an immutable JSON string, and binds it to a lowercase SHA-256 digest. Mutating the caller's original dictionary cannot change the request. Directly constructed or tampered contracts fail validation.

The contract schema version is `node-ai-structured-output-v1`.

## Supported JSON Schema dialect

The v1 dialect deliberately accepts only the primitives exercised by Node AI's router and the installed llama.cpp converter:

| Keyword | Constraint |
|---|---|
| `type` | `object`, `string`, `integer`, `number`, or `boolean` |
| `properties` | At most 64 bounded property names; every value is another supported schema |
| `required` | Unique declared property names only |
| `additionalProperties` | Must be `false` when present |
| `anyOf` | 1–16 inline alternatives |
| `const` | One finite JSON primitive |
| `enum` | 1–64 unique finite JSON primitives |
| `minimum`, `maximum` | Finite numeric bounds on integer/number schemas |
| `minLength`, `maxLength` | Integer bounds from 0–16,384 on string schemas |

The top-level schema must describe an object. Schemas are limited to 32,768 canonical UTF-8 bytes, 24 levels, and 2,048 schema nodes.

Unknown keywords fail closed. This excludes `$ref`, `$dynamicRef`, `$id`, anchors, remote resolution, regex patterns, arbitrary formats, conditionals, unevaluated properties, arrays, and provider-specific extensions. Expand the dialect only after the exact provider/backend accepts the addition and Node AI adds compatibility tests.

Invalid or tampered schemas raise `INVALID_STRUCTURED_OUTPUT`. Passing anything other than a `StructuredOutputSpec` to `GenerationRequest.structured_output` raises `INVALID_GENERATION_REQUEST`.

## Router schemas

`CommandRegistry.structured_output(command_ids)` builds one schema from the same bounded enabled command catalog used in the prompt. It accepts 1–12 unique registered and enabled command IDs.

The generated schema contains disjoint `anyOf` branches:

- one `invoke` branch for each catalog command;
- one `clarify` branch;
- one `refuse` branch.

An invoke branch requires exactly `action`, `command`, and `arguments`. The command is a constant catalog ID. Its arguments object derives types, choices, required fields, numeric bounds, and text limits from `ArgumentSpec`, and refuses additional properties.

Clarify requires exactly a constant `action=clarify` and a 1–512-character `question`. Refuse requires exactly a constant `action=refuse` and a 1–512-character `reason`.

Zero-argument commands still require `"arguments": {}`. This directly addresses the unconstrained calibration outputs that omitted that field.

Cross-field rules remain in `validate_router_proposal()`. Examples include the bounded 3D neighborhood requirements, the prohibition on supplying both `text` and `center`, and mobile node/edge limits. JSON Schema `minLength` also permits whitespace-only strings, so the deterministic validator continues to reject them.

## Provider behavior

A generation request without `structured_output` retains the existing payload and behavior. No `response_format` field is sent.

For a structured request, `generate_local()` validates the contract and maps its decoded canonical schema to the llama.cpp-compatible request. Existing loopback-only endpoint checks, mode-0600 bearer file, redirect refusal, timeout, response-size limit, error redaction, and result normalization remain active.

The adapter returns raw generated text. It does not claim that the response conforms to the schema. The caller must parse and validate the result again; the router evaluator's next checkpoint will record JSON syntax, schema conformance, deterministic proposal validity, and semantic accuracy separately.

## Current commands and limits

`providers generate` accepts one bounded JSON Schema file:

```sh
node-ai providers generate --model MODEL --response-schema SCHEMA.json --max-output-tokens N --temperature T
```

The schema is read from a file path; `-` is refused because stdin carries the prompt. The file is parsed strictly — duplicate object keys and non-standard JSON constants are rejected — and must satisfy the same bounded dialect `StructuredOutputSpec.from_json_schema()` enforces for Python callers. Any violation raises `INVALID_STRUCTURED_OUTPUT` with exit code 2. The schema is resolved before any input is read, so a malformed schema never consumes the prompt on stdin.

`--response-schema` applies only to `--provider local`. Pairing it with a remote provider is refused with `INVALID_ARGUMENT`, at the CLI on the argument combination alone and again inside `services.generate_remote()` so direct Python callers meet the same boundary. No remote adapter maps the contract onto its provider's native schema format, so refusing is what stops the CLI from appearing to enforce a schema it never sent.

Router constrained decoding beyond this flag remains a Python capability used by the evaluation pipeline under construction. It is not connected to `nai>`, command execution, automatic fallback, or default routing.

## Observed constrained smoke

On 2026-09-13 the owner authorized one execution-free request to `qwen3.5-2b-ud` at `http://127.0.0.1:8155/v1`. The selected `c03-provider-status` case had previously produced an envelope without the required arguments object.

The per-case schema SHA-256 was `48f1b0b0e5f63c51ca32c7fca5526a67db73f26e91722dda921ae820bc58338f`. llama.cpp accepted it and returned:

```json
{"action":"invoke","arguments":{},"command":"providers.status"}
```

The deterministic validator produced an eligible read-only `providers status --json` plan. Nothing executed. The provider reported 255 input tokens, 19 output tokens, 274 total tokens, and 10,332.092 ms latency. The temporary receipt is `/tmp/node-ai-qwen35-2b-gbnf-smoke-20260913.json`, SHA-256 `83ce0d8ce03326f96fad482ccde2a65fa6106f28d1c65aa48b90b7f333c252c4`.

This proves the exact server accepts this generated schema and that constrained decoding repairs this one missing-arguments example. It does not establish the other schema variants, semantic routing accuracy, calibration thresholds, model qualification, or execution safety.

## Verification

Focused offline verification covers:

- canonicalization, immutable storage, and digest tamper detection;
- unsupported keywords, references, non-object roots, non-finite bounds, and unbounded schemas;
- exact llama.cpp `response_format` mapping;
- legacy request structure without `response_format`;
- inference-profile pass-through without changing sampling policy;
- catalog-only invoke branches;
- zero-argument, text, choice, integer, numeric, and boolean argument schemas;
- clarify/refuse envelopes and schema stability.

A later runtime checkpoint must bind the schema corpus and exact loaded llama.cpp components, preserve raw outputs, and revalidate every response. A live model request remains a separate Gate B effect.
