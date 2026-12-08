#!/usr/bin/env python3
"""
MinerRetriever — L2→L3 bridge.

Fuses miner outputs into a hybrid retrieval pipeline. Reads from source KG
via UniversalGraphAdapter + reads pre-computed miner outputs from miner_results.db
+ optionally hits a local BGE reranker for 2nd-stage relevance.

Current version:
  - Lexical (BM25 via SQLite FTS5, built on-the-fly per query)
  - Dense structural (cosine over structural_embed_50d)
  - Graph metrics and optional one-hop expansion
  - BM25-seeded node2vec neighborhood expansion when FAISS is available
  - Weighted RRF fusion (k=60) across available pools
  - Rerank (POST to http://localhost:8144/v1/rerank) on fused top-N
  - Deterministic ordering: (score:desc, node_id:asc)
  - Evidence citation per hit — every leg contributes a rationale

Future:
  - Semantic-dim intent-adaptive weighting

Usage:
    r = MinerRetriever(kg_path, results_db)
    hits = r.query("prompt caching", k=10)
    for h in hits:
        print(f"{h.score:.4f}  {h.name}  [via {h.evidence[0]['source']}]")
"""
from __future__ import annotations
import os
import sys
import json
import time
import sqlite3
from pathlib import Path
import urllib.request
import urllib.error
from dataclasses import dataclass, field, asdict
from typing import List, Dict, Optional, Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from universal_graph_adapter import UniversalGraphAdapter  # noqa: E402

try:
    import numpy as _np
    import faiss as _faiss
    _HAS_FAISS = True
    _FAISS_IMPORT_ERROR = None
except ImportError as _e:
    _HAS_FAISS = False
    _FAISS_IMPORT_ERROR = str(_e)

DEFAULT_KGS_DIR = "/root/reasoning-graph/systems/eco-system/extra/kgs"
DEFAULT_RESULTS_DB = "/root/reasoning-graph/systems/eco-system/extra/kgs/miner_results.db"
DEFAULT_RERANK_URL = "http://localhost:8144"


@dataclass
class Evidence:
    source: str                     # e.g., "bm25", "rerank", "topology"
    record_ids: List[str]           # node IDs that produced this hit
    relationship: str               # e.g., "bm25_match", "reranked_relevance"
    rationale: str                  # human-readable explanation
    raw_score: Optional[float] = None


@dataclass
class RetrievalHit:
    node_id: str
    name: str
    type: Optional[str]
    description: Optional[str]
    score: float                    # final fused score
    rank: int                       # 0-indexed rank in the returned list
    evidence: List[Evidence] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "node_id": self.node_id,
            "name": self.name,
            "type": self.type,
            "description": self.description,
            "score": round(self.score, 4),
            "rank": self.rank,
            "evidence": [asdict(e) for e in self.evidence],
        }


