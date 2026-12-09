"""Declared local model-serving lanes, their tenancy policies, and cross-lane divergence.

Three independent systems on this device serve GGUF models over loopback HTTP, and none of
them knows about the others. Five model files are served by more than one of them, with
different devices, ports and context budgets — so "the reranker" names two materially
different services depending on who started it. This module makes that visible.

It declares what each lane *claims*, records the SHA-256 of the file that claim was read
from, and computes conflicts rather than asserting them. Nothing here starts a process,
opens a socket, or reads a GGUF. Reachability is deliberately not modelled: a declared
endpoint is a configuration fact, never evidence that anything is listening.
"""
from dataclasses import dataclass, field
import hashlib
from pathlib import Path

SCHEMA_VERSION = "node-ai-runtime-registry-v1"

_TERMUX_HOME = Path("/data/data/com.termux/files/home")


@dataclass(frozen=True)
class ServingContract:
    """How one model must be served for its declared role to be honest.

    llama-server splits ``-c`` across ``-np`` slots, so the number that decides whether a
    real RAG chunk fits is ``ctx_per_slot``, not the total. In embedding and reranking mode
    ``batch`` and ``ubatch`` must be equal or llama-server silently clamps both down.
    """

    ctx_per_slot: int
    n_parallel: int
    batch: int | None = None
    ubatch: int | None = None
    pooling: str | None = None
    client_prefix_required: bool = False

    def issues(self):
        """Contract violations that would silently degrade output rather than fail loudly."""
        found = []
        if self.ctx_per_slot < 1024:
            found.append(f"ctx_per_slot={self.ctx_per_slot} rejects typical RAG chunks")
        if self.batch is not None and self.ubatch is not None and self.batch != self.ubatch:
            found.append(f"batch={self.batch} != ubatch={self.ubatch}; llama-server clamps both down")
        return tuple(found)

    def to_dict(self):
        return {
            "ctx_per_slot": self.ctx_per_slot,
            "n_parallel": self.n_parallel,
            "batch": self.batch,
            "ubatch": self.ubatch,
            "pooling": self.pooling,
            "client_prefix_required": self.client_prefix_required,
        }


@dataclass(frozen=True)
class Endpoint:
    """One declared service within a lane."""

    role: str
    port: int
    tenant: str
    model_file: str | None
    alias: str | None = None
    serving: ServingContract | None = None
    opt_in: bool = False
    note: str = ""

    def to_dict(self):
        return {
            "role": self.role,
            "port": self.port,
            "tenant": self.tenant,
            "model_file": self.model_file,
            "alias": self.alias,
            "serving": self.serving.to_dict() if self.serving else None,
            "opt_in": self.opt_in,
            "note": self.note,
        }


@dataclass(frozen=True)
class Lane:
    """One serving system, its memory policy, and the file that policy was read from.

    ``multiplexed`` distinguishes a proxy that deliberately answers for many models on one
    port from a lane that assigns a distinct port per service. Sharing a port is the design
    in the first case and a defect in the second, so the two must not be conflated.
    """

    id: str
    policy: str
    source: str
    declared_sha256: str
    endpoints: tuple
    multiplexed: bool = False
    note: str = ""

    def to_dict(self):
        return {
            "id": self.id,
            "policy": self.policy,
            "source": self.source,
            "declared_sha256": self.declared_sha256,
            "multiplexed": self.multiplexed,
            "endpoints": [item.to_dict() for item in self.endpoints],
            "note": self.note,
        }


