#!/usr/bin/env python3
"""
SemanticDimensionMiner — persist Layer 3 (~57 named interpretable dims) per node.

Ports the heuristic scoring rules from kg_ingestion_tool.py.score_base_dimensions
+ score_generative_dimensions, applied to every node in every graph-adapted KG.

Output: one wide row per node with 50 base dims + 6 generative dims + 1 project flag.

Fast (microseconds per node), free (no API calls, no model loads), deterministic.
"""
from __future__ import annotations
import os, sys, json, time, sqlite3
from typing import List, Dict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from base_miner import BaseMiner, DEFAULT_RESULTS_DB  # noqa: E402


# =========================================================================
# Dimension name registry — ordered, must match _score_base_dims output
# =========================================================================
BASE_DIM_NAMES = [
    # Performance & Cost (8)
    "cost_optimization", "latency_sensitivity", "latency_tolerance", "throughput_capacity",
    "caching_benefit", "token_efficiency", "scalability", "resource_intensity",
    # Complexity & Effort (6)
    "implementation_complexity", "learning_curve", "orchestration_depth",
    "state_management_needs", "domain_expertise_required", "error_handling_complexity",
    # Interaction Patterns (7)
    "user_interaction_level", "async_capability", "multi_turn_potential",
    "context_persistence", "streaming_benefit", "human_in_loop_dependency",
    "feedback_loop_potential",
    # Data Characteristics (6)
    "input_data_volume", "output_format_strictness", "multimodal_requirement",
    "structured_data_handling", "context_window_utilization", "temporal_sensitivity",
    # API Capabilities (8)
    "tool_use_intensity", "extended_thinking_benefit", "reasoning_depth_required",
    "vision_capability_usage", "prompt_caching_effectiveness", "batch_api_suitability",
    "model_selection_sensitivity", "citation_grounding_need",
    # Problem Domains (7)
    "code_operations", "content_creation", "data_extraction_analysis",
    "conversational_ai", "task_specialization", "rag_dependency",
    "external_data_dependency",
    # Architectural Patterns (5)
    "parallelization_potential", "task_complexity", "reliability_requirements",
    "repeatability_consistency", "modularity_composability",
    # NLKE Meta (3)
    "meta_learning_contribution", "knowledge_graph_enrichment",
    "recursive_improvement_potential",
]
assert len(BASE_DIM_NAMES) == 50, f"expected 50 base dims, got {len(BASE_DIM_NAMES)}"

GEN_DIM_NAMES = [
    "generative_template_potential", "self_improvement_capability",
    "knowledge_amplification_factor", "integration_pattern_strength",
    "cross_domain_transfer_ability", "emergence_cultivation_potential",
]
assert len(GEN_DIM_NAMES) == 6

PROJECT_DIM_NAME = "project_synthesis_rules"

ALL_DIM_NAMES = BASE_DIM_NAMES + GEN_DIM_NAMES + [PROJECT_DIM_NAME]


