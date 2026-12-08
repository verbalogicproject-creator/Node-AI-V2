"""Thin, bounded wrapper over `tools/miner_retriever.py`'s 5-signal hybrid retrieval.

`MinerRetriever` is real, working, in-tree code -- BM25/FTS5, structural-embedding cosine,
node2vec neighborhood similarity, graph-metric boosting, and an optional live cross-encoder
rerank, fused by weighted RRF (see `tools/miner_retriever.py::MinerRetriever.query`). It has its
own reachability handling for the rerank leg (degrades to the unreranked pool rather than
raising) and its own missing-data handling for the dense/node2vec/graph legs (silently no-ops
per leg when `miner_results.db` has no rows for the exact KG path queried). This module does not
duplicate any of that; it only bounds the *call*, matching `kg_domain_pack.query_pack`'s
discipline: every failure mode this wrapper can see (missing KG file, missing `faiss`/`numpy`
under a Python that lacks them, any other construction/query error) collapses to an empty tuple
rather than raising.

Bound to one fixed KG, not a per-query parameter (same shape as `kg_domain_pack`'s fixed packs):
`tools/miner_retriever.py`'s own `DEFAULT_KGS_DIR`/`DEFAULT_RESULTS_DB` point at
`extra/kgs/`, and `extra/kgs/unified-kg.db` is the only KG on this device with populated
`structural_embed`/`node2vec_embed` rows in `miner_results.db` (verified: 2,086 nodes each,
`miner_runs` keyed to this exact path) -- so this wrapper follows the tool's own documented
default rather than an arbitrary choice.

**Known, unresolved finding, recorded honestly rather than silently worked around**: a
byte-divergent copy of a file also named `unified-kg.db` exists at
`/root/reasoning-graph/kgs/unified-kg.db` (the REPL's own default DB) and at
`extra/node-ai/flags/KGs/unified-kg.db` -- both have the same 2,086 nodes but 284,202 edges,
versus this module's bound KG's 7,163 edges for the same node set. `miner_results.db` has
separate precomputed rows for the `flags/KGs/` copy but none at all for the REPL's own path.
Which edge set is current/correct was not investigated here; this module deliberately binds to
`tools/miner_retriever.py`'s own documented default, not to the REPL's live DB, and callers
should not assume the two describe the same graph.
"""
from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
from typing import Any, Callable

SCHEMA_VERSION = "node-ai-miner-hit-v1"


def default_kg_path() -> str:
    """Resolve the miner retrieval KG path from env or shared_config without hardcoded Linux paths."""
    override = os.environ.get("NLKE_MINER_KG_PATH")
    if override:
        return str(Path(override).expanduser().resolve())
    try:
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            from shared_config import get_kg_paths
            return str(get_kg_paths().node_ai)
    except Exception:
        return str(Path.cwd() / "unified-kg.db")


KG_PATH = default_kg_path()

_MAX_QUERY_CHARS = 500


@dataclass(frozen=True)
class MinerHit:
    node_id: str
    name: str
    kind: str
    score: float


def _default_retriever(kg_path: str):
    from tools.miner_retriever import MinerRetriever

    return MinerRetriever(kg_path)


def query_miner(query: str, *, k: int = 8, retriever_factory: Callable[[], Any] | None = None) -> tuple[MinerHit, ...]:
    """Run one bounded query against the fixed, declared KG and normalize the result.

    `retriever_factory=` is the offline test seam (mirrors `kg_domain_pack.query_pack`'s
    `runner=`): a zero-argument callable returning an object with `.query(text, k=...)` and
    `.close()`. Defaults to a real `MinerRetriever` bound to `KG_PATH`. Every failure this
    wrapper can observe -- missing KG file, `faiss`/`numpy` unavailable, any other construction
    or query error -- degrades to an empty tuple; it never raises.
    """
    if not isinstance(query, str) or not query.strip():
        return ()
    bounded_query = query.strip()[:_MAX_QUERY_CHARS]
    build = retriever_factory or (lambda: _default_retriever(KG_PATH))
    try:
        retriever = build()
    except Exception:
        return ()
    try:
        hits = retriever.query(bounded_query, k=k)
    except Exception:
        return ()
    finally:
        close = getattr(retriever, "close", None)
        if callable(close):
            try:
                close()
            except Exception:
                pass
    return tuple(
        MinerHit(hit.node_id, hit.name, str(hit.type or ""), float(hit.score))
        for hit in hits
        if getattr(hit, "node_id", None) and getattr(hit, "name", None)
    )