# Declared 2026-09-15 by reading each source file. Digests bind the reading, so a lane whose
# source has since changed reports drift instead of quietly serving a stale description.
LANES = (
    Lane(
        id="llama-swap",
        policy="ram-exclusive",
        source=str(_TERMUX_HOME / "llama.cpp/llama-swap.yaml"),
        declared_sha256="94a3618f20a2b43be9f14e58e9fd3807a5f2d1934694800f37cc3aa83385d653",
        multiplexed=True,
        note=(
            "One chat model resident at a time: the `chat` group is swap+exclusive because "
            "LFM 4.6 GB + Qwen 2.5 GB does not fit. Correct for large generators, and "
            "complementary to backend tenancy rather than in conflict with it."
        ),
        endpoints=(
            Endpoint("chat", 8090, "GPUOpenCL", "LFM2-8B-A1B-Q4_0.gguf", "lfm-8b",
                     ServingContract(16384, 1, 512, 512),
                     note="32K OOMs the OpenCL compute buffer; 16K is the measured ceiling."),
            Endpoint("chat", 8090, "GPUOpenCL", "Qwen3.5-4B-Q4_0.gguf", "qwen-4b",
                     ServingContract(8192, 1, 1024, 1024),
                     note="Thinking mode is ON by default; grounded callers must disable it."),
            Endpoint("chat", 8090, "GPUOpenCL", "microsoft_Phi-4-mini-instruct-Q4_0.gguf", "phi4-mini",
                     ServingContract(8192, 1, 1024, 1024)),
            Endpoint("chat", 8090, "GPUOpenCL", "AesCoder-4B-q5_0.gguf", "aescoder-4b",
                     ServingContract(8192, 1, 1024, 1024), note="Speed unmeasured."),
            Endpoint("chat", 8090, "GPUOpenCL", "Bonsai-8B-Q1_0.gguf", "bonsai-8b",
                     ServingContract(8192, 1, 512, 512),
                     note="Measured 2.8 tok/s. Recorded negative result; kept configured only."),
        ),
    ),
    Lane(
        id="rag-stack",
        policy="backend-tenancy",
        source=str(_TERMUX_HOME / "models/rag-loader.sh"),
        declared_sha256="bfbf21d83203688dd693305643a54936dec43185353b09a8777b1bd89d05e029",
        note=(
            "HTP0 rerank / GPUOpenCL embed / CPU extract. These genuinely co-reside because "
            "they occupy different compute units, not because RAM allows it. This is the "
            "policy the cascade should adopt."
        ),
        endpoints=(
            Endpoint("rerank", 8144, "HTP0", "bge-reranker-v2-m3-Q8_0.gguf", "bge-reranker-v2-m3-q8",
                     ServingContract(2048, 4, 2048, 2048),
                     note="Per rerank-server.sh:21-22, ~4x BAAI headroom for typical RAG chunks."),
            Endpoint("embed", 8145, "GPUOpenCL", "embeddinggemma-300M-Q8_0.gguf", "embeddinggemma-300m-q8",
                     ServingContract(4096, 1, 1024, 1024, pooling="mean", client_prefix_required=True),
                     note="768d. Requires task-specific prompt prefixes the server cannot inject."),
            Endpoint("embed-alt", 8146, "GPUOpenCL", "embeddinggemma-300m-Q4_0.gguf", "embeddinggemma-300m-q4-noheads",
                     ServingContract(4096, 1, 512, 512, pooling="mean", client_prefix_required=True),
                     opt_in=True, note="Deliberately defective Q4_0, retained for A/B measurement only."),
            Endpoint("generate", 8147, "HTP0", None, None, None, opt_in=True,
                     note="Interactive model chooser; qwen2.5-3b default. Must be instruction-tuned."),
            Endpoint("classify", 8148, "proxy", None, None, None,
                     note="Python proxy fanning out to the reranker on 8144; serves no weights."),
            Endpoint("extract", 8149, "CPU", "NuExtract-2.0-4B-Q4_0.gguf", "nuextract-2.0-4b-q4_0",
                     ServingContract(8192, 2),
                     note="Template-fill only. In a generator role it returns sufficient=false on "
                          "every input and zero citations, escalating 100% of queries."),
        ),
    ),
    Lane(
        id="loader",
        policy="min-ram-preflight",
        source=str(_TERMUX_HOME / "llama.cpp/loader/combos.yaml"),
        declared_sha256="217736f538f2e0dc80c680b8667ba23c9da39bf26c05b9bb1e873b82c89e58ab",
        note=(
            "Gates on min_ram_mb vs MemAvailable at pre-flight (llm-loader.sh:141). Duplicates "
            "both other lanes, collides with itself on four ports, and re-serves rag-stack "
            "models with narrower context. The lane that needs reconciling."
        ),
        endpoints=(
            Endpoint("chat", 8150, "GPUOpenCL", "qwen2.5-3b-instruct-q4_0.gguf", "qwen2.5-3b"),
            Endpoint("chat", 8151, "GPUOpenCL", "Llama-3.2-3B-Instruct-Q4_0.gguf", "llama-3.2-3b"),
            Endpoint("chat", 8152, "Vulkan", "LFM2-8B-A1B-Q4_0.gguf", "lfm2-8b-a1b-moe",
                     note="device_default=Vulkan and measured=true, but no libggml-vulkan.so "
                          "exists in this build. Its benchmarks are not reproducible."),
            Endpoint("chat", 8153, "GPUOpenCL", "qwen2.5-coder-3b-instruct-q4_0.gguf", "qwen2.5-coder-3b"),
            Endpoint("chat", 8154, "GPUOpenCL", "Qwen3.5-4B-Q4_0.gguf", "qwen3.5-4b"),
            Endpoint("chat", 8155, "CPU", "Qwen3.5-2B-UD-Q4_K_XL.gguf", "qwen3.5-2b-ud"),
            Endpoint("chat", 8156, "GPUOpenCL", "microsoft_Phi-4-mini-instruct-Q4_0.gguf", "phi-4-mini"),
            Endpoint("chat", 8157, "Vulkan", "LFM2.5-2.6B-Q4_0.gguf", "lfm2.5-2.6b",
                     note="device_default=Vulkan; backend not built."),
            Endpoint("chat", 8158, "GPUOpenCL", "DeepSeek-R1-Distill-Qwen-7B-Q4_0.gguf", "deepseek-r1-distill-7b"),
            Endpoint("chat", 8159, "GPUOpenCL", "AesCoder-4B-q4_0.gguf", "aescoder-4b"),
            Endpoint("chat", 8160, "GPUOpenCL", "starcoder2-3b-instruct.Q4_0.gguf", "starcoder2-3b"),
            Endpoint("chat", 8161, "CPU", "SmolLM2-1.7B-Instruct-Q4_0.gguf", "smollm2-1.7b"),
            Endpoint("chat", 8162, "GPUOpenCL", "qwen2.5-coder-1.5b-instruct-q4_0.gguf", "qwen2.5-coder-1.5b"),
            Endpoint("chat", 8163, "HTP0", "gemma-4-E4B-it-Q4_0.gguf", "gemma-4-e4b-it",
                     note="Measured 1.5 tok/s decode sustained; unusable for interactive work."),
            Endpoint("embed", 8170, "HTP0", "Qwen3-Embedding-0.6B-Q8_0.gguf", "qwen3-embedding-0.6b",
                     ServingContract(512, 1, 512, 512, pooling="last", client_prefix_required=True),
                     note="Moved off 8160 2026-09-15 (collided with chat:starcoder2-3b)."),
            Endpoint("embed", 8171, "HTP0", "all-MiniLM-L6-v2-q8_0.gguf", "all-minilm-l6-v2",
                     ServingContract(512, 1, 512, 512),
                     note="Moved off 8161 2026-09-15 (collided with chat:smollm2-1.7b)."),
            Endpoint("rerank", 8172, "HTP0", "bge-reranker-v2-m3-Q8_0.gguf", "bge-reranker-v2-m3",
                     ServingContract(512, 1, 512, 512),
                     note="Moved off 8162 2026-09-15 (collided with chat:qwen2.5-coder-1.5b, which is "
                          "how combo A's reranker was silently skipped on every run). Still observed "
                          "live 2026-09-15 at -c 512 -np 1 plus chat sampling flags on a prefill-only "
                          "encoder -- four times narrower than the rag-stack lane; the port move fixes "
                          "reachability, not the context-budget gap."),
            Endpoint("embed", 8173, "HTP0", "nomic-embed-text-v1.5.Q4_0.gguf", "nomic-embed-text-v1.5",
                     ServingContract(512, 1, 512, 512),
                     note="Moved off 8163 2026-09-15 (collided with chat:gemma-4-e4b-it)."),
            Endpoint("extract", 8164, "HTP0", "NuExtract-2-2B-Q4_0.gguf", "nuextract-2-2b",
                     ServingContract(512, 1, 512, 512)),
            Endpoint("extract", 8165, "HTP0", "NuExtract-2.0-4B-Q4_0.gguf", "nuextract-2.0-4b",
                     ServingContract(512, 1, 512, 512),
                     note="rag-stack serves this same file on CPU at 8192/slot; HTP0 has a hard "
                          "fastrpc_mmap ceiling that larger models fail to load against."),
        ),
    ),
    Lane(
        id="windows-llama-swap",
        policy="ram-exclusive",
        source=str((Path(__file__).resolve().parents[1] / "llama-swap.yaml")),
        declared_sha256="f6c78ba5c5dc38c1bcca87e6084072a2287cf33f27452307976fd434c9523a2a",
        multiplexed=True,
        note=(
            "Node-AI-V2 Windows desktop llama-swap lane tuned for RTX 3060 (12 GB VRAM): "
            "compact group co-loads qwen3-embed (0.60 GB) + qwen35-router (2.71 GB) + llama31-8b-q4 (4.65 GB) = 7.96 GB; "
            "heavy group swaps minicpm5-15b / lfm25-8b / llama31-8b / qwen25-1m exclusively."
        ),
        endpoints=(
            Endpoint("embed", 8090, "RTX3060-12GB", "Qwen3-Embedding-0.6B-Q8_0.gguf", "qwen3-embed",
                     ServingContract(2048, 4, 2048, 2048, pooling="last"),
                     note="0.60 GB always-resident 1024-D dense semantic embedder."),
            Endpoint("embed-multilingual", 8090, "RTX3060-12GB", "bge-m3-Q4_K_M.gguf", "bge-m3-embed",
                     ServingContract(2048, 4, 2048, 2048, pooling="cls"),
                     note="0.41 GB multilingual 1024-D dense semantic embedder."),
            Endpoint("router", 8090, "RTX3060-12GB", "Qwen3.5-4B-UD-Q4_K_XL.gguf", "qwen35-router",
                     ServingContract(4096, 2, 1024, 1024),
                     note="2.71 GB strict JSON command router & viz compiler with --reasoning-budget 0."),
            Endpoint("router-q8", 8090, "RTX3060-12GB", "Qwen_Qwen3.5-4B-Q8_0.gguf", "qwen35-4b-q8",
                     ServingContract(8192, 2, 1024, 1024),
                     note="4.30 GB high-precision Q8_0 JSON router & extractor (262K ctx)."),
            Endpoint("os-local", 8090, "RTX3060-12GB", "Llama-3.1-8B-Instruct-UD-Q4_K_XL.gguf", "llama31-8b-q4",
                     ServingContract(8192, 2, 1024, 1024),
                     note="4.65 GB co-resident OS Harness tool-caller & local coder (--jinja)."),
            Endpoint("helper-light", 8090, "RTX3060-12GB", "gemma-4-E2B-it-UD-Q4_K_XL.gguf", "gemma4-e2b",
                     ServingContract(8192, 2, 1024, 1024),
                     note="2.97 GB ultra-light 1-KV-head helper model."),
            Endpoint("critic", 8090, "RTX3060-12GB", "gemma-4-E4B-it-UD-Q4_K_XL.gguf", "gemma4-e4b",
                     ServingContract(8192, 2, 1024, 1024),
                     note="Low-KV-cache 4B-effective PLE model for critique & planning."),
            Endpoint("moe-heavy", 8090, "RTX3060-12GB", "MiniCPM5-15B-A2.5B-Q4_K_M.gguf", "minicpm5-15b",
                     ServingContract(32768, 1, 1024, 1024),
                     note="8.49 GB 15B MoE (2.5B active, 2 KV heads, 512K ctx) flagship local reasoning & coding (--jinja)."),
            Endpoint("chat", 8090, "RTX3060-12GB", "LFM2.5-8B-A1B-Q8_0.gguf", "lfm25-8b",
                     ServingContract(16384, 1, 1024, 1024),
                     note="Fast MoE (~1B active params) local RAG & enrichment generator."),
            Endpoint("code", 8090, "RTX3060-12GB", "Meta-Llama-3.1-8B-Instruct-Q8_0.gguf", "llama31-8b",
                     ServingContract(16384, 1, 1024, 1024),
                     note="Dense 8B Q8_0 model for codegen, custom viz & offline agentic tools (--jinja)."),
            Endpoint("synthesis", 8090, "RTX3060-12GB", "Qwen2.5-7B-Instruct-1M-Q8_0.gguf", "qwen25-1m",
                     ServingContract(65536, 1, 2048, 2048),
                     note="Long-context whole-KG auditor (q4_0 KV cache on 12 GB GPU)."),
            Endpoint("synthesis-ultra", 8090, "RTX3060+CPU", "Qwen2.5-7B-Instruct-1M-Q8_0.gguf", "qwen25-1m-ultra",
                     ServingContract(262144, 1, 2048, 2048),
                     note="Hybrid CPU+GPU 256K+ ultra-long context corpus synthesis (-ngl 20)."),
        ),
    ),
)


