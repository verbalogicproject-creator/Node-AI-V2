# Lossless CLI help parser pattern

Status: reusable pattern proven by the Codex help adapter; general multi-CLI extraction remains planned.

## Purpose

The lossless CLI help parser pattern converts indentation-sensitive command help into structured data without making the structured projection the only surviving copy. It is the preferred alternative when generic plaintext parsing would flatten command grammar or silently discard unfamiliar syntax.

The first implementation is `tools/codex_help_contract.py`. It is intentionally bound to the Codex capture policy and schema version. Reuse should start from the invariants below, then add an explicit grammar adapter for another CLI. Renaming the current module “universal” without other grammar fixtures would overstate its qualification.

## When to use it

Use this pattern for command help that contains meaningful layout:

- nested command sections;
- short and long option forms;
- argument or value placeholders;
- aliases;
- wrapped and multi-paragraph descriptions;
- defaults and enumerated values;
- examples;
- version-to-version format drift.

A generic text parser remains suitable when only search over raw prose is needed. A Markdown parser is suitable when Markdown tokens are the source grammar. Neither provides the source accounting required for CLI help ingestion.

## Reusable architecture

```text
read-only acquisition
        |
        v
immutable raw byte streams + invocation manifest
        |
        v
physical-line ledger with byte offsets
        |
        v
CLI-specific concrete syntax tree (CST)
        |
        v
semantic projection + provenance relationships
        |
        +--> completeness validator
        |
        +--> deterministic drift report
        |
        +--> optional AI review queue --> human acceptance
```

Raw acquisition and semantic interpretation have separate contracts. A parser upgrade operates on an old raw capture; it does not need to rerun the source command. An AI review can explain ambiguity; it cannot rewrite accepted facts without a human decision.

## Non-negotiable invariants

1. **Raw authority**: store stdout and stderr exactly as bytes before parsing.
2. **Invocation evidence**: record argument vector, executable identity, version, exit status, timeout status, and capture time.
3. **No shell reconstruction**: execute a validated argument vector directly.
4. **Complete accounting**: assign every physical line exactly one classification.
5. **Unknown retention**: preserve unfamiliar headers and content as `unparsed` with source spans.
6. **Contiguous provenance**: structured entities carry raw file digest, line interval, byte interval, and decoded-span digest.
7. **Separate projection**: derived entities and relationships never replace the CST or raw source.
8. **Fail-closed completeness**: reject digest changes, path escape, unsafe invocation records, failed captures, truncation, and missing advertised pages.
9. **Deterministic comparison**: drift output has stable ordering and no generation timestamp.
10. **Human promotion gate**: AI analysis is advisory and cannot promote changes into an ontology or database.

## Contract layers

### Capture manifest

The manifest proves what ran and what was retained. Its stream descriptors include relative path, byte count, and SHA-256. Traversal limits and intentional omissions are explicit. A reusable collector should expose a narrow invocation-policy function rather than accepting arbitrary suffixes.

### Physical-line ledger

Each line records:

- one-based line number;
- half-open byte interval;
- raw decoded text, content, and newline form;
- classification and current section;
- owning entity identifier where applicable.

The raw file remains authoritative for non-UTF-8 input. Decode replacement is a visible integrity field.

### Concrete syntax tree

The CST retains original item headers, continuations, paragraph breaks, ordering, and source spans. It recognizes layout without prematurely normalizing away source syntax.

### Semantic projection

The Codex adapter derives usage forms, examples, commands, arguments, options, aliases, placeholders, defaults, possible values, and parent-child relationships. Another CLI adapter can derive different fields while sharing the raw and line-ledger contracts.

### Drift and review

Comparison runs on semantic projections stripped of capture-time provenance. Collection fields use stable entity keys and report exact additions, removals, and modifications. Ambiguous semantic change and removal enters a review queue whose initial provider fields are null and whose status requires human adjudication.

## Adding another CLI grammar

A future reusable package should separate these interfaces:

```python
class InvocationPolicy:
    def version_argv(self, executable: str) -> list[str]: ...
    def help_argv(self, executable: str, command_path: tuple[str, ...]) -> list[str]: ...
    def validate_discovered_token(self, token: str) -> bool: ...

class HelpGrammar:
    def discover_subcommands(self, raw: bytes) -> list[str]: ...
    def parse_document(self, command_path: tuple[str, ...], raw: bytes) -> dict: ...

class CompletenessPolicy:
    def expected_children(self, document: dict) -> list[tuple[str, ...]]: ...
    def allowed_omissions(self, document: dict) -> list[dict]: ...
```

Each adapter needs golden fixtures for its actual generator family. Candidate families include Rust Clap, Python argparse, Click/Typer, Go Cobra, and GNU-style hand-written help. Qualification requires fixtures for inline and standalone headers, wrapped descriptions, blank paragraphs, aliases, repeated options, Unicode, non-UTF-8 bytes, unknown sections, failures, timeouts, depth limits, and command cycles.

## Current implementation map

| Concern | Current owner |
|---|---|
| Capture, CST, validation, drift | `tools/codex_help_contract.py` |
| Capture command | `tools/codex_help_capture.py` |
| Parse/validate command | `tools/codex_help_parse.py` |
| Drift/review command | `tools/codex_help_drift.py` |
| Contract schemas | `docs/codex-help/contracts/` |
| Codex operator workflow | `docs/codex-help/README.md` |
| Regression and committed-corpus proof | `tests_baseline/test_codex_help_pipeline.py` |
| Official Markdown/MDX source adapter | `tools/codex_source_contract.py` |
| MCP export recorder and official fallback | `tools/codex_source_record.py`, `tools/codex_source_fetch.py` |
| Runtime feature/completion evidence | `tools/codex_runtime_capture.py` |
| Cross-source ledger and coverage | `tools/codex_source_build.py` |

## Generalization backlog

The following work needs a separate approval before this becomes a general Node AI component:

1. Extract capture, line-ledger, source-reference, and drift primitives into a CLI-neutral module.
2. Define the adapter interfaces and a registry keyed by generator family and schema version.
3. Keep the Codex adapter as the first registered grammar without changing its accepted v1 artifacts.
4. Add at least one independent CLI grammar and adversarial fixtures before claiming multi-CLI support.
5. Add bounded streaming/spooling for help outputs large enough to make `subprocess.run(..., stdout=PIPE)` undesirable.
6. Define migration behavior between parser schema versions while preserving old raw captures and accepted corpora.
7. Add a documented plugin boundary if provider-backed ambiguity review is enabled; keep provider output and human decisions as separate evidence.

This pattern can later support API docs, configuration references, and workflow text through different adapters. Those formats should share provenance and review contracts, not a single catch-all grammar.


## Reuse beyond command help

Phase 1A.1 proves a second adapter without forcing Markdown through the indentation-sensitive CLI grammar. Both adapters share raw retention, line accounting, hashes, provenance, unparsed-content reporting, deterministic projection, and manual promotion gates. The documentation adapter additionally distinguishes structural MDX containers from dynamic components whose backing data is absent. Dynamic components remain unresolved rather than being flattened into misleading prose.

This is the intended universal-parser architecture: shared evidence contracts plus source-specific grammar adapters. New formats should register another adapter and fixtures instead of expanding one heuristic parser until it accepts everything.
