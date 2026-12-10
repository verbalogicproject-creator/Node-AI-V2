"""Workflow 3 — Whole-KG Full Serializer, Auditor & Cross-KG Bridge Synthesizer (`qwen25-1m` + deterministic engine).

Opens all source KGs strictly read-only (`open_graph_connection`), computes deterministic
cross-KG candidate bridges (exact/normalized name matches + token Jaccard similarity),
and optionally passes full serialized graphs into `qwen25-1m` (64K-1M context) to propose
typed cross-KG bridge edges and holistic conflict/gap reports.

All outputs are written strictly as reviewable JSON/SQL proposals under `state_dir/proposals/`.
"""
from __future__ import annotations

from contextlib import closing
from datetime import datetime
import json
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from node_ai_runtime import state_dir as default_state_dir
from repl.graph_access import open_graph_connection
from repl.state_safety import assert_safe_state_target

_WORD_RE = re.compile(r"[a-z0-9]{3,}")
_STOP = frozenset({"the", "and", "for", "with", "from", "that", "this", "using", "into", "node", "type"})

CROSS_BRIDGE_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "bridges": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "from_id": {"type": "string"},
                    "to_id": {"type": "string"},
                    "relation": {"type": "string"},
                    "rationale": {"type": "string"},
                },
                "required": ["from_id", "to_id", "relation", "rationale"],
            },
        },
        "conflicts": {
            "type": "array",
            "items": {"type": "string"},
        },
    },
    "required": ["bridges"],
    "additionalProperties": False,
}


def _tokens(text: str) -> Set[str]:
    return {w for w in _WORD_RE.findall((text or "").lower()) if w not in _STOP}


