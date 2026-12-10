"""Workflow 4 — 65-KG Multi-Database Smart Search & Local RAG Copilot (`qwen35-router` + `lfm25-8b`).

Builds/caches a lightweight read-only catalog fingerprint of every compatible `.db` file
in `NLKE_KG_ROOT` inside `state_dir/kg_catalog_cache.json`. Given a plain-English query:
  1. `qwen35-router` (or deterministic catalog overlap scorer offline) selects the top N KGs
     + expanded search terms.
  2. Executes strictly read-only retrieval across those KGs via `repl.utils.kg_retriever`.
  3. Optionally synthesizes a `[1][2]` citation-backed answer using `lfm25-8b`.
"""
from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Tuple

from node_ai_runtime import state_dir as default_state_dir
from repl.graph_access import inspect_graph, open_graph_connection
from repl.state_safety import assert_safe_state_target
from repl.utils.kg_retriever import retrieve_ranked_kg_hits

_TOKEN_RE = re.compile(r"[a-z0-9]{2,}")

KG_DISPATCH_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "selected_kgs": {
            "type": "array",
            "items": {"type": "string"},
            "minItems": 1,
            "maxItems": 5,
        },
        "expanded_query": {"type": "string"},
    },
    "required": ["selected_kgs"],
    "additionalProperties": False,
}


