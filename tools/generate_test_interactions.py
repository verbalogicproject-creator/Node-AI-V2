#!/usr/bin/env python3
"""
Generate synthetic interaction data for testing Markov predictor.

Creates realistic user navigation patterns:
- Query sequences (search → related → deeper)
- Command patterns (query → traverse → path)
- Hub exploration (start from popular nodes)
"""

import sqlite3
import time
import random
from pathlib import Path

db_path = Path("flags/unified-kg.db")
conn = sqlite3.connect(str(db_path))
cursor = conn.cursor()

# Common navigation patterns (realistic user behavior)
patterns = [
    # Pattern 1: Caching exploration
    ["prompt_caching", "batch_processing", "cost_optimization", "thinking_budget"],

    # Pattern 2: Tool usage
    ["tool_use", "tool_caching", "multi_tool_calls", "error_handling"],

    # Pattern 3: Cost optimization
    ["cost_analysis", "prompt_caching", "batch_processing", "context_caching"],

    # Pattern 4: Thinking patterns
    ["extended_thinking", "thinking_budget", "thinking_quality", "cost_analysis"],

    # Pattern 5: Agent patterns
    ["agent_architecture", "session_management", "tool_registry", "error_handling"],
]

# Generate 50 synthetic sessions
session_count = 0
for _ in range(10):  # 10 repetitions
    for pattern in patterns:
        session_id = f"test_session_{session_count:03d}"
        timestamp = time.time() - (100000 - session_count * 100)  # Spread over time

        for i, node in enumerate(pattern):
            cursor.execute("""
                INSERT INTO interaction_log (
                    session_id, timestamp, command_type, query_text,
                    result_count, top_result_id, search_mode, latency_ms
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                session_id,
                timestamp + i * 10,  # 10 seconds between queries
                'query',
                node,
                1,
                node,
                'semantic',
                random.randint(20, 100)
            ))

        session_count += 1

conn.commit()
conn.close()

print(f"✓ Generated {session_count} test sessions")
print(f"✓ Total interactions: {session_count * 4}")  # Average 4 queries per session
print(f"✓ Patterns: {len(patterns)} navigation patterns")
