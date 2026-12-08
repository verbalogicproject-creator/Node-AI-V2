# Codex help knowledge source

This directory defines the lossless source layer for the future `codex.db` knowledge graph. Phase 1A captures and structures the command surface of one installed Codex CLI version. It does not create or update a knowledge-graph database.

## Authority and coverage boundary

For a captured version, the installed CLI's `--help` bytes are the primary authority for the command surface that installation exposes. Official OpenAI documentation is corroborating context and may describe settings or behavior that the CLI help omits. A discrepancy must be retained and reviewed; one source must not silently overwrite the other.

The v1 collector exposes all material present in `codex --help` and recursively exposed subcommand help:

- Codex version and resolved executable
- exact invocation argument vectors, exit status, timeout status, stdout, and stderr
- SHA-256 and byte count for every raw stream
- preamble, usage forms, commands, arguments, options, aliases, value expressions, defaults, possible values, and examples
- parent/subcommand and command/alias relationships
- every physical source line, its byte span, classification, section, and owning entity
- unknown or ambiguous content under `unparsed`
- advertised subcommands, missing help pages, capture failures, traversal truncation, and intentional pseudo-command omissions

This boundary is deliberately honest. Hidden commands, runtime-only capabilities, config keys, hosted-service behavior, and details absent from CLI help are not claimed as captured. Later approved source adapters can add official docs, shell completion, release notes, config schemas, or upstream source as separate provenance-bearing sources.

