# Repository consolidation - 2026-09-12

## Outcome

The pre-consolidation outer Git state contained 353 entries: two tracked modifications and 351
untracked paths. This phase classifies and resolves the Node AI-relevant material without deleting,
resetting, overwriting, or bulk-importing the retained donor.

Canonical Node AI was clean at `be683931f63f23d258813d98810e354632061f99` before this phase.

## Retained sibling audit

`tools/repository_consolidation_audit.py` compared the physical
`extra/node-ai-unified` donor to canonical `extra/node-ai` without opening or hashing private
state. The tracked JSON manifest records all 306 non-generated donor files:

| Classification | Count | Disposition |
|---|---:|---|
| byte-identical to canonical | 277 | Already integrated |
| historical canonical blobs | 15 | Superseded by later canonical commits |
| divergent files | 6 | Curated individually below |
| donor-only documents | 4 | Retained with explicit documentation disposition |
| private/local paths | 4 | Path recorded; contents neither opened nor hashed |

The six divergent files are resolved as follows:

- `node_ai_repl.py` is the one tracked donor file. It remains the compatibility launcher into
  canonical Node AI.
- `tools/base_miner.py`, `tools/miner_retriever.py`, and
  `tools/universal_graph_adapter.py` are superseded by safer canonical implementations.
- donor `CLAUDE.md` is historical guidance; current owner manuals and repository instructions are
  authoritative.
- donor `tools/graph_embedder.py` contains a useful schema-agnostic loading change. It is retained
  for P3/P6 reimplementation because the current tool writes embeddings into source databases and
  remains explicitly unqualified. Porting it here would mix a new write contract into repository
  hygiene without the required data and evaluation gate.

The four donor-only documents are also resolved:

- `CONSOLIDATION.md` is superseded by `docs/consolidation.md`.
- `GEMINI.md` and `complete-SOT.md` are historical capability inventories with stale or
  unqualified claims; `docs/capabilities.json`, the owner manual, and the implementation
  obligations remain authoritative.
- `DIAMONDS-REPORT.md` is retained as a research input. Its perceptual prefetch, embedding
  feedback, confidence-weighted ensemble, stronger schema detection, and semantic capability
  discovery proposals are mapped to P3, P4, P6, and P8. None is promoted as proven behavior.

## Git cleanliness policy

The outer `.gitignore` now records why the following physical artifacts remain outside source
checkpoints:

- the hash-bound `extra/node-ai-unified/` recovery mirror;
- nested graph databases, WAL/SHM companions, database pre-copy files, and the root database backup;
- the local scheduler lock;
- the excluded Cascade plan directory.

The mirror and databases remain in place. Ignoring them is a Git classification decision, not
deletion or implementation evidence. The tracked compatibility launcher remains tracked even
inside the ignored donor directory.

The existing outer `CLAUDE.md`, NPS records, four playbooks, and `inventory.md` are source
documentation rather than runtime state. They are preserved in a separate outer-repository
checkpoint so their authorship and ownership do not get mixed into the Node AI implementation
checkpoint. Meta-Planner and Project Atlas product/release work were not integrated.

## Reproduction

From canonical Node AI:

```sh
.venv/bin/python tools/repository_consolidation_audit.py \
  --repo /root/reasoning-graph/systems/eco-system \
  --canonical /root/reasoning-graph/systems/eco-system/extra/node-ai \
  --donor /root/reasoning-graph/systems/eco-system/extra/node-ai-unified \
  --output /tmp/repository-consolidation-audit.json
python -m json.tool docs/handoff/repository-consolidation-manifest-2026-09-12.json >/dev/null
```

The manifest is a pre-cleanup receipt tied to the observed Git head and status. A rerun after this
checkpoint is expected to report a different Git-status count while preserving donor file
classifications and hashes.

## Proof limit and next gate

This phase proves file identity, history, retention, and Git disposition. It does not qualify
deferred runtime behavior. Phase 1B.3B retrieval performance remains the next implementation phase
and requires the already approved frozen-quality preservation checks plus its manual acceptance
pause.
