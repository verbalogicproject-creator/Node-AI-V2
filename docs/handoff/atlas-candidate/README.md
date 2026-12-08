# Atlas correctness candidate — separate from Node AI

Handoff date 2026-09-12. Status: isolated implementation tested; **not promoted or installed**. These patch artifacts are preserved here for transfer, not applied to Node AI. Source family: native-home `openai/portfolio-repo-tool-to-video/packages/atlas-core`, source revision `746564fbb8e45bf31c7cd434ae99d7c47899abe5`. The inspected corresponding Foundry runtime modules matched that source; installed modules differ. Select the authoritative release owner before any promotion.

## Changes and evidence

Terra/xhigh repaired lexical context budgeting (including first-item overflow and imported score/estimate collisions) and complete embedding-space identity validation across incremental reuse, checkpoints and querying. Identity includes model, digest, dimensions, prompt revision, pooling, normalization, document/query template hashes and chunking parameters.

Agent before/after probes: budget 128 previously returned estimated 1044 with one oversized claim; candidate returned 54 with only a fitting cited claim. A prompt-revision change previously reused one vector without embedding; candidate reused zero and embedded one. These exact probe numbers are agent-reported; parent independently inspected the implementation/regression tests and ran **188 passing offline tests in 38.21 seconds**. Agent also reported 45 passing targeted changed-area tests.

Qualification caveat: the clean source checkout's root README was stale against its historical source ledger. The isolated fixture used the documented Foundry frozen README to satisfy that historical fixture. The two implementation patches do **not** modify that README. A suite run against the unmodified source checkout may therefore expose that preexisting fixture failure; do not hide it or call the candidate run an unchanged-source release test. Parent rerun used the same isolated support fixture.

## Durable artifacts and identity

Apply order, only after exact source preimage checks and fresh approval:

1. `atlas-correctness.patch`: SHA256 `ce24329aeebb516f27772ef0c7d5fc4bf5201daf474234b405b36b843ce2503e`.
2. `atlas-correctness-followup.patch`: SHA256 `9b868e7fd91194e106ab12101c07001264b76a8345ee34fc962dcc2ec2bcf948`.

Apache-2.0 license copied with the preserved patch material; no package installation or new runtime dependency is implied.

| Runtime file | Observed pre-repair source SHA256 | Candidate SHA256 |
|---|---|---|
| `packages/atlas-core/src/atlas_core/core.py` | `e508a694fbdfe2e7233465fb04e8715479df544be251e10c94ed56e0095df9a0` | `1beb9c23f60c0cf8bdac8f77da33daf8f65716b530e777a5ec0e27d8c3155754` |
| `packages/atlas-core/src/atlas_core/retrieval.py` | `46155986564da89bd19c3305c4a56ca8efbead6eb59d821191cc024c3406793e` | `130d9562bd3965fb15de4ceece89bed5f19457ee6191265c98caedb8ed50bd74` |

Installed runtime remained core SHA256 `9527a087cafe27da9479e13883d73dbcd172eded54ba03e532e2afa6c9383c56`, retrieval SHA256 `e9f2b8cb07a469cfda60716705b17d72ce261949c5bfe739f8da56aed753abe0`. Parent independently checked source and installed hashes after candidate completion. These two hashes are not a manifest of the whole installation.

Exactly four proposed source promotion targets: the two runtime files above and `packages/atlas-core/tests/test_atlas.py`, `packages/atlas-core/tests/test_retrieval.py`. The patches preserve the source tests' diff context; revalidate all four targets before applying. Never force a failed hunk. Old incomplete indexes/checkpoints intentionally require re-embedding; approve migration/resource effects independently.

Candidate suite command from its isolated root:

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=packages/atlas-core/src python -m pytest packages/atlas-core/tests -q -p no:cacheprovider
git diff --check
```

Use an interpreter with pytest and the package's Python >=3.12 requirement. Parent used canonical Node AI's existing test interpreter; no dependencies were downloaded. The original temporary candidate may disappear between sessions; these two patches and source revision preserve the implementation. Reconstruct only in an approved isolated location, preserving license/provenance and disclosing the fixture difference.

Remaining reviewer opportunities: directly test changes to query-template hash and numeric chunk size/overlap as well as the exercised document-template and recipe changes; verify chosen release packaging and installed compatibility; qualify the deliberate old-index rebuild policy. Zero-overlap orientation fallback and production lexical versus benchmark BM25 mismatch were not part of this repair.

## Proposed Codex A/B — NOT RUN, NOT YET APPROVED

Parent grounded the command shape in installed `codex --help`, `codex exec --help`, version 0.153.3. Supported flags include ephemeral sessions, ignoring the base user config while retaining authentication, JSONL events, a structured final response schema, explicit sandbox, model/config and working directory. Model availability/effort support are **not established by help**.

Proposed template, not a command to execute without approval:

```sh
codex -a never exec --ephemeral --ignore-user-config \
  -s read-only -C FIXTURE -m RESOLVED_MODEL \
  -c 'model_reasoning_effort="xhigh"' \
  --json --output-schema SCHEMA -o FINAL -
```

After separate approval: two equal synthetic snapshots, same resolved model/effort/task/tool permissions, fresh sessions, one with a bounded candidate Atlas packet and one without it. Parent enforces 120 seconds per process group, no automatic retry. Prefer read-only diagnosis/localization with an external deterministic scorer. Capture exit/timeout, wall time, final correctness, JSONL tool events and usage if available; label unavailable metrics unavailable. Do not upload real code, `.env`, memory or research datasets.

No web search, rules bypass, sandbox bypass, live install or config/auth file copying. `--ignore-user-config` does not establish that all skills/plugins are absent; audit treatment contamination. Label this **packet-injected versus no-packet smoke comparison**, not installed Atlas versus a proven bare Codex environment. Two runs cannot establish a general performance gain. A packaged temporary installation/integration test is a separate future qualification step.
