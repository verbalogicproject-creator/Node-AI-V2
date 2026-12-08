"""Workflow 7 — Missing-Description KG Enricher (`lfm25-8b`) & Session-to-Memory Distiller (`gemma4-e4b`).

Safety invariants:
- `draft_missing_descriptions` NEVER mutates any source KG; it writes reviewable JSON + SQL
  proposals strictly into `state_dir/proposals/`.
- `distill_session_memory` reads `state_dir/interactions-*.db` read-only and optionally saves
  approved insights strictly into isolated `state_dir/memory.db`.
"""
from __future__ import annotations

from collections import Counter
from contextlib import closing
from datetime import datetime
import json
from pathlib import Path
import sqlite3
from typing import Any, Dict, List, Optional

from node_ai import memory_store
from node_ai_runtime import state_dir as default_state_dir
from repl.graph_access import open_graph_connection
from repl.state_safety import assert_safe_state_target

DISTILL_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "insights": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "key": {"type": "string"},
                    "value": {"type": "string"},
                    "tags": {"type": "string"},
                },
                "required": ["key", "value"],
            },
        }
    },
    "required": ["insights"],
    "additionalProperties": False,
}


def draft_missing_descriptions(
    db_path: str | Path,
    *,
    state_root: str | Path | None = None,
    limit: int = 15,
    min_chars: int = 25,
    router=None,
    offline: bool = False,
) -> Dict[str, Any]:
    """Find nodes with empty/short descriptions and draft neighbor-grounded proposals into state_dir/proposals/."""
    source_db = Path(db_path).expanduser().resolve()
    bounded = max(1, min(int(limit), 50))
    use_local = (not offline) and router is not None and router.is_reachable()
    generator = "deterministic"
    llm = router.for_role("fast_rag") if use_local else None

    proposals: List[Dict[str, Any]] = []
    with closing(open_graph_connection(source_db)) as conn:
        rows = conn.execute(
            "SELECT CAST(id AS TEXT) AS id, CAST(name AS TEXT) AS name, "
            "CAST(type AS TEXT) AS type, CAST(description AS TEXT) AS description "
            "FROM nodes WHERE description IS NULL OR length(trim(CAST(description AS TEXT))) < ? "
            "ORDER BY id LIMIT ?",
            (min_chars, bounded),
        ).fetchall()

        id_to_name = {
            str(r[0]): str(r[1] or r[0])
            for r in conn.execute("SELECT CAST(id AS TEXT), CAST(name AS TEXT) FROM nodes").fetchall()
        }

        for row in rows:
            nid = str(row["id"])
            name = str(row["name"] or nid)
            ntype = str(row["type"] or "node")
            edges = conn.execute(
                "SELECT CAST(from_node AS TEXT), CAST(to_node AS TEXT), CAST(type AS TEXT) FROM edges "
                "WHERE CAST(from_node AS TEXT)=? OR CAST(to_node AS TEXT)=? LIMIT 8",
                (nid, nid),
            ).fetchall()
            rel_lines = []
            for s, t, et in edges:
                if s == nid:
                    rel_lines.append(f"--{et}--> {id_to_name.get(t, t)}")
                else:
                    rel_lines.append(f"<--{et}-- {id_to_name.get(s, s)}")

            if llm is not None:
                prompt = (
                    f"Write ONE concise technical sentence (max 30 words) describing Knowledge Graph node "
                    f"'{name}' (type: {ntype}) based strictly on its graph neighbors below. "
                    "Do not invent facts not implied by the name or neighbors.\n"
                    f"Neighbors: {'; '.join(rel_lines) if rel_lines else 'none (isolated node)'}"
                )
                draft = llm.chat(prompt, "", mode="chat").strip().splitlines()[0][:300]
                generator = f"local:{llm.MODEL}"
            else:
                if rel_lines:
                    draft = f"{name} ({ntype}) connected in {source_db.name} via: {', '.join(rel_lines[:4])}."
                else:
                    draft = f"{name} ({ntype}) cataloged in {source_db.name} (isolated node; needs context/edges)."

            proposals.append({
                "node_id": nid,
                "name": name,
                "type": ntype,
                "current_description": str(row["description"] or ""),
                "proposed_description": draft,
                "neighbor_count": len(rel_lines),
                "source": generator,
            })

    base = Path(state_root).expanduser().resolve() if state_root else default_state_dir()
    prop_dir = base / "proposals"
    prop_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_file = prop_dir / f"enrich_{source_db.stem}_{ts}.json"
    assert_safe_state_target(out_file, [source_db])

    report = {
        "schema_version": "node-ai-kg-enrichment-v1",
        "source_db": source_db.name,
        "generator": generator,
        "proposal_count": len(proposals),
        "proposals": proposals,
        "proposal_path": str(out_file),
    }
    out_file.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def distill_session_memory(
    *,
    state_root: str | Path | None = None,
    router=None,
    offline: bool = False,
    save: bool = False,
    limit: int = 30,
) -> Dict[str, Any]:
    """Read recent interaction logs under state_dir/ and distill reusable insights into memory.db."""
    base = Path(state_root).expanduser().resolve() if state_root else default_state_dir()
    interaction_dbs = sorted(base.glob("interactions-*.db"))
    events: List[Dict[str, Any]] = []
    for db_file in interaction_dbs:
        try:
            with closing(sqlite3.connect(db_file.as_uri() + "?mode=ro", uri=True)) as conn:
                tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if "interaction_log" not in tables:
                    continue
                for row in conn.execute(
                    "SELECT command_type, query_text, result_count FROM interaction_log ORDER BY rowid DESC LIMIT ?",
                    (limit,),
                ):
                    events.append({"command": str(row[0] or ""), "query": str(row[1] or ""), "results": int(row[2] or 0)})
        except sqlite3.Error:
            continue

    insights: List[Dict[str, str]] = []
    distiller = "deterministic"
    use_local = (not offline) and router is not None and router.is_reachable() and bool(events)

    if use_local:
        critic = router.for_role("critic")
        log_text = "\n".join(f"- {e['command']}: {e['query']} ({e['results']} results)" for e in events[:25])
        raw = critic.chat_json(
            "Distill up to 5 concise, reusable research insights or workflow habits from this Node-AI session log:\n\n" + log_text,
            DISTILL_SCHEMA,
            max_tokens=512,
        )
        if isinstance(raw, dict) and raw.get("insights"):
            distiller = f"local:{critic.MODEL}"
            for item in raw["insights"][:5]:
                if isinstance(item, dict) and item.get("key") and item.get("value"):
                    insights.append({
                        "key": str(item["key"])[:120],
                        "value": str(item["value"])[:600],
                        "tags": str(item.get("tags") or "session,distilled")[:120],
                    })

    if not insights and events:
        cmd_counts = Counter(e["command"] for e in events if e["command"])
        top_queries = [e["query"] for e in events if e["query"]][:5]
        insights.append({
            "key": f"session_focus_{datetime.now().strftime('%Y%m%d')}",
            "value": (
                f"Recent activity ({len(events)} logged interactions): "
                f"top commands={dict(cmd_counts.most_common(4))}; "
                f"recent queries={', '.join(dict.fromkeys(top_queries))}"
            ),
            "tags": "session,summary",
        })

    saved_ids: List[int] = []
    if save and insights:
        for ins in insights:
            rec = memory_store.record(ins["key"], ins["value"], tags=ins.get("tags", ""), state_root=base)
            saved_ids.append(int(rec["id"]))

    return {
        "schema_version": "node-ai-session-distill-v1",
        "events_inspected": len(events),
        "distiller": distiller,
        "insights": insights,
        "saved": bool(save and saved_ids),
        "saved_ids": saved_ids,
    }