Official corroborating reference used during this phase: [Codex sandbox defaults and matching CLI flags](https://learn.chatgpt.com/docs/sandboxing#configure-defaults).

## Why this is a purpose-built parser

Codex help is plaintext produced by a command grammar. A generic text or Markdown parser can flatten indentation, continuation lines, aliases, placeholders, defaults, and section boundaries. V1 therefore uses a lossless concrete syntax tree (CST): raw bytes remain authoritative, physical lines retain byte offsets, and semantic records point back to exact source spans. Parser improvements can reprocess old captures without reacquiring them.

Useful patterns adopted from Node AI's `tools/universal_parser.py`, `tools/parser_adapters.py`, and `DEV-text-to-structured-data.pb` are schema-first extraction, ordered parse stages, explicit validation, raw retention, and separation of entities from relationships. The generic parser implementation itself is not reused because its plaintext projection is too broad for this grammar. The requested external `~/projects/universal-parser` checkout was not present in either visible home tree during Phase 1A; the repository-local implementations were evaluated instead.

`markdown-it` and Markdown-oriented `markdown-parser` are not primary dependencies. They solve Markdown tokenization, while Codex help is indentation-sensitive plaintext. They can be added later for Markdown sources without changing this capture contract.

The reusable architecture, adapter boundary, qualification requirements, and generalization backlog are documented in [Lossless CLI help parser pattern](../lossless-cli-help-parser.md).

## Official documentation and runtime reinforcement

Phase 1A.1 adds a separate official-documentation adapter and runtime catalog capture. The [full-exposure guide](official/README.md) documents its 40-source inventory, Developer Docs MCP-first workflow, official Markdown fallback, licensing boundary, ignored offline cache, feature/completion capture, coverage report, source-conflict policy, update procedure, and future database projection. The installed CLI remains the version-pinned command authority; documentation adds semantics and capabilities rather than overwriting observed help.

## Artifact layout

A capture directory is immutable and self-contained:

```text
codex-cli-VERSION/
  manifest.json
  corpus.json
  raw/
    version.stdout.txt
    version.stderr.txt
    root.stdout.txt
    root.stderr.txt
    <subcommand-path>.stdout.txt
    <subcommand-path>.stderr.txt
```

Empty stderr is still stored and hashed. Command-path components are accepted only when discovered from a `Commands:` row and match the conservative command-token grammar. The collector invokes no shell and supplies no stdin.

The Clap-generated `help` pseudo-command is a documented exception. Current Codex advertises it in parent help, but paths such as `codex help --help` return an error. V1 preserves every `help` row as a command entity and records the path in `discovery_omissions`; it does not execute that pseudo-command.

## Capture and parse

Run from the canonical Node AI root. The destination must not exist, which prevents accidental overwrite of historical evidence.

```bash
python tools/codex_help_capture.py \
  --codex codex \
  --output docs/codex-help/captures/codex-cli-VERSION \
  --max-depth 6 \
  --max-commands 512 \
  --timeout-seconds 10

python tools/codex_help_parse.py \
  --capture docs/codex-help/captures/codex-cli-VERSION \
  --output docs/codex-help/captures/codex-cli-VERSION/corpus.json

python tools/codex_help_parse.py \
  --validate docs/codex-help/captures/codex-cli-VERSION/corpus.json
```

Allowed subprocess shapes are exactly `codex --version` and `codex [SUBCOMMAND ...] --help`. The manifest stores display arguments rather than relying on a reconstructed command string. The parser rechecks raw hashes, byte counts, allowed argument shape, subcommand discovery, omission accounting, successful exits, traversal completeness, and 100% physical-line accounting. `--validate` requires the corpus to remain beside its manifest and raw directory; it reconstructs the corpus and requires exact equality.

## Lossless and semantic contracts

Contract schemas live under `contracts/`:

- `capture-v1.schema.json`: raw acquisition and traversal manifest
- `corpus-v1.schema.json`: document CST, semantic projection, relationships, and completeness
- `drift-v1.schema.json`: deterministic before/after differences
- `ai-review-v1.schema.json`: optional AI analysis queue with mandatory human acceptance

Every line appears once in `line_accounting`. Recognized classifications include `preamble`, `section_header`, `usage`, `example`, item headers, `description_continuation`, `description_blank`, and `blank`. Unknown section headers and content are retained both in line accounting and `unparsed`. Source references include the raw file digest, line interval, byte interval, and decoded-span digest.

The parser fails closed for a changed raw digest, byte mismatch, path escape, duplicate command path, unsafe invocation record, missing advertised help page, undeclared pseudo-command omission, failed capture, timeout, or truncated traversal. New grammar is retained as unparsed content rather than dropped.

## Version drift and hybrid review

After acquiring and parsing a new version, compare it with the last accepted corpus:

```bash
python tools/codex_help_drift.py \
  --before docs/codex-help/captures/codex-cli-OLD_VERSION/corpus.json \
  --after docs/codex-help/captures/codex-cli-NEW_VERSION/corpus.json \
  --output /tmp/codex-help-drift.json \
  --ai-review-output /tmp/codex-help-ai-review.json
```

The drift report contains stable corpus digests and sorted command additions, removals, and field-level semantic changes, including exact option, argument, and subcommand deltas. It has no current-time field, so identical inputs produce identical output.

The AI queue is a handoff contract, not an automatic agent. Items begin with `provider_invocation: disabled`, `ai_provider: null`, `ai_analysis: null`, and `status: pending-human-review`. A future adapter may ask Haiku or another provider to explain ambiguous drift, but provider output remains advisory. A human must accept, reject, or amend every queued interpretation before ontology or database changes.

## Update acceptance gate

For each Codex update:

1. Capture into a new version directory; never edit an older raw capture.
2. Parse and validate the new corpus.
3. Inspect capture failures, missing pages, omissions, unparsed content, decode replacements, and line coverage.
4. Generate deterministic drift and the AI review queue.
5. Run `pytest -q tests_baseline/test_codex_help_pipeline.py`, then the full Node AI suite.
6. Obtain manual acceptance of the capture and drift interpretation.
7. Only after that gate, run a separately approved phase that projects accepted records into `codex.db`.

Any nonzero unparsed count is visible evidence requiring inspection. It is not automatically a failed capture because preserving unfamiliar syntax is the mechanism that prevents loss during format drift.