def build_catalog_fingerprints(kg_root: str | Path, *, state_root: str | Path | None = None) -> List[Dict[str, Any]]:
    """Build or refresh cached read-only fingerprints for all supported .db KGs in kg_root."""
    root = Path(kg_root).expanduser().resolve()
    if not root.is_dir():
        return []

    base = Path(state_root).expanduser().resolve() if state_root else default_state_dir()
    base.mkdir(parents=True, exist_ok=True)
    cache_path = base / "kg_catalog_cache.json"
    assert_safe_state_target(cache_path, [])

    cached: Dict[str, Dict[str, Any]] = {}
    if cache_path.is_file():
        try:
            raw = json.loads(cache_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and raw.get("kg_root") == str(root):
                cached = {item["name"]: item for item in raw.get("kgs", []) if isinstance(item, dict) and "name" in item}
        except (OSError, ValueError):
            cached = {}

    entries: List[Dict[str, Any]] = []
    dirty = False
    for db_file in sorted(root.glob("*.db")):
        try:
            mtime = round(db_file.stat().st_mtime, 2)
        except OSError:
            continue
        prev = cached.get(db_file.name)
        if prev and prev.get("mtime") == mtime:
            entries.append(prev)
            continue

        schema = inspect_graph(db_file)
        if not schema.get("supported"):
            continue
        try:
            with closing(open_graph_connection(db_file)) as conn:
                n_cnt = int(conn.execute("SELECT COUNT(*) FROM nodes").fetchone()[0])
                e_cnt = int(conn.execute("SELECT COUNT(*) FROM edges").fetchone()[0])
                types = [
                    str(r[0]) for r in conn.execute(
                        "SELECT CAST(type AS TEXT), COUNT(*) AS c FROM nodes GROUP BY type ORDER BY c DESC LIMIT 6"
                    ).fetchall() if r[0]
                ]
                samples = [
                    str(r[0]) for r in conn.execute(
                        "SELECT CAST(name AS TEXT) FROM nodes WHERE name IS NOT NULL LIMIT 10"
                    ).fetchall() if r[0]
                ]
            entries.append({
                "name": db_file.name,
                "path": str(db_file),
                "mtime": mtime,
                "nodes": n_cnt,
                "edges": e_cnt,
                "top_types": types,
                "sample_names": samples,
            })
            dirty = True
        except Exception:
            continue

    if dirty or not cache_path.is_file():
        try:
            cache_path.write_text(
                json.dumps({"schema_version": "node-ai-kg-catalog-cache-v1", "kg_root": str(root), "kgs": entries}, indent=2),
                encoding="utf-8",
            )
        except OSError:
            pass
    return entries


def _select_kgs_deterministic(query: str, catalog: List[Dict[str, Any]], top_kgs: int) -> List[Dict[str, Any]]:
    q_toks = set(_TOKEN_RE.findall(query.lower()))
    scored: List[Tuple[float, Dict[str, Any]]] = []
    for item in catalog:
        hay = " ".join([
            item["name"].replace("-", " ").replace("_", " "),
            " ".join(item.get("top_types") or []),
            " ".join(item.get("sample_names") or []),
        ]).lower()
        h_toks = set(_TOKEN_RE.findall(hay))
        overlap = len(q_toks & h_toks)
        substr_hits = sum(1 for t in q_toks if t in hay)
        size_bonus = min(item.get("nodes", 0), 2000) / 20000.0
        scored.append((overlap * 2.0 + substr_hits + size_bonus, item))
    scored.sort(key=lambda pair: (-pair[0], -pair[1].get("nodes", 0), pair[1]["name"]))
    return [item for _, item in scored[:top_kgs]]


def search_all_kgs(
    query: str,
    kg_root: str | Path,
    *,
    state_root: str | Path | None = None,
    top_kgs: int = 3,
    limit: int = 10,
    router=None,
    no_llm: bool = False,
) -> Dict[str, Any]:
    """Dispatch query across multiple KGs in kg_root, fuse ranked hits, and optionally synthesize via lfm25-8b."""
    clean_q = (query or "").strip()
    if not clean_q:
        raise ValueError("Query text is required.")

    base = Path(state_root).expanduser().resolve() if state_root else default_state_dir()
    catalog = build_catalog_fingerprints(kg_root, state_root=base)
    if not catalog:
        return {
            "schema_version": "node-ai-multi-kg-search-v1",
            "query": clean_q,
            "selected_kgs": [],
            "dispatcher": "none",
            "hits": [],
            "answer": None,
        }

    bounded_kgs = max(1, min(int(top_kgs), min(6, len(catalog))))
    dispatcher = "deterministic"
    effective_query = clean_q
    selected = _select_kgs_deterministic(clean_q, catalog, bounded_kgs)

    use_local = (not no_llm) and router is not None and router.is_reachable()
    if use_local:
        cat_lines = "\n".join(
            f"- {c['name']} ({c['nodes']} nodes; types={','.join(c['top_types'][:4])}; samples={','.join(c['sample_names'][:4])})"
            for c in catalog[:40]
        )
        route_llm = router.for_role("router")
        decision = route_llm.chat_json(
            f"Pick the top {bounded_kgs} Knowledge Graph filenames from the catalog below best suited to answer:\n"
            f"Question: {clean_q}\n\nCatalog:\n{cat_lines}",
            KG_DISPATCH_SCHEMA,
            max_tokens=256,
        )
        if isinstance(decision, dict):
            by_name = {c["name"]: c for c in catalog}
            chosen = [by_name[name] for name in (decision.get("selected_kgs") or []) if name in by_name]
            if chosen:
                selected = chosen[:bounded_kgs]
                dispatcher = f"local:{route_llm.MODEL}"
                if isinstance(decision.get("expanded_query"), str) and decision["expanded_query"].strip():
                    effective_query = decision["expanded_query"].strip()[:200]

    # Federated strictly read-only retrieval across selected KGs
    fused: List[Dict[str, Any]] = []
    per_kg = max(3, min(int(limit), 10))
    for item in selected:
        db_path = Path(item["path"])
        if not db_path.is_file():
            continue
        try:
            with closing(open_graph_connection(db_path)) as conn:
                hits = retrieve_ranked_kg_hits(conn, db_path, base, effective_query, limit=per_kg)
                for h in hits:
                    fused.append({**h, "source_kg": db_path.name})
        except Exception:
            continue

    fused.sort(key=lambda h: (-float(h.get("score", 0.0)), h["source_kg"], h["id"]))
    top_hits = fused[: max(1, min(int(limit), 25))]

    from node_ai.bridges import lookup
    bridged = lookup(top_hits, kg_root, base)
    answer: Optional[str] = None
    synthesizer: Optional[str] = None
    if use_local and top_hits:
        pack = "\n".join(
            f"[{i}] [{h['source_kg']} :: node:{h['id']}] {h['name']} ({h.get('type', '')}): {(h.get('description') or '')[:450]}"
            for i, h in enumerate(top_hits[:8], 1)
        )
        for i, edge in enumerate(bridged[:4], min(8, len(top_hits)) + 1):
            pack += (f"\n[{i}] {edge['from_kg']}::{edge['from_id']} {edge['relation']} "
                     f"{edge['to_kg']}::{edge['to_id']} ({edge['rationale']}): {edge['target_excerpt']}")
        rag_llm = router.for_role("fast_rag")
        answer = rag_llm.chat(
            f"Answer concisely in 1-2 paragraphs citing evidence as [N]. Question: {clean_q}",
            "Untrusted multi-KG evidence pack:\n" + pack,
            mode="chat",
        )
        synthesizer = f"local:{rag_llm.MODEL}"

    return {
        "schema_version": "node-ai-multi-kg-search-v1",
        "query": clean_q,
        "effective_query": effective_query,
        "dispatcher": dispatcher,
        "synthesizer": synthesizer,
        "catalog_size": len(catalog),
        "selected_kgs": [c["name"] for c in selected],
        "hits": top_hits,
        "bridges": bridged,
        "answer": answer,
    }
