"""
Error Logger - ML-powered error tracking and recovery system

Learns from failures over time by:
1. Logging errors with full context
2. Generating contextual embeddings
3. Finding similar past errors
4. Suggesting proven recovery strategies
5. Tracking solution success rates

Database: error.db (separate from knowledge graph)
"""

import sqlite3
import json
import time
import traceback
import hashlib
from pathlib import Path
from typing import Optional, Dict, List, Any, Tuple
from datetime import datetime


class ErrorLogger:
    """
    Error ML subsystem - learns optimal error handling over time.

    Key features:
    - Contextual embeddings for semantic error matching
    - Solution tracking (what worked, what didn't)
    - Pattern discovery (common failure modes)
    - Recovery suggestions based on past successes
    """

    def __init__(self, db_path: Path, session_id: str):
        """
        Initialize error logger.

        Args:
            db_path: Path to error.db
            session_id: Current session ID
        """
        self.db_path = db_path
        self.session_id = session_id
        self.conn = None
        self._init_database()

    def _init_database(self):
        """Initialize error.db with schema"""
        self.conn = sqlite3.connect(self.db_path)
        cursor = self.conn.cursor()

        # Error log table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS error_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp REAL NOT NULL,
                session_id TEXT NOT NULL,

                -- Error identification
                error_type TEXT NOT NULL,
                command TEXT NOT NULL,
                command_args TEXT,
                error_class TEXT NOT NULL,
                error_message TEXT NOT NULL,
                stack_trace TEXT,
                context_json TEXT,

                -- Solution tracking
                solution_applied TEXT,
                solution_success INTEGER,
                recovery_time_ms INTEGER,

                -- ML features
                error_hash TEXT,
                similar_error_id INTEGER,

                FOREIGN KEY (similar_error_id) REFERENCES error_log(id)
            )
        """)

        # Error patterns table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS error_patterns (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                pattern_type TEXT NOT NULL,
                pattern TEXT NOT NULL,
                count INTEGER DEFAULT 1,
                success_rate REAL,
                avg_recovery_time_ms INTEGER,
                best_solution TEXT,
                discovered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(pattern_type, pattern)
            )
        """)

        # Recovery strategies table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS recovery_strategies (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                error_hash TEXT NOT NULL,
                strategy TEXT NOT NULL,
                success_count INTEGER DEFAULT 0,
                failure_count INTEGER DEFAULT 0,
                avg_recovery_time_ms INTEGER,
                last_used TIMESTAMP,
                UNIQUE(error_hash, strategy)
            )
        """)

        self.conn.commit()

    def _generate_error_hash(self, error_class: str, error_message: str, command: str) -> str:
        """
        Generate hash for error deduplication.

        Args:
            error_class: Exception class name
            error_message: Error message
            command: Command that triggered error

        Returns:
            8-character hash
        """
        # Normalize error message (remove specific values)
        normalized = f"{error_class}:{command}"
        return hashlib.md5(normalized.encode()).hexdigest()[:8]

    def _classify_error(self, error: Exception, context: Dict) -> str:
        """
        Classify error type for better handling.

        Args:
            error: Exception object
            context: Command context

        Returns:
            Error type: 'user_error', 'system_error', 'data_error', 'network_error'
        """
        error_class = error.__class__.__name__

        # User errors (bad input, invalid args)
        if error_class in ['ValueError', 'TypeError', 'KeyError', 'AttributeError']:
            return 'user_error'

        # Data errors (database, file system)
        if error_class in ['sqlite3.Error', 'FileNotFoundError', 'PermissionError']:
            return 'data_error'

        # Network errors
        if error_class in ['ConnectionError', 'TimeoutError', 'URLError']:
            return 'network_error'

        # System errors (bugs, unexpected)
        return 'system_error'

    def _generate_context_embedding(self, context: Dict) -> List[float]:
        """
        Generate simple contextual embedding for similarity.

        For now: Simple feature extraction (can be enhanced with actual embeddings later).

        Args:
            context: Error context dict

        Returns:
            Feature vector
        """
        # Simple features for v1
        features = []

        # Command features
        command = context.get('command', '')
        features.append(len(command))  # Command length
        features.append(1 if '--' in context.get('args', '') else 0)  # Has flags

        # Error features
        error_msg = context.get('error_message', '')
        features.append(len(error_msg))
        features.append(1 if 'not found' in error_msg.lower() else 0)
        features.append(1 if 'invalid' in error_msg.lower() else 0)

        # Context features
        features.append(len(context.get('context_json', {})))

        return features

    def log_error(
        self,
        error: Exception,
        command: str,
        command_args: str = '',
        context: Optional[Dict[str, Any]] = None,
        solution: Optional[str] = None,
        solution_success: Optional[bool] = None,
        recovery_time_ms: Optional[int] = None
    ) -> int:
        """
        Log error with full context.

        Args:
            error: Exception object
            command: Command that triggered error
            command_args: Command arguments
            context: Additional context dict
            solution: Solution applied (if any)
            solution_success: Whether solution worked
            recovery_time_ms: Time to recover

        Returns:
            Error log ID
        """
        try:
            timestamp = time.time()
            error_class = error.__class__.__name__
            error_message = str(error)
            stack_trace = traceback.format_exc()

            # Classify error
            error_type = self._classify_error(error, context or {})

            # Generate hash for deduplication
            error_hash = self._generate_error_hash(error_class, error_message, command)

            # Find similar past errors
            similar_error_id = self._find_similar_error(error_hash, error_class, command)

            # Serialize context
            context_json = json.dumps(context) if context else None

            # Insert error log
            cursor = self.conn.cursor()
            cursor.execute("""
                INSERT INTO error_log (
                    timestamp, session_id, error_type, command, command_args,
                    error_class, error_message, stack_trace, context_json,
                    solution_applied, solution_success, recovery_time_ms,
                    error_hash, similar_error_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                timestamp, self.session_id, error_type, command, command_args,
                error_class, error_message, stack_trace, context_json,
                solution, solution_success, recovery_time_ms,
                error_hash, similar_error_id
            ))

            error_id = cursor.lastrowid
            self.conn.commit()

            # Update recovery strategies if solution provided
            if solution and solution_success is not None:
                self._update_recovery_strategy(error_hash, solution, solution_success, recovery_time_ms)

            return error_id

        except Exception as e:
            # Don't let error logging break the system
            print(f"Warning: Failed to log error: {e}")
            return -1

    def _find_similar_error(self, error_hash: str, error_class: str, command: str) -> Optional[int]:
        """
        Find similar past error.

        Args:
            error_hash: Error hash
            error_class: Exception class
            command: Command name

        Returns:
            ID of similar error or None
        """
        cursor = self.conn.cursor()

        # First try: exact hash match
        cursor.execute("""
            SELECT id FROM error_log
            WHERE error_hash = ?
            ORDER BY timestamp DESC
            LIMIT 1
        """, (error_hash,))

        result = cursor.fetchone()
        if result:
            return result[0]

        # Second try: same error class + command
        cursor.execute("""
            SELECT id FROM error_log
            WHERE error_class = ? AND command = ?
            ORDER BY timestamp DESC
            LIMIT 1
        """, (error_class, command))

        result = cursor.fetchone()
        return result[0] if result else None

    def _update_recovery_strategy(
        self,
        error_hash: str,
        strategy: str,
        success: bool,
        recovery_time_ms: Optional[int]
    ):
        """
        Update recovery strategy statistics.

        Args:
            error_hash: Error hash
            strategy: Recovery strategy used
            success: Whether it worked
            recovery_time_ms: Recovery time
        """
        cursor = self.conn.cursor()

        # Check if strategy exists
        cursor.execute("""
            SELECT id, success_count, failure_count, avg_recovery_time_ms
            FROM recovery_strategies
            WHERE error_hash = ? AND strategy = ?
        """, (error_hash, strategy))

        result = cursor.fetchone()

        if result:
            # Update existing
            strategy_id, success_count, failure_count, avg_time = result

            if success:
                success_count += 1
            else:
                failure_count += 1

            # Update average time
            if recovery_time_ms and avg_time:
                total_attempts = success_count + failure_count
                avg_time = int((avg_time * (total_attempts - 1) + recovery_time_ms) / total_attempts)
            elif recovery_time_ms:
                avg_time = recovery_time_ms

            cursor.execute("""
                UPDATE recovery_strategies
                SET success_count = ?, failure_count = ?,
                    avg_recovery_time_ms = ?, last_used = ?
                WHERE id = ?
            """, (success_count, failure_count, avg_time, time.time(), strategy_id))
        else:
            # Insert new
            cursor.execute("""
                INSERT INTO recovery_strategies (
                    error_hash, strategy, success_count, failure_count,
                    avg_recovery_time_ms, last_used
                ) VALUES (?, ?, ?, ?, ?, ?)
            """, (
                error_hash, strategy,
                1 if success else 0,
                0 if success else 1,
                recovery_time_ms,
                time.time()
            ))

        self.conn.commit()

    def get_recovery_suggestions(self, error: Exception, command: str) -> List[Dict[str, Any]]:
        """
        Get recovery suggestions based on past successes.

        Args:
            error: Current exception
            command: Command that failed

        Returns:
            List of recovery suggestions sorted by success rate
        """
        error_class = error.__class__.__name__
        error_message = str(error)
        error_hash = self._generate_error_hash(error_class, error_message, command)

        cursor = self.conn.cursor()
        cursor.execute("""
            SELECT
                strategy,
                success_count,
                failure_count,
                avg_recovery_time_ms,
                last_used
            FROM recovery_strategies
            WHERE error_hash = ?
            ORDER BY (success_count * 1.0 / (success_count + failure_count)) DESC,
                     success_count DESC
            LIMIT 5
        """, (error_hash,))

        suggestions = []
        for row in cursor.fetchall():
            strategy, success_count, failure_count, avg_time, last_used = row
            total = success_count + failure_count
            success_rate = success_count / total if total > 0 else 0

            suggestions.append({
                'strategy': strategy,
                'success_rate': success_rate,
                'success_count': success_count,
                'failure_count': failure_count,
                'avg_recovery_time_ms': avg_time,
                'last_used': last_used
            })

        return suggestions

    def get_error_stats(self, days: int = 7) -> Dict[str, Any]:
        """
        Get error statistics.

        Args:
            days: Number of days to look back

        Returns:
            Dict with error metrics
        """
        cutoff_time = time.time() - (days * 24 * 60 * 60)
        cursor = self.conn.cursor()

        # Total errors
        cursor.execute("""
            SELECT COUNT(*) FROM error_log WHERE timestamp >= ?
        """, (cutoff_time,))
        total_errors = cursor.fetchone()[0]

        # By error type
        cursor.execute("""
            SELECT error_type, COUNT(*) as count
            FROM error_log
            WHERE timestamp >= ?
            GROUP BY error_type
            ORDER BY count DESC
        """, (cutoff_time,))
        by_type = {row[0]: row[1] for row in cursor.fetchall()}

        # By command
        cursor.execute("""
            SELECT command, COUNT(*) as count
            FROM error_log
            WHERE timestamp >= ?
            GROUP BY command
            ORDER BY count DESC
            LIMIT 10
        """, (cutoff_time,))
        by_command = {row[0]: row[1] for row in cursor.fetchall()}

        # Recovery success rate
        cursor.execute("""
            SELECT
                COUNT(CASE WHEN solution_success = 1 THEN 1 END) as successes,
                COUNT(CASE WHEN solution_success = 0 THEN 1 END) as failures
            FROM error_log
            WHERE timestamp >= ? AND solution_success IS NOT NULL
        """, (cutoff_time,))
        result = cursor.fetchone()
        successes, failures = result if result else (0, 0)
        total_attempts = successes + failures
        success_rate = successes / total_attempts if total_attempts > 0 else 0

        return {
            'total_errors': total_errors,
            'time_range_days': days,
            'by_type': by_type,
            'by_command': by_command,
            'recovery': {
                'success_count': successes,
                'failure_count': failures,
                'success_rate': success_rate
            }
        }

    def get_recent_errors(self, limit: int = 10) -> List[Dict[str, Any]]:
        """
        Get recent errors for this session.

        Args:
            limit: Max errors to return

        Returns:
            List of error dicts
        """
        cursor = self.conn.cursor()
        cursor.execute("""
            SELECT
                id, timestamp, error_type, command, error_class,
                error_message, solution_applied, solution_success
            FROM error_log
            WHERE session_id = ?
            ORDER BY timestamp DESC
            LIMIT ?
        """, (self.session_id, limit))

        errors = []
        for row in cursor.fetchall():
            errors.append({
                'id': row[0],
                'timestamp': row[1],
                'error_type': row[2],
                'command': row[3],
                'error_class': row[4],
                'error_message': row[5],
                'solution_applied': row[6],
                'solution_success': bool(row[7]) if row[7] is not None else None
            })

        return errors

    def close(self):
        """Close database connection"""
        if self.conn:
            self.conn.close()