def lanes():
    return LANES


def _file_sha256(path):
    try:
        with open(path, "rb") as handle:
            digest = hashlib.sha256()
            for chunk in iter(lambda: handle.read(65536), b""):
                digest.update(chunk)
    except OSError:
        return None
    return digest.hexdigest()


def source_state(lane):
    """Whether a lane's source file is present and still matches the declared digest.

    Absent is a normal offline state, not an error: this package runs on hosts that have no
    Termux tree at all. Absent and changed are reported distinctly so neither is mistaken
    for agreement.
    """
    actual = _file_sha256(lane.source)
    if actual is None:
        return {"source_present": False, "actual_sha256": None, "digest_matches": None}
    return {"source_present": True, "actual_sha256": actual,
            "digest_matches": actual == lane.declared_sha256}


def port_conflicts():
    """Ports claimed by more than one endpoint within a single non-multiplexed lane.

    Cross-lane reuse is not a conflict — the lanes are alternatives, never run together. A
    multiplexed lane sharing one port is its design, not a defect. What remains is a lane
    that assigns a port per service and double-books one, so two services cannot start
    concurrently. That is how the loader's combo A silently loses its reranker.
    """
    found = []
    for lane in LANES:
        if lane.multiplexed:
            continue
        claims = {}
        for endpoint in lane.endpoints:
            claims.setdefault(endpoint.port, []).append(endpoint)
        for port, endpoints in sorted(claims.items()):
            models = {item.model_file for item in endpoints}
            if len(endpoints) > 1 and len(models) > 1:
                found.append({
                    "lane": lane.id,
                    "port": port,
                    "claimants": sorted(f"{item.role}:{item.alias or item.model_file}" for item in endpoints),
                })
    return found


