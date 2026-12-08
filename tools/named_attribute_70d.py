#!/usr/bin/env python3
"""
named_attribute_70d — 70-dimension interpretable embedder.

Per production-studio KG-RAG plan (locked decision):
    12 structural + 10 role/layer + 14 concept + 8 trust/provenance +
    10 design-intent + 10 benchmark taxonomy + 6 external = 70 dims

Each dimension is rule-based (name/type/description pattern matching) scored
in [0, 1]. Vectors are L2-normalized before persistence.

Runs across ALL 3 production-studio KGs — the schema is deliberately
project-wide so the same 70-d space applies to code/design/docs nodes.

Persistence: table `named_attribute_70d` in miner_results.db, mirroring
the structural_embed_50d + node2vec_embed_128d convention.

    named_attribute_70d(run_id, node_id, vector_json, dominant_dims_json)
"""
from __future__ import annotations
import argparse
import json
import math
import os
import re
import sys
from typing import Dict, List

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from base_miner import BaseMiner, DEFAULT_RESULTS_DB  # noqa: E402
from universal_graph_adapter import UniversalGraphAdapter  # noqa: E402


DIMENSIONS = [
    # ─── Structural (12)
    "is_tool_schema",
    "is_component",
    "is_hook",
    "is_type",
    "is_zod_schema",
    "is_prompt_fragment",
    "is_design_token",
    "is_config",
    "has_side_effect",
    "is_pure_function",
    "is_test",
    "is_migration",
    # ─── Role/layer (10)
    "role_frontend",
    "role_backend",
    "role_worker",
    "role_preview",
    "role_shared_core",
    "layer_ui",
    "layer_api",
    "layer_orchestration",
    "layer_persistence",
    "layer_sandbox",
    # ─── Concept (14)
    "concept_design_intent",
    "concept_verification",
    "concept_repair",
    "concept_immutability",
    "concept_revision",
    "concept_checkpoint",
    "concept_security",
    "concept_csp",
    "concept_auth",
    "concept_prompt_engineering",
    "concept_tool_loop",
    "concept_sandbox",
    "concept_rate_limit",
    "concept_evidence",
    # ─── Trust/provenance (8)
    "source_of_truth",
    "verified_by_test",
    "verified_by_playwright",
    "has_evidence",
    "has_screenshot",
    "immutable",
    "versioned",
    "has_hash",
    # ─── Design-intent (10)
    "color_role",
    "typography_role",
    "spacing_role",
    "motion_role",
    "component_pattern",
    "accessibility_flag",
    "csp_constraint",
    "viewport_target",
    "ui_density",
    "palette_family",
    # ─── Benchmark taxonomy (10)
    "domain_hospitality",
    "domain_architecture",
    "domain_booking",
    "domain_dashboard",
    "domain_productivity",
    "domain_game",
    "flow_type_booking",
    "flow_type_dashboard",
    "flow_type_gallery",
    "flow_type_form_wizard",
    # ─── External (6)
    "uses_gemini",
    "uses_e2b",
    "uses_playwright",
    "uses_fastify",
    "uses_codemirror",
    "uses_zod",
]

assert len(DIMENSIONS) == 70, f"Expected 70 dims, got {len(DIMENSIONS)}"
DIM_INDEX = {name: i for i, name in enumerate(DIMENSIONS)}


# ── Scoring rules ──────────────────────────────────────────────────────────
# Each rule returns a score in [0, 1] for the given dimension.
# Rules operate on node dict: {id, name, type, description}.

def _contains_any(text: str, needles: List[str]) -> float:
    """Return 1.0 if any needle in text, 0.0 otherwise."""
    t = text.lower()
    return 1.0 if any(n.lower() in t for n in needles) else 0.0


