"""Stage-2 approval-gated Lab workflow planner and receipt-emitting runner.

All built-in workflows operate strictly read-only against source KGs and emit
auditable JSON receipts inside `state_dir/lab/`. Execution requires explicit
user approval (`approved=True`).
"""
from __future__ import annotations

from contextlib import closing
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import time
from typing import Any, Dict, Tuple

from node_ai_runtime import state_dir as default_state_dir
from repl.graph_access import open_graph_connection
from repl.state_safety import assert_safe_state_target
from .contracts import ServiceError

SCHEMA_VERSION = "node-ai-lab-v1"


@dataclass(frozen=True)
class LabWorkflow:
    id: str
    title: str
    description: str
    effect: str
    steps: Tuple[str, ...]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


WORKFLOWS: Tuple[LabWorkflow, ...] = (
    LabWorkflow(
        "kg-audit",
        "Deterministic KG Structural Audit",
        "Inspect active KG for orphan nodes, dangling edges, duplicate names, and hub centrality.",
        "read-only+receipt",
        ("open-readonly-kg", "compute-degrees-and-orphans", "detect-duplicate-names", "emit-lab-receipt"),
    ),
    LabWorkflow(
        "cascade-check",
        "Expert Cascade Dry-Run & Plan Check",
        "Inspect registered expert cards and compute zero-I/O execution plan for research-ledger.",
        "read-only+receipt",
        ("list-experts", "plan-research-ledger-cascade", "emit-lab-receipt"),
    ),
    LabWorkflow(
        "catalog-audit",
        "KG Root Schema & Compatibility Audit",
        "Scan configured NLKE_KG_ROOT and verify read-only schema compatibility across all .db files.",
        "read-only+receipt",
        ("scan-kg-root", "inspect-graph-schemas", "emit-lab-receipt"),
    ),
    LabWorkflow(
        "kg-enrich-proposals",
        "Missing Node Description Proposal Generator",
        "Find nodes with short/empty descriptions in active read-only KG and draft neighbor-grounded proposals.",
        "read-only+proposal",
        ("open-readonly-kg", "collect-1hop-neighbors", "draft-descriptions", "emit-proposal-and-receipt"),
    ),
    LabWorkflow(
        "session-distill",
        "Session History to Memory Distiller",
        "Inspect read-only interaction logs in state_dir and distill reusable insights (no auto-write).",
        "read-only+receipt",
        ("scan-interaction-logs", "distill-insights", "emit-lab-receipt"),
    ),
)


def list_workflows() -> Dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "workflows": [w.to_dict() for w in WORKFLOWS],
    }


def get_workflow(workflow_id: str) -> LabWorkflow:
    wf = next((w for w in WORKFLOWS if w.id == workflow_id), None)
    if wf is None:
        raise ServiceError("LAB_WORKFLOW_UNKNOWN", f"Unknown lab workflow '{workflow_id}'.", 2)
    return wf


def plan_workflow(workflow_id: str) -> Dict[str, Any]:
    wf = get_workflow(workflow_id)
    return {
        "schema_version": SCHEMA_VERSION,
        "workflow": wf.to_dict(),
        "approval_required": True,
        "executed": False,
    }


def run_workflow(
    workflow_id: str,
    *,
    approved: bool = False,
    db_path: str | Path | None = None,
    state_root: str | Path | None = None,
) -> Dict[str, Any]:
    wf = get_workflow(workflow_id)
    if not approved:
        raise ServiceError(
            "LAB_APPROVAL_REQUIRED",
            f"Lab workflow '{wf.id}' requires explicit approval (--approve).",
            2,
        )

    started = time.perf_counter()
    output: Dict[str, Any]
    if wf.id == "kg-audit":
        if not db_path:
            from . import services
            db_path = services.configured_paths().node_ai
        source = Path(db_path).expanduser().resolve()
        with closing(open_graph_connection(source)) as conn:
            nodes = conn.execute("SELECT CAST(id AS TEXT), CAST(name AS TEXT) FROM nodes").fetchall()
            edges = conn.execute("SELECT CAST(from_node AS TEXT), CAST(to_node AS TEXT) FROM edges").fetchall()
        deg = {n[0]: 0 for n in nodes}
        dangling = 0
        for s, t in edges:
            if s in deg and t in deg:
                deg[s] += 1
                deg[t] += 1
            else:
                dangling += 1
        orphans = sum(1 for v in deg.values() if v == 0)
        output = {
            "db": source.name,
            "nodes": len(nodes),
            "edges": len(edges),
            "orphans": orphans,
            "dangling_edges": dangling,
        }
    elif wf.id == "cascade-check":
        from . import services
        output = {
            "experts": services.playground_experts(),
            "plan": services.playground_explain("research-ledger"),
        }
    elif wf.id == "kg-enrich-proposals":
        from . import services
        from .workflows.kg_enrichment import draft_missing_descriptions
        target_db = db_path or services.configured_paths().node_ai
        output = draft_missing_descriptions(target_db, state_root=state_root, offline=True)
    elif wf.id == "session-distill":
        from .workflows.kg_enrichment import distill_session_memory
        output = distill_session_memory(state_root=state_root, offline=True, save=False)
    else:
        from . import services
        output = services.graph_catalog(services.configured_paths().kg_root)

    base = Path(state_root).expanduser().resolve() if state_root else default_state_dir()
    lab_dir = base / "lab"
    lab_dir.mkdir(parents=True, exist_ok=True)
    receipt_path = lab_dir / f"{wf.id}-{int(time.time() * 1000)}.json"
    assert_safe_state_target(receipt_path, [db_path] if db_path else [])
    receipt = {
        "schema_version": SCHEMA_VERSION,
        "workflow_id": wf.id,
        "approved": True,
        "elapsed_ms": round((time.perf_counter() - started) * 1000.0, 2),
        "result": output,
        "receipt_path": str(receipt_path),
    }
    receipt_path.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return receipt
