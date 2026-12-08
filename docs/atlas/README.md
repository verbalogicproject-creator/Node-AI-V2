# Node AI owner Atlas

Open `project-atlas.html` directly in a browser. It is self-contained and includes a complete static owner manual inside its no-JavaScript fallback. Curated knowledge lives in `project-atlas.json`; preserve this file when refreshing.

The snapshot describes local implementation, not a release or deployment. It includes 45 command handlers (44 historical plus the read-only workspace adapter), six research families, operating boundaries, source citations and proof limits. Source files and current test receipts remain stronger authority than this projection.

The Stage 2 foundation is at manual acceptance gate A, not a completed ecosystem build. Use the owner manual for exact test commands and planned pause points. The active external engine has known lexical-budget and embedding-reuse issues under separate isolated repair; Node AI's new `atlas context` consumer rejects oversized estimated selected-context packets.

## Bounded context

From the canonical application root:

```sh
python3 tools/atlas_context.py --check
python3 tools/atlas_context.py --intent "query retrieval graph switching state isolation" --budget-tokens 1800 --format json
```

The wrapper finds the official skill at `$PROJECT_ATLAS_SKILL/scripts/atlas.py`, or `$CODEX_HOME/skills/project-atlas/scripts/atlas.py`. Set one explicitly when running outside the owning Codex environment. It uses lexical retrieval, no provider or model server, and refuses stale sources or a missing skill.

The budget is the official engine's estimated selected-context budget. The JSON envelope also reports citations, omissions, freshness and a no-authority proof boundary. It is not a tokenizer-specific limit for the entire transport envelope.

## Refresh and validate

Set `PROJECT_ATLAS_SKILL` to the installed skill directory. Run from the canonical application root after source, test or receipt updates:

```sh
python3 "$PROJECT_ATLAS_SKILL/scripts/atlas.py" refresh . --output docs/atlas/project-atlas.html --knowledge docs/atlas/project-atlas.json --knowledge-output docs/atlas/project-atlas.json --exclude docs/atlas/project-atlas.html --exclude docs/atlas/project-atlas.json --exclude docs/atlas/README.md --date 2026-09-12
python3 tools/atlas_context.py --check
```

Update the snapshot date for a later session. Repeat the exact refresh with unchanged inputs and compare SHA256 of the HTML to check deterministic output. Each managed Atlas file is explicitly excluded from inventory so it does not create self-induced stale snapshots. The official CLI treats exclusions as exact paths, not recursive directory patterns.

The project fingerprint includes relevant Git state. Unrelated tracked changes in the enclosing repository can require a refresh; a stale refusal is explicit evidence, not a request to silently permit stale context.

## Verification limits

Official validation and fixture tests cover integrity, citations, budget accounting and stale-source refusal. Static inspection verifies complete no-JavaScript content and repository-relative source links. Narrow, wide, print and interactive browser rendering require a browser verification receipt; they are not inferred from static HTML checks.
