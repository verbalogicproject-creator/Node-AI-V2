#!/usr/bin/env python3
"""
Simple Pattern Miner - Discover frequent query patterns

Uses frequency counting instead of full Apriori algorithm.
Optimized for small datasets (~100-1000 interactions).

Discovers:
- Most queried nodes
- Common keyword pairs (co-occurrence)
- Query sequences (command chains)

Usage:
    python3 tools/simple_pattern_miner.py
    python3 tools/simple_pattern_miner.py --min-support 3
    python3 tools/simple_pattern_miner.py --top 20

Performance Target: <30s for pattern mining batch
"""

import sqlite3
import json
import time
from pathlib import Path
from typing import Dict, List, Tuple, Any
from collections import Counter, defaultdict
from itertools import combinations
from datetime import datetime, timedelta


class SimplePatternMiner:
    """
    Lightweight pattern miner using frequency counting.

    No complex algorithms - just count things and find patterns.
    """

    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.conn = sqlite3.connect(db_path)
        self.cursor = self.conn.cursor()

    def _ensure_patterns_table(self):
        """Create query_patterns table if it doesn't exist"""
        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS query_patterns (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                pattern_type TEXT NOT NULL,
                pattern TEXT NOT NULL,
                count INTEGER NOT NULL,
                confidence REAL,
                metadata TEXT,
                discovered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(pattern_type, pattern)
            )
        """)
        self.conn.commit()

    def get_interactions(self, days: int = 30) -> List[Dict[str, Any]]:
        """
        Get recent interactions from log.

        Args:
            days: Number of days to look back

        Returns:
            List of interaction dicts
        """
        cutoff_time = time.time() - (days * 24 * 60 * 60)

        self.cursor.execute("""
            SELECT
                id, session_id, timestamp, command_type, query_text,
                result_count, top_result_id, dimension_filter, search_mode,
                session_context
            FROM interaction_log
            WHERE timestamp >= ?
            ORDER BY timestamp ASC
        """, (cutoff_time,))

        interactions = []
        for row in self.cursor.fetchall():
            interactions.append({
                'id': row[0],
                'session_id': row[1],
                'timestamp': row[2],
                'command_type': row[3],
                'query_text': row[4],
                'result_count': row[5],
                'top_result_id': row[6],
                'dimension_filter': row[7],
                'search_mode': row[8],
                'session_context': json.loads(row[9]) if row[9] else {}
            })

        return interactions

    def find_frequent_nodes(
        self,
        interactions: List[Dict[str, Any]],
        min_support: int = 2
    ) -> List[Tuple[str, int]]:
        """
        Find most frequently queried nodes.

        Args:
            interactions: List of interactions
            min_support: Minimum number of occurrences

        Returns:
            List of (node_query, count) tuples sorted by frequency
        """
        node_counts = Counter()

        for interaction in interactions:
            query_text = interaction.get('query_text')
            if query_text:
                # Count this query
                node_counts[query_text] += 1

                # Also count top result if available
                top_result = interaction.get('top_result_id')
                if top_result:
                    node_counts[top_result] += 1

        # Filter by min support
        frequent = [(node, count) for node, count in node_counts.items()
                    if count >= min_support]

        # Sort by frequency descending
        frequent.sort(key=lambda x: x[1], reverse=True)

        return frequent

    def find_keyword_pairs(
        self,
        interactions: List[Dict[str, Any]],
        min_support: int = 2
    ) -> List[Tuple[Tuple[str, str], int]]:
        """
        Find common keyword pairs (co-occurrence).

        Args:
            interactions: List of interactions
            min_support: Minimum number of occurrences

        Returns:
            List of ((keyword1, keyword2), count) tuples
        """
        pair_counts = Counter()

        for interaction in interactions:
            query_text = interaction.get('query_text')
            if not query_text:
                continue

            # Split into keywords
            keywords = query_text.lower().split()

            # Skip very short queries
            if len(keywords) < 2:
                continue

            # Count all pairs
            for k1, k2 in combinations(sorted(keywords), 2):
                pair_counts[(k1, k2)] += 1

        # Filter by min support
        frequent = [(pair, count) for pair, count in pair_counts.items()
                    if count >= min_support]

        # Sort by frequency descending
        frequent.sort(key=lambda x: x[1], reverse=True)

        return frequent

    def find_command_sequences(
        self,
        interactions: List[Dict[str, Any]],
        min_support: int = 2
    ) -> List[Tuple[Tuple[str, str], int]]:
        """
        Find common command sequences (query chains).

        Args:
            interactions: List of interactions
            min_support: Minimum number of occurrences

        Returns:
            List of ((command1, command2), count) tuples
        """
        sequence_counts = Counter()

        # Group by session
        by_session = defaultdict(list)
        for interaction in interactions:
            session_id = interaction['session_id']
            by_session[session_id].append(interaction)

        # Find command pairs in each session
        for session_id, session_interactions in by_session.items():
            # Sort by timestamp
            session_interactions.sort(key=lambda x: x['timestamp'])

            # Extract command types
            commands = [i['command_type'] for i in session_interactions]

            # Count sequential pairs
            for i in range(len(commands) - 1):
                pair = (commands[i], commands[i + 1])
                sequence_counts[pair] += 1

        # Filter by min support
        frequent = [(pair, count) for pair, count in sequence_counts.items()
                    if count >= min_support]

        # Sort by frequency descending
        frequent.sort(key=lambda x: x[1], reverse=True)

        return frequent

    def find_search_mode_patterns(
        self,
        interactions: List[Dict[str, Any]]
    ) -> Dict[str, int]:
        """
        Find distribution of search modes.

        Args:
            interactions: List of interactions

        Returns:
            Dict of search_mode -> count
        """
        mode_counts = Counter()

        for interaction in interactions:
            if interaction['command_type'] == 'query':
                mode = interaction.get('search_mode', 'unknown')
                mode_counts[mode] += 1

        return dict(mode_counts)

    def store_patterns(
        self,
        frequent_nodes: List[Tuple[str, int]],
        keyword_pairs: List[Tuple[Tuple[str, str], int]],
        command_sequences: List[Tuple[Tuple[str, str], int]],
        search_modes: Dict[str, int]
    ):
        """
        Store discovered patterns in database.

        Args:
            frequent_nodes: List of frequent node queries
            keyword_pairs: List of frequent keyword pairs
            command_sequences: List of frequent command sequences
            search_modes: Dict of search mode distribution
        """
        # Clear existing patterns
        self.cursor.execute("DELETE FROM query_patterns")

        # Store frequent nodes
        for node, count in frequent_nodes:
            self.cursor.execute("""
                INSERT INTO query_patterns (pattern_type, pattern, count, confidence)
                VALUES (?, ?, ?, ?)
            """, ('frequent_node', node, count, None))

        # Store keyword pairs
        for (k1, k2), count in keyword_pairs:
            pattern = f"{k1} + {k2}"
            self.cursor.execute("""
                INSERT INTO query_patterns (pattern_type, pattern, count, confidence)
                VALUES (?, ?, ?, ?)
            """, ('keyword_pair', pattern, count, None))

        # Store command sequences
        for (c1, c2), count in command_sequences:
            pattern = f"{c1} → {c2}"
            self.cursor.execute("""
                INSERT INTO query_patterns (pattern_type, pattern, count, confidence)
                VALUES (?, ?, ?, ?)
            """, ('command_sequence', pattern, count, None))

        # Store search mode distribution
        for mode, count in search_modes.items():
            self.cursor.execute("""
                INSERT INTO query_patterns (pattern_type, pattern, count, confidence)
                VALUES (?, ?, ?, ?)
            """, ('search_mode', mode, count, None))

        self.conn.commit()

    def mine_patterns(
        self,
        min_support: int = 2,
        days: int = 30,
        top_n: int = 20
    ) -> Dict[str, Any]:
        """
        Mine patterns from interaction log.

        Args:
            min_support: Minimum occurrences for a pattern
            days: Number of days to look back
            top_n: Number of top patterns to return

        Returns:
            Dict with pattern discovery results
        """
        start_time = time.time()

        # Ensure patterns table exists
        self._ensure_patterns_table()

        # Get interactions
        interactions = self.get_interactions(days=days)

        if not interactions:
            return {
                'error': 'No interactions found in the specified time period',
                'total_interactions': 0
            }

        # Find patterns
        frequent_nodes = self.find_frequent_nodes(interactions, min_support)[:top_n]
        keyword_pairs = self.find_keyword_pairs(interactions, min_support)[:top_n]
        command_sequences = self.find_command_sequences(interactions, min_support)[:top_n]
        search_modes = self.find_search_mode_patterns(interactions)

        # Store patterns
        self.store_patterns(frequent_nodes, keyword_pairs, command_sequences, search_modes)

        # Calculate stats
        elapsed_ms = int((time.time() - start_time) * 1000)

        return {
            'total_interactions': len(interactions),
            'time_range_days': days,
            'patterns_discovered': {
                'frequent_nodes': len(frequent_nodes),
                'keyword_pairs': len(keyword_pairs),
                'command_sequences': len(command_sequences),
                'search_modes': len(search_modes)
            },
            'top_patterns': {
                'frequent_nodes': frequent_nodes,
                'keyword_pairs': keyword_pairs,
                'command_sequences': command_sequences,
                'search_modes': search_modes
            },
            'execution_time_ms': elapsed_ms,
            'min_support': min_support
        }

    def close(self):
        """Close database connection"""
        if self.conn:
            self.conn.close()


def main():
    import argparse

    parser = argparse.ArgumentParser(description='Simple pattern miner for interaction logs')
    parser.add_argument('--db', type=str,
                        default='flags/unified-kg.db',
                        help='Path to database')
    parser.add_argument('--min-support', type=int, default=2,
                        help='Minimum occurrences for a pattern')
    parser.add_argument('--days', type=int, default=30,
                        help='Number of days to look back')
    parser.add_argument('--top', type=int, default=20,
                        help='Number of top patterns to show')

    args = parser.parse_args()

    db_path = Path(args.db)
    if not db_path.exists():
        print(f"Error: Database not found: {db_path}")
        return

    print(f"Mining patterns from {db_path}...")
    print(f"  Min support: {args.min_support}")
    print(f"  Time range: {args.days} days")
    print(f"  Top N: {args.top}")
    print()

    miner = SimplePatternMiner(db_path)
    try:
        results = miner.mine_patterns(
            min_support=args.min_support,
            days=args.days,
            top_n=args.top
        )

        if 'error' in results:
            print(f"Error: {results['error']}")
            return

        # Display results
        print(f"✓ Pattern mining complete!")
        print(f"  Total interactions analyzed: {results['total_interactions']}")
        print(f"  Execution time: {results['execution_time_ms']}ms")
        print()

        patterns = results['patterns_discovered']
        print(f"Patterns discovered:")
        print(f"  - Frequent nodes: {patterns['frequent_nodes']}")
        print(f"  - Keyword pairs: {patterns['keyword_pairs']}")
        print(f"  - Command sequences: {patterns['command_sequences']}")
        print(f"  - Search modes: {patterns['search_modes']}")
        print()

        # Show top patterns
        top = results['top_patterns']

        if top['frequent_nodes']:
            print("Top frequent nodes:")
            for node, count in top['frequent_nodes'][:10]:
                print(f"  {count:3d}x  {node}")
            print()

        if top['keyword_pairs']:
            print("Top keyword pairs:")
            for (k1, k2), count in top['keyword_pairs'][:10]:
                print(f"  {count:3d}x  {k1} + {k2}")
            print()

        if top['command_sequences']:
            print("Top command sequences:")
            for (c1, c2), count in top['command_sequences'][:10]:
                print(f"  {count:3d}x  {c1} → {c2}")
            print()

        if top['search_modes']:
            print("Search mode distribution:")
            for mode, count in top['search_modes'].items():
                print(f"  {count:3d}x  {mode}")

    finally:
        miner.close()


if __name__ == "__main__":
    main()
