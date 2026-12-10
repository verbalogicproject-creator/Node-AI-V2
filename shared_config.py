"""
Shared Configuration for Knowledge Ecosystem

Centralizes database paths and configuration for:
- eco-system (ecosystem.py, enhanced_query.py, etc.)
- node-ai (node_ai_repl.py)
- MCP servers

Environment Variables:
    NLKE_KG_ROOT: Base path for knowledge graphs (default: ~/reasoning-graph/kgs)
    NLKE_UNIFIED_DB: Path to unified-master.db (cross-domain)
    NLKE_NODE_AI_DB: Path to node-ai's unified-kg.db (ML features)
    NLKE_CODE_KG_DB: Path to code_kg.db (structural navigation)

Usage:
    from shared_config import KG_PATHS

    db = sqlite3.connect(KG_PATHS.unified_master)
    node_ai_db = sqlite3.connect(KG_PATHS.node_ai)
"""

import os
from pathlib import Path
from dataclasses import dataclass


def _safe_home() -> Path:
    try:
        return Path.home()
    except RuntimeError:
        return Path.cwd()


def _detect_default_kg_root() -> Path:
    home_default = _safe_home() / "reasoning-graph" / "kgs"
    if home_default.is_dir():
        return home_default
    here = Path(__file__).resolve()
    candidates = [
        here.parent / "kgs",
        here.parent.parent / "graph" / "reasoning-graph" / "kgs",
        here.parent.parent / "kgs",
    ]
    if len(here.parents) > 4:
        candidates.append(here.parents[4] / "kgs")
    for candidate in candidates:
        if (candidate / "unified-kg.db").is_file() or candidate.is_dir():
            return candidate
    return home_default


# Base paths
_DEFAULT_KG_ROOT = _detect_default_kg_root()


@dataclass(frozen=True)
class KGPaths:
    """
    Canonical Knowledge Graph paths.

    Three databases serve different purposes:
    - unified_master: Cross-domain unified KG (Claude + Gemini patterns)
    - node_ai: Node-AI REPL database with ML features (embeddings, UMAP)
    - code_kg: Structural navigation with node2vec embeddings
    """

    # Root directory for KGs
    kg_root: Path

    # Primary databases
    unified_master: Path  # 3.6MB - Cross-domain, used by eco-system
    node_ai: Path         # 78MB - ML features, used by node_ai_repl
    code_kg: Path         # 1.8MB - Structural, used for node2vec

    # Support databases
    error_db: Path        # Error logging
    doc_embeddings: Path  # Document embeddings for RAG

    def __post_init__(self):
        """Validate paths exist."""
        for name in ['unified_master', 'node_ai', 'code_kg']:
            path = getattr(self, name)
            if not path.exists():
                # Warn but don't fail - database might be created later
                import warnings
                warnings.warn(f"Database not found: {path}")


def get_kg_paths() -> KGPaths:
    """
    Get KG paths with environment variable overrides.

    Environment variables:
        NLKE_KG_ROOT: Override base KG directory
        NLKE_UNIFIED_DB: Override unified-master.db path
        NLKE_NODE_AI_DB: Override node-ai database path
        NLKE_CODE_KG_DB: Override code_kg.db path

    Returns:
        KGPaths with resolved paths
    """
    kg_root_env = os.environ.get("NLKE_KG_ROOT")
    kg_root = Path(kg_root_env if kg_root_env is not None else str(_DEFAULT_KG_ROOT)).expanduser().resolve()
    state_dir_env = os.environ.get("NLKE_STATE_DIR")
    if state_dir_env is not None:
        state_dir = Path(state_dir_env).expanduser().resolve()
    else:
        xdg_state = os.environ.get("XDG_STATE_HOME")
        base_state = Path(xdg_state) if xdg_state is not None else (_safe_home() / ".local" / "state")
        state_dir = (base_state / "node-ai").expanduser().resolve()
    unified_default = kg_root / "unified-complete.db"
    if not unified_default.is_file():
        unified_default = kg_root / "unified-master.db"

    def resolved(name, default):
        return Path(os.environ.get(name, str(default))).expanduser().resolve()

    home_graph = state_dir / "built_kgs" / "Node-AI.db"
    return KGPaths(
        kg_root=kg_root,
        unified_master=resolved("NLKE_UNIFIED_DB", unified_default),
        node_ai=resolved("NLKE_NODE_AI_DB", home_graph if home_graph.is_file() else kg_root / "unified-kg.db"),
        code_kg=resolved("NLKE_CODE_KG_DB", kg_root / "code_kg.db"),
        error_db=resolved("NLKE_ERROR_DB", state_dir / "error.db"),
        doc_embeddings=resolved("NLKE_DOC_EMBEDDINGS_DB", kg_root / "doc_embeddings.db"),
    )


