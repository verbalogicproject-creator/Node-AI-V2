# Phase 1B.3 — durable `codex.db` publication

The owner approved publication of the already accepted `/tmp/codex-a.db` candidate to Node AI's configured default KG root. Checkpoint `bd85771` first added and tested the publication/rollback command so the protected effect used committed code.

## Published identity

| Field | Value |
|---|---|
| target | `/root/reasoning-graph/kgs/codex.db` |
| candidate | `/tmp/codex-a.db` |
| bytes | 18,137,088 |
| mode / links | `0600` / 1 |
| file SHA-256 | `1f14b6ca71d6bad57611564dd3e410b419f379d370eb0afc192b845e90aae223` |
| logical digest | `b2df2c7ab2937f1e23618136e978edc9f1cc3cec0d5a66028c5e05ae952393e8` |
| SQLite integrity | `ok` |
| foreign-key violations | 0 |
| receipt | `/root/reasoning-graph/kgs/.node-ai-receipts/codex-db-publish-b2df2c7a.json` |
| prior target / rollback | absent / none required |

The command validated schema, logical digest, build receipt, ready-index digests, integrity, foreign keys, and file digest; copied through an fsynced mode-`0600` sibling temporary file; atomically replaced the target; fsynced the directory; and reopened the durable target for validation.

## Default-resolution proof

Fresh commands without `--db` passed:

```sh
.venv/bin/node-ai codex status --json
.venv/bin/node-ai codex show e --json
.venv/bin/node-ai codex query "approval policy" --limit 3 --json
```

They resolved `file:///root/reasoning-graph/kgs/codex.db`, retained the accepted digest, resolved alias `e` to `command:codex exec`, and returned cited approval-policy evidence. The candidate and durable target file hashes matched.

## Verification

The complete canonical suite before publication passed `134 passed, 2 skipped, 52 subtests passed`. The six focused publication tests cover atomic/default publication, idempotency, receipts, replacement backup, rollback and forward backup, digest refusal, existing-target refusal, direct symlink refusal, rollback-root restriction, and required CLI approval arguments.

Publication establishes durability and default availability. It does not establish retrieval quality, dense retrieval, reranking, generated answers, automatic updates, or bounded 3D. Phase 1B.3A begins by freezing its held-out evaluation set before the first retrieval run.
