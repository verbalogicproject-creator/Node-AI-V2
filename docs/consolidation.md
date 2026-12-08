# Stage 1 consolidation record

Date: 2026-09-12. Canonical application: sibling `node-ai`. Recovery donor: sibling `node-ai-unified`.

## Evidence and selection

The pre-change, credential-excluded source archives contain 315 canonical and 302 donor files. There are 296 byte-identical shared files. Only shared `CLAUDE.md` and `run_benchmarks.py` differ; canonical instructions were retained, and the donor benchmark constructor correction was selected.

Canonical-only Studio boundaries, evaluation utilities and embedding modules remain intact. The donor-only `repl/OrbitControls.js` asset was copied to canonical. Donor-only `DIAMONDS-REPORT.md`, `GEMINI.md` and `complete-SOT.md` remain in the retained donor and its recovery archive. They are historical documents, not replacements for the current owner manual.

The donor `node_ai_repl.py` is now a small compatibility launcher. CLI calls use canonical's virtual environment when available; legacy imports resolve canonical classes. The donor tree is retained, not deleted. New application changes belong in canonical.

## Ownership and recovery

Outer Git HEAD: `dd3f7cc51bf2129fdd112a2132a9e1d02c9aa553`.
Nested `flags` HEAD: `1795ba5340b4735c94db7c61dd60f3f0773e0c88`.
Nested `eco-system` HEAD: `c95b81cf9f0c3dbea31f6cb8dbb1df3c719ec519`.

All three trees had existing changes. No commits, resets, pushes, nested-repository flattening, or model-server changes were performed. Existing graph-embedding work and independent nested repositories were preserved. A private Git status snapshot is included in the local consolidation ledger; it is not a clean-tree claim.

Recovery files are in the local application-state directory under `recovery/stage1-2026-09-12-t39137h9/`, with directory mode 0700 and file mode 0600:

| Artifact | SHA-256 |
|---|---|
| canonical-before.tar.gz | 588c6ddc14d2a2c31a6b8940a295f7717b8cbdf6452b709bbb3962f0fe765e66 |
| donor-before.tar.gz | 2876540e911cbd0e73dc1094a1a8ba568f5a9cf19ca65720500a9e438561b2fc |

Archives exclude dotenv credentials, graph databases, caches, virtual environments and independently owned nested repositories. They are source recovery archives, not full filesystem backups. The retained donor's dotenv remains in place; startup reports its fallback provenance if canonical dotenv is absent. No credential value was copied into tracked documentation.

For recovery, first inspect archive members and extract into a new temporary directory; compare selected files before restoring them with fresh approval. Do not extract either archive over the live tree blindly. Nested repositories and graph/model data have separate ownership and were not migrated.

The private `consolidation-ledger.json` records file selection and archive inventories. The private `graph-index-ledger.json` records source/index identity observations; `research-roots.json` maps portable research aliases to local paths.

## Parity boundary

The canonical console, canonical Python entrypoint and donor Python entrypoint passed read-only synthetic CLI/doctor checks from a different working directory. Legacy donor imports resolve canonical code. Optional visual features and historical agent simulations are not qualified by entrypoint parity; consult [capabilities](capabilities.md) and [the delivery receipt](stage1-receipt.md).
