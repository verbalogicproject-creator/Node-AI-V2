#!/usr/bin/env python3
"""
UniversalGraphAdapter — schema-agnostic graph loader for the eco-system KGs.

Auto-detects the KG's schema and normalizes to a single (nodes, edges) shape
that downstream miners can consume regardless of source structure.

Supported schemas (checked in priority order):

  A. Node-AI:       nodes(id, name, type, source_kg) + edges(from_node, to_node, type, weight)
  B. KG-Registry:   kg_nodes(id, name, ...) + kg_edges(source, target, ...)
  C. Unified-RAG:   unified_nodes(id, name, ...) + unified_edges(source, target, ...)
  D. Memory-Graph:  kg_entities + memory_links [+ sessions]      (unified_memory)
  E. Content-KG:    content_nodes + usage_patterns [+ content_embeddings]  (llm_brain_kg)
  F. Multi-Table:   16-table gemini-3-pro-kg — attempts nodes+edges then content_nodes
  G. Entity-only:   entities(...) [+ document_entities for co-occurrence edges]
  H. Pure-embed:    doc_embeddings only — no graph (routes to EmbeddingClusterMiner)

Utility DBs (cache/error/session-log) are marked schema='utility' and yield 0 nodes.
"""
from __future__ import annotations
import sqlite3
from pathlib import Path
from typing import Dict, List, Tuple, Optional