class MinerRetriever:
    """Read-only retriever over one KG + its miner outputs."""

    def __init__(
        self,
        kg_path: str,
        results_db_path: str = DEFAULT_RESULTS_DB,
        rerank_url: str = DEFAULT_RERANK_URL,
        rerank_timeout: float = 5.0,
    ):
        self.kg_path = kg_path
        self.kg_basename = os.path.basename(kg_path)
        self.results_db_path = results_db_path
        self.rerank_url = rerank_url
        self.rerank_timeout = rerank_timeout

        self.adapter = UniversalGraphAdapter(kg_path)
        # In-memory copy of nodes for BM25 corpus
        self._nodes_index: List[Dict[str, Any]] = self._load_nodes_index()
        # FTS5 in-memory DB
        self._fts_conn = self._build_fts()
        # Dense (structural embedding) — lazy loaded on first dense query
        self._dense_vectors: Optional[Dict[str, List[float]]] = None
        self._dense_vocab_idx: Optional[Dict[str, int]] = None
        self._dense_projection: Optional[List[List[float]]] = None
        self._dense_faiss = None            # faiss.IndexFlatIP or None
        self._dense_faiss_ids: List[str] = []
        # node2vec neighborhood-similarity leg (BM25-seeded → faiss NN in n2v space)
        self._n2v_faiss = None
        self._n2v_faiss_ids: List[str] = []
        self._n2v_id_to_idx: Dict[str, int] = {}
        # Graph metrics — lazy loaded on first graph query
        self._graph_metrics: Optional[Dict[str, Dict[str, float]]] = None
        self._graph_max_pr: float = 1.0
        self._graph_max_gravity: float = 1.0
        # Adjacency for 1-hop expansion — built lazily
        self._adj_out: Optional[Dict[str, List[str]]] = None
        self._adj_in: Optional[Dict[str, List[str]]] = None
        self._results_conn: Optional[sqlite3.Connection] = None
        # Local diagnostics only; RetrievalHit/Studio wire contracts are unchanged.
        self.stage_diagnostics: Dict[str, Dict[str, str]] = {}
        if not _HAS_FAISS:
            self.stage_diagnostics["faiss"] = {
                "status": "unavailable",
                "reason": (
                    f"{_FAISS_IMPORT_ERROR}; dense search uses the Python fallback "
                    "and node2vec search is disabled"
                ),
            }

    def _open_results(self, stage: str) -> bool:
        """Read-only optional index access; missing stores never create files."""
        if self._results_conn is not None:
            return True
        try:
            path = Path(self.results_db_path).expanduser().resolve(strict=True)
            self._results_conn = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)
            return True
        except (OSError, sqlite3.Error) as exc:
            self.stage_diagnostics[stage] = {
                'status': 'unavailable', 'reason': f'Results database unavailable: {exc}'}
            return False

    def _load_nodes_index(self) -> List[Dict[str, Any]]:
        """Load nodes as [{id, name, type, description}]. Pull description from source KG if present."""
        adapter_nodes = self.adapter.load_nodes()
        # Try to also pull description column if the source table has it
        desc_lookup: Dict[str, str] = {}
        try:
            s = self.adapter.schema
            node_table = s.get("node_table")
            id_col = s.get("node_id_col")
            cols = [r[1] for r in self.adapter.conn.execute(
                f"PRAGMA table_info({node_table})"
            ).fetchall()]
            desc_col = None
            for cand in ("description", "summary", "content", "title"):
                if cand in cols and cand != s.get("node_name_col"):
                    desc_col = cand
                    break
            if desc_col:
                rows = self.adapter.conn.execute(
                    f"SELECT {id_col}, {desc_col} FROM {node_table}"
                ).fetchall()
                for r in rows:
                    desc_lookup[str(r[0])] = str(r[1] or "")
        except (sqlite3.OperationalError, KeyError, TypeError):
            pass

        out = []
        for n in adapter_nodes:
            nid = str(n["id"])
            out.append({
                "id": nid,
                "name": str(n.get("name") or nid),
                "type": str(n.get("type") or ""),
                "description": desc_lookup.get(nid, ""),
            })
        return out

    def _build_fts(self) -> sqlite3.Connection:
        """Build an in-memory FTS5 index over node text."""
        conn = sqlite3.connect(":memory:")
        conn.execute("""
            CREATE VIRTUAL TABLE fts USING fts5(
                node_id UNINDEXED,
                name,
                type,
                description,
                tokenize = 'unicode61 remove_diacritics 2'
            )
        """)
        conn.executemany(
            "INSERT INTO fts (node_id, name, type, description) VALUES (?, ?, ?, ?)",
            [(n["id"], n["name"], n["type"], n["description"]) for n in self._nodes_index],
        )
        conn.commit()
        return conn

    def _bm25_search(self, query: str, k: int = 50) -> List[RetrievalHit]:
        """Return top-K by SQLite FTS5 BM25 (via bm25() ranking function)."""
        # FTS5 escaping: wrap query in double quotes to treat as phrase, then also try each token
        # Simpler: sanitize + OR-join tokens for permissive match
        tokens = [t for t in query.replace('"', " ").split() if t]
        if not tokens:
            return []
        fts_query = " OR ".join(f'"{t}"*' for t in tokens)  # prefix + phrase-safe
        try:
            rows = self._fts_conn.execute(
                "SELECT node_id, name, type, description, bm25(fts) AS s "
                "FROM fts WHERE fts MATCH ? ORDER BY s LIMIT ?",
                (fts_query, k),
            ).fetchall()
        except sqlite3.OperationalError as e:
            # FTS5 can reject some queries; fall back to LIKE
            return self._like_fallback(query, k)

        hits = []
        for i, (nid, name, ntype, desc, s) in enumerate(rows):
            # FTS5 bm25() returns negative-log; invert for a positive "goodness" score in [0, 1]
            # Normalize by rank position so highest gets ~1.0
            score = 1.0 / (i + 1)
            hits.append(RetrievalHit(
                node_id=nid, name=name, type=ntype, description=desc,
                score=score, rank=i,
                evidence=[Evidence(
                    source="bm25",
                    record_ids=[nid],
                    relationship="fts5_match",
                    rationale=f"BM25 rank #{i+1} for tokens {tokens}",
                    raw_score=s,
                )],
            ))
        return hits

    def _like_fallback(self, query: str, k: int) -> List[RetrievalHit]:
        """LIKE-based fallback when FTS5 rejects the query."""
        q = f"%{query.lower()}%"
        hits = []
        i = 0
        for n in self._nodes_index:
            if q.strip("%") in (n["name"] + " " + n["description"]).lower():
                hits.append(RetrievalHit(
                    node_id=n["id"], name=n["name"], type=n["type"],
                    description=n["description"], score=1.0/(i+1), rank=i,
                    evidence=[Evidence(source="like_fallback", record_ids=[n["id"]],
                                        relationship="substring_match",
                                        rationale=f"LIKE match on '{query}'")],
                ))
                i += 1
                if i >= k: break
        return hits

    def _load_dense_index(self) -> bool:
        """Load structural embeddings + rebuild vocab/projection for query-side embedding.

        Returns True if dense index is available for this KG, False otherwise.
        """
        if self._dense_vectors is not None:
            return True  # already loaded

        # Find the latest structural_embed run for this KG
        if not self._open_results('dense'):
            return False
        try:
            run_row = self._results_conn.execute(
                "SELECT run_id FROM miner_runs WHERE miner_name='structural_embed' "
                "AND source_kg = ? ORDER BY started_at DESC LIMIT 1",
                (self.kg_path,),
            ).fetchone()
        except sqlite3.OperationalError as exc:
            self.stage_diagnostics['dense'] = {'status': 'unavailable', 'reason': str(exc)}
            return False
        if not run_row:
            self.stage_diagnostics['dense'] = {'status': 'unavailable', 'reason': 'No index run for exact source path; inspect relocation ledger'}
            return False
        run_id = run_row[0]
        self.stage_diagnostics['dense'] = {'status': 'unverified', 'reason': 'Exact-path run selected; freshness requires a bound graph digest', 'run_id': run_id}

        # Load all vectors
        vectors = {}
        for r in self._results_conn.execute(
            "SELECT node_id, vector_json FROM structural_embed_50d WHERE run_id = ?",
            (run_id,),
        ):
            vectors[r[0]] = json.loads(r[1])
        if not vectors:
            return False
        self._dense_vectors = vectors

        if _HAS_FAISS:
            ids = list(vectors.keys())
            mat = _np.asarray([vectors[i] for i in ids], dtype="float32")
            dim = mat.shape[1]
            _faiss.normalize_L2(mat)
            idx = _faiss.IndexFlatIP(dim)
            idx.add(mat)
            self._dense_faiss = idx
            self._dense_faiss_ids = ids

        # Rebuild vocab + projection for query-side embedding (identical to miner)
        # This matches structural_embedding_miner.py exactly.
        import re as _re
        import math as _math
        import random as _random
        from collections import defaultdict as _dd
        WORD_RX = _re.compile(r"\b[a-zA-Z][a-zA-Z0-9_]{2,}\b")
        STOP = {"the", "a", "an", "of", "for", "and", "or", "in", "on", "to", "with",
                "is", "are", "be", "was", "were", "have", "has", "had", "this", "that",
                "these", "those", "from", "by", "at", "as", "not", "but", "if", "then"}
        def _tok(s):
            if not s: return []
            return [t.lower() for t in WORD_RX.findall(str(s))
                    if t.lower() not in STOP and len(t) >= 3]
        self._dense_tokenize = _tok  # cache for query use

        nodes = self.adapter.load_nodes()
        edges = self.adapter.load_edges()

        # Vocab identical to miner: node text + edge-type markers + type markers + _entry_point
        vocab = set()
        # Also pull descriptions using same helper the miner uses
        descs: Dict[str, str] = {}
        try:
            s = self.adapter.schema
            id_col = s.get("node_id_col")
            node_table = s.get("node_table")
            cols = [r[1] for r in self.adapter.conn.execute(
                f"PRAGMA table_info({node_table})"
            ).fetchall()]
            desc_col = None
            for cand in ("description", "summary", "content", "title"):
                if cand in cols and cand != s.get("node_name_col"):
                    desc_col = cand; break
            if desc_col:
                for r in self.adapter.conn.execute(
                    f"SELECT {id_col}, {desc_col} FROM {node_table}"
                ):
                    descs[str(r[0])] = str(r[1] or "")
        except Exception:
            pass

        for n in nodes:
            nid = str(n["id"])
            vocab.update(_tok(str(n.get("name") or nid)))
            vocab.update(_tok(descs.get(nid, "")))
            vocab.update(_tok(str(n.get("type") or "")))
        edge_types = {str(et or "edge") for _s, _t, et, _w in edges}
        for et in edge_types:
            vocab.add(f"_{et}_neighbor")
            vocab.add(f"_is_{et}_by")
        for n in nodes:
            ntype = str(n.get("type") or "component").lower()
            vocab.add(f"_type_{ntype}")
        vocab.add("_entry_point")

        self._dense_vocab_idx = {t: i for i, t in enumerate(sorted(vocab))}
        # Projection — identical seed to miner
        rng = _random.Random(42)
        sigma = 1.0 / _math.sqrt(50)
        self._dense_projection = [
            [rng.gauss(0, sigma) for _ in range(len(self._dense_vocab_idx))]
            for _ in range(50)
        ]
        return True

    def _embed_query(self, query: str) -> Optional[List[float]]:
        """Compute a 50-D query vector using the same pipeline as the miner (self-tokens only)."""
        if not self._load_dense_index(): return None
        vocab = self._dense_vocab_idx
        # Query has no type / neighbors / group — only self-token signal (weight 1.0)
        sparse = [0.0] * len(vocab)
        for t in self._dense_tokenize(query):
            i = vocab.get(t)
            if i is not None: sparse[i] += 1.0
        if not any(v != 0.0 for v in sparse):
            return None  # query tokens all out-of-vocab

        # Project
        proj = self._dense_projection
        result = [0.0] * 50
        for d in range(50):
            row = proj[d]
            s = 0.0
            for i, v in enumerate(sparse):
                if v != 0.0: s += row[i] * v
            result[d] = s
        # L2 normalize
        import math as _math
        norm = _math.sqrt(sum(x * x for x in result))
        if norm > 0:
            result = [x / norm for x in result]
        return result

    def _dense_search(self, query: str, k: int = 20) -> List[RetrievalHit]:
        """Cosine similarity over structural_embed_50d — top-K by dot product (vectors L2-normalized).

        Uses faiss IndexFlatIP when available; falls back to
        pure-Python dot-product loop when faiss is missing.
        """
        qv = self._embed_query(query)
        if qv is None or self._dense_vectors is None:
            return []
        node_meta = {n["id"]: n for n in self._nodes_index}

        if self._dense_faiss is not None:
            q = _np.asarray([qv], dtype="float32")
            _faiss.normalize_L2(q)
            D, I = self._dense_faiss.search(q, min(k, len(self._dense_faiss_ids)))
            ranked = [(float(D[0][j]), self._dense_faiss_ids[I[0][j]])
                      for j in range(I.shape[1]) if I[0][j] >= 0]
        else:
            sims = []
            for nid, vec in self._dense_vectors.items():
                s = sum(a * b for a, b in zip(qv, vec))
                sims.append((s, nid))
            sims.sort(reverse=True)
            ranked = sims[:k]

        hits = []
        for rank, (score, nid) in enumerate(ranked):
            n = node_meta.get(nid, {})
            hits.append(RetrievalHit(
                node_id=nid,
                name=str(n.get("name", nid)),
                type=str(n.get("type", "")),
                description=str(n.get("description", "")),
                score=(score + 1.0) / 2.0,  # map cosine [-1,1] → [0,1]
                rank=rank,
                evidence=[Evidence(
                    source="dense_structural",
                    record_ids=[nid],
                    relationship="cosine_over_structural_embed_50d",
                    rationale=f"structural embed cos={score:.4f} (rank #{rank+1})",
                    raw_score=score,
                )],
            ))
        return hits

    def _load_n2v_index(self) -> bool:
        """Load node2vec_embed_128d vectors into a faiss IndexFlatIP.

        node2vec vectors are per-node (no text→vector projection), so this
        leg is used via BM25-seeded expansion: seed → centroid → faiss NN.
        """
        if self._n2v_faiss is not None:
            return True
        if not _HAS_FAISS:
            self.stage_diagnostics['node2vec'] = {'status': 'disabled', 'reason': 'FAISS dependency unavailable'}
            return False
        if not self._open_results('node2vec'):
            return False
        try:
            run_row = self._results_conn.execute(
                "SELECT run_id FROM miner_runs WHERE miner_name='node2vec_embed' "
                "AND source_kg = ? ORDER BY started_at DESC LIMIT 1",
                (self.kg_path,),
            ).fetchone()
        except sqlite3.OperationalError as exc:
            self.stage_diagnostics['node2vec'] = {'status': 'unavailable', 'reason': str(exc)}
            return False
        if not run_row:
            self.stage_diagnostics['node2vec'] = {'status': 'unavailable', 'reason': 'No index run for exact source path; inspect relocation ledger'}
            return False
        run_id = run_row[0]
        self.stage_diagnostics['node2vec'] = {'status': 'unverified', 'reason': 'Exact-path run selected; freshness requires a bound graph digest', 'run_id': run_id}

        ids: List[str] = []
        vecs: List[List[float]] = []
        for r in self._results_conn.execute(
            "SELECT node_id, vector_json FROM node2vec_embed_128d WHERE run_id = ?",
            (run_id,),
        ):
            ids.append(r[0])
            vecs.append(json.loads(r[1]))
        if not ids:
            return False

        mat = _np.asarray(vecs, dtype="float32")
        _faiss.normalize_L2(mat)
        idx = _faiss.IndexFlatIP(mat.shape[1])
        idx.add(mat)
        self._n2v_faiss = idx
        self._n2v_faiss_ids = ids
        self._n2v_id_to_idx = {nid: i for i, nid in enumerate(ids)}
        return True

    def _n2v_search(self, seed_hits: List[RetrievalHit], k: int = 20) -> List[RetrievalHit]:
        """BM25-seeded expansion in node2vec space.

        Uses the centroid of the seeds' n2v vectors (those seeds that exist in
        the index) as the query point, returns top-K nodes by cosine to centroid.
        Adds "you may also want" candidates the other legs would miss.
        """
        if not self._load_n2v_index() or not seed_hits:
            return []
        seed_idx = [self._n2v_id_to_idx[h.node_id]
                    for h in seed_hits if h.node_id in self._n2v_id_to_idx]
        if not seed_idx:
            return []

        # Recover the underlying (already-normalized) vectors from the faiss index
        seed_vecs = _np.vstack([self._n2v_faiss.reconstruct(i) for i in seed_idx])
        centroid = seed_vecs.mean(axis=0, keepdims=True).astype("float32")
        _faiss.normalize_L2(centroid)

        # Ask for k + len(seeds) so we can filter seeds out after
        want = min(k + len(seed_idx), len(self._n2v_faiss_ids))
        D, I = self._n2v_faiss.search(centroid, want)

        seed_id_set = {h.node_id for h in seed_hits}
        node_meta = {n["id"]: n for n in self._nodes_index}
        hits: List[RetrievalHit] = []
        for j in range(I.shape[1]):
            if I[0][j] < 0:
                continue
            nid = self._n2v_faiss_ids[I[0][j]]
            if nid in seed_id_set:
                continue  # don't return seeds as their own neighbors
            score = float(D[0][j])
            n = node_meta.get(nid, {})
            hits.append(RetrievalHit(
                node_id=nid,
                name=str(n.get("name", nid)),
                type=str(n.get("type", "")),
                description=str(n.get("description", "")),
                score=(score + 1.0) / 2.0,
                rank=len(hits),
                evidence=[Evidence(
                    source="dense_n2v",
                    record_ids=[nid],
                    relationship="node2vec_centroid_expansion",
                    rationale=f"n2v cos-to-BM25-centroid={score:.4f} "
                              f"(seeded from {len(seed_idx)} BM25 nodes)",
                    raw_score=score,
                )],
            ))
            if len(hits) >= k:
                break
        return hits

    def _load_graph_metrics(self) -> bool:
        """Load topology_node_metrics for this KG (pagerank, gravity, bridge_weight)."""
        if self._graph_metrics is not None:
            return len(self._graph_metrics) > 0
        if not self._open_results('graph'):
            return False
        try:
            run_row = self._results_conn.execute(
                "SELECT run_id FROM miner_runs WHERE miner_name='topology' "
                "AND source_kg = ? ORDER BY started_at DESC LIMIT 1",
                (self.kg_path,),
            ).fetchone()
        except sqlite3.OperationalError as exc:
            self.stage_diagnostics['graph'] = {'status': 'unavailable', 'reason': str(exc)}
            self._graph_metrics = {}
            return False
        if not run_row:
            self.stage_diagnostics['graph'] = {'status': 'unavailable', 'reason': 'No index run for exact source path; inspect relocation ledger'}
            self._graph_metrics = {}
            return False
        run_id = run_row[0]
        self.stage_diagnostics['graph'] = {'status': 'unverified', 'reason': 'Exact-path run selected; freshness requires a bound graph digest', 'run_id': run_id}
        metrics: Dict[str, Dict[str, float]] = {}
        for r in self._results_conn.execute(
            "SELECT node_id, pagerank, gravity_score, bridge_weight FROM topology_node_metrics "
            "WHERE run_id = ?",
            (run_id,),
        ):
            metrics[r[0]] = {
                "pagerank": float(r[1] or 0),
                "gravity": float(r[2] or 0),
                "bridge": float(r[3] or 0),
            }
        self._graph_metrics = metrics
        # Normalization constants
        if metrics:
            self._graph_max_pr = max((m["pagerank"] for m in metrics.values()), default=1.0) or 1.0
            self._graph_max_gravity = max((m["gravity"] for m in metrics.values()), default=1.0) or 1.0
        return True

    def _build_adjacency(self):
        """Build 1-hop adjacency lists from source KG (used for expansion)."""
        if self._adj_out is not None: return
        out: Dict[str, List[str]] = {}
        inc: Dict[str, List[str]] = {}
        for src, tgt, _et, _w in self.adapter.load_edges():
            s, t = str(src), str(tgt)
            out.setdefault(s, []).append(t)
            inc.setdefault(t, []).append(s)
        self._adj_out = out
        self._adj_in = inc

    def _graph_score(self, node_id: str,
                     w_pr: float = 0.3, w_gravity: float = 0.2, w_bridge: float = 0.5) -> float:
        """Combined normalized graph score in [0, 1]."""
        m = (self._graph_metrics or {}).get(node_id)
        if not m: return 0.0
        pr_n = m["pagerank"] / self._graph_max_pr if self._graph_max_pr > 0 else 0
        grav_n = m["gravity"] / self._graph_max_gravity if self._graph_max_gravity > 0 else 0
        bridge = m["bridge"]  # already in [0, 1]
        return w_pr * pr_n + w_gravity * grav_n + w_bridge * bridge

    def _graph_search(
        self, seed_hits: List[RetrievalHit],
        expand_neighbors: bool = True,
        max_neighbors_per_seed: int = 3,
        top_n: int = 20,
    ) -> List[RetrievalHit]:
        """Take BM25/dense seed hits, apply graph-metric boost, optionally expand 1-hop.

        Returns re-ranked hits by graph_score (pagerank + gravity + bridge_weight).
        Adds evidence records showing the graph signal contribution.
        """
        if not self._load_graph_metrics():
            return []  # no graph metrics for this KG

        # 1. Score existing seeds by graph metrics
        node_meta = {n["id"]: n for n in self._nodes_index}
        candidates: Dict[str, RetrievalHit] = {}
        for h in seed_hits:
            g_score = self._graph_score(h.node_id)
            m = self._graph_metrics.get(h.node_id, {})
            hit_copy = RetrievalHit(
                node_id=h.node_id, name=h.name, type=h.type,
                description=h.description, score=g_score, rank=0,
                evidence=[Evidence(
                    source="graph_signal",
                    record_ids=[h.node_id],
                    relationship="topology_metrics",
                    rationale=(
                        f"pagerank={m.get('pagerank',0):.4f}, "
                        f"gravity={m.get('gravity',0):.4f}, "
                        f"bridge_weight={m.get('bridge',0):.3f} "
                        f"→ combined graph_score={g_score:.4f}"
                    ),
                    raw_score=g_score,
                )],
            )
            candidates[h.node_id] = hit_copy

        # 2. Optionally expand: 1-hop neighbors of top-5 seeds that themselves have decent graph metrics
        if expand_neighbors and seed_hits:
            self._build_adjacency()
            expansion_added = 0
            for seed in seed_hits[:5]:
                # Get all neighbors (outgoing + incoming)
                neighbors = (self._adj_out.get(seed.node_id, [])
                             + self._adj_in.get(seed.node_id, []))
                # Score each; keep only those with meaningful graph presence
                scored_nbrs = []
                for nbr in neighbors:
                    if nbr in candidates: continue  # already have it
                    if nbr not in self._graph_metrics: continue
                    g = self._graph_score(nbr)
                    if g < 0.05: continue  # too weak to matter
                    scored_nbrs.append((g, nbr))
                scored_nbrs.sort(reverse=True)
                for g, nbr in scored_nbrs[:max_neighbors_per_seed]:
                    n_data = node_meta.get(nbr, {"id": nbr, "name": nbr, "type": "", "description": ""})
                    m = self._graph_metrics.get(nbr, {})
                    candidates[nbr] = RetrievalHit(
                        node_id=nbr,
                        name=str(n_data.get("name", nbr)),
                        type=str(n_data.get("type", "")),
                        description=str(n_data.get("description", "")),
                        score=g, rank=0,
                        evidence=[Evidence(
                            source="graph_expansion",
                            record_ids=[nbr, seed.node_id],
                            relationship="one_hop_neighbor",
                            rationale=(
                                f"1-hop neighbor of '{seed.name[:30]}'; "
                                f"pagerank={m.get('pagerank',0):.4f}, "
                                f"bridge={m.get('bridge',0):.3f}"
                            ),
                            raw_score=g,
                        )],
                    )
                    expansion_added += 1

        # 3. Sort + return
        results = sorted(candidates.values(), key=lambda h: -h.score)[:top_n]
        for i, h in enumerate(results):
            h.rank = i
        return results

    def _rrf_fuse(self, pools: List[tuple], k: int = 60, top_n: int = 40) -> List[RetrievalHit]:
        """Weighted Reciprocal Rank Fusion.

        pools = [(name, weight, [RetrievalHit, ...]), ...]
        RRF formula: for each doc, score = Σ_pool (weight / (k + rank_in_pool))
        """
        # First pass: gather all unique node_ids + their per-pool ranks
        combined: Dict[str, list] = {}  # node_id -> [score, evidence, meta, pools]
        for pool_name, weight, hits in pools:
            for h in hits:
                inc = weight / (k + h.rank + 1)  # +1 to make rank 1-indexed as RRF expects
                if h.node_id not in combined:
                    combined[h.node_id] = [0.0, [], h, []]
                combined[h.node_id][0] += inc
                combined[h.node_id][1].extend(h.evidence)
                combined[h.node_id][3].append(pool_name)
        # Materialize + sort
        fused = []
        for nid, (score, evs, meta_hit, pool_names) in combined.items():
            fused_hit = RetrievalHit(
                node_id=nid, name=meta_hit.name, type=meta_hit.type,
                description=meta_hit.description,
                score=score, rank=0,
                evidence=list(evs) + [Evidence(
                    source="rrf_fusion",
                    record_ids=[nid],
                    relationship="weighted_rrf",
                    rationale=(
                        f"fused_score={score:.4f} across {len(pool_names)} legs "
                        f"({', '.join(pool_names)})"
                    ),
                    raw_score=score,
                )],
            )
            fused.append(fused_hit)
        fused.sort(key=lambda h: -h.score)
        for i, h in enumerate(fused[:top_n]):
            h.rank = i
        return fused[:top_n]

    def _rerank(self, query: str, hits: List[RetrievalHit], top_n: int) -> List[RetrievalHit]:
        """POST candidates to BGE reranker, return top-N reordered."""
        if not hits:
            return []
        documents = [(h.name + " — " + h.description).strip(" —")[:400] for h in hits]
        payload = {
            "query": query,
            "documents": documents,
            "top_n": min(top_n, len(hits)),
        }
        req = urllib.request.Request(
            f"{self.rerank_url}/v1/rerank",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.rerank_timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, json.JSONDecodeError) as e:
            # Reranker unavailable — return hits unchanged with a warning evidence
            for h in hits[:top_n]:
                h.evidence.append(Evidence(
                    source="rerank_skipped",
                    record_ids=[h.node_id],
                    relationship="rerank_unavailable",
                    rationale=f"reranker unreachable: {type(e).__name__}",
                ))
            return hits[:top_n]

        results = data.get("results", [])
        if not isinstance(results, list):
            results = []
        reranked: List[RetrievalHit] = []
        seen_indexes = set()
        for r in results:
            if not isinstance(r, dict):
                continue
            idx = r.get("index")
            if (
                not isinstance(idx, int)
                or isinstance(idx, bool)
                or idx < 0
                or idx >= len(hits)
                or idx in seen_indexes
            ):
                continue
            try:
                rel = float(r.get("relevance_score", 0.0))
            except (TypeError, ValueError):
                continue
            import math
            if not math.isfinite(rel):
                continue
            seen_indexes.add(idx)
            new_rank = len(reranked)
            h = hits[idx]
            old_rank = h.rank
            # Update score to rerank score (mapped to [0, 1] via sigmoid-like)
            # BGE relevance is a logit; sigmoid gives probability of relevance
            if rel >= 0:
                sigmoid = 1.0 / (1.0 + math.exp(-rel))
            else:
                exp_rel = math.exp(rel)
                sigmoid = exp_rel / (1.0 + exp_rel)
            h.score = sigmoid
            h.rank = new_rank
            h.evidence.append(Evidence(
                source="rerank",
                record_ids=[h.node_id],
                relationship="bge_reranker_v2_m3",
                rationale=(
                    f"BGE relevance={rel:.3f} (sigmoid={sigmoid:.3f}); "
                    f"reranked from #{old_rank} to #{new_rank}"
                ),
                raw_score=rel,
            ))
            reranked.append(h)
        if reranked:
            return reranked
        for h in hits[:top_n]:
            h.evidence.append(Evidence(
                source="rerank_skipped",
                record_ids=[h.node_id],
                relationship="rerank_malformed",
                rationale="reranker returned no valid result records",
            ))
        return hits[:top_n]

    def query(
        self,
        q: str,
        k: int = 10,
        bm25_pool: int = 20,
        dense_pool: int = 20,
        n2v_pool: int = 20,
        use_dense: bool = True,
        use_graph: bool = True,
        use_n2v: bool = True,
        graph_expand: bool = True,
        use_rerank: bool = True,
        bm25_weight: float = 1.0,
        dense_weight: float = 0.5,
        graph_weight: float = 0.5,
        n2v_weight: float = 0.4,
    ) -> List[RetrievalHit]:
        """Main entry point. Returns k hits from weighted RRF fusion + optional rerank.

        Pipeline: BM25 + dense + graph + node2vec → weighted RRF → rerank → top-K.
        """
        t0 = time.time()
        bm25_hits = self._bm25_search(q, k=bm25_pool)
        t_bm25 = time.time() - t0

        # Dense leg (structural embedding cosine)
        t0 = time.time()
        dense_hits = self._dense_search(q, k=dense_pool) if use_dense else []
        t_dense = time.time() - t0

        # Graph leg — apply topology/bridge boost to seeds + optionally expand 1-hop
        t0 = time.time()
        graph_hits: List[RetrievalHit] = []
        if use_graph and bm25_hits:
            # Use BM25 hits as seeds for graph enrichment
            graph_hits = self._graph_search(
                seed_hits=bm25_hits,
                expand_neighbors=graph_expand,
                top_n=max(bm25_pool, 20),
            )
        t_graph = time.time() - t0

        # node2vec neighborhood-similarity leg — seeded from BM25 top-K, expands
        # via centroid in n2v space. Only fires if the n2v miner ran on this KG.
        t0 = time.time()
        n2v_hits: List[RetrievalHit] = []
        if use_n2v and bm25_hits:
            n2v_hits = self._n2v_search(seed_hits=bm25_hits[:5], k=n2v_pool)
        t_n2v = time.time() - t0

        # Fuse via weighted RRF (up to 4 legs)
        t0 = time.time()
        pools = []
        if bm25_hits: pools.append(("bm25", bm25_weight, bm25_hits))
        if dense_hits: pools.append(("dense", dense_weight, dense_hits))
        if graph_hits: pools.append(("graph", graph_weight, graph_hits))
        if n2v_hits: pools.append(("n2v", n2v_weight, n2v_hits))
        if len(pools) >= 2:
            candidates = self._rrf_fuse(pools=pools, k=60,
                                        top_n=max(bm25_pool, dense_pool, n2v_pool, 20))
        elif pools:
            candidates = pools[0][2]
        else:
            candidates = []
        t_fuse = time.time() - t0

        # Rerank the fused pool
        if use_rerank and candidates:
            t0 = time.time()
            hits = self._rerank(q, candidates, top_n=k)
            t_rerank = time.time() - t0
        else:
            hits = candidates[:k]
            t_rerank = 0.0

        # Canonical ordering: score desc, node_id asc
        hits.sort(key=lambda h: (-h.score, h.node_id))
        for i, h in enumerate(hits):
            h.rank = i

        # Attach timing evidence to the batch
        for h in hits:
            h.evidence.append(Evidence(
                source="retrieval_meta",
                record_ids=[],
                relationship="timing",
                rationale=(
                    f"bm25={t_bm25*1000:.1f}ms, dense={t_dense*1000:.1f}ms, "
                    f"graph={t_graph*1000:.1f}ms, n2v={t_n2v*1000:.1f}ms, "
                    f"fuse={t_fuse*1000:.1f}ms, rerank={t_rerank*1000:.1f}ms"
                ),
            ))
        return hits

    def close(self):
        try: self.adapter.close()
        except Exception: pass
        try: self._fts_conn.close()
        except Exception: pass
        try:
            if self._results_conn: self._results_conn.close()
        except Exception: pass