def score_node(node: Dict) -> List[float]:
    """Return a 70-vector for a single node."""
    vec = [0.0] * 70
    nid = node.get("id", "") or ""
    name = node.get("name", "") or ""
    ntype = node.get("type", "") or ""
    desc = node.get("description", "") or ""
    all_text = f"{nid} {name} {ntype} {desc}".lower()

    # ─── Structural (0-11)
    if ntype == "tool" or nid.startswith("tool:"):
        vec[DIM_INDEX["is_tool_schema"]] = 1.0
    if ntype == "component":
        vec[DIM_INDEX["is_component"]] = 1.0
    if ntype == "hook" or re.search(r"\buse[A-Z]", name):
        vec[DIM_INDEX["is_hook"]] = 1.0
    if ntype in {"type_alias", "interface", "enum"}:
        vec[DIM_INDEX["is_type"]] = 1.0
    if ntype == "zod_schema" or "zod_" in ntype.lower() or "zod_" in nid:
        vec[DIM_INDEX["is_zod_schema"]] = 1.0
    if ntype in {"prompt_section", "prompt_version"}:
        vec[DIM_INDEX["is_prompt_fragment"]] = 1.0
    if ntype == "design_token":
        vec[DIM_INDEX["is_design_token"]] = 1.0
    if "config" in all_text or ntype == "config":
        vec[DIM_INDEX["is_config"]] = 0.7
    if _contains_any(all_text, ["mutation", "writes", "side effect", "commits", "persist"]):
        vec[DIM_INDEX["has_side_effect"]] = 0.6
    if ntype == "function" and vec[DIM_INDEX["has_side_effect"]] < 0.3:
        vec[DIM_INDEX["is_pure_function"]] = 0.5
    if ntype == "test" or "test" in nid.split(":")[0]:
        vec[DIM_INDEX["is_test"]] = 1.0
    if "migration" in all_text or ntype == "sql_table":
        vec[DIM_INDEX["is_migration"]] = 0.5

    # ─── Role/layer (12-21)
    if "apps/studio" in all_text or "components" in all_text:
        vec[DIM_INDEX["role_frontend"]] = 1.0
        vec[DIM_INDEX["layer_ui"]] = 1.0
    if "apps/api" in all_text or "fastify" in all_text or ntype == "api_route":
        vec[DIM_INDEX["role_backend"]] = 1.0
        vec[DIM_INDEX["layer_api"]] = 1.0
    if "apps/worker" in all_text:
        vec[DIM_INDEX["role_worker"]] = 1.0
        vec[DIM_INDEX["layer_orchestration"]] = 1.0
    if "apps/preview" in all_text:
        vec[DIM_INDEX["role_preview"]] = 1.0
    if "packages/core" in all_text:
        vec[DIM_INDEX["role_shared_core"]] = 1.0
    if "store.ts" in all_text or ntype in {"sql_table", "sql_column"}:
        vec[DIM_INDEX["layer_persistence"]] = 1.0
    if _contains_any(all_text, ["e2b", "sandbox"]):
        vec[DIM_INDEX["layer_sandbox"]] = 1.0

    # ─── Concept (22-35)
    if _contains_any(all_text, ["direction", "typography", "composition", "color", "design"]):
        vec[DIM_INDEX["concept_design_intent"]] = 0.7
    if _contains_any(all_text, ["verify", "verification", "playwright", "screenshot"]):
        vec[DIM_INDEX["concept_verification"]] = 0.8
    if _contains_any(all_text, ["repair", "auto-repair", "critique"]):
        vec[DIM_INDEX["concept_repair"]] = 0.7
    if _contains_any(all_text, ["immutab", "immutable"]):
        vec[DIM_INDEX["concept_immutability"]] = 1.0
    if _contains_any(all_text, ["revision"]):
        vec[DIM_INDEX["concept_revision"]] = 0.9
    if _contains_any(all_text, ["checkpoint"]):
        vec[DIM_INDEX["concept_checkpoint"]] = 0.9
    if _contains_any(all_text, ["security", "auth", "csrf", "csp", "cookie", "safety"]):
        vec[DIM_INDEX["concept_security"]] = 0.7
    if _contains_any(all_text, ["csp", "content-security-policy"]):
        vec[DIM_INDEX["concept_csp"]] = 1.0
    if _contains_any(all_text, ["auth", "login", "session", "cookie", "password"]):
        vec[DIM_INDEX["concept_auth"]] = 0.7
    if ntype in {"prompt_section", "prompt_version"} or "prompt" in all_text:
        vec[DIM_INDEX["concept_prompt_engineering"]] = 0.7
    if _contains_any(all_text, ["tool loop", "tool-loop", "worker.ts"]):
        vec[DIM_INDEX["concept_tool_loop"]] = 0.8
    if _contains_any(all_text, ["sandbox", "e2b"]):
        vec[DIM_INDEX["concept_sandbox"]] = 0.7
    if _contains_any(all_text, ["rate limit", "rate_limit", "rate-limit"]):
        vec[DIM_INDEX["concept_rate_limit"]] = 1.0
    if _contains_any(all_text, ["evidence", "provenance", "cited"]):
        vec[DIM_INDEX["concept_evidence"]] = 0.7

    # ─── Trust/provenance (36-43)
    if ntype in {"tool", "sql_table", "prompt_section", "benchmark_brief"}:
        vec[DIM_INDEX["source_of_truth"]] = 0.5
    if ntype == "test" or "exercises" in desc:
        vec[DIM_INDEX["verified_by_test"]] = 0.7
    if "playwright" in all_text:
        vec[DIM_INDEX["verified_by_playwright"]] = 1.0
    if _contains_any(all_text, ["evidence"]):
        vec[DIM_INDEX["has_evidence"]] = 0.7
    if _contains_any(all_text, ["screenshot"]):
        vec[DIM_INDEX["has_screenshot"]] = 0.9
    if _contains_any(all_text, ["immutab"]):
        vec[DIM_INDEX["immutable"]] = 1.0
    if _contains_any(all_text, ["version", "versioned", "promptversion"]):
        vec[DIM_INDEX["versioned"]] = 0.7
    if _contains_any(all_text, ["hash"]):
        vec[DIM_INDEX["has_hash"]] = 0.9

    # ─── Design-intent (44-53)
    if ntype == "design_token" and "role=" in desc:
        vec[DIM_INDEX["color_role"]] = 1.0 if "type=color" in desc else 0.0
        vec[DIM_INDEX["typography_role"]] = 1.0 if "type=typography" in desc else 0.0
        vec[DIM_INDEX["spacing_role"]] = 1.0 if "type=spacing" in desc else 0.0
        vec[DIM_INDEX["motion_role"]] = 1.0 if "type=motion" in desc else 0.0
    if _contains_any(all_text, ["component", "card", "list", "form"]):
        vec[DIM_INDEX["component_pattern"]] = 0.4
    if _contains_any(all_text, ["accessibility", "aria", "keyboard", "focus", "reduced-motion", "reduced motion"]):
        vec[DIM_INDEX["accessibility_flag"]] = 0.8
    if _contains_any(all_text, ["csp"]):
        vec[DIM_INDEX["csp_constraint"]] = 0.9
    if _contains_any(all_text, ["390", "768", "1440", "viewport", "responsive"]):
        vec[DIM_INDEX["viewport_target"]] = 0.7
    if _contains_any(all_text, ["dense", "sparse", "compact"]):
        vec[DIM_INDEX["ui_density"]] = 0.4
    if _contains_any(all_text, ["palette", "theme"]):
        vec[DIM_INDEX["palette_family"]] = 0.6

    # ─── Benchmark taxonomy (54-63)
    for genre in ("hospitality", "architecture", "booking", "dashboard", "productivity", "game"):
        if genre in all_text:
            vec[DIM_INDEX[f"domain_{genre}"]] = 1.0
    for flow_type in ("booking", "dashboard", "gallery", "form_wizard"):
        if flow_type in all_text or flow_type.replace("_", " ") in all_text:
            key = f"flow_type_{flow_type}"
            if key in DIM_INDEX:
                vec[DIM_INDEX[key]] = 0.5

    # ─── External (64-69)
    if _contains_any(all_text, ["gemini", "@google/genai"]):
        vec[DIM_INDEX["uses_gemini"]] = 1.0
    if _contains_any(all_text, ["e2b"]):
        vec[DIM_INDEX["uses_e2b"]] = 1.0
    if _contains_any(all_text, ["playwright"]):
        vec[DIM_INDEX["uses_playwright"]] = 1.0
    if _contains_any(all_text, ["fastify"]):
        vec[DIM_INDEX["uses_fastify"]] = 1.0
    if _contains_any(all_text, ["codemirror"]):
        vec[DIM_INDEX["uses_codemirror"]] = 1.0
    if _contains_any(all_text, ["zod"]):
        vec[DIM_INDEX["uses_zod"]] = 1.0

    return vec