class UniversalGraphAdapter:
    """Auto-detects KG schema; yields normalized nodes + edges."""

    def __init__(self, db_path: str):
        self.db_path = db_path
        path = Path(db_path).expanduser().resolve(strict=True)
        self.conn = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)
        self.conn.row_factory = sqlite3.Row
        self.schema = self._detect_schema()

    def _tables(self) -> List[str]:
        c = self.conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        return [r[0] for r in c.fetchall()]

    def _cols(self, table: str) -> List[str]:
        try:
            c = self.conn.execute(f"PRAGMA table_info({table})")
            return [r[1] for r in c.fetchall()]
        except sqlite3.Error:
            return []

    def _detect_schema(self) -> Dict:
        tables = set(self._tables())

        # A. Node-AI
        if "nodes" in tables and "edges" in tables:
            nc, ec = self._cols("nodes"), self._cols("edges")
            return dict(
                schema_name="node-ai",
                node_table="nodes",
                node_id_col=self._pick(nc, ["id", "node_id", "entity_id"]),
                node_name_col=self._pick(nc, ["name", "title"]),
                node_type_col=self._pick(nc, ["type", "node_type"]),
                edge_table="edges",
                edge_src=self._pick(ec, ["from_node", "source_node_id", "source_id", "source", "from"]),
                edge_tgt=self._pick(ec, ["to_node", "target_node_id", "target_id", "target", "to"]),
                edge_type_col=self._pick(ec, ["type", "edge_type", "relation_type", "relation"]),
                edge_weight_col=self._pick(ec, ["weight"]),
            )

        # B. KG-Registry
        if "kg_nodes" in tables and "kg_edges" in tables:
            nc, ec = self._cols("kg_nodes"), self._cols("kg_edges")
            return dict(
                schema_name="kg-registry",
                node_table="kg_nodes",
                node_id_col=self._pick(nc, ["id"]),
                node_name_col=self._pick(nc, ["name"]),
                node_type_col=self._pick(nc, ["type", "node_type"]),
                edge_table="kg_edges",
                edge_src=self._pick(ec, ["source", "source_node_id", "source_id", "from_node", "from"]),
                edge_tgt=self._pick(ec, ["target", "target_node_id", "target_id", "to_node", "to"]),
                edge_type_col=self._pick(ec, ["type", "edge_type"]),
                edge_weight_col=self._pick(ec, ["weight"]),
            )

        # C. Unified-RAG
        if "unified_nodes" in tables and "unified_edges" in tables:
            nc, ec = self._cols("unified_nodes"), self._cols("unified_edges")
            return dict(
                schema_name="unified-rag",
                node_table="unified_nodes",
                node_id_col=self._pick(nc, ["id", "node_id"]),
                node_name_col=self._pick(nc, ["name", "title"]),
                node_type_col=self._pick(nc, ["type", "node_type"]),
                edge_table="unified_edges",
                edge_src=self._pick(ec, ["source", "source_node_id", "source_id", "from_node", "from"]),
                edge_tgt=self._pick(ec, ["target", "target_node_id", "target_id", "to_node", "to"]),
                edge_type_col=self._pick(ec, ["edge_type", "type"]),
                edge_weight_col=self._pick(ec, ["weight"]),
            )

        # D. Memory-Graph (unified_memory.db)
        if "kg_entities" in tables and "memory_links" in tables:
            nc, ec = self._cols("kg_entities"), self._cols("memory_links")
            return dict(
                schema_name="memory-graph",
                node_table="kg_entities",
                node_id_col=self._pick(nc, ["id", "entity_id"]),
                node_name_col=self._pick(nc, ["name", "entity_name"]),
                node_type_col=self._pick(nc, ["entity_type", "type"]),
                edge_table="memory_links",
                edge_src=self._pick(ec, ["source", "from_entity", "source_entity", "from_node"]),
                edge_tgt=self._pick(ec, ["target", "to_entity", "target_entity", "to_node"]),
                edge_type_col=self._pick(ec, ["link_type", "relation", "type"]),
                edge_weight_col=self._pick(ec, ["weight", "strength"]),
            )

        # E. Content-KG (llm_brain_kg.db)
        if "content_nodes" in tables:
            nc = self._cols("content_nodes")
            edge_table = "usage_patterns" if "usage_patterns" in tables else None
            ec = self._cols(edge_table) if edge_table else []
            return dict(
                schema_name="content-kg",
                node_table="content_nodes",
                node_id_col=self._pick(nc, ["id", "node_id"]),
                node_name_col=self._pick(nc, ["name", "title", "content_name"]),
                node_type_col=self._pick(nc, ["node_type", "content_type", "type"]),
                edge_table=edge_table,
                edge_src=self._pick(ec, ["source", "source_node", "from_node", "pattern_source"]) if ec else None,
                edge_tgt=self._pick(ec, ["target", "target_node", "to_node", "pattern_target"]) if ec else None,
                edge_type_col=self._pick(ec, ["pattern_type", "type"]) if ec else None,
                edge_weight_col=self._pick(ec, ["frequency", "weight", "count"]) if ec else None,
            )

        # G. Entity-only (with optional co-occurrence via document_entities)
        if "entities" in tables:
            nc = self._cols("entities")
            has_doc_ent = "document_entities" in tables
            return dict(
                schema_name="entity-only",
                node_table="entities",
                node_id_col=self._pick(nc, ["id", "entity_id"]),
                node_name_col=self._pick(nc, ["name", "entity_name"]),
                node_type_col=self._pick(nc, ["entity_type", "type"]),
                edge_table="document_entities" if has_doc_ent else None,
                edge_src=None, edge_tgt=None, edge_type_col=None, edge_weight_col=None,
                cooccurrence_mode=has_doc_ent,
            )

        # F. Multi-Table (gemini-3-pro-kg-style) — best-effort probe
        # Any table whose name contains 'node' and any containing 'edge' or 'relation'
        node_candidates = [t for t in tables if "node" in t.lower() and "meta" not in t.lower()]
        edge_candidates = [t for t in tables if "edge" in t.lower() or "relation" in t.lower() or "link" in t.lower()]
        if node_candidates and edge_candidates:
            nt, et = node_candidates[0], edge_candidates[0]
            nc, ec = self._cols(nt), self._cols(et)
            return dict(
                schema_name="probed:" + nt + "/" + et,
                node_table=nt,
                node_id_col=self._pick(nc, ["id", "node_id", "entity_id"]),
                node_name_col=self._pick(nc, ["name", "title"]),
                node_type_col=self._pick(nc, ["type", "node_type"]),
                edge_table=et,
                edge_src=self._pick(ec, ["source", "source_node_id", "source_id", "from_node", "from"]),
                edge_tgt=self._pick(ec, ["target", "target_node_id", "target_id", "to_node", "to"]),
                edge_type_col=self._pick(ec, ["type", "edge_type", "relation"]),
                edge_weight_col=self._pick(ec, ["weight"]),
            )

        # H. Pure-embed (doc_embeddings)
        if "doc_embeddings" in tables and len([t for t in tables if not t.startswith("sqlite_")]) <= 2:
            return dict(schema_name="pure-embed", node_table=None, edge_table=None)

        # Utility / unknown
        return dict(schema_name="unknown", node_table=None, edge_table=None)

    @staticmethod
    def _pick(cols: List[str], candidates: List[str]) -> Optional[str]:
        """Return first matching column name from candidates, case-insensitive; None if none match."""
        cs = {c.lower(): c for c in cols}
        for cand in candidates:
            if cand.lower() in cs:
                return cs[cand.lower()]
        return None

    def load_nodes(self) -> List[Dict]:
        s = self.schema
        if not s.get("node_table") or not s.get("node_id_col"):
            return []
        cols = [s["node_id_col"]]
        if s.get("node_name_col"): cols.append(s["node_name_col"])
        if s.get("node_type_col"): cols.append(s["node_type_col"])
        sql = f"SELECT {', '.join(cols)} FROM {s['node_table']}"
        try:
            rows = self.conn.execute(sql).fetchall()
        except sqlite3.Error:
            return []
        out = []
        for r in rows:
            d = {"id": r[0]}
            i = 1
            if s.get("node_name_col"):
                d["name"] = r[i]; i += 1
            if s.get("node_type_col"):
                d["type"] = r[i]; i += 1
            out.append(d)
        return out

    def load_edges(self) -> List[Tuple[str, str, str, float]]:
        s = self.schema
        if not s.get("edge_table"):
            return []
        if s.get("cooccurrence_mode"):
            return self._synthesize_cooccurrence_edges()
        if not s.get("edge_src") or not s.get("edge_tgt"):
            return []
        cols = [s["edge_src"], s["edge_tgt"]]
        if s.get("edge_type_col"): cols.append(s["edge_type_col"])
        if s.get("edge_weight_col"): cols.append(s["edge_weight_col"])
        sql = f"SELECT {', '.join(cols)} FROM {s['edge_table']}"
        try:
            rows = self.conn.execute(sql).fetchall()
        except sqlite3.Error:
            return []
        out = []
        for r in rows:
            src, tgt = r[0], r[1]
            if src is None or tgt is None:
                continue
            i = 2
            etype = r[i] if s.get("edge_type_col") else "edge"
            if s.get("edge_type_col"): i += 1
            w = 1.0
            if s.get("edge_weight_col"):
                try: w = float(r[i]) if r[i] is not None else 1.0
                except (TypeError, ValueError): w = 1.0
            out.append((str(src), str(tgt), str(etype) if etype else "edge", w))
        return out

    def _synthesize_cooccurrence_edges(self) -> List[Tuple[str, str, str, float]]:
        """For entity-only KGs with document_entities: build entity-entity edges from shared docs."""
        cols = self._cols("document_entities")
        doc_col = self._pick(cols, ["document_id", "doc_id", "source_doc"])
        ent_col = self._pick(cols, ["entity_id", "id"])
        if not doc_col or not ent_col:
            return []
        try:
            rows = self.conn.execute(
                f"SELECT {doc_col}, {ent_col} FROM document_entities LIMIT 100000"
            ).fetchall()
        except sqlite3.Error:
            return []
        docmap: Dict[str, List[str]] = {}
        for r in rows:
            d, e = r[0], r[1]
            if d is None or e is None: continue
            docmap.setdefault(str(d), []).append(str(e))
        edges = []
        for _, ents in docmap.items():
            if len(ents) > 20:
                ents = ents[:20]  # bound per-doc quadratic explosion
            for i in range(len(ents)):
                for j in range(i + 1, len(ents)):
                    edges.append((ents[i], ents[j], "cooccurrence", 1.0))
        return edges

    def stats(self) -> Dict:
        n = self.load_nodes()
        e = self.load_edges()
        return {
            "schema": self.schema.get("schema_name"),
            "node_count": len(n),
            "edge_count": len(e),
        }

    def close(self):
        try: self.conn.close()
        except Exception: pass


