#!/usr/bin/env python3
"""
Markov Predictor - Next-Node Suggestion System

Learns user navigation patterns from interaction logs to predict
what nodes/commands the user is likely to query next.

Uses first-order Markov chains:
- P(next_node | current_node) = frequency(current → next) / frequency(current)
- Simple, fast, interpretable
- No need for higher-order chains (Week 4 optimization)

Database: Reads from interaction_log in unified-kg.db

Usage:
    predictor = MarkovPredictor(db_path)
    suggestions = predictor.predict_next_nodes("prompt_caching", top_k=5)
    # Returns: ["batch_processing", "cost_optimization", ...]
"""

import sqlite3
import json
import time
from pathlib import Path
from typing import List, Dict, Optional, Tuple, Any
from collections import defaultdict, Counter


class MarkovPredictor:
    """
    First-order Markov chain predictor for next-node suggestions.

    Learns from interaction_log:
    - User queries node A, then queries node B
    - Builds transition matrix: P(B | A)
    - Predicts: Given current node, what's next?
    """

    def __init__(self, db_path: Path):
        """
        Initialize Markov predictor.

        Args:
            db_path: Path to unified-kg.db (contains interaction_log)
        """
        self.db_path = db_path
        self.conn = None
        self.cursor = None
        self.history_available = False
        self.history_status = "unavailable"
        try:
            path = Path(db_path).expanduser().resolve(strict=True)
            self.conn = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
            self.cursor = self.conn.cursor()
            columns = {row[1] for row in self.conn.execute("PRAGMA table_info(interaction_log)")}
            required = {"session_id", "query_text", "top_result_id", "timestamp", "command_type"}
            self.history_available = required.issubset(columns)
            self.history_status = "available" if self.history_available else "missing_history_schema"
        except (OSError, sqlite3.Error):
            if self.conn:
                self.conn.close()
            self.conn = self.cursor = None

        # Transition matrix: {node_a: {node_b: count}}
        self.transitions = defaultdict(lambda: Counter())

        # Node visit counts: {node: total_visits}
        self.node_counts = Counter()

        # Load transitions from database
        self._load_transitions()

    def _load_transitions(self):
        """
        Load transition counts from interaction_log.

        Builds first-order Markov chain:
        - Read sequential queries from same session
        - Count transitions: node_i → node_i+1
        """

        if not self.history_available:
            return
        # Get all interactions grouped by session, ordered by time
        self.cursor.execute("""
            SELECT session_id, query_text, top_result_id, timestamp
            FROM interaction_log
            WHERE command_type IN ('query', 'traverse')
            ORDER BY session_id, timestamp ASC
        """)

        rows = self.cursor.fetchall()

        # Group by session
        by_session = defaultdict(list)
        for session_id, query_text, top_result_id, timestamp in rows:
            # Use top_result_id if available, else query_text
            node = top_result_id if top_result_id else query_text
            if node:
                by_session[session_id].append((node, timestamp))

        # Build transition matrix
        for session_id, nodes_timestamps in by_session.items():
            # Extract just nodes
            nodes = [n for n, t in nodes_timestamps]

            # Count sequential transitions
            for i in range(len(nodes) - 1):
                current = nodes[i]
                next_node = nodes[i + 1]

                # Skip self-loops (same query repeated)
                if current == next_node:
                    continue

                # Count transition
                self.transitions[current][next_node] += 1
                self.node_counts[current] += 1

    def predict_next_nodes(
        self,
        current_node: str,
        top_k: int = 5,
        min_confidence: float = 0.05
    ) -> List[Dict[str, Any]]:
        """
        Predict next likely nodes given current node.

        Args:
            current_node: Current node user is viewing
            top_k: Number of predictions to return
            min_confidence: Minimum transition probability (default: 5%)

        Returns:
            List of predictions with probabilities:
            [
                {
                    'node': 'batch_processing',
                    'probability': 0.45,
                    'count': 12,
                    'confidence': 'high'
                },
                ...
            ]
        """

        if current_node not in self.transitions:
            return []  # No history for this node

        # Get transition counts for this node
        next_counts = self.transitions[current_node]
        total_transitions = self.node_counts[current_node]

        if total_transitions == 0:
            return []

        # Calculate probabilities
        predictions = []
        for next_node, count in next_counts.items():
            probability = count / total_transitions

            # Filter by minimum confidence
            if probability < min_confidence:
                continue

            # Classify confidence level
            if probability >= 0.5:
                confidence = 'very_high'
            elif probability >= 0.3:
                confidence = 'high'
            elif probability >= 0.15:
                confidence = 'medium'
            else:
                confidence = 'low'

            predictions.append({
                'node': next_node,
                'probability': probability,
                'count': count,
                'confidence': confidence
            })

        # Sort by probability descending
        predictions.sort(key=lambda x: x['probability'], reverse=True)

        return predictions[:top_k]

    def predict_next_command(
        self,
        current_command: str,
        top_k: int = 3
    ) -> List[Dict[str, Any]]:
        """
        Predict next likely command given current command.

        Similar to predict_next_nodes but for command sequences.

        Args:
            current_command: Current command (query, traverse, path, etc.)
            top_k: Number of predictions

        Returns:
            List of command predictions with probabilities
        """

        if not self.history_available:
            return []
        # Get command sequences from interaction log
        self.cursor.execute("""
            SELECT session_id, command_type, timestamp
            FROM interaction_log
            ORDER BY session_id, timestamp ASC
        """)

        rows = self.cursor.fetchall()

        # Group by session
        by_session = defaultdict(list)
        for session_id, command_type, timestamp in rows:
            by_session[session_id].append(command_type)

        # Build command transition matrix
        cmd_transitions = defaultdict(lambda: Counter())
        cmd_counts = Counter()

        for session_id, commands in by_session.items():
            for i in range(len(commands) - 1):
                current_cmd = commands[i]
                next_cmd = commands[i + 1]

                # Skip self-loops
                if current_cmd == next_cmd:
                    continue

                cmd_transitions[current_cmd][next_cmd] += 1
                cmd_counts[current_cmd] += 1

        # Get predictions
        if current_command not in cmd_transitions:
            return []

        next_counts = cmd_transitions[current_command]
        total = cmd_counts[current_command]

        if total == 0:
            return []

        predictions = []
        for next_cmd, count in next_counts.items():
            probability = count / total
            predictions.append({
                'command': next_cmd,
                'probability': probability,
                'count': count
            })

        predictions.sort(key=lambda x: x['probability'], reverse=True)
        return predictions[:top_k]

    def get_transition_matrix(self, normalize: bool = True) -> Dict[str, Dict[str, float]]:
        """
        Get full transition matrix.

        Args:
            normalize: If True, return probabilities; if False, return counts

        Returns:
            Dict of {node_a: {node_b: probability/count}}
        """

        if not normalize:
            # Return raw counts
            return {
                node: dict(next_counts)
                for node, next_counts in self.transitions.items()
            }

        # Normalize to probabilities
        matrix = {}
        for node, next_counts in self.transitions.items():
            total = self.node_counts[node]
            if total > 0:
                matrix[node] = {
                    next_node: count / total
                    for next_node, count in next_counts.items()
                }

        return matrix

    def get_most_visited_nodes(self, top_k: int = 10) -> List[Tuple[str, int]]:
        """
        Get most frequently visited nodes.

        Args:
            top_k: Number of top nodes to return

        Returns:
            List of (node, visit_count) tuples
        """
        return self.node_counts.most_common(top_k)

    def get_dead_ends(self, min_visits: int = 3) -> List[str]:
        """
        Find nodes that users visit but rarely navigate from.

        "Dead ends" = nodes with visits but few outgoing transitions.
        Could indicate:
        - Terminal nodes (users found what they need)
        - Nodes needing better connections

        Args:
            min_visits: Minimum visits to consider

        Returns:
            List of node names
        """

        dead_ends = []

        for node, visit_count in self.node_counts.items():
            if visit_count < min_visits:
                continue

            # Count outgoing transitions
            outgoing_count = sum(self.transitions[node].values())

            # Dead end if <20% of visits lead to navigation
            if outgoing_count < visit_count * 0.2:
                dead_ends.append(node)

        return dead_ends

    def get_hubs(self, min_connections: int = 5) -> List[Tuple[str, int]]:
        """
        Find hub nodes - nodes with many outgoing connections.

        Hubs indicate:
        - Starting points for exploration
        - Central concepts in the knowledge graph

        Args:
            min_connections: Minimum unique outgoing nodes

        Returns:
            List of (node, unique_outgoing_count) tuples
        """

        hubs = []

        for node, next_counts in self.transitions.items():
            unique_outgoing = len(next_counts)

            if unique_outgoing >= min_connections:
                hubs.append((node, unique_outgoing))

        # Sort by outgoing count descending
        hubs.sort(key=lambda x: x[1], reverse=True)

        return hubs

    def get_statistics(self) -> Dict[str, Any]:
        """
        Get Markov chain statistics.

        Returns:
            Dict with stats about the learned model
        """

        total_nodes = len(self.node_counts)
        total_transitions = sum(self.node_counts.values())
        unique_edges = sum(len(next_counts) for next_counts in self.transitions.values())

        # Calculate sparsity
        max_possible_edges = total_nodes * total_nodes
        sparsity = 1.0 - (unique_edges / max_possible_edges) if max_possible_edges > 0 else 0

        # Average branching factor
        avg_branching = unique_edges / total_nodes if total_nodes > 0 else 0

        return {
            'total_nodes': total_nodes,
            'total_transitions': total_transitions,
            'unique_edges': unique_edges,
            'sparsity': sparsity,
            'avg_branching_factor': avg_branching,
            'most_visited': self.get_most_visited_nodes(5),
            'hubs': self.get_hubs(5)[:5],
            'dead_ends_count': len(self.get_dead_ends())
        }

    def close(self):
        """Close database connection"""
        if self.conn:
            self.conn.close()


