"""Productive local GGUF + offline-deterministic workflows for Node-AI-V2."""
from .viz_generator import VizSpec, generate_visualization
from .kg_builder import build_kg_from_source
from .frontend_kg_builder import build_frontend_design_kg
from .cross_kg_auditor import discover_cross_kg_bridges, serialize_kg_compact
from .multi_kg_search import build_catalog_fingerprints, search_all_kgs
from .kg_enrichment import distill_session_memory, draft_missing_descriptions
from .productivity import review_code_path, scaffold_project, summarize_target

__all__ = [
    "VizSpec",
    "generate_visualization",
    "build_kg_from_source",
    "discover_cross_kg_bridges",
    "serialize_kg_compact",
    "build_catalog_fingerprints",
    "search_all_kgs",
    "draft_missing_descriptions",
    "distill_session_memory",
    "summarize_target",
    "scaffold_project",
    "review_code_path",
]