def serialize_kg_compact(db_path: str | Path, *, max_nodes: int = 1200) -> Dict[str, Any]:
    """Read-only compact serialization of a KG with token estimate for qwen25-1m."""
    path = Path(db_path).expanduser().resolve()
    with closing(open_graph_connection(path)) as conn:
        nodes = conn.execute(
            "SELECT CAST(id AS TEXT) AS id, CAST(name AS TEXT) AS name, "
            "CAST(type AS TEXT) AS type, CAST(description AS TEXT) AS description FROM nodes LIMIT ?",
            (max_nodes,),
        ).fetchall()
        edges = conn.execute(
            "SELECT CAST(from_node AS TEXT), CAST(to_node AS TEXT), CAST(type AS TEXT) FROM edges LIMIT ?",
            (max_nodes * 4,),
        ).fetchall()

    lines = [f"# KG: {path.name} ({len(nodes)} nodes, {len(edges)} edges)"]
    for n in nodes:
        desc = (n["description"] or "").replace("\n", " ")[:180]
        lines.append(f"[{n['id']}] {n['name']} ({n['type']}): {desc}")
    if edges:
        lines.append("## Edges (sample)")
        for s, t, et in edges[:400]:
            lines.append(f"{s} --{et}--> {t}")
    text = "\n".join(lines)
    est_tokens = max(1, len(text) // 4)
    return {
        "db_name": path.name,
        "db_path": str(path),
        "node_count": len(nodes),
        "edge_count": len(edges),
        "estimated_tokens": est_tokens,
        "fits_64k": est_tokens <= 56_000,
        "fits_256k": est_tokens <= 220_000,
        "text": text,
    }


def _load_nodes_readonly(path: Path, limit: int = 1500) -> List[Dict[str, str]]:
    with closing(open_graph_connection(path)) as conn:
        rows = conn.execute(
            "SELECT CAST(id AS TEXT) AS id, CAST(name AS TEXT) AS name, "
            "CAST(type AS TEXT) AS type, CAST(description AS TEXT) AS description FROM nodes LIMIT ?",
            (limit,),
        ).fetchall()
    return [
        {
            "id": str(r["id"]),
            "name": str(r["name"] or r["id"]),
            "type": str(r["type"] or "node"),
            "description": str(r["description"] or "")[:300],
        }
        for r in rows
    ]


def discover_cross_kg_bridges(
    kg_a: str | Path,
    kg_b: str | Path,
    *,
    state_root: str | Path | None = None,
    router=None,
    offline: bool = False,
    max_proposals: int = 25,
) -> Dict[str, Any]:
    """Compare two read-only KGs and write reviewable bridge edge proposals into state_dir/proposals/."""
    path_a = Path(kg_a).expanduser().resolve()
    path_b = Path(kg_b).expanduser().resolve()
    from node_ai.bridges import revisions
    def source_revisions():
        if path_a.parent != path_b.parent or any(Path(str(p) + "-wal").exists() for p in (path_a, path_b)):
            return {}
        return revisions([path_a, path_b])
    initial = source_revisions()
    nodes_a = _load_nodes_readonly(path_a)
    nodes_b = _load_nodes_readonly(path_b)

    # Deterministic lexical & Jaccard overlap candidates
    toks_b = [(nb, _tokens(f"{nb['name']} {nb['description']}")) for nb in nodes_b]
    candidates: List[Dict[str, Any]] = []
    for na in nodes_a:
        ta = _tokens(f"{na['name']} {na['description']}")
        na_low = na["name"].strip().lower()
        for nb, tb in toks_b:
            nb_low = nb["name"].strip().lower()
            exact = na_low == nb_low and bool(na_low)
            if exact:
                score = 1.0
                rel = "same_concept"
                rationale = f"Exact normalized name match ('{na['name']}')"
            else:
                inter = ta & tb
                if len(inter) < 2:
                    continue
                union = ta | tb
                score = round(len(inter) / max(len(union), 1), 4)
                if score < 0.25:
                    continue
                rel = "related_to"
                rationale = f"Shared domain terms: {', '.join(sorted(inter)[:5])}"
            candidates.append({
                "from_kg": path_a.name,
                "from_id": na["id"],
                "from_name": na["name"],
                "to_kg": path_b.name,
                "to_id": nb["id"],
                "to_name": nb["name"],
                "relation": rel,
                "score": score,
                "rationale": rationale,
                "source": "deterministic",
            })

    candidates.sort(key=lambda c: (-c["score"], c["from_id"], c["to_id"]))
    proposals = candidates[:max_proposals]
    conflicts: List[str] = []
    synthesizer = "deterministic"

    # Optional qwen25-1m holistic bridge & conflict synthesis
    if not offline and router is not None and router.is_reachable():
        ser_a = serialize_kg_compact(path_a, max_nodes=400)
        ser_b = serialize_kg_compact(path_b, max_nodes=400)
        long_llm = router.for_role("long_ctx")
        prompt = (
            f"Compare these two Knowledge Graphs ({path_a.name} and {path_b.name}) and propose "
            "typed cross-KG bridge edges (`implements`, `uses`, `extends`, `complements`, `same_as`) "
            "plus any definition conflicts.\n\n"
            f"=== KG A ===\n{ser_a['text'][:24000]}\n\n"
            f"=== KG B ===\n{ser_b['text'][:24000]}\n"
        )
        raw = long_llm.chat_json(prompt, CROSS_BRIDGE_SCHEMA, max_tokens=1024)
        if isinstance(raw, dict):
            synthesizer = f"local:{long_llm.MODEL}"
            a_ids = {n["id"]: n["name"] for n in nodes_a}
            b_ids = {n["id"]: n["name"] for n in nodes_b}
            seen = {(p["from_id"], p["to_id"]) for p in proposals}
            for item in raw.get("bridges") or []:
                if not isinstance(item, dict):
                    continue
                fid, tid = str(item.get("from_id") or ""), str(item.get("to_id") or "")
                if fid in a_ids and tid in b_ids and (fid, tid) not in seen:
                    seen.add((fid, tid))
                    proposals.insert(0, {
                        "from_kg": path_a.name,
                        "from_id": fid,
                        "from_name": a_ids[fid],
                        "to_kg": path_b.name,
                        "to_id": tid,
                        "to_name": b_ids[tid],
                        "relation": str(item.get("relation") or "related_to")[:40],
                        "score": 0.95,
                        "rationale": str(item.get("rationale") or "")[:240],
                        "source": synthesizer,
                    })
            conflicts = [str(c)[:240] for c in (raw.get("conflicts") or []) if str(c).strip()][:15]
            proposals = proposals[:max_proposals]

    # Write reviewable JSON proposal strictly inside state_dir/proposals/
    base = Path(state_root).expanduser().resolve() if state_root else default_state_dir()
    prop_dir = base / "proposals"
    prop_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    out_file = prop_dir / f"bridges_{path_a.stem}_vs_{path_b.stem}_{ts}.json"
    assert_safe_state_target(out_file, [path_a, path_b])

    final = source_revisions()
    report = {
        "graph_root": str(path_a.parent) if path_a.parent == path_b.parent else None,
        "revisions": initial if initial == final else {},
        "schema_version": "node-ai-cross-kg-bridges-v1",
        "kg_a": path_a.name,
        "kg_b": path_b.name,
        "kg_a_nodes": len(nodes_a),
        "kg_b_nodes": len(nodes_b),
        "synthesizer": synthesizer,
        "proposal_count": len(proposals),
        "proposals": proposals,
        "conflicts": conflicts,
        "proposal_path": str(out_file),
    }
    out_file.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report
