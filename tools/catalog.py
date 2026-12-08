"""Categorized catalog of Node-AI-V2 standalone tools, miners, analyzers, and pipelines.

Keeps all flat script paths inside `tools/` intact so existing intra-tool imports
never break, while providing a single discoverable registry for both the CLI
(`node-ai tools`) and the interactive REPL (`mine`, `analyze`, `tools`).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

TOOLS_DIR = Path(__file__).resolve().parent


@dataclass(frozen=True)
class ToolEntry:
    id: str
    script: str
    category: str
    summary: str
    miner_class: Optional[str] = None
    core_miner: bool = False

    @property
    def path(self) -> Path:
        return TOOLS_DIR / self.script

    @property
    def exists(self) -> bool:
        return self.path.is_file()

    def to_dict(self) -> Dict[str, object]:
        data = asdict(self)
        data["exists"] = self.exists
        return data


MINERS: Tuple[ToolEntry, ...] = (
    ToolEntry("topology", "topology_miner.py", "miners", "12-D structural metrics (PageRank, gravity wells, bridges)", "TopologyMiner", core_miner=True),
    ToolEntry("community", "community_miner.py", "miners", "Louvain community partitions and inter-cluster bridges", "CommunityMiner", core_miner=True),
    ToolEntry("anomaly", "anomaly_miner.py", "miners", "KG health & structural anomaly diagnostics", "AnomalyMiner", core_miner=True),
    ToolEntry("fts_topic", "fts_topic_miner.py", "miners", "TF-IDF + co-occurrence topic mining over FTS5", "FTSTopicMiner", core_miner=True),
    ToolEntry("structural_embed", "structural_embedding_miner.py", "miners", "50-D structural contextual node embeddings", "StructuralEmbeddingMiner", core_miner=False),
    ToolEntry("node2vec", "node2vec_embedding_miner.py", "miners", "128-D random-walk neighborhood embeddings", "Node2VecEmbeddingMiner", core_miner=False),
    ToolEntry("motif", "graph_motif_miner.py", "miners", "Small-subgraph motif & triangle pattern discovery", "GraphMotifMiner", core_miner=False),
    ToolEntry("semantic_dim", "semantic_dimension_miner.py", "miners", "57 named interpretable semantic dimensions per node", "SemanticDimensionMiner", core_miner=False),
    ToolEntry("embedding_cluster", "embedding_cluster_miner.py", "miners", "Cluster, outlier & near-duplicate discovery over embeddings", "EmbeddingClusterMiner", core_miner=False),
    ToolEntry("bridge", "cross_kg_bridge_miner.py", "miners", "Cross-KG federation bridge node discovery", "CrossKGBridgeMiner", core_miner=False),
    ToolEntry("code_structure", "code_structure_miner.py", "miners", "Code KG structural call/dependency miner", "CodeStructureMiner", core_miner=False),
    ToolEntry("session_entity", "session_entity_miner.py", "miners", "Session-window entity co-occurrence & lifecycle miner", "SessionEntityMiner", core_miner=False),
    ToolEntry("usage_pattern", "usage_pattern_miner.py", "miners", "Interaction-history usage pattern miner", "UsagePatternMiner", core_miner=False),
)

ANALYZERS: Tuple[ToolEntry, ...] = (
    ToolEntry("cost", "cost_analyzer.py", "analyzers", "Analyze API cost optimization opportunities"),
    ToolEntry("thinking-budget", "thinking_budget_optimizer.py", "analyzers", "Optimize extended-thinking token budgets by complexity"),
    ToolEntry("thinking-quality", "thinking_quality_validator.py", "analyzers", "Evaluate reasoning output quality & accuracy"),
    ToolEntry("thinking-roi", "thinking_roi_estimator.py", "analyzers", "Estimate ROI of reasoning depth vs. latency/cost"),
    ToolEntry("task-classify", "task_classifier.py", "analyzers", "Classify task complexity to recommend reasoning effort"),
    ToolEntry("cache-roi", "cache_roi_calculator.py", "analyzers", "Calculate prompt caching savings & breakeven points"),
    ToolEntry("batch-opt", "batch_optimizer.py", "analyzers", "Optimize Batch API grouping & cost reduction"),
    ToolEntry("workflow", "workflow_analyzer.py", "analyzers", "Analyze multi-step workflow bottlenecks"),
    ToolEntry("agent-patterns", "agent_pattern_analyzer.py", "analyzers", "Analyze agent architecture patterns"),
    ToolEntry("composition-validate", "composition_validator.py", "analyzers", "Validate composed agent graphs against constraints"),
    ToolEntry("code-review", "code_review_generator.py", "analyzers", "Automated structured code reviewer"),
    ToolEntry("refactor", "refactoring_analyzer.py", "analyzers", "Code complexity & refactoring recommendation engine"),
    ToolEntry("tdd", "tdd_assistant.py", "analyzers", "Automated TDD test-scaffolding assistant"),
    ToolEntry("docs-audit", "documentation_auditor.py", "analyzers", "Audit documentation coverage and drift"),
    ToolEntry("ingest", "kg_ingestion_tool.py", "ingestion", "Ingest Markdown/JSON/code into SQLite KGs"),
)

RETRIEVAL_AND_VIZ: Tuple[ToolEntry, ...] = (
    ToolEntry("miner-retriever", "miner_retriever.py", "retrieval", "5-leg weighted RRF hybrid retriever (BM25+dense+node2vec+topology+rerank)"),
    ToolEntry("rag-answer", "rag_answer.py", "retrieval", "Streaming local RAG generator on top of MinerRetriever"),
    ToolEntry("atlas-context", "atlas_context.py", "retrieval", "Freshness-checked, token-budgeted project Atlas context packets"),
    ToolEntry("ascii-viz", "ascii_graph_viz.py", "viz", "Zero-dependency terminal ASCII graph visualizer"),
    ToolEntry("textual-viewer", "textual_viewer.py", "viz", "Interactive Textual TUI viewer for query results"),
    ToolEntry("kdtree-index", "kdtree_spatial_index.py", "embedders", "KD-Tree nearest-neighbor spatial index for KG embeddings"),
    ToolEntry("named-70d", "named_attribute_70d.py", "embedders", "70-D interpretable attribute embedder"),
    ToolEntry("tool-24d", "tool_signature_embed_24d.py", "embedders", "24-D tool-signature embedder"),
    ToolEntry("design-16d", "design_token_embed_16d.py", "embedders", "16-D UI design-token embedder"),
    ToolEntry("codex-build", "codex_db_build.py", "codex", "Deterministic codex.db SQLite builder"),
    ToolEntry("codex-eval", "codex_db_evaluate.py", "codex", "Blind Codex retrieval quality evaluator"),
    ToolEntry("codex-perf", "codex_db_performance_gate.py", "codex", "Codex retrieval performance gate"),
    ToolEntry("codex-drift", "codex_help_drift.py", "codex", "Lossless CLI help capture drift detector"),
    ToolEntry("checked-patch", "checked_patch.py", "gates", "Hash-bound Git patch verifier"),
    ToolEntry("router-eval", "router_evaluate.py", "gates", "Offline command-router accuracy evaluation harness"),
)

ALL_TOOLS: Tuple[ToolEntry, ...] = MINERS + ANALYZERS + RETRIEVAL_AND_VIZ


def get_tool(tool_id: str) -> Optional[ToolEntry]:
    target = tool_id.strip().lower()
    for entry in ALL_TOOLS:
        if entry.id == target:
            return entry
    return None


def get_miner(miner_id: str) -> Optional[ToolEntry]:
    target = miner_id.strip().lower()
    for entry in MINERS:
        if entry.id == target:
            return entry
    return None


def list_by_category(category: Optional[str] = None) -> List[ToolEntry]:
    if not category:
        return list(ALL_TOOLS)
    cat = category.strip().lower()
    return [entry for entry in ALL_TOOLS if entry.category == cat]


def categories() -> Tuple[str, ...]:
    seen: List[str] = []
    for entry in ALL_TOOLS:
        if entry.category not in seen:
            seen.append(entry.category)
    return tuple(seen)


def catalog_summary() -> Dict[str, object]:
    """Return JSON-serializable catalog summary for CLI/workspace inspection."""
    return {
        "schema_version": "node-ai-tools-catalog-v1",
        "tools_dir": str(TOOLS_DIR),
        "total_cataloged": len(ALL_TOOLS),
        "total_scripts_on_disk": len(list(TOOLS_DIR.glob("*.py"))),
        "categories": {
            cat: [item.to_dict() for item in list_by_category(cat)]
            for cat in categories()
        },
    }
