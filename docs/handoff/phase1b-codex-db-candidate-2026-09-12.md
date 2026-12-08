# Phase 1B — deterministic `codex.db` candidate

Phase 1B assembles the already accepted Codex help and official-source layers into a deterministic,
read-only knowledge database. It adds Node AI CLI access, exact/lexical/graph retrieval, explicit
no-evidence behavior, a regression harness, and a renderer-neutral interactive bounded 2D visualization candidate. It does not publish the
database, call a provider, build embeddings, generate answers, or activate automatic updates.

## Implemented surface

- `tools/codex_db_build.py`: deterministic candidate builder with provenance, integrity checks,
  unresolved-content retention, conflict records, and a non-published receipt.
- `node_ai/codex_knowledge.py`: read-only status, query, show, sources, conflicts, coverage, index,
  ask-evidence, and graph-view service entry points.
- `node_ai/graph_view.py` and `node_ai/graph_visualization.py`: deterministic overview, aggregate, and
  neighborhood projections plus an offline responsive G6 explorer package.
- `node_ai/codex_publication.py`: digest-locked, validated, atomic publication and rollback with local receipts and preserved backups.
- `node_ai codex`: full CLI exposure documented in `docs/codex-db/USER-MANUAL.md`.
- `tools/codex_db_evaluate.py`: builder-regression evaluation that cannot overstate blind quality.
- `tests_baseline/test_codex_db.py`: determinism, alias, provenance, abstention, graph compatibility,
  regression, graph-contract, deterministic layout, visual-size, asset, and projection-scope checks.
- `tests_baseline/test_codex_publication.py`: digest, symlink, idempotency, backup, rollback, receipt, and default-resolution checks.

## Evidence

Two builds are byte-identical with SHA-256
`1f14b6ca71d6bad57611564dd3e410b419f379d370eb0afc192b845e90aae223`. The database contains 3,568
nodes, 3,527 edges, 2,176 chunks, 72 commands, 569 options, 37 arguments, 135 features, 112 sources,
35 unresolved fragments, and one cross-source conflict. `PRAGMA integrity_check` is `ok` and
foreign-key violations are zero.

Before Phase 1B.2A, the complete canonical suite passed `127` tests and `52` subtests, with two opt-in live tests skipped. The interactive graph candidate focused suite passes `5/5`; its complete-suite result is recorded after canonical integration. The ten builder regression queries reached Recall@5 `1.0`; the quality
qualification stays `NOT_ESTABLISHED` because the independent blind-query count is zero. The interactive 250-node candidate has 209 induced edges, a 225,722-byte HTML file, and a 1,619,717-byte complete offline package, compared with the approximately 43 MB legacy whole-graph 3D artifact reported unusable by the owner.

## Design corrections made during qualification

- Child-command aliases are attached to the child at every command depth. The prior projection
  attached command-table aliases to the current document and made `e` resolve to root `codex`.
- Only `HAS_SUBCOMMAND` relationships become command hierarchy edges; source aliases are stored in
  the alias table rather than projected as graph hierarchy.
- `--visual-limit` directly specifies 1–5,000 nodes. It no longer overloads retrieval `--limit`.
- The dangerous-option regression uses its canonical scoped node ID, avoiding an ambiguous option
  form that legitimately exists under several `exec` variants.

## Manual Gate B0/V1: candidate acceptance before publication

From canonical `extra/node-ai`, run:

```sh
.venv/bin/node-ai --db /tmp/codex-a.db codex status --json
.venv/bin/node-ai --db /tmp/codex-a.db codex show e --json
.venv/bin/node-ai --db /tmp/codex-a.db codex query "approval policy" --limit 5 --json
.venv/bin/node-ai --db /tmp/codex-a.db codex query "multi_agent" --limit 5 --json
.venv/bin/node-ai --db /tmp/codex-a.db codex conflicts --json
.venv/bin/node-ai --db /tmp/codex-a.db codex visualize --visual-limit 250 --edge-limit 500 --output /tmp/codex-overview.html --json
```

Expected: integrity `ok`, `e` resolves to `command:codex exec`, query results carry citations and
the same database digest, the conflict is visible, and the offline 2D package is small enough to serve and interact with in Android Chrome. Report
irrelevant top results as failures; they are evidence for recalibration rather than something to
explain away.

After owner acceptance, the next bounded effect is atomic publication to the configured KG root
with rollback preservation, followed by the independent blind-query set. Publication is not
authorized by this candidate receipt alone.

## Owner manual run

The owner ran all six Gate B0 commands. Status reported integrity `ok`, zero foreign-key
violations, read-only access, and the expected digest. Alias `e` resolved to `command:codex exec`.
`approval policy` ranked official approval/sandbox guidance first, and `multi_agent` ranked the exact
stable/effective runtime feature first while retaining related removed/disabled feature variants.
The installed/documented `mcp-server` conflict remained visible. Two bounded visualization runs
each produced a 250-node, 210-edge, 47,122-byte file.

The owner tested logical digest `5f607a422060945ddb57f5d838537e81606016fa63fb6d60cee70e4517b1e92e`. The transcript then exposed one stale conflict-disposition phrase. Its source generator was corrected to “before semantic resolution or promotion”; the rebuilt logical digest is `b2df2c7ab2937f1e23618136e978edc9f1cc3cec0d5a66028c5e05ae952393e8` and the corrected conflict response was smoke-tested. The transcript proves artifact generation but does not explicitly report opening/rendering the HTML.
Artifact generation passed Gate B0. Native Android Chrome interaction remains Gate V1; see `docs/codex-db/graph-explorer-gate-v1.md`. The
conflict disposition wording was corrected from “before database projection” to “before semantic
resolution or promotion”; the conflict itself was already intentionally projected as evidence.

## Post-candidate closure

The owner later approved durable publication. The accepted bytes are now available by default at
`/root/reasoning-graph/kgs/codex.db` with a digest-bound publication receipt. Phase 1B.3A froze
28 independent operator-intent and four no-evidence queries before the first run. The v1 recipe
failed; the field-aware v2 recipe passed the unchanged fixture with Recall@5 and critical Recall@5
`1.0`, MRR `0.788690`, citation validity `1.0`, and no-evidence accuracy `1.0`.
See `docs/handoff/phase1b3a-retrieval-quality-2026-09-12.md`. This appendix closes the
historical candidate state without rewriting its original evidence.
