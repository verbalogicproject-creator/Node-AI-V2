#!/usr/bin/env python3
"""
UsagePatternMiner — upgraded interaction-based pattern miner.

Extends the original `simple_pattern_miner` to work on multiple session/log-store
schemas, not just `interaction_log`:

  A. interaction_log (Node-AI REPL — top_result_id, query_text, command_type, ...)
  B. query_logs (query_log.db)
  C. session_registry + session_state_transitions (nlke_registry.db)
  D. sessions + memory_entries (unified_memory.db)
  E. entries + sessions (memorylog.db)
  F. sessions + specifications + implementations + pattern_usage (development_insights.db)

Auto-detects which log store is present. Mines:

  1. Frequent items (top nodes / queries / commands by count)
  2. Keyword pairs (co-occurrence in text fields, if present)
  3. Sequences (ordered pairs, if timestamps present)
  4. Search-mode / command-mode distribution (if categorical fields present)

Output tables:
  usage_frequent_items(run_id, item, count, item_type)
  usage_sequences(run_id, seq_a, seq_b, count)
  usage_pair_cooccurrence(run_id, term_a, term_b, count)
"""
from __future__ import annotations
import os, sys, json, time, re, sqlite3
from collections import Counter
from typing import List, Dict, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from base_miner import BaseMiner, DEFAULT_RESULTS_DB  # noqa: E402


# Log-store detection matrix: (table_name, has_signal)
LOG_STORES = [
    ("interaction_log", ["top_result_id", "query_text", "command_type", "timestamp"]),
    ("query_logs", ["query_text", "timestamp"]),
    ("session_registry", ["session_id", "created_at"]),
    ("sessions", ["session_id", "started_at"]),
    ("entries", ["content", "created_at"]),
    ("memory_entries", ["content", "created_at"]),
    ("pattern_usage", ["pattern", "used_at"]),
    ("query_outcomes", ["query_id", "outcome"]),
]

WORD_RX = re.compile(r"\b[a-zA-Z][a-zA-Z0-9_]{2,}\b")
STOP = {"the", "a", "an", "of", "for", "and", "or", "in", "on", "to", "with", "is", "are",
        "how", "what", "why", "when", "which", "this", "that", "from", "by", "at", "as"}


def tokenize(s: str) -> List[str]:
    if not s: return []
    return [t.lower() for t in WORD_RX.findall(str(s)) if t.lower() not in STOP]


