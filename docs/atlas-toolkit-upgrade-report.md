# Atlas toolkit: highest-value upgrade recommendations

Research snapshot: 2026-09-12. Status: suggestion report, not an Atlas release or installation receipt. The owner subsequently authorized Terra/xhigh to implement only the two correctness priorities in an isolated candidate; promotion remains a separate reviewed step.

## Executive recommendation

Make Atlas a **reliable, versioned context compiler with a measured task-context interface**, not a larger collection of overlapping retrieval frameworks. First fix budget enforcement and embedding-space identity. Then qualify the actual distributed engine, expose installation/runtime provenance, and measure whether its packets improve real engineering tasks.

The biggest immediate opportunity is correctness and distribution discipline. The existing system already has deterministic HTML, curated knowledge, freshness refusal, incremental embeddings, resumable checkpoints, reranking, and held-out qualification. Adding those again would duplicate existing work.

## What was inspected and who owns it

Portable aliases below refer to the corresponding folders under the owner's native Termux `openai` workspace; `installed` refers to the active user Project Atlas skill. No credentials, private traces, or source graphs were ingested into this report.

| Alias/component | Observed relationship | Evidence limit |
|---|---|---|
| `portfolio-repo-tool-to-video/packages/atlas-core` | Inspected source Project Atlas Python kernel | Not the entire Atlas Suite/DKG product |
| `knowledge-foundry/packages/atlas-core` | Four inspected central modules are byte-identical to Portfolio | Whole repositories are not claimed identical |
| `knowledge-foundry/PROVENANCE.md:3–11` | Explicitly preserves extracted kernel 0.3.0 and historical evidence | Historical receipts do not qualify current working state |
| `installed/scripts/atlas_core` | `core.py`, `cli.py`, `retrieval.py`, `evaluation.py` differ from both source copies | Difference is observed, not proof which copy should overwrite another |
| Installed Context Atlas | Instruction/reference-based workflow; no executable runtime found | Its authoritative release-source owner remains unresolved |
| In-the-Loop | Orchestration and provider-specific packaging boundary | Its Codex contributor rules require a skills-only plugin; do not add a server there |

Observed source revisions: Portfolio `746564fbb8e45bf31c7cd434ae99d7c47899abe5`; Foundry `8a32314fc2c9378adbbcf0fad371ced5c9c5bd1f`; In-the-Loop `e6dc53438c191548752ac397c32c2adfd5de6076`. Foundry has existing tracked changes. Source hashes, rather than branch names alone, must bind any promoted patch.

## Ranked recommendations

### 1. Enforce the declared context budget — correctness, highest priority

Observed in source and installed `core.py`, `context_pack`: the overflow check is conditional on an already nonempty selection. The first oversized item is therefore admitted. A synthetic oversized observed claim reproduced output above a 128-estimated-token budget during the audit.

Repair the selector, not the documentation alone. Skip an item that cannot fit; preserve citations and omission counts. Define whether the limit covers selected evidence or the complete serialized transport. Current estimates are not tokenizer-exact counts. Do not pretend that a selected-content budget caps the full JSON envelope.

Acceptance: first-item overflow, exact fit, later overflow, no item fitting, Unicode, imported metadata collisions, deterministic ordering, and citation preservation. Node AI should independently reject an oversized returned context packet while the installed engine remains unpatched.

### 2. Validate complete embedding identity before reuse — correctness, highest priority

Source `retrieval.py:433–436` and installed `retrieval.py:421–424` gate old-vector reuse on model digest plus chunking recipe. Query validation also checks model, dimensions, prompt revision, pooling, and normalization (`source retrieval.py:548–550`). This asymmetry can allow a rebuilt index to relabel old vectors after a profile change.

Use one complete identity contract for reuse, checkpoint resume, publication, and querying. Missing identity information must trigger safe recomputation/refusal, not assumed compatibility. Verify dimensions before publication. This finding is source-traced; a stateful before/after mock-embedder reproduction belongs in the repair qualification.

Acceptance: change every identity field independently; unchanged profiles reuse; changed profiles recompute; malformed dimensions and mismatched resumes fail closed. Preserve existing chunk/source digests and deletion behavior.

### 3. Ship an installation-provenance and capability receipt — production

The repository synchronization script updates a repository-local skill bundle, not necessarily the active user installation. Source CLI has intake/acquisition/promotion surfaces absent from the inspected installed CLI. A source test pass therefore cannot qualify the bytes this assistant actually uses.

Add a read-only `atlas doctor --json` contract identifying package version, source revision, installed module digests, supported CLI actions/schemas, actual executable location, and drift. Build release artifacts from one declared source and test those artifacts in an isolated install. Keep rollback explicit; never silently replace an active skill.

