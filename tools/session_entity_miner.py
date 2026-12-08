#!/usr/bin/env python3
"""
SessionEntityMiner — session-window entity co-occurrence + entity lifecycles.

Targets KGs where entities/nodes are grouped by session:

  A. session_kg.db      — sessions + entities + entity_tags
  B. unified_memory.db  — sessions + memory_entries + kg_entities + memory_links
  C. eyal_kg.db         — kg_nodes with session/session_id foreign keys (probed)
  D. memorylog.db       — entries + tags + sessions
  E. any KG with a `sessions` table + a way to join to entities

Auto-detects the join structure. Mines:

  1. Session sizes (# entities touched per session)
  2. Entity co-occurrence in same session (top pairs)
  3. Entity lifecycles: first-seen / last-seen / span
  4. Session-to-entity heatmap: dominant entities per session

Output tables:
  session_entity_pairs(run_id, entity_a, entity_b, cooccurrence_count)
  session_summaries(run_id, session_id, entity_count, unique_types)
  entity_lifecycles(run_id, entity_id, name, first_session, last_session, session_count)
"""
from __future__ import annotations
import os, sys, json, time, sqlite3
from collections import Counter, defaultdict
from typing import List, Dict, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from base_miner import BaseMiner, DEFAULT_RESULTS_DB  # noqa: E402


# Signatures for detecting session-entity schemas: (session_table, entity_table, join_pattern)
SESSION_SCHEMAS = [
    # (sess_table, ent_table, join_desc)
    # join_desc: fn to build (session_id, entity_id) rows
    ("sessions", "kg_entities", "session_id_in_entity"),
    ("sessions", "memory_entries", "session_id_in_entry"),
    ("sessions", "entities", "session_id_in_entity"),
    ("sessions", "memory_links", "shared_session"),
    ("session_registry", "kg_entities", "session_id_in_entity"),
]