def _cli():
    import argparse
    p = argparse.ArgumentParser(description="MinerRetriever CLI")
    p.add_argument("--kg", default=os.path.join(DEFAULT_KGS_DIR, "unified-kg.db"))
    p.add_argument("--results-db", default=DEFAULT_RESULTS_DB,
                   help="derived miner-results database (opened read-only)")
    p.add_argument("--query", "-q", required=True)
    p.add_argument("--k", type=int, default=10)
    p.add_argument("--no-dense", action="store_true", help="disable dense leg")
    p.add_argument("--no-graph", action="store_true", help="disable graph leg")
    p.add_argument("--no-n2v", action="store_true", help="disable node2vec leg")
    p.add_argument("--no-graph-expand", action="store_true", help="disable 1-hop expansion in graph leg")
    p.add_argument("--no-rerank", action="store_true")
    p.add_argument("--bm25-weight", type=float, default=1.0)
    p.add_argument("--dense-weight", type=float, default=0.5)
    p.add_argument("--graph-weight", type=float, default=0.5)
    p.add_argument("--n2v-weight", type=float, default=0.4)
    p.add_argument("--json", action="store_true")
    # --- F4: pass-through generation stage (rag_answer.py) ---
    p.add_argument("--generate", action="store_true",
                   help="after retrieval, call rag_answer.generate() and stream LM output")
    p.add_argument("--task", choices=["answer", "synthesis", "routing"], default="answer",
                   help="generation task preset (default: answer)")
    p.add_argument("--model", default=None,
                   help="override task's default model (lfm-8b | phi4-mini)")
    p.add_argument("--endpoint", default=None,
                   help="override LLM_ENDPOINT (default http://127.0.0.1:8090)")
    p.add_argument("--no-stream", action="store_true", help="disable SSE streaming for --generate")
    p.add_argument("--max-tokens", type=int, default=None)
    args = p.parse_args()

    r = MinerRetriever(args.kg, results_db_path=args.results_db)
    hits = r.query(
        args.query, k=args.k,
        use_dense=not args.no_dense,
        use_graph=not args.no_graph,
        use_n2v=not args.no_n2v,
        graph_expand=not args.no_graph_expand,
        use_rerank=not args.no_rerank,
        bm25_weight=args.bm25_weight,
        dense_weight=args.dense_weight,
        graph_weight=args.graph_weight,
        n2v_weight=args.n2v_weight,
    )
    if args.json:
        print(json.dumps({"query": args.query, "kg": os.path.basename(args.kg),
                          "hits": [h.to_dict() for h in hits]}, indent=2, default=str))
    else:
        print(f"Query: '{args.query}'  KG: {os.path.basename(args.kg)}  ({len(hits)} hits)")
        print("-" * 80)
        for h in hits:
            desc_snip = (h.description or "")[:60]
            print(f"#{h.rank+1}  score={h.score:.4f}  {h.name[:50]}  [{h.type}]  {desc_snip}")
        # Show timing from last hit's evidence
        if hits:
            for e in hits[-1].evidence:
                if e.source == "retrieval_meta":
                    print(f"\nTiming: {e.rationale}")

    # --- F4: optional generation stage via rag_answer.generate() ---
    if args.generate:
        from rag_answer import generate as _rag_generate  # local import: keeps LM deps optional
        print("\n" + "=" * 80)
        print(f"GENERATE  task={args.task}  model={args.model or '(preset default)'}")
        print("=" * 80)
        stream = not args.no_stream
        result = _rag_generate(
            args.query, args.kg,
            model=args.model, task=args.task, endpoint=args.endpoint,
            k=args.k, stream=stream, max_tokens=args.max_tokens,
            retriever=r,  # reuse loaded KG; rag_answer will re-query
        )
        if stream:
            for chunk in result:
                sys.stdout.write(chunk); sys.stdout.flush()
            print()
        else:
            print(result)

    r.close()


if __name__ == "__main__":
    _cli()