def divergent_models():
    """Model files served by more than one lane under a different tenant or context budget.

    This is the finding that motivates the expert registry: a role that says "rerank with
    bge-reranker-v2-m3" is underspecified, because two lanes answer it differently and only
    one of them fits a real chunk.
    """
    placements = {}
    for lane in LANES:
        for endpoint in lane.endpoints:
            if endpoint.model_file is None:
                continue
            placements.setdefault(endpoint.model_file, []).append((lane, endpoint))
    found = []
    for model_file, entries in sorted(placements.items()):
        if len({lane.id for lane, _ in entries}) < 2:
            continue
        variants = []
        for lane, endpoint in entries:
            variants.append({
                "lane": lane.id,
                "port": endpoint.port,
                "tenant": endpoint.tenant,
                "ctx_per_slot": endpoint.serving.ctx_per_slot if endpoint.serving else None,
                "issues": list(endpoint.serving.issues()) if endpoint.serving else [],
            })
        # An undeclared value is unknown, not divergent. Comparing None against a real
        # number would manufacture a conflict out of a gap in our own declaration.
        differs = sorted({
            key for key in ("tenant", "ctx_per_slot")
            if len({item[key] for item in variants if item[key] is not None}) > 1
        })
        if differs:
            found.append({"model_file": model_file, "differs_on": differs, "placements": variants})
    return found