Acceptance: stale copy, duplicate skill, missing renderer, schema mismatch, and wrong-executable fixtures explain the mismatch without executing providers or reading credentials. Official Codex documentation says duplicate skill names are not merged, and skills use progressive disclosure; clear scope and provenance matter more than adding near-duplicate skills. [OpenAI Build Skills](https://learn.chatgpt.com/docs/build-skills)

### 4. Benchmark the production path — effectiveness

Observed: production lexical context ranks curated claims by term overlap, phrase match, and evidence-status bonus (`core.py:343–355`). The lexical benchmark ranks source bodies with BM25 plus source aliases (`evaluation.py:340–373`). Both may be useful, but one does not qualify the other.

Replay through the actual CLI/context function and identify the exact implementation in every receipt. Separate source-document recall, claim selection, context packing, and downstream edit/test success. Keep existing frozen fixtures, adding real tasks rather than changing thresholds after seeing failures.

Current inspiration: Agent Retrieval Bench defines code-to-test, comment-to-context, trace-to-code, and edit-to-ripple tasks, plus natural no-evidence and wrong-repository controls. Its results vary by task and retrieval family; it supports testing task-specific selection, not assuming dense vectors always win. Borrow the evaluation structure, not its entire corpus or infrastructure. [Paper](https://arxiv.org/abs/2607.24882), [benchmark repository](https://github.com/eyuansu62/agent-retrieval-bench)

Acceptance: compare plain file search, current Atlas, and proposed Atlas on frozen tasks under equal context budgets. Measure correct files exposed per budget, wrong-source rate, abstention, elapsed time, peak memory, tool calls, and final test outcomes. Distinguish retrieval gains from model implementation skill.

### 5. Separate evidence retrieval from orientation fallback — workflow/safety

Observed: status points can admit a claim with zero query overlap. That can be useful for general orientation but should not masquerade as relevant support. Add an explicit no-relevant-evidence result and a separately requested, labeled orientation mode. This is a policy change, unlike the two correctness repairs, and should have its own approval and evaluation.

Keep instructions, operational observations, proposed conclusions, and approved facts distinct. Retrieved text must not grant authority. Add negative tests for injected instructions, stale permissions, wrong-project memory, and claimed approval inside a source document. Memory poisoning is a demonstrated research concern, not something solved by similarity filtering alone. [AgentPoison](https://arxiv.org/abs/2407.12784)

### 6. Improve change granularity without weakening freshness — phone efficiency

Incremental reuse and resumable body-free checkpoints already exist. The remaining opportunity is finer-grained invalidation: source-wide hashes and offset-based chunk IDs can cause a small edit to invalidate many otherwise unchanged chunks. Repeated complete inventory hashing also has a mobile I/O cost.

Prototype content-addressed chunks with stable symbol anchors and separately refreshed source lineage. Reuse parsed structure where safe. Treat filesystem notifications/mtime as dirty hints, not proof of unchanged bytes; retain full verification at publication and periodic consistency checks. Benchmark function insertion, rename, deletion, and interrupted refresh before adopting a more complex cache.

A low-visibility inspiration candidate is `JochenYang/context-codebase`: a dependency-light SQLite/structural context engine. Its existence is not a performance qualification or a dependency recommendation; inspect its indexing and test ideas selectively, with license checks before code reuse. [Repository](https://github.com/JochenYang/context-codebase)

### 7. Make Context Atlas packets machine-checkable, not larger — workflow

Keep Context Atlas as the task-investigation and handoff workflow; let Project Atlas own deterministic projections. Add a small validator for evidence anchors, owning system, snapshot identity, unresolved questions, allowed effects, proof limits, and remaining manual gates. A packet supplies context, not approval. Do not create another memory database merely to validate this contract.

Use layered disclosure: short orientation, task-focused packet, then source expansion on demand. Do not inject the whole owner manual by default. A 2026 empirical study found repository context files did not generally improve task success and increased costs in its evaluated settings; this argues for local ablation tests, not abolishing useful project instructions. [Evaluating AGENTS.md](https://arxiv.org/abs/2602.11988)

Historical long-context research also warns that relevant information can be used unevenly depending on placement. Use it as motivation to measure packet organization, not as an assumed diagnosis of current Codex models. [Lost in the Middle](https://arxiv.org/abs/2307.03172)

### 8. Add environment qualification and explicit pause receipts — operations

Record native Termux versus Ubuntu PRoot executable ownership, architecture, C-library ABI, optional model endpoints, browser location, and observed versus untested capability. Use Ubuntu apt packages, Termux pkg packages, or source builds in the correct environment; PRoot does not turn ARM64 into x86.

The missing-browser conclusion during Stage 1 was too broad: an installed Chromium was later found outside PATH and used for bounded visual checks. An environment inventory would have avoided that dead end. The native patch-helper failure is another reason to distinguish filesystem policy, executor capability, and ordinary shell writability.

Codex permissions are enforcement contracts, not a promise every executor can implement them. Keep patch approval separate from context and never recommend disabling all protections as routine setup. [OpenAI Permissions](https://learn.chatgpt.com/docs/permissions)

## Suggested delivery order

1. Two correctness fixes in an isolated candidate, with before/after regression evidence. Terra/xhigh has this bounded assignment; no installed repair is claimed here.
2. Resolve release ownership; qualify a packaged artifact and expose provenance/capabilities.
3. Add production-path evaluation and explicit evidence/orientation modes.
4. Prototype chunk-level reuse and compact task packets; retain only measured improvements.
5. Add broader source connectors or retrieval strategies only when a named task demonstrates the need.

Simple staged engineering remains a useful baseline: Agentless separated localization, repair, and patch validation rather than assuming a more elaborate autonomous workflow was necessary. This supports a measured Atlas context stage before increasing orchestration complexity. [Agentless](https://arxiv.org/abs/2407.01489)

## Limits and integration with Node AI

This is a bounded audit of the inspected Python Atlas family and installed Context Atlas, not a whole-suite production certificate. Existing source suites were inspected, not all rerun; synthetic probes are narrow. Public papers/repos provide inspiration, not claims about this phone. The Context Atlas release-source owner and full Atlas Suite/DKG scope remain unresolved.

Node AI should consume versioned packets through its adapter, verify budget/freshness/error contracts, and retain local graph retrieval independently. The Atlas side quest must not migrate Node AI state or silently change its installed engine. Provider adapters, memory approval, and execution permissions remain owned by their respective subsystems.