# Singleton instance
KG_PATHS = get_kg_paths()


# Convenience accessors (for backward compatibility)
UNIFIED_MASTER_DB = str(KG_PATHS.unified_master)
NODE_AI_DB = str(KG_PATHS.node_ai)
CODE_KG_DB = str(KG_PATHS.code_kg)


def get_models_dir() -> Path:
    """Resolve local GGUF models directory (env-overridable, Windows/POSIX safe)."""
    env_val = os.environ.get("NLKE_MODELS_DIR")
    if env_val:
        return Path(env_val).expanduser().resolve()
    here = Path(__file__).resolve()
    for candidate in (here.parent.parent / "models", _safe_home() / "models"):
        if candidate.is_dir():
            return candidate.resolve()
    return (_safe_home() / "models").resolve()


def get_miner_results_db() -> Path:
    """Resolve miner_results.db path (prefers env var, then writable state_dir)."""
    env_val = os.environ.get("NLKE_MINER_RESULTS_DB")
    if env_val:
        return Path(env_val).expanduser().resolve()
    from node_ai_runtime import state_dir
    state_candidate = state_dir() / "miner_results.db"
    if state_candidate.is_file():
        return state_candidate
    here = Path(__file__).resolve()
    for candidate in (
        get_kg_paths().kg_root / "miner_results.db",
        here.parent.parent / "graph" / "reasoning-graph" / "systems" / "eco-system" / "extra" / "kgs" / "miner_results.db",
    ):
        if candidate.is_file():
            return candidate.resolve()
    return state_candidate


def get_research_ledger_root() -> Path:
    """Resolve external research-evidence ledger root (env-overridable)."""
    env_val = os.environ.get("NODE_AI_RESEARCH_LEDGER_ROOT")
    if env_val:
        return Path(env_val).expanduser().resolve()
    from node_ai_runtime import state_dir
    return (state_dir() / "research-ledger").resolve()


def get_llama_swap_config() -> Path:
    """Resolve local llama-swap.yaml path (env-overridable, defaults to project root)."""
    env_val = os.environ.get("NODE_AI_LLAMA_SWAP_CONFIG")
    if env_val:
        return Path(env_val).expanduser().resolve()
    return (Path(__file__).resolve().parent / "llama-swap.yaml").resolve()


# =============================================================================
# Generation Thresholds Configuration
# =============================================================================
# These thresholds control when queries bypass LLM processing for instant responses.
# Higher thresholds = more conservative matching = fewer false positives
# Lower thresholds = more aggressive matching = better cost savings

@dataclass(frozen=True)
class GenerationThresholds:
    """
    Configurable thresholds for template and FAQ matching.

    Cost optimization strategy:
    - template_threshold: Match templates for definitional queries (0.80 = +3.5% bypass)
    - faq_threshold: Match FAQ entries for common questions (0.85 = +1% bypass)

    Total LLM bypass rate: ~66.7% of queries with these defaults.
    """
    template_threshold: float = 0.80  # Template confidence threshold
    faq_threshold: float = 0.85       # FAQ confidence threshold
    semantic_min_similarity: float = 0.30  # Minimum semantic similarity for retrieval

    @classmethod
    def from_env(cls) -> 'GenerationThresholds':
        """Create thresholds from environment variables."""
        return cls(
            template_threshold=float(os.environ.get("ECO_TEMPLATE_THRESHOLD", "0.80")),
            faq_threshold=float(os.environ.get("ECO_FAQ_THRESHOLD", "0.85")),
            semantic_min_similarity=float(os.environ.get("ECO_SEMANTIC_MIN", "0.30")),
        )


