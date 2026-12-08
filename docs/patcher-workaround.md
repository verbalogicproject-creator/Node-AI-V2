# Checked patch workflow for Termux/PRoot

## Diagnosis and boundary

Observed on 2026-09-12: the installed CLI reports 0.153.3; its Termux package metadata identifies upstream 0.153.2. Native `apply_patch` Add succeeds, while Update fails before applying changes with `filesystem sandbox cannot be enforced on this executor`. A disposable existing file under the permitted temporary directory reproduces it. It is not specific to Node AI's dirty worktree or the canonical sibling path.

The Termux fork has a matching report, issue 22, including the existing-file read/approval failure. The issue is closed, but the failure still reproduced in this installation; closure is not evidence that this environment is fixed. The exact remaining executor/capability defect needs fork-level qualification. [Termux Codex issue 22](https://github.com/DioNanos/codex-termux/issues/22)

No global sandbox, permission, launcher, or installed Codex binary was changed. An unrestricted interactive invocation is not the prescribed solution: it changes the approval/enforcement boundary. [OpenAI Permissions](https://learn.chatgpt.com/docs/permissions)

## Working local alternative

`tools/checked_patch.py` stages ordinary existing-file text updates through Git with an explicit target manifest and SHA256 preimages. It defaults to validation only. It does not commit, stage, reset, execute hooks, or authorize its own writes. Host permissions and active user authorization still apply.

1. Read the exact current files and inspect existing edits.
2. Use `apply_patch` Add to create a temporary unified Git patch; each section names `a/relative/path` and `b/relative/path`.
3. Record each target's SHA256 immediately before review.
4. Run the checker without `--apply`.
5. After authorization for those exact effects, repeat with `--apply`.
6. Review the resulting diff and run the relevant regression tests.

From the canonical Node AI root:

```sh
python3 tools/checked_patch.py --help
sha256sum node_ai/cli.py
```

For a real patch, pass `--root . --patch PATH_TO_REVIEWED_PATCH --expect node_ai/cli.py=OBSERVED_SHA256`. These uppercase values deliberately stand for the actual reviewed artifact and digest; do not copy guessed hashes. Add another `--expect` for each additional file. `--apply` is the only flag that requests application.

The checker rejects missing/changed preimages, targets absent from the manifest, path traversal, links, database/credential targets, protected Git/agent configuration, and create/delete/rename/mode/binary patches. It checks Git's resolved targets and patch context before applying. New files can continue using the native Add operation.

Limits: simple relative filenames only; existing regular text files only; no malicious concurrent-filesystem-replacement guarantee or multi-process lock. This is a conservative editing workflow, not an OS sandbox. Avoid concurrent writers to the selected files. If an operation is denied by host policy, stop; the helper is not a route around that denial.

## Qualification

Run `.venv/bin/python -m pytest tests_baseline/test_checked_patch.py -q -p no:cacheprovider`.

Tests use temporary Git repositories and cover dry run, apply, stale-preimage/reapply refusal, nested project roots, link/path protection, and failed-context preservation. Current source changes were also applied through checked exact-context patches and the Node AI baseline was rerun.

Permanent repair belongs in the Termux Codex executor/native patch path: add a minimal existing-file Add/Update/read/approval fixture, qualify it inside native Termux and Ubuntu PRoot, preserve explicit read/write restrictions, and verify the installed artifact rather than assuming an upgrade resolves it. No upgrade, rebuild, or installation of that fork is included in this workaround.
