# Future local generation and NVIDIA provider cohort

Date recorded: 2026-09-12

Status: inventory and roadmap input only. No model was loaded, benchmarked, promoted, or connected to Node AI.

## Purpose and separation of concerns

This cohort supports three later workstreams that must share evaluation contracts without becoming one implementation:

1. **Local generation backend:** qualify small GGUF models as offline task-specific alternatives to routine Haiku calls.
2. **Provider boundary:** add a provider-neutral fourth provider route for NVIDIA-hosted NIM models alongside local, Google, OpenAI, and optional Anthropic transports.
3. **Node AI text generation:** route bounded generation requests through declared capabilities, consistent timeouts/cancellation, structured receipts, and task-specific quality gates.

The four local files below are Qwen and Microsoft model artifacts, not NVIDIA-authored models. They are the local comparison cohort associated with the broader NVIDIA provider research. NVIDIA Nemotron downloads and hosted endpoints remain separate candidates.

## Verified local artifacts

Private runtime root: native Termux `~/models`. Store only aliases, sizes, and hashes in tracked Node AI documentation; never copy GGUF files into the repository.

| Stable alias | Filename | Bytes | SHA-256 |
|---|---|---:|---|
| `qwen35-2b-ud-q4kxl` | `Qwen3.5-2B-UD-Q4_K_XL.gguf` | 1,339,752,704 | `0af96165ea615bea39a04118d63f0b6d35908aea850ee4a51aa6151d851b8b35` |
| `qwen35-4b-q4` | `Qwen3.5-4B-Q4_0.gguf` | 2,583,221,408 | `298fcb5fe7a77ccc79745ae24751560c5ac56874caff4bb39b1f2055bd72b8bb` |
| `phi4-mini-q4` | `microsoft_Phi-4-mini-instruct-Q4_0.gguf` | 2,331,442,560 | `2124412a2d3410dd05c5d01796457283812210633165a2a86c909f815971518e` |
| `qwen25-3b-q4` | `qwen2.5-3b-instruct-q4_0.gguf` | 1,997,879,712 | `670d82d0fbee6289b661eb323612c65bd2e97ec8c65cdbd9131aa44d30e9816a` |

Artifact presence and hashes prove identity only. They do not prove model origin, license, chat template, tokenizer compatibility, output quality, speed, memory fit, or suitability as a Haiku replacement. Resolve those from exact model cards and GGUF metadata before execution.

## Research inputs

The owner supplied two private research notes under `/storage/emulated/0/Download/research/nvidia-models`:

| Alias | Filename | SHA-256 | Use |
|---|---|---|---|
| `nvidia_termux_guide` | `nvidia-termux.md` | `5ed66b4a72893ed58386ec986382994d28f9314713fa59d44644a42fc63d6cdc` | Native Termux/llama.cpp setup, server, benchmark, memory, thermal, PRoot, and optional Vulkan considerations |
| `nvidia_endpoint_research` | `top-15-2.md` | `3dbd4ee2c3f84602be652fe814b2c89c268c5bacd4b8ea87379e6f42ae7d745b` | Candidate NVIDIA-hosted models and use-case comparisons |

These are research inputs, not validated provider contracts or benchmark results. Revalidate changing endpoint availability, quotas, model IDs, context limits, licenses, and benchmark claims against current first-party sources at the future provider gate. The files also contain visible character-encoding damage in some punctuation; preserve the originals and normalize only through a separately reviewed derived copy.

## Observed backend state

Native Termux currently resolves `llama-cli`. Its version command reported:

```text
version: 0.1.2-dev (build 0, commit unknown)
built with Clang 21.0.0 for Android aarch64
```

The same probe reported no usable OpenCL device and permission denial for `/dev/dri/renderD128`. This does not prove CPU inference is unavailable. It means GPU/OpenCL acceleration must not be assumed, and the backend build needs a reproducible source commit/build-feature identity before performance comparisons.

## Optimal implementation order

### Phase 0 evidence extension — inventory only

- Resolve exact model-card URL, upstream revision, artifact license, GGUF converter/quantizer, architecture, context limit, tokenizer, and chat template for each hash.
- Freeze a shared task manifest using Node AI work: structured JSON, grounded RAG answer, command/help explanation, short planning, code transformation, abstention, malformed-input handling, and tool-call proposal.
- Define held-out prompts and scoring before any output is inspected.
- Keep quality, latency, tokens/second, time-to-first-token, peak RSS, context size, temperature, thermal state, battery impact, and failure mode separate.

No new model download is needed for this four-model cohort. Pause before adding another comparator or private test data.

### Phase 2A — provider-neutral generation contract

- Define request/result, streaming, cancellation, timeout, context/output limits, structured-output capability, tool-call capability, accounting, and error taxonomy.
- Implement mocks first for local HTTP/llama.cpp, NVIDIA NIM, Google, OpenAI, and optional Anthropic.
- Keep transport configuration and provider authentication outside the generation service.

Pause at Gate B before any live provider request.

### Phase 2B — native local GGUF adapter

- Native Termux owns llama.cpp processes and hardware-facing execution; Ubuntu/PRoot coordinates through a bounded localhost interface.
- Pin the llama.cpp build identity and inspect GGUF metadata before inference.
- Use conservative context/output limits. The 2026-09-13 functional gate used the owner-selected native OpenCL backend successfully; backend performance and thermal suitability remain unmeasured.
- Use one model at a time, fixed prompts and seeds where supported, explicit chat templates, process-group cancellation, bounded logs, and no arbitrary shell reconstruction.

Pause before the first sustained benchmark or thermal stress run.


### Observed Phase 2B Gate B0 — 2026-09-13

The hardened native Termux loader served hash-matched Qwen3.5 2B on OpenCL at authenticated loopback. Node AI's frozen v1 cohort made four sequential synthetic requests with a 448-token combined output ceiling. Automated scoring was 3/4; manual review found only two clean passes because the cited response appended a contradictory abstention. This proves the transport path and exposes a model/evaluator refinement need; it does not qualify default routing, broad generation quality, sustained performance, or thermal behavior. See [`../providers/LOCAL-TEXT-GENERATION.md`](../providers/LOCAL-TEXT-GENERATION.md).


Gate B1 then removed the extraction ambiguity and rejected contradictory abstention. It passed 4/4 automated rules, while manual review rejected the cited answer for first stating its facts without citations and then repeating them with citations. The exact extraction, classification, and abstention cases are preliminary positive evidence only. The next RAG evaluator should use validated structured claims and citation IDs rather than prose substring scoring.

### Phase 2C — NVIDIA provider adapter

- Revalidate the hosted catalog and exact entitlement at execution time.
- Use synthetic/non-private prompts, an explicit request/token budget, retry/backoff limits, redacted receipts, and provider-specific capability discovery.
- Do not treat a free endpoint as offline, unlimited, stable, or production-qualified.

### Phase 2D — reliability qualification and routing

- Compare every candidate against the same fixed task suite and current Haiku baseline.
- Promote per capability, not as a blanket model replacement. A model may be accepted for classification or extraction and rejected for planning, tool use, or code editing.
- Add confidence/abstention and deterministic fallback rules. Local failure may fall back to a provider only when the request policy allows network use.
- Record model hash, backend build, prompt/template, parameters, resources, output, score, and failure class for every run.

Only human-accepted capability records may influence Node AI routing defaults.

## Acceptance boundary

This roadmap addition authorizes documentation and inventory only. Future execution requires the existing gates: Gate B for a named live provider with synthetic data and budget, and Gate E for exact model, task set, backend, context, duration, memory/thermal ceiling, and stop conditions before local stress or training.
