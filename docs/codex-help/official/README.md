# Official Codex source coverage

Phase 1A.1 adds official documentation and runtime-generated catalogs as separate evidence classes for the future local `codex.db`. It does not build or activate the database.

## Licensing boundary

The public [`openai/codex`](https://github.com/openai/codex) repository declares Apache-2.0 for material contained in that repository. The separate [`learn.chatgpt.com` Codex documentation index](https://learn.chatgpt.com/docs/llms.txt) publishes machine-readable pages for direct ingestion, but no explicit open-source license for that whole web corpus was found during this phase. Public availability and an ingestion endpoint do not by themselves grant redistribution rights.

The enforced policy is:

- `openai/codex` repository material may be copied or transformed under Apache-2.0 when its license and attribution accompany the derived work.
- Learn/Developer Docs MCP content is stored in `docs/codex-help/cache/`, which Git ignores. The future local `codex.db` may use this private cache for offline retrieval.
- Git-safe artifacts contain source identity, hashes, counts, retrieval method, coverage, and conflicts. They do not reproduce the cached Learn prose.
- A future redistributable database must use licensed repository content, independently authored summaries/facts, and citations, or obtain an explicit license for additional source text.

This is a conservative engineering policy, not a legal opinion. Change `license.status` only when a source carries a license that covers that exact material.

## Evidence hierarchy

1. The installed CLI capture is authoritative for commands and flags exposed by that exact executable version.
2. Official documentation is authoritative for documented meanings, workflows, configuration, safety, and cross-surface capabilities.
3. `codex features list` and generated shell completions are runtime corroboration. Effective feature state is machine-specific.
4. AI analysis may explain drift but cannot accept a claim. Human review resolves conflicts before semantic resolution or promotion.

No layer silently overwrites another. The coverage report currently retains a concrete conflict: the official removal notice describes `codex mcp-server` as removed while installed Codex 0.153.3 still exposes it in recursive help.

## Full exposure inventory

[`source-catalog.json`](source-catalog.json) is the curated inventory. Its 40 entries cover:

- documentation discovery and the machine-oriented Codex manual;
- CLI commands, slash commands, customization, and automation;
- `config.toml`, requirements, environment variables, and examples;
- authentication, models, permissions, sandboxing, approval review, and rules;
- AGENTS.md, subagents, skills, plugins, hooks, and MCP;
- App Server, SDK, GitHub Action, cloud environments, code review, prompting, and worktrees;
- feature maturity, change feeds, open-source boundaries, and migration notices.

The inventory remains broader than the installed CLI because `codex.db` is intended to answer capability and workflow questions as well as command syntax. It intentionally excludes general ChatGPT pages that do not materially describe Codex.

## Artifact layout

```text
docs/codex-help/
  captures/codex-cli-VERSION/
    manifest.json                 # recursive --help capture
    corpus.json                   # lossless CLI projection
    runtime/
      manifest.json               # feature stages/state and invocation receipts
      raw/                        # five completion scripts and feature output
  official/
    source-catalog.json           # reviewed source inventory and license policy
    source-ledger.json            # Git-safe hashes, counts, and retrieval receipts
    coverage-codex-cli-VERSION.json
  cache/                          # ignored raw web/MCP text and lossless docs corpus
```

## Acquisition workflow

Use the OpenAI Developer Docs MCP first. Search before fetch, export the exact returned Markdown to a temporary file, then record it:

```bash
python tools/codex_source_record.py \
  --catalog docs/codex-help/official/source-catalog.json \
  --source-id developer-commands \
  --input /tmp/developer-commands.md \
  --cache docs/codex-help/cache/official-YYYY-MM-DD \
  --transport openai-developer-docs-mcp \
  --final-url 'https://learn.chatgpt.com/docs/developer-commands.md?surface=cli'
```

When the MCP cannot export a page, fetch only missing official Markdown/text endpoints:

```bash
python tools/codex_source_fetch.py \
  --catalog docs/codex-help/official/source-catalog.json \
  --cache docs/codex-help/cache/official-YYYY-MM-DD
```

The fallback allows only HTTPS on `learn.chatgpt.com` or `developers.openai.com`, follows only redirects that remain on those hosts, applies time and byte limits, refuses HTML masquerading as Markdown, and records failures. It never sends credentials.

Capture version-bound runtime catalogs separately:

```bash
python tools/codex_runtime_capture.py \
  --codex codex \
  --output docs/codex-help/captures/codex-cli-VERSION/runtime
```

Allowed invocations are exactly `codex --version`, `codex features list`, and `codex completion` for bash, elvish, fish, PowerShell, and zsh. No shell is used by the collector.

Build the local lossless corpus, Git-safe ledger, and coverage report:

```bash
python tools/codex_source_build.py \
  --catalog docs/codex-help/official/source-catalog.json \
  --cache docs/codex-help/cache/official-YYYY-MM-DD \
  --cli-corpus docs/codex-help/captures/codex-cli-VERSION/corpus.json \
  --runtime-capture docs/codex-help/captures/codex-cli-VERSION/runtime \
  --ledger-output docs/codex-help/official/source-ledger.json \
  --coverage-output docs/codex-help/official/coverage-codex-cli-VERSION.json \
  --local-corpus-output docs/codex-help/cache/official-YYYY-MM-DD/corpus.json \
  --receipts docs/codex-help/cache/official-YYYY-MM-DD/retrieval-receipts.json
```

## Lossless documentation adapter

Raw bytes remain authoritative. The Markdown adapter accounts for every physical line and extracts frontmatter, headings, links, inline code, and fenced examples. MDX container markup is retained as structure. Dynamic components such as `ConfigTable` remain under `unparsed` because their data is not present in the Markdown response.

The current snapshot reports all 29 required sources present and 35 unresolved dynamic-component lines. The two optional unavailable pages remain explicit: the best-practices Markdown URL returns 404, and the changelog Markdown twin returns 404 while the extensionless route returns HTML. These are retrieval-adapter gaps, not permission to silently omit the sources.

## Database projection boundary

Phase 1B projects source documents, commands, flags, arguments, features, capabilities, examples, and source conflicts into the deterministic `codex.db` candidate. Config keys, workflows, constraints, and releases remain searchable as cited documentation chunks until their typed ontology mappings pass review. Every claim needs a source ID and version or retrieval digest. Suggested edges include `HAS_FLAG`, `HAS_ARGUMENT`, `CONFIGURES`, `ENABLES`, `REQUIRES`, `AVAILABLE_IN`, `DEPRECATED_BY`, `SOURCE_SUPPORTS`, and `OBSERVED_IN_VERSION`.

Unresolved command-like prose is retained as cited content and is not projected as a command. The explicit MCP-server conflict remains visible in the database and cannot be semantically resolved or promoted without human review. Publication/activation remains a separate gate.

## Update gate

For each Codex update:

1. Create new CLI and runtime capture directories; never overwrite accepted evidence.
2. Create a new ignored official-doc snapshot and record MCP/direct retrieval receipts.
3. Build the ledger and coverage report.
4. Review missing sources, unexpected HTML, decode replacements, unparsed components, command candidates, feature-stage changes, and source conflicts.
5. Run the focused tests and full offline suite.
6. Obtain human acceptance before projecting changes into `codex.db`.
