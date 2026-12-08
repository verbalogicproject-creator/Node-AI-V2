#!/usr/bin/env python3
"""
FTSTopicMiner — TF-IDF + co-occurrence topic mining over SQLite FTS5 indexes.

Targets any KG with an `*_fts` table (unified-master.db has `unified_nodes_fts`).
FTS5 already indexed the tokens — we exploit that instead of re-tokenizing.

Mines:

  1. Vocabulary — SELECT * FROM {fts_table}_vocab (term, doc frequency, total occurrences)
  2. IDF-weighted top terms — the "descriptive" vocabulary
  3. Term co-occurrence — pure Python from the source-table text columns
  4. Latent topics via co-occurrence clustering (connected components in
     term-similarity graph at threshold)

Output tables:
  fts_vocabulary(run_id, term, doc_freq, total_occurrences, idf)
  fts_term_cooccurrence(run_id, term_a, term_b, count)
  fts_topics(run_id, topic_id, terms_json, size)
"""
from __future__ import annotations
import os, sys, json, time, re, sqlite3, math
from collections import Counter, defaultdict
from typing import List, Dict, Optional

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from base_miner import BaseMiner, DEFAULT_RESULTS_DB  # noqa: E402


WORD_RX = re.compile(r"\b[a-zA-Z][a-zA-Z0-9_]{2,}\b")
STOP = {"the", "a", "an", "of", "for", "and", "or", "in", "on", "to", "with", "is", "are",
        "how", "what", "why", "when", "which", "this", "that", "from", "by", "at", "as",
        "be", "was", "were", "will", "can", "not", "if", "but", "have", "has", "had",
        "you", "your", "we", "our", "they", "their", "it", "its"}


def tokenize(s: str) -> List[str]:
    if not s: return []
    return [t.lower() for t in WORD_RX.findall(str(s)) if t.lower() not in STOP and len(t) > 2]