def unbacked_backends():
    """Endpoints whose declared tenant is a backend this llama.cpp build does not provide.

    Checked against the shared library directory rather than a hardcoded list, so a rebuild
    that adds Vulkan clears these without a code change.
    """
    lib_dir = _TERMUX_HOME / "llama.cpp/lib"
    try:
        built = {item.name for item in lib_dir.iterdir()}
    except OSError:
        return {"checked": False, "reason": "llama.cpp lib directory not readable", "endpoints": []}
    available = {
        "GPUOpenCL": "libggml-opencl.so" in built,
        "HTP0": "libggml-hexagon.so" in built,
        "CPU": "libggml-cpu.so" in built,
        "Vulkan": "libggml-vulkan.so" in built,
    }
    found = []
    for lane in LANES:
        for endpoint in lane.endpoints:
            if available.get(endpoint.tenant) is False:
                found.append({"lane": lane.id, "port": endpoint.port, "tenant": endpoint.tenant,
                              "alias": endpoint.alias})
    return {"checked": True, "available": available, "endpoints": found}


def runtime_status():
    """Declared-configuration report. Makes no claim that any endpoint is listening."""
    return {
        "schema_version": SCHEMA_VERSION,
        "lanes": [{**lane.to_dict(), **source_state(lane)} for lane in LANES],
        "port_conflicts": port_conflicts(),
        "divergent_models": divergent_models(),
        "unbacked_backends": unbacked_backends(),
        "network_requests": 0,
        "reachability_checked": False,
        "proof_limit": (
            "Declared configuration only, read from lane source files. No endpoint was "
            "contacted, no GGUF was opened, and no model was qualified."
        ),
    }