def _score_base_dims(name: str, ntype: str, description: str) -> List[float]:
    """Ported from kg_ingestion_tool.score_base_dimensions.

    Returns 50 floats in [0, 1] — one per base dimension, in BASE_DIM_NAMES order.
    """
    comp_name = (name or "").lower()
    comp_type = (ntype or "").lower()
    description = (description or "").lower()
    s = []
    # Performance & Cost (8)
    s.append(0.9 if any(x in comp_name for x in ["cache", "batch", "optim"]) else 0.3)  # cost_optimization
    s.append(0.2 if "batch" in comp_name or comp_type == "executable_tool" else 0.7)   # latency_sensitivity
    s.append(0.8 if "batch" in comp_name else 0.3)                                       # latency_tolerance
    s.append(0.8 if "batch" in comp_name or "analyzer" in comp_name else 0.4)            # throughput_capacity
    s.append(0.9 if "cache" in comp_name else 0.3)                                       # caching_benefit
    s.append(0.8 if any(x in comp_name for x in ["optim", "effic"]) else 0.5)            # token_efficiency
    s.append(0.9 if "batch" in comp_name or comp_type == "system" else 0.5)              # scalability
    s.append(0.7 if any(x in comp_name for x in ["thinking", "extended", "complex"]) else 0.4)  # resource_intensity
    # Complexity & Effort (6)
    s.append(0.8 if "orchestr" in comp_name or comp_type == "system" else 0.4)           # implementation_complexity
    s.append(0.7 if any(x in comp_name for x in ["orchestr", "agent", "workflow"]) else 0.3)  # learning_curve
    s.append(0.9 if "orchestr" in comp_name or "agent" in comp_name else 0.2)            # orchestration_depth
    s.append(0.7 if "orchestr" in comp_name or "workflow" in comp_name else 0.3)         # state_management_needs
    s.append(0.8 if comp_type == "system" else 0.4)                                       # domain_expertise_required
    s.append(0.7 if "agent" in comp_name or "orchestr" in comp_name else 0.3)             # error_handling_complexity
    # Interaction Patterns (7)
    s.append(0.8 if "interact" in comp_name or "interview" in comp_name else 0.2)         # user_interaction_level
    s.append(0.9 if "batch" in comp_name else 0.3)                                        # async_capability
    s.append(0.8 if "agent" in comp_name or "interview" in comp_name else 0.2)            # multi_turn_potential
    s.append(0.8 if "context" in comp_name or "agent" in comp_name else 0.3)              # context_persistence
    s.append(0.7 if "stream" in comp_name else 0.2)                                        # streaming_benefit
    s.append(0.8 if "interview" in comp_name or "validator" in comp_name else 0.2)         # human_in_loop_dependency
    s.append(0.8 if "optim" in comp_name or "agent" in comp_name else 0.4)                 # feedback_loop_potential
    # Data Characteristics (6)
    s.append(0.8 if any(x in comp_name for x in ["parser", "document", "analyzer"]) else 0.3)  # input_data_volume
    s.append(0.9 if "generator" in comp_name or "parser" in comp_name else 0.3)           # output_format_strictness
    s.append(0.1)                                                                          # multimodal_requirement
    s.append(0.8 if "parser" in comp_name or "validator" in comp_name else 0.3)            # structured_data_handling
    s.append(0.7 if "context" in comp_name or "document" in comp_name else 0.3)            # context_window_utilization
    s.append(0.2)                                                                          # temporal_sensitivity
    # API Capabilities (8)
    s.append(0.9 if "tool" in comp_name or "agent" in comp_name else 0.2)                  # tool_use_intensity
    s.append(0.9 if "thinking" in comp_name or "complex" in comp_name else 0.3)            # extended_thinking_benefit
    s.append(0.8 if any(x in comp_name for x in ["analyzer", "validator", "thinking"]) else 0.4)  # reasoning_depth_required
    s.append(0.1)                                                                          # vision_capability_usage
    s.append(0.9 if "cache" in comp_name else 0.4)                                         # prompt_caching_effectiveness
    s.append(0.9 if "batch" in comp_name else 0.3)                                         # batch_api_suitability
    s.append(0.6)                                                                          # model_selection_sensitivity
    s.append(0.3)                                                                          # citation_grounding_need
    # Problem Domains (7)
    s.append(0.9 if any(x in comp_name for x in ["code", "review", "refactor", "tdd"]) else 0.2)  # code_operations
    s.append(0.7 if "generator" in comp_name else 0.2)                                     # content_creation
    s.append(0.8 if any(x in comp_name for x in ["parser", "extract", "analyzer"]) else 0.3)  # data_extraction_analysis
    s.append(0.7 if "interview" in comp_name or "agent" in comp_name else 0.2)             # conversational_ai
    s.append(0.8 if comp_type == "system" else 0.5)                                        # task_specialization
    s.append(0.3)                                                                          # rag_dependency
    s.append(0.4)                                                                          # external_data_dependency
    # Architectural Patterns (5)
    s.append(0.8 if "batch" in comp_name else 0.4)                                         # parallelization_potential
    s.append(0.7 if "orchestr" in comp_name or comp_type == "system" else 0.4)             # task_complexity
    s.append(0.7 if "validator" in comp_name or "production" in description else 0.4)      # reliability_requirements
    s.append(0.8 if any(x in comp_name for x in ["validator", "classifier", "parser"]) else 0.4)  # repeatability_consistency
    s.append(0.9 if comp_type == "system" or "orchestr" in comp_name else 0.5)             # modularity_composability
    # NLKE Meta-Dimensions (3)
    s.append(0.8 if any(x in comp_name for x in ["pattern", "analyzer", "discovery"]) else 0.4)  # meta_learning_contribution
    s.append(0.7 if "kg" in comp_name or "knowledge" in comp_name else 0.3)                 # knowledge_graph_enrichment
    s.append(0.7 if "optim" in comp_name or "self" in comp_name else 0.3)                   # recursive_improvement_potential
    return s


