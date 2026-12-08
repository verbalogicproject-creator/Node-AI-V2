# Node AI Phase 0 qualification — 2026-09-12

Scope: canonical `extra/node-ai` only. This report consolidates the supplied
manual transcripts and screenshots with the fresh miner/retrieval qualification.
It excludes Meta-Planner, Project Atlas product/release work, live providers,
training, source-graph changes, deployment, and release.

## Evidence inputs

- Native Termux transcript:
  `/data/data/com.termux/files/home/openai/test-run.txt` (58,070 bytes).
- The requested `test-run2.txt` was absent. The available second transcript,
  `first-run2.txt` (3,344 bytes), was reviewed and treated as the likely
  intended input; the filename discrepancy remains recorded.
- Screenshots:
  `Screenshot_Termux_20260912_170318.jpg` (457,291 bytes) and
  `Screenshot_Termux_20260912_171001.jpg` (754,545 bytes).
- Owner-supplied Gate A follow-up using `calculus_kg.db`.
- Fresh canonical Git, test, command-help, disposable-miner, and SQLite checks
  performed during commit preparation.

No environment values, private dataset rows, provider calls, model downloads,
source graph writes, or existing derived-cache writes were used.

## Manual Gate A

The initial transcript established the top-level help, doctor, graph catalog,
literal cited query, offline provider status, training catalog, memory boundary,
and honest rejection of `train run`. It reported zero Node AI network requests.
The available second transcript showed `workspace --help`, but its bare `use`
command only printed usage and the following query still cited
`unified-kg.db`; that transcript alone did not prove active-graph forwarding.

The owner then completed the missing check:

```text
use calculus_kg.db
workspace query caching --limit 3 --json
workspace query development --limit 3 --json
```

The REPL reported 56 nodes and 63 edges. Both queries returned valid
`node-ai-response-v1` JSON with honest empty matches and
`source_uri=file:///root/reasoning-graph/kgs/calculus_kg.db`. This proves that
the workspace child received the graph selected in the live REPL. The owner
explicitly approved revised Phase 0 after supplying this evidence. Manual Gate A
is passed.

## Automated qualification

The final canonical offline suite passed:

```text
107 passed, 2 skipped, 52 subtests passed in 23.65s
```

Command:

```sh
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider
```

The two skipped cases are opt-in live tests. The result qualifies the current
offline Node AI checkout and does not qualify external providers, model quality,
deployment, or the enclosing multi-project repository.

Focused miner/retrieval coverage includes:

- versioned project-query input/output and cited BM25 retrieval;
- byte-for-byte read-only graph and results access;
- legacy, migration-only, stale, and verified lineage behavior;
- migration source preservation and output-path collision rejection;
- stable design-token shingle vectors across Python hash seeds;
- unique miner run IDs;
- normalized edge-schema handling by the tool-signature embedder;
- complete reciprocal-rank-fusion evidence;
- malformed reranker index, duplicate, non-finite, and extreme-logit handling;
- FAISS-absent diagnostics without import-time stderr noise.

Every miner and embedder help entry point loaded. All 16 operational miners and
embedders were run against a disposable four-node/four-edge graph and a new
results database. Schema-specific tools returned explicit unsupported-input
results when their required FTS, session, log, or embedding tables were absent.
The results database reported `PRAGMA integrity_check=ok`, contained 16 run
records, and the source graph SHA-256 was unchanged.

`production-studio-retrieval-baseline.json` parsed as valid JSON. Its stored
24-case report remains historical benchmark evidence. Current migration
snapshots are now labeled `migration-unverified`; a matching migration-time
digest no longer activates dense, graph, or node2vec state because it does not
prove generation-time lineage or complete vector coverage.

`git diff --cached --check` passed for the source candidate. No source
database, results database, WAL/SHM file, environment file, model, virtual
environment, nested repository, or runtime log is part of the candidate.

## Visualization evidence and scaling limit

The first screenshot confirms the top-level command/help display. The second
confirms a legacy `react` search and successful Three.js generation for 1,794
nodes and 283,385 edges. Generation success proves the export path works; it
does not prove that a phone browser can interactively render that graph.

Both `visualize_3d` and `viz3d` write HTML into Node AI's state directory:
`$NLKE_STATE_DIR` when set, otherwise
`$XDG_STATE_HOME/node-ai`, otherwise `~/.local/state/node-ai`. Filenames are
`graph_3d_*.html` or `kg_viz_*.html`.

The owner reports that the full export is about 43 MB and too large to render
usefully in 3D, while smaller clusters work. The next visualizer phase should
keep bounded 3D for local neighborhoods and add a 2D aggregate path for large
graphs. The 2D path should cluster or collapse nodes server-side, cap rendered
nodes and edges, preserve citations back to source IDs, and expose the applied
limits in the artifact. That work is not part of this Phase 0 commit candidate.

## Git preservation and limits

Before modification, all dirty canonical Node AI files were preserved under
`/tmp/node-ai-phase0-preservation-20260912/` with the original revision,
porcelain status, tracked binary patch, file list, archive, and SHA-256 manifest.

Two pre-existing tracked edits were removed from the candidate after review:

- the replay/export `sys.path` insertions were redundant with the already
  qualified package import;
- `graph_embedder.py` remains an unqualified legacy writer with no current
  retriever caller and a separate retirement/repair decision.

Local `.context-keeper` and `.vouch` records are ignored. The enclosing
`eco-system` repository will remain dirty after canonical Node AI commits
because unrelated outer files, database artifacts, the sibling donor tree, and
independent nested repositories are outside this phase and require their own
ownership decisions.