class UsagePatternMiner(BaseMiner):
    MINER_NAME = "usage_pattern"

    def detail_ddl(self) -> List[str]:
        return [
            """CREATE TABLE IF NOT EXISTS usage_frequent_items (
                run_id TEXT NOT NULL,
                item TEXT,
                count INTEGER,
                item_type TEXT,
                idx INTEGER
            )""",
            """CREATE INDEX IF NOT EXISTS idx_usage_frequent
                ON usage_frequent_items(run_id, item_type, count DESC)""",
            """CREATE TABLE IF NOT EXISTS usage_sequences (
                run_id TEXT NOT NULL,
                seq_a TEXT,
                seq_b TEXT,
                count INTEGER,
                seq_type TEXT
            )""",
            """CREATE TABLE IF NOT EXISTS usage_pair_cooccurrence (
                run_id TEXT NOT NULL,
                term_a TEXT,
                term_b TEXT,
                count INTEGER
            )""",
            """CREATE INDEX IF NOT EXISTS idx_usage_pair
                ON usage_pair_cooccurrence(run_id, count DESC)""",
        ]

    def _detect_log_stores(self) -> List[Tuple[str, List[str]]]:
        """Return list of (table_name, [available_cols]) for present log-store tables."""
        conn = self.adapter.conn
        tables_row = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        tables = {r[0] for r in tables_row}
        stores = []
        for tname, wanted_cols in LOG_STORES:
            if tname not in tables: continue
            try:
                cols = [r[1] for r in conn.execute(f"PRAGMA table_info({tname})").fetchall()]
            except sqlite3.OperationalError:
                continue
            present = [c for c in wanted_cols if c in cols]
            if present:
                stores.append((tname, present, cols))
        return stores

    def _mine_frequent_items(self, table: str, cols: List[str], all_cols: List[str],
                             cur, top_n: int = 50) -> Dict:
        """Mine top-N frequent values from key text/categorical columns of the table."""
        counts = {"total_rows": 0}
        try:
            counts["total_rows"] = self.adapter.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        except sqlite3.OperationalError:
            return counts

        # Frequent items from each key column
        for col in cols:
            try:
                q = f"SELECT {col}, COUNT(*) as c FROM {table} WHERE {col} IS NOT NULL AND {col} != '' GROUP BY {col} ORDER BY c DESC LIMIT {top_n}"
                rows = self.adapter.conn.execute(q).fetchall()
            except sqlite3.OperationalError:
                continue
            item_type = f"{table}:{col}"
            for i, (item, c) in enumerate(rows):
                cur.execute(
                    "INSERT INTO usage_frequent_items VALUES (?,?,?,?,?)",
                    (self.run_id, str(item)[:200], c, item_type, i)
                )
            counts[f"{col}_distinct_top"] = len(rows)
        return counts

    def _mine_keyword_pairs(self, table: str, text_col: str, cur, top_n: int = 30) -> int:
        """Mine word-pair co-occurrence from a text column."""
        try:
            rows = self.adapter.conn.execute(
                f"SELECT {text_col} FROM {table} WHERE {text_col} IS NOT NULL"
            ).fetchall()
        except sqlite3.OperationalError:
            return 0
        pair_counts = Counter()
        for (text,) in rows:
            tokens = tokenize(text)
            unique_tokens = sorted(set(tokens))
            for i in range(len(unique_tokens)):
                for j in range(i + 1, len(unique_tokens)):
                    pair_counts[(unique_tokens[i], unique_tokens[j])] += 1
        top_pairs = pair_counts.most_common(top_n)
        for a, b in top_pairs:
            cur.execute(
                "INSERT INTO usage_pair_cooccurrence VALUES (?,?,?,?)",
                (self.run_id, a[0], a[1], b)
            )
        return len(top_pairs)

    def _mine_sequences(self, table: str, cur, top_n: int = 30) -> int:
        """Mine sequential command/action pairs (requires timestamp + session_id + command_type)."""
        cols = [r[1] for r in self.adapter.conn.execute(f"PRAGMA table_info({table})").fetchall()]
        if not all(c in cols for c in ("session_id", "timestamp", "command_type")):
            return 0
        try:
            rows = self.adapter.conn.execute(
                f"SELECT session_id, timestamp, command_type FROM {table} "
                f"WHERE command_type IS NOT NULL ORDER BY session_id, timestamp"
            ).fetchall()
        except sqlite3.OperationalError:
            return 0
        seq_counts = Counter()
        by_session: Dict[str, List[str]] = {}
        for sid, ts, ct in rows:
            by_session.setdefault(str(sid), []).append(str(ct))
        for sid, cmds in by_session.items():
            for i in range(len(cmds) - 1):
                seq_counts[(cmds[i], cmds[i+1])] += 1
        top_seqs = seq_counts.most_common(top_n)
        for (a, b), c in top_seqs:
            cur.execute(
                "INSERT INTO usage_sequences VALUES (?,?,?,?,?)",
                (self.run_id, a, b, c, f"{table}:command_type")
            )
        return len(top_seqs)

    def run(self) -> Dict:
        # We deliberately don't need a graph — this is a log-store miner.
        # Register with 0 nodes/edges; use adapter only for conn.
        stores = self._detect_log_stores()
        if not stores:
            self.register_run(0, 0)
            summary = {"error": "no log-store tables detected"}
            self.finalize(summary)
            return summary

        self.register_run(len(stores), 0)

        cur = self.results.cursor()
        summary = {"log_stores_found": [s[0] for s in stores], "per_store": {}}
        total_freq_items = 0
        total_pairs = 0
        total_seqs = 0

        for tname, key_cols, all_cols in stores:
            store_stats = self._mine_frequent_items(tname, key_cols, all_cols, cur)
            # Attempt keyword-pair mining on text-y columns
            text_cols = [c for c in ("query_text", "content", "description", "pattern", "outcome") if c in all_cols]
            for tc in text_cols:
                p = self._mine_keyword_pairs(tname, tc, cur)
                total_pairs += p
                store_stats[f"pairs_from_{tc}"] = p
            # Sequence mining on interaction_log-like tables
            seq = self._mine_sequences(tname, cur)
            if seq:
                total_seqs += seq
                store_stats["sequences"] = seq
            summary["per_store"][tname] = store_stats
            total_freq_items += store_stats.get("total_rows", 0)

        self.results.commit()

        summary.update({
            "total_rows_mined": total_freq_items,
            "total_keyword_pairs": total_pairs,
            "total_sequences": total_seqs,
            "duration_s": round(time.time() - self.started_at, 2),
        })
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
            m = UsagePatternMiner(path, results_db)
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
        m = UsagePatternMiner(args.kg, args.results_db)
        print(json.dumps(m.run(), indent=2, default=str))
        m.close()
    elif args.all:
        for r in mine_all(results_db=args.results_db):
            print(json.dumps(r, indent=2, default=str))