def _score_generative_dims(name: str, ntype: str, description: str) -> List[float]:
    """Ported from kg_ingestion_tool.score_generative_dimensions. Returns 6 floats."""
    comp_name = (name or "").lower()
    comp_type = (ntype or "").lower()
    description = (description or "").lower()
    s = []
    # 1. generative_template_potential
    if "generator" in comp_name or "template" in comp_name: s.append(0.95)
    elif comp_type == "system" or "pattern" in comp_name: s.append(0.85)
    elif any(x in comp_name for x in ["orchestr", "workflow"]): s.append(0.75)
    else: s.append(0.5)
    # 2. self_improvement_capability
    if "optim" in comp_name or "self" in comp_name: s.append(0.9)
    elif "learning" in description or "recursive" in description: s.append(0.8)
    elif "analyzer" in comp_name: s.append(0.6)
    else: s.append(0.3)
    # 3. knowledge_amplification_factor
    if "thinking" in comp_name or "meta" in comp_name: s.append(0.9)
    elif any(x in comp_name for x in ["pattern", "discovery", "analyzer"]): s.append(0.8)
    elif "kg" in comp_name or "knowledge" in comp_name: s.append(0.7)
    else: s.append(0.4)
    # 4. integration_pattern_strength
    if "orchestr" in comp_name or "workflow" in comp_name: s.append(0.9)
    elif "agent" in comp_name or comp_type == "system": s.append(0.8)
    elif "tool" in comp_type: s.append(0.6)
    else: s.append(0.4)
    # 5. cross_domain_transfer_ability
    if comp_type == "system" or "pattern" in comp_name: s.append(0.8)
    elif "meta" in comp_name or "universal" in comp_name: s.append(0.9)
    elif "analyzer" in comp_name: s.append(0.7)
    else: s.append(0.4)
    # 6. emergence_cultivation_potential
    if "orchestr" in comp_name or "agent" in comp_name: s.append(0.85)
    elif "workflow" in comp_name or "interview" in comp_name: s.append(0.75)
    elif "validator" in comp_name: s.append(0.6)
    else: s.append(0.3)
    return s


