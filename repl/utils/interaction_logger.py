"""
Interaction Logger - Track all REPL command usage

Logs every command execution to interaction_log table for:
- Pattern discovery (frequent queries, keyword pairs)
- Markov prediction (next-node suggestions)
- Usage analytics (performance metrics)

Design:
- Minimal overhead (<1ms per command)
- Async writes (don't block REPL)
- Session tracking (correlate commands)
"""

import sqlite3
import time
import uuid
import json
from datetime import datetime
from typing import Optional, List, Dict, Any
from pathlib import Path
from functools import wraps


class InteractionLogger:
    """
    Logs REPL command interactions to database.

    Usage:
        logger = InteractionLogger(db_path)
        logger.log_interaction(
            command_type='query',
            query_text='caching',
            result_count=10,
            latency_ms=23,
            search_mode='semantic'
        )
    """

    def __init__(self, db_path: Path, session_id: Optional[str] = None, source_graph: Optional[str] = None):
        """
        Initialize logger.

        Args:
            db_path: Path to unified-kg.db
            session_id: Optional session ID (auto-generated if not provided)
        """
        self.db_path = db_path
        self.source_graph = source_graph
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.session_id = session_id or self._generate_session_id()
        self.conn = sqlite3.connect(db_path)
        self.cursor = self.conn.cursor()
        self.conn.execute("""CREATE TABLE IF NOT EXISTS interaction_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT, timestamp REAL, command_type TEXT, query_text TEXT,
            result_count INTEGER, top_result_id TEXT, dimension_filter TEXT, search_mode TEXT,
            latency_ms INTEGER, user_action TEXT, refinement_pattern TEXT,
            session_context TEXT, result_dimensions TEXT, cross_dimensional INTEGER
        )""")
        self.conn.commit()

    def _generate_session_id(self) -> str:
        """Generate unique session ID"""
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        short_uuid = str(uuid.uuid4())[:8]
        return f"session_{timestamp}_{short_uuid}"

    def log_interaction(
        self,
        command_type: str,
        query_text: Optional[str] = None,
        result_count: Optional[int] = None,
        top_result_id: Optional[str] = None,
        dimension_filter: Optional[str] = None,
        search_mode: Optional[str] = None,
        latency_ms: Optional[int] = None,
        user_action: Optional[str] = None,
        refinement_pattern: Optional[str] = None,
        session_context: Optional[Dict[str, Any]] = None,
        result_dimensions: Optional[List[str]] = None,
        cross_dimensional: bool = False
    ) -> None:
        """
        Log a single interaction.

        Args:
            command_type: Command executed ('query', 'traverse', 'path', etc.)
            query_text: Search term or command arguments
            result_count: Number of results returned
            top_result_id: ID of top result
            dimension_filter: Dimension filter applied (if any)
            search_mode: Search mode used ('keyword', 'semantic', 'hybrid')
            latency_ms: Command execution time in milliseconds
            user_action: User action ('view', 'refine', 'navigate')
            refinement_pattern: Query refinement pattern
            session_context: Additional context as dict
            result_dimensions: List of dimensions in results
            cross_dimensional: Whether results span dimensions
        """
        try:
            if self.source_graph:
                session_context = {**(session_context or {}), "source_graph": self.source_graph}
            # Convert timestamp to Unix time (float)
            timestamp = time.time()

            # Convert complex types to JSON
            session_context_json = json.dumps(session_context) if session_context else None
            result_dimensions_json = json.dumps(result_dimensions) if result_dimensions else None

            # Insert into database
            self.cursor.execute("""
                INSERT INTO interaction_log (
                    session_id, timestamp, command_type, query_text,
                    result_count, top_result_id, dimension_filter, search_mode,
                    latency_ms, user_action, refinement_pattern, session_context,
                    result_dimensions, cross_dimensional
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                self.session_id,
                timestamp,
                command_type,
                query_text,
                result_count,
                top_result_id,
                dimension_filter,
                search_mode,
                latency_ms,
                user_action,
                refinement_pattern,
                session_context_json,
                result_dimensions_json,
                cross_dimensional
            ))

            # Commit immediately (minimal overhead)
            self.conn.commit()

        except Exception as e:
            # Don't let logging errors break commands
            print(f"Warning: Failed to log interaction: {e}")

    def get_recent_interactions(self, limit: int = 100) -> List[Dict[str, Any]]:
        """
        Get recent interactions for this session.

        Args:
            limit: Maximum number of interactions to retrieve

        Returns:
            List of interaction dicts
        """
        self.cursor.execute("""
            SELECT
                id, session_id, timestamp, command_type, query_text,
                result_count, top_result_id, dimension_filter, search_mode,
                latency_ms, user_action, refinement_pattern, session_context,
                result_dimensions, cross_dimensional
            FROM interaction_log
            WHERE session_id = ?
            ORDER BY timestamp DESC
            LIMIT ?
        """, (self.session_id, limit))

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
                'latency_ms': row[9],
                'user_action': row[10],
                'refinement_pattern': row[11],
                'session_context': json.loads(row[12]) if row[12] else None,
                'result_dimensions': json.loads(row[13]) if row[13] else None,
                'cross_dimensional': bool(row[14])
            })

        return interactions

    def get_session_stats(self) -> Dict[str, Any]:
        """
        Get statistics for current session.

        Returns:
            Dict with session metrics
        """
        # Total interactions
        self.cursor.execute("""
            SELECT COUNT(*) FROM interaction_log WHERE session_id = ?
        """, (self.session_id,))
        total_interactions = self.cursor.fetchone()[0]

        # Command type breakdown
        self.cursor.execute("""
            SELECT command_type, COUNT(*) as count
            FROM interaction_log
            WHERE session_id = ?
            GROUP BY command_type
            ORDER BY count DESC
        """, (self.session_id,))
        command_counts = {row[0]: row[1] for row in self.cursor.fetchall()}

        # Average latency by command
        self.cursor.execute("""
            SELECT command_type, AVG(latency_ms) as avg_latency
            FROM interaction_log
            WHERE session_id = ? AND latency_ms IS NOT NULL
            GROUP BY command_type
        """, (self.session_id,))
        avg_latency = {row[0]: row[1] for row in self.cursor.fetchall()}

        # Search mode distribution (for query commands)
        self.cursor.execute("""
            SELECT search_mode, COUNT(*) as count
            FROM interaction_log
            WHERE session_id = ? AND command_type = 'query' AND search_mode IS NOT NULL
            GROUP BY search_mode
        """, (self.session_id,))
        search_modes = {row[0]: row[1] for row in self.cursor.fetchall()}

        return {
            'session_id': self.session_id,
            'total_interactions': total_interactions,
            'command_counts': command_counts,
            'avg_latency': avg_latency,
            'search_modes': search_modes
        }

    def close(self):
        """Close database connection"""
        if self.conn:
            self.conn.close()


def log_command(logger: InteractionLogger):
    """
    Decorator to automatically log command execution.

    Usage:
        @log_command(logger)
        def do_query(self, args):
            # Command implementation
            pass
    """
    def decorator(func):
        @wraps(func)
        def wrapper(self, *args, **kwargs):
            # Record start time
            start_time = time.time()

            # Execute command
            result = func(self, *args, **kwargs)

            # Calculate latency
            latency_ms = int((time.time() - start_time) * 1000)

            # Log interaction (extract metadata from command)
            # Note: This is a basic implementation
            # Commands can override by calling logger.log_interaction() directly
            command_name = func.__name__.replace('do_', '')

            logger.log_interaction(
                command_type=command_name,
                latency_ms=latency_ms
            )

            return result
        return wrapper
    return decorator


# Convenience function for one-off logging
def log_interaction_simple(
    db_path: Path,
    command_type: str,
    query_text: Optional[str] = None,
    result_count: Optional[int] = None,
    latency_ms: Optional[int] = None,
    search_mode: Optional[str] = None
) -> None:
    """
    Simple one-off interaction logging (no session persistence).

    Args:
        db_path: Path to database
        command_type: Command name
        query_text: Query string
        result_count: Number of results
        latency_ms: Execution time
        search_mode: Search mode used
    """
    logger = InteractionLogger(db_path)
    try:
        logger.log_interaction(
            command_type=command_type,
            query_text=query_text,
            result_count=result_count,
            latency_ms=latency_ms,
            search_mode=search_mode
        )
    finally:
        logger.close()
