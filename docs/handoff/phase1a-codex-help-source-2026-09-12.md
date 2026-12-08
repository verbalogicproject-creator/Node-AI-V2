# Phase 1A qualification: lossless Codex help source

Date: 2026-09-12
Canonical project: `/root/reasoning-graph/systems/eco-system/extra/node-ai`
Enclosing Git root: `/root/reasoning-graph/systems/eco-system`
Status: implementation and verification complete; awaiting manual commit gate

## Outcome

Phase 1A implements a safe, lossless source layer for the future `codex.db`. It does not build a database, change the Node AI runtime, call an AI provider, or modify the visualizer.

Reusable component documentation: [`docs/lossless-cli-help-parser.md`](../lossless-cli-help-parser.md)

The implementation:

- recursively invokes only `codex --version` and `codex [SUBCOMMAND ...] --help` without a shell or stdin;
- stores stdout and stderr as exact raw bytes with byte counts, SHA-256 digests, exit status, timeout status, capture time, resolved executable, and Codex version;
- parses an indentation-sensitive CST and semantic projection for usage, examples, commands, arguments, options, aliases, value expressions, defaults, and possible values;
- accounts for every physical line and retains unknown syntax as `unparsed` with raw content and source spans;
- validates capture topology, pseudo-command omissions, hashes, byte counts, invocation shapes, successful exits, timeouts, depth/count truncation, and missing advertised pages;
- compares accepted corpora deterministically, including exact added, removed, and modified command/argument/option records;
- emits a provider-disabled, human-gated AI review queue for semantic drift;
- documents the complete operator workflow, contracts, authority boundary, update gate, and parser decisions.

## Current Codex baseline

Capture: `docs/codex-help/captures/codex-cli-0.153.3/`

| Measure | Result |
|---|---:|
| Executable help pages captured | 72 |
| Advertised subcommand rows | 85 |
| Explicit Clap `help` pseudo-path omissions | 14 |
| Missing executable help pages | 0 |
| Physical source lines | 2,791 |
| Accounted source lines | 2,791 (100%) |
| UTF-8 exact round-trip documents | 72/72 |
| Unparsed lines | 0 |
| Usage forms | 74 |
| Examples | 14 |
| Command entities | 85 |
| Argument entities | 37 |
| Option appearances | 569 |
| Alias relationships | 2 |
| Defaults extracted | 6 |
| Possible-value sets extracted | 13 |
| Raw help bytes | 105,598 |

Integrity evidence:

- manifest SHA-256: `5015575bac2ccb3dd2fb8876fb20acf1b706ded462a017cc88c8a713fc781008`
- corpus file SHA-256: `7e5a666b268d65256d7ae6cc502f3ff5a5b92dc375f796d506ae5ce6ab368a11`
- sorted raw-file checksum ledger SHA-256: `6f8267c52fc93c4c370a6c3d430125c2d1dff10ff218401ff4014ec2bdb7a6f9`

The 14 omitted paths are generated `help` pseudo-commands. The parent pages retain those command rows and descriptions. Current Codex returns exit code 2 for paths such as `codex help --help`, so the collector records the omission instead of misclassifying the pseudo-command as a failed executable page.

## Verification

Focused suite:

```text
7 passed
```

Complete canonical Node AI suite:

```text
114 passed, 2 skipped, 52 subtests passed in 31.98s
```

Independent acquisition test:

- captured Codex 0.153.3 again through the canonical file entrypoint;
- parsed 72 documents and 2,791 lines;
- obtained 100% line coverage, 72/72 UTF-8 round trips, zero unparsed lines, and no missing pages;
- compared the independent corpus with the repository baseline;
- drift result: 0 added, 0 removed, 0 changed;
- AI review queue: 0 pending items.

Four Draft 2020-12 JSON Schema files pass schema checks. The validation command independently reparses the raw capture and requires exact corpus equality. The candidate manifest and corpus validate against their respective schemas.

## Parser and library decisions

The repository-local `tools/universal_parser.py` and `tools/parser_adapters.py` supplied useful schema-first, sequential-validation, raw-retention, and result-contract patterns. Their generic plaintext layer was not reused because it cannot preserve Codex help grammar with adequate fidelity.

The requested external `~/projects/universal-parser` checkout was not present in the visible `/root` or Termux home trees. The repository-local implementations were evaluated.

The `DEV-text-to-structured-data.pb` playbook contributed schema-first and entity-before-relationship guidance. Its provider-specific cloud examples were not introduced as runtime dependencies.

`markdown-it` and `markdown-parser` remain supplemental for future Markdown sources. Codex help is indentation-sensitive plaintext, so a Markdown tokenizer would not solve its command grammar.

Official OpenAI documentation is a corroborating source. The installed CLI output remains primary for the exact captured binary and version. Source disagreement must remain explicit and human-reviewed.

## Refinements found during implementation

1. Generic plaintext parsing was replaced with a lossless CST. This preserves every byte and makes semantic parser upgrades reversible.
2. Clap `help` pseudo-commands are retained as entities and explicit omissions. This avoids known failing invocations while preserving their exposure.
3. Top-level `Example:` and `Examples:` sections became first-class structured data after the live corpus exposed them.
4. Inline `Usage: ...` headers gained an explicit grammar rule after review showed that raw coverage alone could mask an incomplete semantic projection.
5. Blank lines inside multi-paragraph descriptions are attached to their owning entity so source spans and decoded-span digests remain contiguous.
6. Drift output became field-level and entity-level. Reviewers can see the exact option, argument, or subcommand change without manually diffing the full corpus.

## Manual gate and recommended next phase

Do not create `codex.db` until this candidate is reviewed and committed.

Before ontology projection, a small coverage-reinforcement phase is recommended for approval: capture shell-completion output and the read-only `codex features list` catalog as separate provenance-bearing sources, then cross-check them against help. This is better than claiming that help alone contains every capability: completion is generated from the command definition, while `features list` exposes named feature flags and stages that `features --help` does not enumerate. Machine-specific effective state must remain separate from the versioned feature catalog.

After that reinforcement, the next bounded database phase should define the Codex ontology, deterministic projection, provenance rules, retrieval evaluation set, and an aggregated 2D view for large graphs. That phase requires a new manual approval.
