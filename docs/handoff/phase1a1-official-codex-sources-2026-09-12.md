# Phase 1A.1 receipt — official Codex sources and drift ledger

Date: 2026-09-12

Status: implementation and offline verification complete; uncommitted candidate awaiting the owner's manual projection gate.

## Bounded result

Phase 1A.1 adds official documentation and runtime-generated evidence around the lossless Codex help corpus. It does not create, update, activate, or visualize `codex.db`. No provider-generated interpretation was accepted as fact.

Implemented:

- a reviewed 40-source Codex inventory with per-source authority, acquisition order, and license state;
- Developer Docs MCP export recording plus bounded direct-official Markdown fallback;
- an ignored local raw-document cache and lossless Markdown/MDX corpus;
- Git-safe source ledger with hashes, retrieval receipts, structural counts, and no copied Learn prose;
- version-bound `codex features list` and five-shell completion capture;
- cross-source command/option coverage and explicit conflict reporting;
- full-exposure operator/update documentation and reusable adapter documentation;
- JSON Schema identifiers and regression tests for the new contracts.

## Licensing decision

The `openai/codex` repository declares Apache-2.0 for repository material. The separate Learn corpus exposes machine-readable ingestion endpoints but no explicit corpus-wide open-source license was found. Its raw documents and lossless corpus therefore remain in Git-ignored `docs/codex-help/cache/`. The catalog and ledger preserve this distinction instead of inferring redistribution rights from public access.

## Captured source evidence

| Measure | Result |
|---|---:|
| Catalog entries | 40 |
| Required entries | 29 |
| Required entries missing | 0 |
| Captured entries | 38 |
| Developer Docs MCP captures | 4 |
| Official Markdown HTTP captures | 33 |
| `openai/codex` Git capture | 1 |
| Source lines | 58,397 |
| Accounted source lines | 58,397 |
| UTF-8 exact round trips | 38/38 documents |
| Dynamic MDX lines retained as unparsed | 35 |

The 35 unresolved dynamic lines are 28 `ConfigTable`, three `CodexModelSwitcher`, and one each of `PermissionModeSelectorDemo`, `Plugin`, `Settings`, and `Tools`. MDX containers whose inner Markdown is already present are classified as structure rather than falsely counted as missing prose.

Two optional sources remain unavailable through the current ingestion routes:

- the official best-practices Markdown URL returns 404;
- the changelog Markdown twin returns 404, while its extensionless route returns HTML and is refused by the fallback.

Both remain in the inventory and retrieval receipts. They were not silently removed.

## Installed runtime evidence

For Codex CLI 0.153.3:

- 135 feature records parsed with zero unparsed feature lines;
- 47 effective features enabled on this machine at capture time;
- maturity counts: 42 stable, one experimental, 53 under development, three deprecated, and 36 removed;
- completion scripts captured for bash, elvish, fish, PowerShell, and zsh;
- only `codex --version`, `codex features list`, and `codex completion SHELL` were invoked; no shell was used by the collector.

## Coverage and conflicts

- 72 installed command paths; 51 have literal official-documentation mentions and 21 do not.
- 99 distinct installed option forms; 82 appear in the captured documentation and 17 do not.
- 12 command-like documentation candidates remain unpromoted because prose and argument examples are insufficient command-grammar evidence.
- One qualified conflict is retained: official documentation says the Codex MCP server was removed, while installed 0.153.3 recursive help still exposes `codex mcp-server`.

The report does not treat documentation-only option mentions as installed CLI flags. They may belong to config, IDE, cloud, SDK, security, or older/newer versions.

## Verification

Focused source/help pipeline:

```text
14 passed in 5.10s
```

Final complete offline Node AI suite after artifact binding test:

```text
122 passed, 2 skipped, 52 subtests passed in 32.53s
```

`git diff --check -- .` passed. The official-doc cache is confirmed ignored by `.gitignore`. No live provider test, database projection, graph visualization, training, Atlas change, deployment, or release was performed.

## Manual gate before `codex.db`

The owner must decide how to treat:

1. the installed `codex mcp-server` versus official removal conflict;
2. the 35 dynamic MDX components, especially the 28 configuration tables;
3. whether the next phase may use a rendered-page or upstream component-data adapter for those gaps;
4. whether database artifacts remain local/ignored while Learn corpus licensing is unconfirmed.

After acceptance, propose a separate bounded ontology and SQLite projection phase. Do not infer permission to build or activate `codex.db` from this receipt.