def main():
    """CLI interface for Markov predictor"""
    import argparse

    parser = argparse.ArgumentParser(description='Markov-based next-node prediction')
    parser.add_argument('--db', type=str,
                        default='flags/unified-kg.db',
                        help='Path to database')
    parser.add_argument('--node', type=str,
                        help='Current node to predict from')
    parser.add_argument('--command', type=str,
                        help='Current command to predict next command from')
    parser.add_argument('--stats', action='store_true',
                        help='Show Markov chain statistics')
    parser.add_argument('--hubs', action='store_true',
                        help='Show hub nodes')
    parser.add_argument('--dead-ends', action='store_true',
                        help='Show dead-end nodes')
    parser.add_argument('--top-k', type=int, default=5,
                        help='Number of predictions to show')

    args = parser.parse_args()

    db_path = Path(args.db)
    if not db_path.exists():
        print(f"Error: Database not found: {db_path}")
        return

    print(f"Loading Markov predictor from {db_path}...")
    predictor = MarkovPredictor(db_path)

    try:
        if args.stats:
            # Show statistics
            stats = predictor.get_statistics()

            print("\n" + "=" * 60)
            print("Markov Chain Statistics")
            print("=" * 60)

            print(f"\nTotal nodes: {stats['total_nodes']}")
            print(f"Total transitions: {stats['total_transitions']}")
            print(f"Unique edges: {stats['unique_edges']}")
            print(f"Sparsity: {stats['sparsity']:.2%}")
            print(f"Avg branching factor: {stats['avg_branching_factor']:.2f}")
            print(f"Dead ends count: {stats['dead_ends_count']}")

            print(f"\nMost visited nodes:")
            for node, count in stats['most_visited']:
                print(f"  {count:3d}x  {node}")

            if stats['hubs']:
                print(f"\nHub nodes (most outgoing connections):")
                for node, outgoing in stats['hubs']:
                    print(f"  {outgoing:2d} →  {node}")

        elif args.hubs:
            # Show hubs
            hubs = predictor.get_hubs(min_connections=3)

            print("\n" + "=" * 60)
            print("Hub Nodes (Starting Points for Exploration)")
            print("=" * 60)

            if not hubs:
                print("\nNo hub nodes found")
            else:
                print(f"\nFound {len(hubs)} hubs:\n")
                for node, outgoing_count in hubs[:args.top_k]:
                    print(f"  {outgoing_count:2d} connections →  {node}")

        elif args.dead_ends:
            # Show dead ends
            dead_ends = predictor.get_dead_ends(min_visits=2)

            print("\n" + "=" * 60)
            print("Dead-End Nodes (Terminal/Poorly Connected)")
            print("=" * 60)

            if not dead_ends:
                print("\nNo dead ends found")
            else:
                print(f"\nFound {len(dead_ends)} dead ends:\n")
                for node in dead_ends[:args.top_k]:
                    visits = predictor.node_counts[node]
                    outgoing = sum(predictor.transitions[node].values())
                    print(f"  {node}")
                    print(f"    Visits: {visits}, Outgoing: {outgoing} ({outgoing/visits:.0%})")

        elif args.node:
            # Predict next nodes
            predictions = predictor.predict_next_nodes(args.node, top_k=args.top_k)

            print("\n" + "=" * 60)
            print(f"Predictions from: {args.node}")
            print("=" * 60)

            if not predictions:
                print("\nNo predictions available (node not in history)")
            else:
                print(f"\nNext likely nodes ({len(predictions)}):\n")
                for i, pred in enumerate(predictions, 1):
                    print(f"{i}. {pred['node']}")
                    print(f"   Probability: {pred['probability']:.1%} ({pred['confidence']})")
                    print(f"   Observed: {pred['count']}x")

        elif args.command:
            # Predict next command
            predictions = predictor.predict_next_command(args.command, top_k=args.top_k)

            print("\n" + "=" * 60)
            print(f"Predictions after: {args.command}")
            print("=" * 60)

            if not predictions:
                print("\nNo predictions available")
            else:
                print(f"\nNext likely commands ({len(predictions)}):\n")
                for i, pred in enumerate(predictions, 1):
                    print(f"{i}. {pred['command']}")
                    print(f"   Probability: {pred['probability']:.1%}")
                    print(f"   Observed: {pred['count']}x")

        else:
            # Default: show stats
            stats = predictor.get_statistics()
            print(f"\n✓ Markov predictor loaded")
            print(f"  Nodes: {stats['total_nodes']}")
            print(f"  Transitions: {stats['total_transitions']}")
            print(f"  Edges: {stats['unique_edges']}")
            print(f"\nUse --help for available commands")

    finally:
        predictor.close()


if __name__ == "__main__":
    main()
