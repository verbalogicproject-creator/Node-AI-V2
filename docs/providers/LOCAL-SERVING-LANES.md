# Local model-serving lanes

Three independent systems on this device serve GGUF models over loopback HTTP. None of them
knows about the others, and five model files are served by more than one. `node_ai/runtime_registry.py`
declares what each lane claims, binds that claim to the SHA-256 of the file it was read from, and
computes the conflicts rather than asserting them.

```
node-ai playground runtime --json
```

Node AI does not start, stop, or configure any of these. The owner launches them in native Termux,
exactly as `LOCAL-TEXT-GENERATION.md` already states for the local generator.

## The three lanes

| Lane | Ports | Policy | Source |
|---|---|---|---|
| `llama-swap` | 8090 (multiplexed) | RAM exclusivity — the `chat` group is `swap: true, exclusive: true` | `~/llama.cpp/llama-swap.yaml` |
| `rag-stack` | 8144–8149 | Backend tenancy — HTP0 rerank / GPUOpenCL embed / CPU extract | `~/models/rag-loader.sh` |
| `loader` | 8150–8165 | `min_ram_mb` pre-flight against `MemAvailable` | `~/llama.cpp/loader/combos.yaml` |

The first two are **complementary, not contradictory**, which is the load-bearing observation.
Backend tenancy lets small encoders co-reside because they occupy different compute units; RAM
exclusivity governs the one large generator that does not fit twice. Together they describe a
cascade of one generator plus small specialists.

A one-model measurement on 2026-09-15 supports this: `bge-reranker-v2-m3` resident on HTP0 used
~497 MB RSS and left `MemAvailable` at 6.91 GiB. LFM 4.6 + NuExtract 1.1 + rerank 0.5 + embed 0.33
≈ 6.5 GiB fits. Two chat models do not.

`llama-swap` multiplexes one port across five models deliberately; that is a proxy, not a clash,
and `port_conflicts()` excludes multiplexed lanes for this reason.

## Known defects

### 1. Four double-booked ports in the `loader` lane — fixed 2026-09-15

The loader assigned one port per service, and its chat models (8150–8163) overlapped its
embedders (8160–8165):

| Port | Chat model | Embedder / reranker (moved to) |
|---|---|---|
| 8160 | `starcoder2-3b` | `qwen3-embedding-0.6b` → **8170** |
| 8161 | `smollm2-1.7b` | `all-minilm-l6-v2` → **8171** |
| 8162 | `qwen2.5-coder-1.5b` | `bge-reranker-v2-m3` → **8172** |
| 8163 | `gemma-4-e4b-it` | `nomic-embed-text-v1.5` → **8173** |

**Combo A could not run as declared.** It requests `qwen2.5-coder-1.5b` and `bge-reranker-v2-m3`
concurrently, and both claimed 8162. This never surfaced because the reranker is `required: false`
and was silently skipped on every run — `pick_free_port` would have bumped one of them, so any
consumer holding a hardcoded URL would have reached the wrong service rather than failed loudly.

Fixed by moving the four embedder/reranker `config.json` files onto 8170–8173, clear of both
`RESERVED_PORTS` (8090, 8144–8149) and every chat-model port. `combos.yaml` and every chat-model
config were left untouched; nothing that referenced the old embedder ports existed outside these
four files (checked — the only `816x` hits elsewhere in the loader are docs describing
*chat-model* ports, which did not move). `node_ai/runtime_registry.py`'s declared endpoints and
regression tests were updated to match. The port move fixes reachability only — see finding 3
below for the still-open context-budget gap on the same reranker.

### 2. Two endpoints target a backend this build does not provide

`lfm2-8b-a1b-moe` (8152) and `lfm2.5-2.6b` (8157) declare `device_default: Vulkan`. There is no
`libggml-vulkan.so` in `~/llama.cpp/lib` — only the `ggml-vulkan.h` header. `lfm2-8b-a1b-moe` also
carries `"measured": true` Vulkan benchmarks, and the second tree those were taken from
(`~/llama.cpp-vulkan-opencl/`) does not exist. **Those numbers are not reproducible on this device
and must not be inherited into any receipt.**

`unbacked_backends()` checks the shared-library directory rather than a hardcoded list, so a
rebuild that adds Vulkan clears this without a code change.

### 3. The same model is served two ways, and one of them truncates evidence

| Model | Lane | Port | Tenant | ctx/slot |
|---|---|---|---|---|
| `bge-reranker-v2-m3-Q8_0` | `rag-stack` | 8144 | HTP0 | **2048** |
| | `loader` | 8172 (was 8162; moved, see finding 1) | HTP0 | **512** |
| `NuExtract-2.0-4B-Q4_0` | `rag-stack` | 8149 | CPU | **8192** |
| | `loader` | 8165 | HTP0 | **512** |
| `LFM2-8B-A1B-Q4_0` | `llama-swap` | 8090 | GPUOpenCL | 16384 |
| | `loader` | 8152 | Vulkan | undeclared |

`~/models/CLAUDE.md` names 512 tokens/slot as the precise failure: llama-server splits `-c` across
`-np` slots, and a slot that small *"rejects most real RAG chunks with `input is larger than the
max context size (512)`"*. `rerank-server.sh:21-22` says 2048/slot gives roughly 4× BAAI headroom.

Observed live 2026-09-15, twice across a reload (pid 24033, then 26045, byte-identical argv): the
loader launches the reranker as `-c 512 -np 1`, passes `-b 512 -ub 512` twice, and applies
`--temp 0.7 --top-k 40 --top-p 0.9 --min-p 0.05 --repeat-penalty 1.05 --seed -1` to a prefill-only
encoder. The sampling flags are **inert** — an encoder never decodes, so they change nothing; they
are configuration hygiene inherited from the chat-model template. **The 512-token slot is the
defect that changes output.**

This is why a role named "rerank with bge-reranker-v2-m3" is underspecified. The expert card must
carry the serving contract, and a cascade whose live endpoint does not satisfy it is refused before
it runs rather than silently returning truncated evidence.

## The serving contract

`ServingContract` encodes the invariants `~/models/CLAUDE.md` documents as data:

- `ctx_per_slot = CTX / n_parallel` — the number that decides whether a real chunk fits, not the total.
- `batch == ubatch` in embedding and reranking mode, or llama-server clamps both down to 512 and
  produces a second, differently-worded truncation.
- `pooling` — EmbeddingGemma is mean/768d, Qwen3-Embedding is last-token/1024d.
- `client_prefix_required` — EmbeddingGemma needs task-specific prompt prefixes the server cannot
  inject, so a client that omits them silently degrades retrieval quality.

`issues()` reports only degradations that are **silent**: a contract that would fail loudly needs
no registry entry to be discovered.

## Proof limits

- Declared configuration only. No endpoint is contacted, no socket is opened, no GGUF is read.
  `reachability_checked` is always `false` in this phase and `network_requests` is always `0`.
- A digest match means the lane's source file is unchanged since it was read on 2026-09-15. It
  does not mean the described service is running, or that it ever ran.
- Absent and changed are reported distinctly. A host with no Termux tree reports
  `source_present: false`, which is a normal offline state, not an error.
- Memory figures are one observation on one device at one moment, not a benchmark.
- Nothing here qualifies a model for any role. Lane membership is configuration, not evidence.