# Singleton instance
THRESHOLDS = GenerationThresholds.from_env()


# =============================================================================
# Haptic/Visualization Thresholds
# =============================================================================
# These thresholds control when nodes are considered "hubs" for feedback purposes.
# Based on degree distribution analysis of unified-complete.db (2026-01-07):
#   P50 = 46, P90 = 450, P95 = 660, P99 = 1286
# Previous threshold (50) flagged 49% of nodes as hubs - way too many!

@dataclass(frozen=True)
class HapticThresholds:
    """
    Configurable thresholds for hub detection and haptic feedback.

    Based on degree distribution analysis:
    - hub_degree: Minimum degree to be considered a hub (P95 = top 5%)
    - super_hub_degree: Very high connectivity nodes (P99 = top 1%)
    - low_degree: Threshold for "peripheral" nodes

    Environment variables:
    - NLKE_HUB_DEGREE: Override hub threshold
    - NLKE_SUPER_HUB_DEGREE: Override super-hub threshold
    """
    hub_degree: int = 660        # P95 - top 5% of nodes
    super_hub_degree: int = 1286 # P99 - top 1% of nodes
    low_degree: int = 10         # Peripheral/sparse nodes

    @classmethod
    def from_env(cls) -> 'HapticThresholds':
        """Create thresholds from environment variables."""
        return cls(
            hub_degree=int(os.environ.get("NLKE_HUB_DEGREE", "660")),
            super_hub_degree=int(os.environ.get("NLKE_SUPER_HUB_DEGREE", "1286")),
            low_degree=int(os.environ.get("NLKE_LOW_DEGREE", "10")),
        )


# Singleton instance
HAPTIC_THRESHOLDS = HapticThresholds.from_env()


# Database purpose documentation
DATABASE_INFO = {
    "unified-master.db": {
        "purpose": "Cross-domain unified KG (Claude + Gemini patterns)",
        "size": "~3.6MB",
        "tables": ["unified_nodes", "unified_edges", "kg_metadata"],
        "used_by": ["ecosystem.py", "enhanced_query.py", "unified_kg.py"],
        "features": ["FTS search", "Cross-KG bridges", "220D scoring"],
    },
    "unified-kg.db": {
        "purpose": "Node-AI REPL with ML features",
        "size": "~78MB",
        "tables": ["nodes", "edges", "embeddings", "tfidf_index", "umap_coordinates"],
        "used_by": ["node_ai_repl.py"],
        "features": ["Embeddings", "UMAP", "TF-IDF", "Query patterns", "Association rules"],
    },
    "code_kg.db": {
        "purpose": "Structural navigation with node2vec",
        "size": "~1.8MB",
        "tables": ["entities", "document_entities"],
        "used_by": ["session_pipeline.py", "node_ai_adapter.py"],
        "features": ["Node2vec embeddings", "Structural similarity"],
    },
}


if __name__ == "__main__":
    # Print current configuration
    print("=== Knowledge Graph Paths ===")
    print(f"KG Root:         {KG_PATHS.kg_root}")
    print(f"Unified Master:  {KG_PATHS.unified_master} (exists: {KG_PATHS.unified_master.exists()})")
    print(f"Node-AI:         {KG_PATHS.node_ai} (exists: {KG_PATHS.node_ai.exists()})")
    print(f"Code KG:         {KG_PATHS.code_kg} (exists: {KG_PATHS.code_kg.exists()})")
    print(f"Error DB:        {KG_PATHS.error_db} (exists: {KG_PATHS.error_db.exists()})")
    print(f"Doc Embeddings:  {KG_PATHS.doc_embeddings} (exists: {KG_PATHS.doc_embeddings.exists()})")
