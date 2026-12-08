#!/usr/bin/env python3
"""
Agent Composer - Pattern-Based Agent Configuration Generator

Generates agent configurations from high-level use case descriptions
by finding relevant patterns in the knowledge graph and composing them
into executable agent specifications.

Week 5 Implementation: Simple standalone version
Week 6 Plan: Integration with Markov predictor for suggestions

Usage:
    composer = AgentComposer(db_path)
    config = composer.compose("customer support chatbot")
    print(json.dumps(config, indent=2))
"""

import sqlite3
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from repl.graph_access import open_graph_connection
from typing import List, Dict, Optional, Any
from collections import defaultdict


class AgentComposer:
    """
    Compose agent configurations from use case descriptions.

    Uses knowledge graph to find:
    - Relevant capabilities for the use case
    - Required tools and patterns
    - Composition strategy (sequential vs parallel)
    - Dependencies and constraints
    """

    def __init__(self, db_path: Path):
        """
        Initialize agent composer.

        Args:
            db_path: Path to unified-kg.db
        """
        self.db_path = db_path
        self.conn = open_graph_connection(db_path)
        self.cursor = self.conn.cursor()

    def find_relevant_patterns(self, use_case: str, top_k: int = 5) -> List[Dict]:
        """
        Find patterns relevant to a use case.

        Args:
            use_case: Use case description (e.g., "customer support chatbot")
            top_k: Number of patterns to return

        Returns:
            List of pattern nodes with metadata
        """
        # Simple keyword-based search (Week 5)
        # Week 6: Use embeddings for semantic search

        keywords = use_case.lower().split()

        patterns = []

        # Search in nodes table
        for keyword in keywords:
            self.cursor.execute("""
                SELECT id, name, type, description
                FROM nodes
                WHERE
                    LOWER(name) LIKE ? OR
                    LOWER(description) LIKE ?
                ORDER BY
                    CASE
                        WHEN type LIKE '%pattern%' THEN 1
                        WHEN type LIKE '%capability%' THEN 2
                        WHEN type LIKE '%tool%' THEN 3
                        ELSE 4
                    END
                LIMIT ?
            """, (f"%{keyword}%", f"%{keyword}%", top_k))

            for row in self.cursor.fetchall():
                node_id, name, node_type, description = row
                patterns.append({
                    'id': node_id,
                    'name': name,
                    'type': node_type,
                    'description': description,
                    'keyword': keyword
                })

        # Deduplicate by ID
        seen = {}
        for p in patterns:
            if p['id'] not in seen:
                seen[p['id']] = p

        return list(seen.values())[:top_k]

    def get_required_tools(self, pattern_id: str) -> List[Dict]:
        """
        Get tools required by a pattern.

        Args:
            pattern_id: Pattern node ID

        Returns:
            List of tool nodes
        """
        # Find edges: pattern -[requires]-> tool
        self.cursor.execute("""
            SELECT to_node, type, weight
            FROM edges
            WHERE from_node = ? AND type IN ('requires', 'uses', 'implements')
        """, (pattern_id,))

        tools = []
        for to_node, edge_type, metadata in self.cursor.fetchall():
            # Get tool node details
            self.cursor.execute("""
                SELECT id, name, type, description
                FROM nodes
                WHERE id = ?
            """, (to_node,))

            row = self.cursor.fetchone()
            if row:
                tool_id, name, node_type, description = row
                tools.append({
                    'id': tool_id,
                    'name': name,
                    'type': node_type,
                    'description': description,
                    'relationship': edge_type
                })

        return tools

    def determine_workflow(self, patterns: List[Dict]) -> str:
        """
        Determine if workflow should be sequential or parallel.

        Args:
            patterns: List of pattern nodes

        Returns:
            'sequential' or 'parallel'
        """
        # Check if patterns have sequential dependencies
        # Look for 'feeds_into' or 'depends_on' edges between patterns

        pattern_ids = [p['id'] for p in patterns]

        for pattern_id in pattern_ids:
            self.cursor.execute("""
                SELECT COUNT(*) FROM edges
                WHERE from_node = ? AND to_node IN ({})
                AND type IN ('feeds_into', 'depends_on', 'requires')
            """.format(','.join('?' * len(pattern_ids))),
            (pattern_id, *pattern_ids))

            count = self.cursor.fetchone()[0]
            if count > 0:
                return 'sequential'

        return 'parallel'

    def get_optimization_strategies(self, patterns: List[Dict]) -> List[str]:
        """
        Suggest optimization strategies for the composition.

        Args:
            patterns: List of patterns in the composition

        Returns:
            List of strategy names (e.g., 'three_layer_caching', 'batch_processing')
        """
        strategies = []

        # Check if any pattern mentions caching
        for pattern in patterns:
            desc_lower = (pattern.get('description') or '').lower()
            name_lower = pattern['name'].lower()

            if 'caching' in desc_lower or 'cache' in name_lower:
                if 'three_layer' not in strategies:
                    strategies.append('three_layer_caching')

            if 'batch' in desc_lower or 'batch' in name_lower:
                if 'batch_processing' not in strategies:
                    strategies.append('batch_processing')

            if 'thinking' in desc_lower or 'reasoning' in name_lower:
                if 'extended_thinking' not in strategies:
                    strategies.append('extended_thinking')

        # Default strategy if none found
        if not strategies:
            strategies.append('tool_caching')

        return strategies

    def compose(self, use_case: str) -> Dict[str, Any]:
        """
        Compose an agent configuration from a use case description.

        Args:
            use_case: High-level use case (e.g., "customer support chatbot")

        Returns:
            Agent configuration dict with:
            {
                'use_case': str,
                'patterns': List[Dict],
                'tools': List[Dict],
                'workflow': str (sequential|parallel),
                'optimization': List[str],
                'config': Dict (agent config ready to use)
            }
        """
        # Find relevant patterns
        patterns = self.find_relevant_patterns(use_case, top_k=5)

        if not patterns:
            return {
                'status': 'not_found',
                'use_case': use_case,
                'message': 'No relevant patterns found. Try different keywords.'
            }

        # Get tools for each pattern
        all_tools = []
        pattern_tools = {}

        for pattern in patterns:
            tools = self.get_required_tools(pattern['id'])
            pattern_tools[pattern['id']] = tools
            all_tools.extend(tools)

        # Deduplicate tools
        seen_tools = {}
        for tool in all_tools:
            if tool['id'] not in seen_tools:
                seen_tools[tool['id']] = tool
        unique_tools = list(seen_tools.values())

        # Determine workflow type
        workflow = self.determine_workflow(patterns)

        # Get optimization strategies
        optimization = self.get_optimization_strategies(patterns)

        # Build agent configuration
        config = {
            'agent_name': f"agent_{use_case.replace(' ', '_')}",
            'workflow': workflow,
            'patterns': [p['name'] for p in patterns],
            'tools': [t['name'] for t in unique_tools],
            'optimization_strategy': optimization[0] if optimization else 'tool_caching',
            'max_iterations': 10,
            'timeout_seconds': 300,
            'budget_usd': 1.0
        }

        return {
            'status': 'success',
            'use_case': use_case,
            'patterns': patterns,
            'tools': unique_tools,
            'pattern_tools': pattern_tools,
            'workflow': workflow,
            'optimization': optimization,
            'config': config,
            'summary': self._generate_summary(use_case, patterns, unique_tools, workflow, optimization)
        }

    def _generate_summary(
        self,
        use_case: str,
        patterns: List[Dict],
        tools: List[Dict],
        workflow: str,
        optimization: List[str]
    ) -> str:
        """Generate human-readable summary of composition."""

        summary = f"Agent Composition for: {use_case}\n"
        summary += "=" * 60 + "\n\n"

        summary += f"Workflow: {workflow}\n"
        summary += f"Optimization: {', '.join(optimization)}\n\n"

        summary += f"Patterns ({len(patterns)}):\n"
        for i, p in enumerate(patterns, 1):
            summary += f"  {i}. {p['name']} ({p['type']})\n"

        summary += f"\nTools ({len(tools)}):\n"
        for i, t in enumerate(tools, 1):
            summary += f"  {i}. {t['name']} ({t['type']})\n"

        return summary

    def close(self):
        """Close database connection."""
        if self.conn:
            self.conn.close()