class SemanticDimensionMiner(BaseMiner):
    MINER_NAME = "semantic_dimension"

    def detail_ddl(self) -> List[str]:
        # Wide-schema table: 50 base + 6 generative + 1 project = 57 dim columns
        # + run_id + node_id + node_name = 60 cols total
        dim_cols = ",\n                ".join(f"{d} REAL" for d in ALL_DIM_NAMES)
        return [
            f"""CREATE TABLE IF NOT EXISTS semantic_node_dims (
                run_id TEXT NOT NULL,
                node_id TEXT NOT NULL,
                node_name TEXT,
                node_type TEXT,
                {dim_cols},
                PRIMARY KEY (run_id, node_id)
            )""",
            """CREATE INDEX IF NOT EXISTS idx_semdim_cost
                ON semantic_node_dims(run_id, cost_optimization DESC)""",
            """CREATE INDEX IF NOT EXISTS idx_semdim_cache
                ON semantic_node_dims(run_id, prompt_caching_effectiveness DESC)""",
            """CREATE INDEX IF NOT EXISTS idx_semdim_orch
                ON semantic_node_dims(run_id, orchestration_depth DESC)""",
        ]

    def run(self) -> Dict:
        nodes = self.adapter.load_nodes()
        if not nodes:
            self.register_run(0, 0)
            summary = {"error": "empty KG"}
            self.finalize(summary)
            return summary

        self.register_run(len(nodes), 0)

        # Column order: run_id, node_id, node_name, node_type + 57 dim columns
        cols_sql = "run_id, node_id, node_name, node_type, " + ", ".join(ALL_DIM_NAMES)
        placeholders = ", ".join(["?"] * (4 + len(ALL_DIM_NAMES)))
        insert_sql = f"INSERT OR REPLACE INTO semantic_node_dims ({cols_sql}) VALUES ({placeholders})"

        cur = self.results.cursor()
        rows_to_insert = []
        dim_sums = [0.0] * len(ALL_DIM_NAMES)
        dim_maxes = [(0.0, "", "")] * len(ALL_DIM_NAMES)  # (score, node_id, node_name)

        for n in nodes:
            nid = str(n["id"])
            name = str(n.get("name") or nid)
            ntype = str(n.get("type") or "unknown")
            desc = ""  # adapter doesn't currently load description — future upgrade

            base = _score_base_dims(name, ntype, desc)
            gen = _score_generative_dims(name, ntype, desc)
            proj = 1.0 if "synthesis" in name.lower() or "synthesis" in ntype.lower() else 0.0
            all_scores = base + gen + [proj]

            rows_to_insert.append((self.run_id, nid, name, ntype, *all_scores))

            # Track sums + argmax for summary
            for i, sc in enumerate(all_scores):
                dim_sums[i] += sc
                if sc > dim_maxes[i][0]:
                    dim_maxes[i] = (sc, nid, name)

        cur.executemany(insert_sql, rows_to_insert)
        self.results.commit()

        # Summary — average per dim + top-scored node per dim
        n_total = len(nodes)
        dim_stats = []
        for i, dim in enumerate(ALL_DIM_NAMES):
            avg = dim_sums[i] / n_total
            max_score, max_nid, max_name = dim_maxes[i]
            dim_stats.append({"dim": dim, "avg": round(avg, 3), "max": max_score, "max_node": max_name[:40]})

        # Top-3 dims with highest average (dominant capabilities of this KG)
        top_dims = sorted(dim_stats, key=lambda x: -x["avg"])[:5]
        bottom_dims = sorted(dim_stats, key=lambda x: x["avg"])[:5]

        summary = {
            "node_count": n_total,
            "dims_persisted": len(ALL_DIM_NAMES),
            "schema": self.adapter.schema.get("schema_name"),
            "top_5_dims_by_avg": top_dims,
            "bottom_5_dims_by_avg": bottom_dims,
            "duration_s": round(time.time() - self.started_at, 3),
        }
        self.finalize(summary)
        return summary


def mine_all(kgs_dir: str = "/root/reasoning-graph/systems/eco-system/extra/kgs",
             results_db: str = DEFAULT_RESULTS_DB) -> List[Dict]:
    reports = []
    for f in sorted(os.listdir(kgs_dir)):
        if not f.endswith(".db"): continue
        if any(x in f for x in [".backup", ".bak", ".pre-copy"]): continue
        if f == "miner_results.db": continue
        path = os.path.join(kgs_dir, f)
        try:
            m = SemanticDimensionMiner(path, results_db)
            summary = m.run()
            m.close()
            if not summary.get("error"):
                reports.append({"db": f, **summary})
        except Exception as ex:
            reports.append({"db": f, "error": type(ex).__name__ + ": " + str(ex)[:60]})
    return reports


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("--kg")
    p.add_argument("--all", action="store_true")
    p.add_argument("--results-db", default=DEFAULT_RESULTS_DB)
    args = p.parse_args()
    if args.kg:
        m = SemanticDimensionMiner(args.kg, args.results_db)
        print(json.dumps(m.run(), indent=2, default=str))
        m.close()
    elif args.all:
        for r in mine_all(results_db=args.results_db):
            print(json.dumps(r, indent=2, default=str))