class SessionEntityMiner(BaseMiner):
    MINER_NAME = "session_entity"
    MAX_PAIRS_TO_STORE = 3000

    def detail_ddl(self) -> List[str]:
        return [
            """CREATE TABLE IF NOT EXISTS session_entity_pairs (
                run_id TEXT NOT NULL,
                entity_a TEXT,
                entity_b TEXT,
                cooccurrence_count INTEGER,
                PRIMARY KEY (run_id, entity_a, entity_b)
            )""",
            """CREATE INDEX IF NOT EXISTS idx_sepairs_count
                ON session_entity_pairs(run_id, cooccurrence_count DESC)""",
            """CREATE TABLE IF NOT EXISTS session_summaries (
                run_id TEXT NOT NULL,
                session_id TEXT,
                entity_count INTEGER,
                unique_types INTEGER,
                PRIMARY KEY (run_id, session_id)
            )""",
            """CREATE TABLE IF NOT EXISTS entity_lifecycles (
                run_id TEXT NOT NULL,
                entity_id TEXT,
                name TEXT,
                first_session TEXT,
                last_session TEXT,
                session_count INTEGER,
                PRIMARY KEY (run_id, entity_id)
            )""",
        ]

    def _find_join(self) -> Optional[Tuple[str, str, str]]:
        """Return (session_table, entity_table, session_fk_col_in_entity) if a valid
        session→entity join can be built; else None."""
        conn = self.adapter.conn
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}

        # Look for pairs where the entity table has a session_id-ish FK
        session_candidates = [t for t in ("sessions", "session_registry") if t in tables]
        entity_candidates = [t for t in ("kg_entities", "memory_entries", "entities", "entries", "memory_links") if t in tables]

        for sess_t in session_candidates:
            for ent_t in entity_candidates:
                cols = [r[1] for r in conn.execute(f"PRAGMA table_info({ent_t})").fetchall()]
                for fk in ("session_id", "sessionId", "session"):
                    if fk in cols:
                        return (sess_t, ent_t, fk)
        return None

    def _extract_session_entities(self, sess_t: str, ent_t: str, fk: str) -> Dict[str, List[Tuple[str, str, Optional[str]]]]:
        """Return {session_id: [(entity_id, entity_name, entity_type)]}"""
        conn = self.adapter.conn
        ent_cols = [r[1] for r in conn.execute(f"PRAGMA table_info({ent_t})").fetchall()]
        id_col = "id" if "id" in ent_cols else (
            "entity_id" if "entity_id" in ent_cols else ent_cols[0])
        name_col = "name" if "name" in ent_cols else (
            "entity_name" if "entity_name" in ent_cols else None)
        type_col = "entity_type" if "entity_type" in ent_cols else (
            "type" if "type" in ent_cols else None)

        select_cols = [f"{fk} as sid", f"{id_col} as eid"]
        if name_col: select_cols.append(f"{name_col} as ename")
        else: select_cols.append("NULL as ename")
        if type_col: select_cols.append(f"{type_col} as etype")
        else: select_cols.append("NULL as etype")

        try:
            rows = conn.execute(
                f"SELECT {', '.join(select_cols)} FROM {ent_t} WHERE {fk} IS NOT NULL"
            ).fetchall()
        except sqlite3.OperationalError:
            return {}

        by_session: Dict[str, List[Tuple[str, str, Optional[str]]]] = defaultdict(list)
        for r in rows:
            sid = str(r[0])
            eid = str(r[1])
            ename = str(r[2]) if r[2] is not None else eid
            etype = str(r[3]) if r[3] is not None else None
            by_session[sid].append((eid, ename, etype))
        return dict(by_session)

    def run(self) -> Dict:
        join = self._find_join()
        if not join:
            self.register_run(0, 0)
            summary = {"skipped": "no session→entity join detected"}
            self.finalize(summary)
            return summary
        sess_t, ent_t, fk = join

        by_session = self._extract_session_entities(sess_t, ent_t, fk)
        if not by_session:
            self.register_run(0, 0)
            summary = {"skipped": f"join {sess_t}.{fk} → {ent_t} returned 0 rows"}
            self.finalize(summary)
            return summary

        # For scale bound: skip sessions with insane entity counts (would explode C(n,2))
        MAX_ENT_PER_SESSION = 50

        self.register_run(sum(len(v) for v in by_session.values()), 0)

        # 1. Co-occurrence pairs
        pair_counts = Counter()
        entity_names: Dict[str, str] = {}
        entity_sessions: Dict[str, set] = defaultdict(set)
        entity_types: Dict[str, str] = {}

        for sid, entities in by_session.items():
            # Cap entities per session
            if len(entities) > MAX_ENT_PER_SESSION:
                entities = entities[:MAX_ENT_PER_SESSION]
            eids = []
            for eid, ename, etype in entities:
                eids.append(eid)
                entity_names[eid] = ename
                entity_sessions[eid].add(sid)
                if etype: entity_types[eid] = etype
            # Pairs
            for i in range(len(eids)):
                for j in range(i + 1, len(eids)):
                    a, b = eids[i], eids[j]
                    if a > b: a, b = b, a
                    pair_counts[(a, b)] += 1

        # Persist top pairs
        cur = self.results.cursor()
        top_pairs = pair_counts.most_common(self.MAX_PAIRS_TO_STORE)
        for (a, b), c in top_pairs:
            cur.execute(
                "INSERT OR REPLACE INTO session_entity_pairs VALUES (?,?,?,?)",
                (self.run_id, a, b, c)
            )

        # 2. Session summaries
        for sid, entities in by_session.items():
            types = {e[2] for e in entities if e[2]}
            cur.execute(
                "INSERT OR REPLACE INTO session_summaries VALUES (?,?,?,?)",
                (self.run_id, sid, len(entities), len(types))
            )

        # 3. Entity lifecycles
        # (first_session and last_session as string sort — best we can do without timestamps)
        for eid, sessions in entity_sessions.items():
            ordered = sorted(sessions)
            cur.execute(
                "INSERT OR REPLACE INTO entity_lifecycles VALUES (?,?,?,?,?,?)",
                (self.run_id, eid, entity_names.get(eid, eid), ordered[0], ordered[-1], len(ordered))
            )

        self.results.commit()

        # Summary stats
        session_sizes = [len(v) for v in by_session.values()]
        summary = {
            "join_schema": f"{sess_t}.{fk} → {ent_t}",
            "session_count": len(by_session),
            "total_entity_touches": sum(session_sizes),
            "unique_entities": len(entity_sessions),
            "avg_entities_per_session": round(sum(session_sizes) / max(len(by_session), 1), 2),
            "max_entities_per_session": max(session_sizes) if session_sizes else 0,
            "unique_pairs": len(pair_counts),
            "top_pairs_stored": len(top_pairs),
            "top_5_pairs": [
                {"a": entity_names.get(a, a), "b": entity_names.get(b, b), "count": c}
                for (a, b), c in top_pairs[:5]
            ],
            "top_5_recurring_entities": [
                {"entity": entity_names.get(eid, eid), "sessions": len(s)}
                for eid, s in sorted(entity_sessions.items(), key=lambda x: -len(x[1]))[:5]
            ],
            "duration_s": round(time.time() - self.started_at, 2),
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
            m = SessionEntityMiner(path, results_db)
            summary = m.run()
            m.close()
            if not summary.get("error") and not summary.get("skipped"):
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
        m = SessionEntityMiner(args.kg, args.results_db)
        print(json.dumps(m.run(), indent=2, default=str))
        m.close()
    elif args.all:
        for r in mine_all(results_db=args.results_db):
            print(json.dumps(r, indent=2, default=str))
