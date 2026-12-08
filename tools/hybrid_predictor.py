#!/usr/bin/env python3
"""
Hybrid Predictor - Multi-Level Fallback Prediction System

Solves the "cold start problem" for node prediction using 4-level fallback:
- Level 1: Markov (personalized history) - Best when available
- Level 2: Global patterns (aggregate behavior) - Fallback for new nodes
- Level 3: Semantic similarity (content-based) - Fallback for rare nodes
- Level 4: Graph structure (topology-based) - Ultimate fallback

Week 7 Priority 3 Implementation.
"""

import sqlite3
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from repl.graph_access import open_graph_connection
from typing import List, Dict, Any, Optional, Tuple
from collections import Counter

# Import Markov predictor (Level 1)
from markov_predictor import MarkovPredictor


class HybridPredictor:
    """
    Multi-level prediction with intelligent fallback.

    Prediction Strategy:
    1. Try Markov (if user has history for this node)
    2. Try global patterns (aggregate of all users)
    3. Try semantic similarity (based on embeddings)
    4. Try graph structure (direct edges)

    Each level has different characteristics:
    - Level 1: Most personalized, but requires history
    - Level 2: Popular choices, crowd-sourced wisdom
    - Level 3: Content similarity, discovers related nodes
    - Level 4: Always works, structural connections
    """

    def __init__(self, db_path: Path, history_db_path: Optional[Path] = None):
        """
        Initialize hybrid predictor.

        Args:
            db_path: Path to unified-kg.db
        """
        self.db_path = db_path
        self.conn = open_graph_connection(db_path)
        self.cursor = self.conn.cursor()

        # Level 1: Markov predictor
        try:
            self.markov = MarkovPredictor(history_db_path if history_db_path is not None else db_path)
        except Exception:
            self.conn.close()
            raise
        embedding_columns = {row[1] for row in self.conn.execute("PRAGMA table_info(embeddings)")}
        self._has_embeddings = {"node_id", "dimensions"}.issubset(embedding_columns)

    def predict(
        self,
        node_id: str,
        top_k: int = 5,
        min_confidence: float = 0.05
    ) -> Dict[str, Any]:
        """
        Predict next nodes with multi-level fallback.

        Args:
            node_id: Current node to predict from
            top_k: Number of predictions to return
            min_confidence: Minimum confidence threshold

        Returns:
            Dict with predictions and metadata about which level was used
        """

        # Try each level in order
        predictions, level, source = self._try_all_levels(
            node_id, top_k, min_confidence
        )

        return {
            'success': len(predictions) > 0,
            'current_node': node_id,
            'predictions': predictions,
            'level': level,
            'source': source,
            'source_description': self._get_level_description(level)
        }

    def _try_all_levels(
        self,
        node_id: str,
        top_k: int,
        min_confidence: float
    ) -> Tuple[List[Dict[str, Any]], int, str]:
        """
        Try all prediction levels until one succeeds.

        Returns:
            (predictions, level_number, source_name)
        """

        # Level 1: Markov (personalized)
        predictions = self._level1_markov(node_id, top_k, min_confidence)
        if predictions:
            return predictions, 1, 'markov'

        # Level 2: Global patterns
        predictions = self._level2_global(node_id, top_k, min_confidence)
        if predictions:
            return predictions, 2, 'global'

        # Level 3: Semantic similarity
        predictions = self._level3_semantic(node_id, top_k)
        if predictions:
            return predictions, 3, 'semantic'

        # Level 4: Graph structure (always returns something)
        predictions = self._level4_graph(node_id, top_k)
        return predictions, 4, 'graph'

    def _level1_markov(
        self,
        node_id: str,
        top_k: int,
        min_confidence: float
    ) -> List[Dict[str, Any]]:
        """
        Level 1: Markov chain predictions (personalized history).

        Uses actual user navigation patterns from interaction_log.
        Best predictions when history exists.
        """

        predictions = self.markov.predict_next_nodes(
            node_id,
            top_k=top_k,
            min_confidence=min_confidence
        )

        return predictions

    def _level2_global(
        self,
        node_id: str,
        top_k: int,
        min_confidence: float
    ) -> List[Dict[str, Any]]:
        """
        Level 2: Global pattern predictions (aggregate behavior).

        When no personal history, use what most users do.
        Aggregates transitions across ALL sessions.
        """

        if not self.markov.history_available:
            return []
        # History is separate from the read-only source graph.
        self.markov.cursor.execute("""
            SELECT
                il2.top_result_id as next_node,
                COUNT(*) as transition_count
            FROM interaction_log il1
            JOIN interaction_log il2
                ON il1.session_id = il2.session_id
                AND il2.timestamp > il1.timestamp
            WHERE il1.top_result_id = ?
                AND il2.top_result_id IS NOT NULL
                AND il2.top_result_id != ?
            GROUP BY il2.top_result_id
            ORDER BY transition_count DESC
            LIMIT ?
        """, (node_id, node_id, top_k))

        rows = self.markov.cursor.fetchall()

        if not rows:
            return []

        # Calculate total for probability
        total = sum(count for _, count in rows)

        predictions = []
        for next_node, count in rows:
            probability = count / total

            if probability < min_confidence:
                continue

            # Classify confidence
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

        return predictions

    def _level3_semantic(
        self,
        node_id: str,
        top_k: int
    ) -> List[Dict[str, Any]]:
        """
        Level 3: Semantic similarity predictions (content-based).

        Uses embeddings to find semantically similar nodes.
        Discovers related content even without navigation history.
        """

        if not self._has_embeddings:
            return []
        # Check if embeddings exist for this node
        self.cursor.execute("""
            SELECT dimensions
            FROM embeddings
            WHERE node_id = ?
        """, (node_id,))

        row = self.cursor.fetchone()
        if not row:
            return []  # No embedding available

        # Parse embedding
        try:
            target_embedding = json.loads(row[0])
        except (json.JSONDecodeError, TypeError):
            return []

        # Find similar nodes using cosine similarity
        self.cursor.execute("""
            SELECT node_id, dimensions
            FROM embeddings
            WHERE node_id != ?
        """, (node_id,))

        rows = self.cursor.fetchall()

        similarities = []
        for other_node_id, embedding_json in rows:
            try:
                other_embedding = json.loads(embedding_json)

                # Cosine similarity
                similarity = self._cosine_similarity(target_embedding, other_embedding)
                similarities.append((other_node_id, similarity))
            except (json.JSONDecodeError, TypeError):
                continue

        # Sort by similarity descending
        similarities.sort(key=lambda x: x[1], reverse=True)

        # Take top-k
        predictions = []
        for other_node_id, similarity in similarities[:top_k]:
            # Classify confidence based on similarity score
            if similarity >= 0.9:
                confidence = 'very_high'
            elif similarity >= 0.75:
                confidence = 'high'
            elif similarity >= 0.6:
                confidence = 'medium'
            else:
                confidence = 'low'

            predictions.append({
                'node': other_node_id,
                'probability': similarity,  # Use similarity as proxy for probability
                'count': 0,  # No count for semantic similarity
                'confidence': confidence
            })

        return predictions

    def _level4_graph(
        self,
        node_id: str,
        top_k: int
    ) -> List[Dict[str, Any]]:
        """
        Level 4: Graph structure predictions (topology-based).

        Ultimate fallback: uses direct edges in the knowledge graph.
        Always returns something (nodes connected to current node).
        """

        # Get direct neighbors via edges
        self.cursor.execute("""
            SELECT to_node, type, COUNT(*) as edge_count
            FROM edges
            WHERE from_node = ?
            GROUP BY to_node, type
            ORDER BY edge_count DESC
            LIMIT ?
        """, (node_id, top_k * 2))  # Get more to filter

        rows = self.cursor.fetchall()

        if not rows:
            # Try reverse direction if no outgoing edges
            self.cursor.execute("""
                SELECT from_node, type, COUNT(*) as edge_count
                FROM edges
                WHERE to_node = ?
                GROUP BY from_node, type
                ORDER BY edge_count DESC
                LIMIT ?
            """, (node_id, top_k * 2))

            rows = self.cursor.fetchall()

        if not rows:
            return []  # Truly isolated node

        # Calculate total for probability
        total = sum(count for _, _, count in rows)

        predictions = []
        for next_node, edge_type, count in rows[:top_k]:
            probability = count / total

            # All graph structure predictions are low confidence
            # (no evidence of actual navigation)
            predictions.append({
                'node': next_node,
                'probability': probability,
                'count': count,
                'confidence': 'low',
                'edge_type': edge_type  # Extra metadata for graph predictions
            })

        return predictions

    def _cosine_similarity(
        self,
        vec1: List[float],
        vec2: List[float]
    ) -> float:
        """
        Calculate cosine similarity between two vectors.

        Returns:
            Similarity score 0.0 to 1.0
        """
        if len(vec1) != len(vec2):
            return 0.0

        dot_product = sum(a * b for a, b in zip(vec1, vec2))
        magnitude1 = sum(a * a for a in vec1) ** 0.5
        magnitude2 = sum(b * b for b in vec2) ** 0.5

        if magnitude1 == 0 or magnitude2 == 0:
            return 0.0

        return dot_product / (magnitude1 * magnitude2)

    def _get_level_description(self, level: int) -> str:
        """Get human-readable description of prediction level."""
        descriptions = {
            1: "Personalized (your navigation history)",
            2: "Popular choices (what others do)",
            3: "Similar content (semantic relatedness)",
            4: "Connected nodes (graph structure)"
        }
        return descriptions.get(level, "Unknown")

    def get_statistics(self) -> Dict[str, Any]:
        """
        Get statistics about prediction coverage.

        Returns:
            Dict with stats about how many nodes are covered at each level
        """

        # Get total nodes
        self.cursor.execute("SELECT COUNT(DISTINCT id) FROM nodes")
        total_nodes = self.cursor.fetchone()[0]

        # Level 1: Nodes with Markov history
        markov_stats = self.markov.get_statistics()
        level1_coverage = markov_stats['total_nodes']

        # Optional state/history and source embeddings have independent availability.
        level2_coverage = 0
        if self.markov.history_available:
            level2_coverage = self.markov.cursor.execute(
                "SELECT COUNT(DISTINCT top_result_id) FROM interaction_log "
                "WHERE top_result_id IS NOT NULL").fetchone()[0]
        level3_coverage = 0
        if self._has_embeddings:
            level3_coverage = self.cursor.execute("SELECT COUNT(*) FROM embeddings").fetchone()[0]

        # Level 4: Nodes with edges (connected nodes)
        self.cursor.execute("""
            SELECT COUNT(DISTINCT from_node)
            FROM edges
        """)
        level4_coverage = self.cursor.fetchone()[0]

        return {
            'total_nodes': total_nodes,
            'level1_coverage': level1_coverage,
            'level1_percentage': (level1_coverage / total_nodes * 100) if total_nodes > 0 else 0,
            'level2_coverage': level2_coverage,
            'level2_percentage': (level2_coverage / total_nodes * 100) if total_nodes > 0 else 0,
            'level3_coverage': level3_coverage,
            'level3_percentage': (level3_coverage / total_nodes * 100) if total_nodes > 0 else 0,
            'level4_coverage': level4_coverage,
            'level4_percentage': (level4_coverage / total_nodes * 100) if total_nodes > 0 else 0
        }

    def close(self):
        """Close database connections"""
        if self.markov:
            self.markov.close()
        if self.conn:
            self.conn.close()