def l2_normalize(vec: List[float]) -> List[float]:
    n = math.sqrt(sum(x * x for x in vec))
    if n == 0.0:
        return vec
    return [x / n for x in vec]


class NamedAttribute70dMiner(BaseMiner):
    MINER_NAME = "named_attribute_70d"

    def detail_ddl(self) -> List[str]:
        return [
            """CREATE TABLE IF NOT EXISTS named_attribute_70d (
                run_id TEXT NOT NULL,
                node_id TEXT NOT NULL,
                node_name TEXT,
                node_type TEXT,
                vector_json TEXT,
                dominant_dims_json TEXT,
                nonzero_count INTEGER,
                PRIMARY KEY (run_id, node_id)
            )"""
        ]

    def run(self) -> Dict:
        import time
        t0 = time.time()
        nodes = self.adapter.load_nodes()
        n = len(nodes)
        self.register_run(node_count=n, edge_count=0)

        cur = self.results.cursor()
        signal_starved = 0
        for node in nodes:
            vec = score_node(node)
            nonzero = sum(1 for x in vec if x > 0.0)
            if nonzero == 0:
                signal_starved += 1
            dominant = sorted(
                [(DIMENSIONS[i], float(vec[i])) for i in range(70) if vec[i] > 0.0],
                key=lambda x: -x[1],
            )[:5]
            vec = l2_normalize(vec)
            cur.execute(
                "INSERT OR REPLACE INTO named_attribute_70d "
                "(run_id, node_id, node_name, node_type, vector_json, dominant_dims_json, nonzero_count) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    self.run_id,
                    node["id"],
                    str(node.get("name", "")),
                    str(node.get("type", "")),
                    json.dumps([float(x) for x in vec]),
                    json.dumps(dominant),
                    nonzero,
                ),
            )
        self.results.commit()

        summary = {
            "nodes": n,
            "signal_starved_count": signal_starved,
            "signal_starved_pct": round(signal_starved / max(n, 1) * 100, 2),
            "dims": 70,
            "duration_s": round(time.time() - t0, 3),
        }
        self.finalize(summary)
        return summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kg", required=True)
    ap.add_argument("--results-db", default=DEFAULT_RESULTS_DB)
    args = ap.parse_args()
    m = NamedAttribute70dMiner(args.kg, args.results_db)
    try:
        summary = m.run()
        print(json.dumps(summary, indent=2))
    finally:
        m.close()


if __name__ == "__main__":
    main()