def main():
    """CLI interface for agent composer."""
    import argparse

    parser = argparse.ArgumentParser(
        description='Compose agent configurations from use case descriptions'
    )
    parser.add_argument(
        'use_case',
        type=str,
        help='Use case description (e.g., "customer support chatbot")'
    )
    parser.add_argument(
        '--db',
        type=str,
        default='flags/unified-kg.db',
        help='Path to database'
    )
    parser.add_argument(
        '--json',
        action='store_true',
        help='Output JSON only (no summary)'
    )
    parser.add_argument(
        '--config-only',
        action='store_true',
        help='Output only the agent config (for direct use)'
    )

    args = parser.parse_args()

    db_path = Path(args.db)
    if not db_path.exists():
        print(f"Error: Database not found: {db_path}")
        return 1

    composer = AgentComposer(db_path)

    try:
        result = composer.compose(args.use_case)

        if args.config_only:
            # Output only the config dict for direct use
            if result['status'] == 'success':
                print(json.dumps(result['config'], indent=2))
            else:
                print(json.dumps({'error': result.get('message', 'Composition failed')}, indent=2))
        elif args.json:
            # Full JSON output
            print(json.dumps(result, indent=2))
        else:
            # Human-readable output
            if result['status'] == 'success':
                print(result['summary'])
                print("\nAgent Configuration:")
                print(json.dumps(result['config'], indent=2))
            else:
                print(f"❌ {result.get('message', 'Composition failed')}")
                print(f"\nUse case: {result['use_case']}")

    finally:
        composer.close()

    return 0


if __name__ == "__main__":
    exit(main())