def main():
    """CLI interface for hybrid predictor"""
    import argparse

    parser = argparse.ArgumentParser(description='Hybrid predictor with multi-level fallback')
    parser.add_argument('--db', type=str,
                        default='flags/unified-kg.db',
                        help='Path to database')
    parser.add_argument('--node', type=str,
                        help='Node to predict from')
    parser.add_argument('--stats', action='store_true',
                        help='Show coverage statistics')
    parser.add_argument('--top-k', type=int, default=5,
                        help='Number of predictions')

    args = parser.parse_args()

    db_path = Path(args.db)
    if not db_path.exists():
        print(f"Error: Database not found: {db_path}")
        return

    print(f"Loading hybrid predictor from {db_path}...")
    predictor = HybridPredictor(db_path)

    try:
        if args.stats:
            # Show coverage statistics
            stats = predictor.get_statistics()

            print("\n" + "=" * 60)
            print("Hybrid Predictor Coverage Statistics")
            print("=" * 60)

            print(f"\nTotal nodes in KG: {stats['total_nodes']}")
            print(f"\nLevel 1 (Markov): {stats['level1_coverage']} nodes ({stats['level1_percentage']:.1f}%)")
            print(f"Level 2 (Global): {stats['level2_coverage']} nodes ({stats['level2_percentage']:.1f}%)")
            print(f"Level 3 (Semantic): {stats['level3_coverage']} nodes ({stats['level3_percentage']:.1f}%)")
            print(f"Level 4 (Graph): {stats['level4_coverage']} nodes ({stats['level4_percentage']:.1f}%)")

        elif args.node:
            # Predict from node
            result = predictor.predict(args.node, top_k=args.top_k)

            print("\n" + "=" * 60)
            print(f"Predictions from: {args.node}")
            print("=" * 60)

            if not result['success']:
                print("\nNo predictions available")
            else:
                print(f"\nPrediction Level: {result['level']} ({result['source_description']})")
                print(f"\nNext likely nodes ({len(result['predictions'])}):\n")

                for i, pred in enumerate(result['predictions'], 1):
                    print(f"{i}. {pred['node']}")
                    print(f"   Score: {pred['probability']:.1%} ({pred['confidence']})")
                    if pred['count'] > 0:
                        print(f"   Observed: {pred['count']}x")
                    if 'edge_type' in pred:
                        print(f"   Edge type: {pred['edge_type']}")

        else:
            # Default: show stats
            stats = predictor.get_statistics()
            print(f"\n✓ Hybrid predictor loaded")
            print(f"  Total nodes: {stats['total_nodes']}")
            print(f"  Level 1 coverage: {stats['level1_percentage']:.1f}%")
            print(f"  Level 2 coverage: {stats['level2_percentage']:.1f}%")
            print(f"\nUse --help for available commands")

    finally:
        predictor.close()


if __name__ == "__main__":
    main()
