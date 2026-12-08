# Dirty repository consolidation ledger

This ledger replaces the vague phrase “unrelated dirty changes.” The supplied systems are the
distributed implementation history and natural component set of Node AI. Every observed change
has a boundary and an assembly disposition. Nothing listed here was reset, deleted, overwritten,
or silently folded into the `codex.db` checkpoint.

An item is resolved only when it is integrated, reimplemented behind a shared Node AI contract,
retained as a named experimental track with a gate, or explicitly superseded with evidence.
Inspection, inventory, or “considered” status is not completion. Phase boundaries control risk and
verification order; they do not remove the obligation to assemble the parts.

## Canonical Node AI

`extra/node-ai` is the implementation root. The deterministic `codex.db` core, interactive 2D graph explorer, durable default publication, and frozen lexical quality baseline are committed through `be68393`. Canonical `extra/node-ai` was clean before this consolidation checkpoint.

The earlier lossless-help and official-source phases are already committed as `2c62d1a` and
`69f5c39`. They are dependencies of the current database build and remain part of the unified
implementation.

## Enclosing `eco-system` repository changes

| Observed path or group | Classification | Disposition |
|---|---|---|
| `.nps/comm.nps.md`, `CLAUDE.md` | Outer repository instructions/documentation | Preserve. Review in a separate outer-repository checkpoint; do not mix into Node AI runtime code. |
| `.cascade/`, `.claude/scheduled_tasks.lock`, `.nps/manifest.yaml` | Local orchestration/session state | Preserve. Determine tracked-versus-local policy at the outer-repository checkpoint. |
| `contexts/playbooks/playbooks-v2/*` | Reusable orchestration and Termux playbooks | Preserve as cross-project inputs. Link/adapt applicable contracts; do not copy opaque product behavior into Node AI. |
| `eco_corpus_kg.db.bak-pre-v1.1-2026-05-09` | Database backup/runtime artifact | Preserve outside source checkpoints. Verify retention location before any future cleanup. |
| `extra/kgs/` | Runtime/source graph data | Preserve. Node AI consumes graph locations through configuration; databases are never staged with application source. |
| `inventory.md` | Outer inventory | Preserve and reconcile with this ledger during the outer-repository checkpoint. |

The repository-consolidation audit observed 353 entries: two tracked modifications and 351
untracked paths. Generated databases and companions, the retained donor mirror, the root database
backup, the scheduler lock, and the excluded Cascade plan are now covered by explicit ignore
policy. No file was deleted. The remaining outer documentation, playbooks, inventory, and NPS
records are preserved in a separate outer-repository checkpoint rather than mixed into Node AI
runtime code.

## Sibling `extra/node-ai-unified`

The sibling tree is a distributed Node AI component corpus. It includes documents, REPL
code, tests, scripts, local state, an environment file, and old model/visualization experiments.
Its contents must be reviewed by capability, not bulk-added to canonical Node AI.

| Group | Planned integration rule |
|---|---|
| REPL commands, graph switching, sessions, replay, export | Compare behavior and tests against canonical services; port missing supported behavior through the shared CLI/service contracts. |
| model/provider code and StarCoder/TinyLlama research | Feed Phase 2 and the model registry; qualify each capability rather than inheriting historical completion claims. |
| visualization code | Feed `CROSS-VISUAL-SCALE`; retain bounded 3D neighborhoods and build a general 2D aggregate path. |
| training/ML tools | Feed Phases 6–7 after exact model/data/backend gates. |
| planning, summaries, insights, manuals | Mine requirements and provenance into the obligation/donor ledgers; do not treat prose as proof of implementation. |
| `.env`, caches, local state, generated output | Keep private/local and outside Git. Extract only redacted configuration contracts. |

The source remains physically untouched. A deterministic audit records 306 non-generated donor
files: 277 byte-identical to canonical, 15 proven historical canonical blobs, six divergent files,
four donor-only documents, and four private/local paths whose contents were not opened or hashed.
The mirror is ignored only after this evidence was committed, and its tracked compatibility
launcher remains active. See `docs/handoff/repository-consolidation-2026-09-12.md` and its JSON
manifest. Its presence is not a second canonical runtime.

## Separate repositories

`kg-rag-cookbook` is a reusable dependency and remains independently versioned. Its grounding
coverage fix is committed there as `2709cca`. `universal_parser` is also independently versioned
and already had its own dirty documentation changes when inspected; Node AI did not modify or
stage them. Meta-Planner and Project Atlas product/release work stay outside this Node AI
implementation, as requested.

## Checkpoint rule

Before every checkpoint:

```sh
git diff --cached --check
git diff --cached --name-status
git status --short
```

The staged list must match the phase receipt. Any mixed-ownership file is reconstructed or staged
by hunk so earlier work remains in the working tree. A clean scoped checkpoint does not permit
claiming that the enclosing multi-project repository is clean.