def _cli():
    import os, sys, time
    default_dir = "/root/reasoning-graph/systems/eco-system/extra/kgs"
    d = sys.argv[1] if len(sys.argv) > 1 else default_dir
    if os.path.isfile(d):
        ad = UniversalGraphAdapter(d)
        print(ad.stats())
        return
    print(f"{'db':<42} {'schema':<20} {'nodes':>8} {'edges':>8} {'time':>7}")
    print("-" * 90)
    ok = 0
    for f in sorted(os.listdir(d)):
        if not f.endswith(".db"): continue
        if any(x in f for x in [".backup", ".bak", ".pre-copy"]): continue
        p = os.path.join(d, f)
        try:
            t0 = time.time()
            ad = UniversalGraphAdapter(p)
            n = ad.load_nodes()
            e = ad.load_edges()
            ad.close()
            dt = time.time() - t0
            print(f"{f:<42} {ad.schema.get('schema_name','?'):<20} {len(n):>8} {len(e):>8} {dt:>6.2f}s")
            if len(n) > 0: ok += 1
        except Exception as ex:
            print(f"{f:<42} FAIL: {type(ex).__name__}: {str(ex)[:40]}")
    print(f"\nSuccessfully adapted (nodes>0): {ok}")


if __name__ == "__main__":
    _cli()