class FTSTopicMiner(BaseMiner):
    MINER_NAME = "fts_topic"
    MAX_VOCAB_STORE = 500
    MAX_COOCCURRENCE_STORE = 2000
    COOCCURRENCE_THRESHOLD = 3      # min shared docs to link terms
    TOP_TERMS_FOR_TOPICS = 300      # top-N terms considered for co-occurrence graph

    def detail_ddl(self) -> List[str]:
        return [
            """CREATE TABLE IF NOT EXISTS fts_vocabulary (
                run_id TEXT NOT NULL,
                term TEXT,
                doc_freq INTEGER,
                total_occurrences INTEGER,
                idf REAL,
                rank INTEGER
            )""",
            """CREATE INDEX IF NOT EXISTS idx_fts_vocab
                ON fts_vocabulary(run_id, doc_freq DESC)""",
            """CREATE TABLE IF NOT EXISTS fts_term_cooccurrence (
                run_id TEXT NOT NULL,
                term_a TEXT,
                term_b TEXT,
                count INTEGER,
                PRIMARY KEY (run_id, term_a, term_b)
            )""",
            """CREATE TABLE IF NOT EXISTS fts_topics (
                run_id TEXT NOT NULL,
                topic_id INTEGER,
                terms_json TEXT,
                size INTEGER,
                PRIMARY KEY (run_id, topic_id)
            )""",
        ]

    def _find_fts_table(self) -> Optional[str]:
        conn = self.adapter.conn
        tables_row = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        for row in tables_row:
            name = row[0]
            if name.endswith("_fts") and not any(
                name.endswith(sfx) for sfx in ("_fts_data", "_fts_config", "_fts_content",
                                                "_fts_docsize", "_fts_idx")):
                return name
        return None

    def _text_columns(self, base_table: str) -> List[str]:
        """Return likely text columns of the source table backing an FTS5 index."""
        conn = self.adapter.conn
        try:
            cols_info = conn.execute(f"PRAGMA table_info({base_table})").fetchall()
        except sqlite3.OperationalError:
            return []
        text_cols = []
        for r in cols_info:
            col_name, col_type = r[1], (r[2] or "").upper()
            if "TEXT" in col_type or "CHAR" in col_type or "CLOB" in col_type:
                text_cols.append(col_name)
        return text_cols

    def run(self) -> Dict:
        fts_table = self._find_fts_table()
        if not fts_table:
            self.register_run(0, 0)
            summary = {"skipped": "no FTS5 table detected"}
            self.finalize(summary)
            return summary

        # Base table = fts_table without "_fts"
        base_table = fts_table[:-4] if fts_table.endswith("_fts") else fts_table
        conn = self.adapter.conn

        # Verify base table exists
        try:
            n_docs = conn.execute(f"SELECT COUNT(*) FROM {base_table}").fetchone()[0]
        except sqlite3.OperationalError:
            self.register_run(0, 0)
            summary = {"skipped": f"base table {base_table} not found"}
            self.finalize(summary)
            return summary

        # 1. Query FTS5 vocab (if available)
        vocab: Dict[str, tuple] = {}
        vocab_table = f"{base_table}_fts_vocab"
        try:
            # FTS5 vocab virtual table
            conn.execute(f"CREATE VIRTUAL TABLE IF NOT EXISTS temp.tmp_vocab USING fts5vocab({fts_table}, 'row')")
            rows = conn.execute("SELECT term, doc, cnt FROM temp.tmp_vocab").fetchall()
            for term, doc_freq, occurrences in rows:
                if term and len(term) > 2 and term.lower() not in STOP:
                    vocab[term.lower()] = (doc_freq or 0, occurrences or 0)
            conn.execute("DROP TABLE IF EXISTS temp.tmp_vocab")
        except sqlite3.OperationalError:
            # Fallback: tokenize the base table ourselves
            text_cols = self._text_columns(base_table)
            if not text_cols:
                self.register_run(0, 0)
                summary = {"skipped": "no text columns to tokenize"}
                self.finalize(summary)
                return summary
            doc_freq_counter = Counter()
            occ_counter = Counter()
            select_cols = ", ".join(text_cols)
            try:
                rows = conn.execute(f"SELECT {select_cols} FROM {base_table}").fetchall()
            except sqlite3.OperationalError:
                self.register_run(0, 0)
                summary = {"skipped": "could not read base table"}
                self.finalize(summary)
                return summary
            for row in rows:
                combined = " ".join(str(v) for v in row if v is not None)
                toks = tokenize(combined)
                for t in toks: occ_counter[t] += 1
                for t in set(toks): doc_freq_counter[t] += 1
            for term in doc_freq_counter:
                vocab[term] = (doc_freq_counter[term], occ_counter[term])

        if not vocab:
            self.register_run(0, 0)
            summary = {"skipped": "empty vocabulary"}
            self.finalize(summary)
            return summary

        self.register_run(n_docs, len(vocab))
        cur = self.results.cursor()

        # 2. Compute IDF and persist top vocabulary
        vocab_ranked = sorted(vocab.items(), key=lambda x: -x[1][0])
        for rank, (term, (df, occ)) in enumerate(vocab_ranked[:self.MAX_VOCAB_STORE]):
            idf = math.log((n_docs + 1) / (df + 1)) + 1
            cur.execute(
                "INSERT INTO fts_vocabulary VALUES (?,?,?,?,?,?)",
                (self.run_id, term, df, occ, round(idf, 4), rank)
            )

        # 3. Term co-occurrence: pick top N vocab terms, scan docs, count pair co-occurrence
        text_cols = self._text_columns(base_table)
        top_terms = {t for t, _ in vocab_ranked[:self.TOP_TERMS_FOR_TOPICS]}
        pair_counts = Counter()
        if text_cols:
            select_cols = ", ".join(text_cols)
            try:
                rows = conn.execute(f"SELECT {select_cols} FROM {base_table}").fetchall()
            except sqlite3.OperationalError:
                rows = []
            for row in rows:
                combined = " ".join(str(v) for v in row if v is not None)
                toks = set(tokenize(combined)) & top_terms
                toks_list = sorted(toks)
                for i in range(len(toks_list)):
                    for j in range(i + 1, len(toks_list)):
                        pair_counts[(toks_list[i], toks_list[j])] += 1

        # Store top pairs (above threshold)
        stored_pairs = 0
        for (a, b), c in pair_counts.most_common(self.MAX_COOCCURRENCE_STORE):
            if c < self.COOCCURRENCE_THRESHOLD: break
            cur.execute(
                "INSERT OR REPLACE INTO fts_term_cooccurrence VALUES (?,?,?,?)",
                (self.run_id, a, b, c)
            )
            stored_pairs += 1

        # 4. Latent topics via connected components of term-similarity graph
        # Union-find on terms
        parent = {}
        def find(x):
            parent.setdefault(x, x)
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x
        def union(a, b):
            ra, rb = find(a), find(b)
            if ra != rb: parent[ra] = rb

        for (a, b), c in pair_counts.items():
            if c >= self.COOCCURRENCE_THRESHOLD:
                union(a, b)

        topics: Dict[str, List[str]] = defaultdict(list)
        for term in top_terms:
            if term in parent:
                topics[find(term)].append(term)

        # Only store topics with ≥2 terms
        topic_list = sorted(
            [(root, terms) for root, terms in topics.items() if len(terms) >= 2],
            key=lambda x: -len(x[1])
        )
        for topic_id, (_, terms) in enumerate(topic_list):
            cur.execute(
                "INSERT OR REPLACE INTO fts_topics VALUES (?,?,?,?)",
                (self.run_id, topic_id, json.dumps(terms[:30]), len(terms))
            )

        self.results.commit()

        summary = {
            "fts_table": fts_table,
            "base_table": base_table,
            "doc_count": n_docs,
            "vocabulary_size": len(vocab),
            "top_vocab_stored": min(self.MAX_VOCAB_STORE, len(vocab)),
            "cooccurrence_pairs": stored_pairs,
            "topics_found": len(topic_list),
            "top_5_topics": [
                {"size": len(t[1]), "sample_terms": t[1][:8]}
                for t in topic_list[:5]
            ],
            "top_10_terms": [
                {"term": t, "df": df, "occurrences": occ}
                for t, (df, occ) in vocab_ranked[:10]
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
            m = FTSTopicMiner(path, results_db)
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
        m = FTSTopicMiner(args.kg, args.results_db)
        print(json.dumps(m.run(), indent=2, default=str))
        m.close()
    elif args.all:
        for r in mine_all(results_db=args.results_db):
            print(json.dumps(r, indent=2, default=str))
