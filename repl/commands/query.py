"""
Query Command Module - Advanced search for Node AI REPL

Wraps query-cookbook.py functionality and adds:
- Semantic search (LSH-based)
- Hybrid search (semantic + keyword)
- Enhanced result ranking
- Filter by type, phase, etc.

Usage (from REPL):
    query caching
    query caching --semantic --top 10
    query "prompt optimization" --hybrid
    query auth --type claude_api_feature
"""

import sys
import sqlite3
from typing import List, Dict, Optional, Any
from pathlib import Path
from repl.graph_access import open_graph_connection

# Import from query-cookbook.py
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "python_apps" / "claude-cookbook-kg"))

try:
    from query_cookbook import ClaudeCookbookKG
except ImportError:
    # Fallback if module can't be imported
    ClaudeCookbookKG = None

# Import TF-IDF indexer for semantic search
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "tools"))
try:
    from tfidf_indexer import TFIDFIndexer
except ImportError:
    TFIDFIndexer = None


class QueryCommand:
    """
    Advanced query command for Node AI REPL.

    Integrates:
    - query-cookbook.py (keyword search)
    - LSH search (semantic, Week 3)
    - Hybrid search (combine both)
    """

    def __init__(self, db_path: str):
        """
        Initialize query command.

        Args:
            db_path: Path to unified-kg.db
        """
        self.db_path = db_path
        self.conn = open_graph_connection(db_path)
        self.conn.row_factory = sqlite3.Row
        self.cursor = self.conn.cursor()

        # LSH index (will be initialized in Week 3)
        self.lsh_index = None

        # TF-IDF indexer (lazy initialization for semantic search)
        self.tfidf_indexer = None

    def search(
        self,
        search_term: str,
        mode: str = 'keyword',
        top_n: int = 10,
        node_type: Optional[str] = None,
        filters: Optional[Dict[str, Any]] = None
    ) -> List[Dict]:
        """
        Main search method.

        Args:
            search_term: Search query
            mode: 'keyword', 'semantic', or 'hybrid'
            top_n: Number of results to return
            node_type: Filter by node type
            filters: Additional filters (phase, etc.)

        Returns:
            List of matching nodes with scores
        """
        if top_n < 1:
            raise ValueError('top_n must be positive')
        if mode == 'keyword':
            return self._keyword_search(search_term, top_n, node_type)
        elif mode == 'semantic':
            return self._semantic_search(search_term, top_n, node_type)
        elif mode == 'hybrid':
            return self._hybrid_search(search_term, top_n, node_type)
        else:
            raise ValueError(f"Unknown search mode: {mode}")

    def _keyword_search(
        self,
        search_term: str,
        top_n: int,
        node_type: Optional[str] = None
    ) -> List[Dict]:
        """
        Keyword-based search (current implementation).

        Args:
            search_term: Search query
            top_n: Number of results
            node_type: Filter by type

        Returns:
            List of matching nodes
        """
        # Build query with optional type filter
        if node_type:
            query = """
                SELECT id, name, type, description,
                       (CASE
                           WHEN LOWER(name) = LOWER(?) THEN 10
                           WHEN LOWER(name) LIKE ? THEN 5
                           WHEN LOWER(description) LIKE ? THEN 2
                           ELSE 1
                       END) as relevance_score
                FROM nodes
                WHERE (LOWER(name) LIKE ? OR LOWER(description) LIKE ?)
                  AND type = ?
                ORDER BY relevance_score DESC, name
                LIMIT ?
            """
            search_pattern = f"%{search_term.lower()}%"
            exact_match = search_term.lower()
            self.cursor.execute(
                query,
                (exact_match, search_pattern, search_pattern, search_pattern, search_pattern, node_type, top_n)
            )
        else:
            query = """
                SELECT id, name, type, description,
                       (CASE
                           WHEN LOWER(name) = LOWER(?) THEN 10
                           WHEN LOWER(name) LIKE ? THEN 5
                           WHEN LOWER(description) LIKE ? THEN 2
                           ELSE 1
                       END) as relevance_score
                FROM nodes
                WHERE LOWER(name) LIKE ? OR LOWER(description) LIKE ?
                ORDER BY relevance_score DESC, name
                LIMIT ?
            """
            search_pattern = f"%{search_term.lower()}%"
            exact_match = search_term.lower()
            self.cursor.execute(
                query,
                (exact_match, search_pattern, search_pattern, search_pattern, search_pattern, top_n)
            )

        results = []
        for row in self.cursor.fetchall():
            results.append({
                'id': row['id'],
                'name': row['name'],
                'type': row['type'],
                'description': row['description'],
                'score': row['relevance_score'],
                'search_mode': 'keyword'
            })

        return results

    def _semantic_search(
        self,
        search_term: str,
        top_n: int,
        node_type: Optional[str] = None
    ) -> List[Dict]:
        """
        Semantic search using TF-IDF indexer.

        Week 3 implementation using pure Python TF-IDF.

        Args:
            search_term: Search query
            top_n: Number of results
            node_type: Filter by type

        Returns:
            List of matching nodes with similarity scores
        """
        # Check if TF-IDF indexer is available
        if TFIDFIndexer is None:
            raise RuntimeError('TF-IDF search unavailable: TFIDFIndexer dependency missing')

        # Lazy initialization of TF-IDF indexer
        if self.tfidf_indexer is None:
            try:
                self.tfidf_indexer = TFIDFIndexer(Path(self.db_path), read_only=True)
                # Load pre-built index from database
                self.tfidf_indexer.load_index()
                if not self.tfidf_indexer.tf_idf_vectors or not self.tfidf_indexer.idf_scores:
                    raise ValueError('Index is empty or missing IDF scores')
            except Exception as e:
                if self.tfidf_indexer is not None:
                    self.tfidf_indexer.close()
                    self.tfidf_indexer = None
                raise RuntimeError(f'TF-IDF index unavailable for {self.db_path}: {e}. Use keyword search or explicitly build an index in the engineering workflow.') from e

        # Perform TF-IDF semantic search
        try:
            tfidf_results = self.tfidf_indexer.search(search_term, top_k=top_n * 2)  # Get extra for filtering
        except Exception as e:
            raise RuntimeError(f'TF-IDF search failed: {e}') from e

        # Convert TF-IDF results to standard format
        results = []
        for node_id, similarity in tfidf_results:
            # Get full node details from database
            node = self.find_by_id(node_id)
            if node is None:
                continue

            # Apply type filter if specified
            if node_type and node['type'] != node_type:
                continue

            # Add to results with TF-IDF similarity score
            results.append({
                'id': node['id'],
                'name': node['name'],
                'type': node['type'],
                'description': node['description'],
                'score': similarity,  # TF-IDF cosine similarity (0-1)
                'search_mode': 'semantic'
            })

            # Stop when we have enough results
            if len(results) >= top_n:
                break

        return results

    def _hybrid_search(
        self,
        search_term: str,
        top_n: int,
        node_type: Optional[str] = None
    ) -> List[Dict]:
        """
        Hybrid search combining keyword and semantic.

        Week 3 implementation combining TF-IDF and keyword search.

        Args:
            search_term: Search query
            top_n: Number of results
            node_type: Filter by type

        Returns:
            Combined results from both methods
        """
        # Run both searches (get extra results for combining)
        keyword_results = self._keyword_search(search_term, top_n * 2, node_type)
        semantic_results = self._semantic_search(search_term, top_n * 2, node_type)

        # Combine results by node ID
        combined = {}

        # Weight parameters (α for keyword, β for semantic)
        alpha = 0.4  # Keyword weight
        beta = 0.6   # Semantic weight (TF-IDF often more accurate)

        # Add keyword results
        for result in keyword_results:
            node_id = result['id']
            # Normalize keyword score (0-10) to 0-1
            normalized_score = result['score'] / 10.0
            combined[node_id] = {
                **result,
                'score': alpha * normalized_score,
                'search_mode': 'hybrid',
                'keyword_score': normalized_score,
                'semantic_score': 0.0
            }

        # Add/merge semantic results
        for result in semantic_results:
            node_id = result['id']
            # Skip error placeholders
            if node_id in ['error', 'placeholder']:
                continue

            semantic_score = result['score']  # Already 0-1

            if node_id in combined:
                # Node found by both methods - boost score
                combined[node_id]['score'] += beta * semantic_score
                combined[node_id]['semantic_score'] = semantic_score
            else:
                # Node only found by semantic search
                combined[node_id] = {
                    **result,
                    'score': beta * semantic_score,
                    'search_mode': 'hybrid',
                    'keyword_score': 0.0,
                    'semantic_score': semantic_score
                }

        # Sort by combined score
        results = list(combined.values())
        results.sort(key=lambda x: x['score'], reverse=True)

        return results[:top_n]

    def find_by_type(self, node_type: str, limit: int = 100) -> List[Dict]:
        """
        Find all nodes of a specific type.

        Args:
            node_type: Node type to search for
            limit: Maximum results

        Returns:
            List of nodes of that type
        """
        query = """
            SELECT id, name, type, description
            FROM nodes
            WHERE type = ?
            ORDER BY name
            LIMIT ?
        """
        self.cursor.execute(query, (node_type, limit))

        results = []
        for row in self.cursor.fetchall():
            results.append({
                'id': row['id'],
                'name': row['name'],
                'type': row['type'],
                'description': row['description']
            })

        return results

    def find_by_id(self, node_id: str) -> Optional[Dict]:
        """
        Find node by exact ID.

        Args:
            node_id: Node identifier

        Returns:
            Node dict or None
        """
        query = """
            SELECT id, name, type, description
            FROM nodes
            WHERE id = ?
        """
        self.cursor.execute(query, (node_id,))
        row = self.cursor.fetchone()

        if row:
            return {
                'id': row['id'],
                'name': row['name'],
                'type': row['type'],
                'description': row['description']
            }
        return None

    def get_stats(self) -> Dict[str, Any]:
        """
        Get search statistics.

        Returns:
            Dict with node counts, types, etc.
        """
        stats = {}

        # Total nodes
        self.cursor.execute("SELECT COUNT(*) FROM nodes")
        stats['total_nodes'] = self.cursor.fetchone()[0]

        # Total edges
        self.cursor.execute("SELECT COUNT(*) FROM edges")
        stats['total_edges'] = self.cursor.fetchone()[0]

        # Node types
        self.cursor.execute("""
            SELECT type, COUNT(*) as count
            FROM nodes
            GROUP BY type
            ORDER BY count DESC
        """)
        stats['node_types'] = {row[0]: row[1] for row in self.cursor.fetchall()}

        # Edge types
        self.cursor.execute("""
            SELECT type, COUNT(*) as count
            FROM edges
            GROUP BY type
            ORDER BY count DESC
            LIMIT 20
        """)
        stats['edge_types'] = {row[0]: row[1] for row in self.cursor.fetchall()}

        return stats

    def close(self):
        """Close database connection."""
        if self.tfidf_indexer is not None:
            self.tfidf_indexer.close()
            self.tfidf_indexer = None
        if self.conn:
            self.conn.close()


# Helper function for REPL integration
def execute_query(
    db_path: str,
    search_term: str,
    mode: str = 'keyword',
    top_n: int = 10,
    node_type: Optional[str] = None
) -> List[Dict]:
    """
    Execute a query (convenience wrapper for REPL).

    Args:
        db_path: Path to unified-kg.db
        search_term: Search query
        mode: 'keyword', 'semantic', or 'hybrid'
        top_n: Number of results
        node_type: Filter by type

    Returns:
        List of matching nodes
    """
    query_cmd = QueryCommand(db_path)
    try:
        results = query_cmd.search(search_term, mode, top_n, node_type)
        return results
    finally:
        query_cmd.close()
