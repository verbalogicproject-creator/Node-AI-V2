#!/usr/bin/env python3
"""
Natural Language Parser for Node AI REPL

Maps natural language queries to REPL commands.
Pattern-based approach for common phrases.

Examples:
    "show me everything about caching" → query caching --semantic
    "find nodes related to optimization" → query optimization --hybrid
    "go to prompt caching" → focus "prompt caching"
    "what can I do from here" → show
    "navigate to requires" → follow requires
    "go back" → back
"""

import re
from typing import Optional, Dict, List


class NaturalLanguageParser:
    """
    Parse natural language queries into REPL commands.

    Uses pattern matching with regex for common phrases.
    Gracefully falls back to passthrough if no pattern matches.
    """

    def __init__(self):
        """Initialize parser with command patterns"""
        self.patterns = self._build_patterns()

    def _build_patterns(self) -> List[Dict]:
        """
        Build pattern matching rules.

        Each pattern has:
        - regex: Pattern to match
        - command: REPL command template
        - description: What this pattern does
        """
        return [
            # Query patterns
            {
                "regex": r"(?:show me|find|search for|look for)\s+(?:everything )?(?:about |related to )?(.+)",
                "command": "query {match_1} --semantic",
                "description": "Search for nodes semantically"
            },
            {
                "regex": r"(?:what is|tell me about|explain)\s+(.+)",
                "command": "query {match_1} --semantic --top 5",
                "description": "Get information about concept"
            },
            {
                "regex": r"(?:list|show)\s+all\s+(.+)",
                "command": "query {match_1} --keyword --top 20",
                "description": "List all nodes matching keyword"
            },

            # Navigation patterns
            {
                "regex": r"(?:go to|focus on|move to|navigate to)\s+(.+)",
                "command": "focus \"{match_1}\"",
                "description": "Focus on a node"
            },
            {
                "regex": r"(?:follow|traverse)\s+(.+)\s+(?:edge|relationship|link)",
                "command": "follow {match_1}",
                "description": "Follow edge type"
            },
            {
                "regex": r"(?:what can i|what's)\s+(?:do|see)\s+(?:from )?here",
                "command": "show",
                "description": "Show neighbors from current position"
            },
            {
                "regex": r"(?:go back|return|undo)",
                "command": "back",
                "description": "Return to previous node"
            },
            {
                "regex": r"(?:where am i|current (?:position|node|location))",
                "command": "show",
                "description": "Show current position"
            },

            # Path and traversal patterns
            {
                "regex": r"(?:find|show)\s+path\s+(?:from\s+)?(.+?)\s+(?:to\s+)(.+)",
                "command": "path \"{match_1}\" \"{match_2}\"",
                "description": "Find path between nodes"
            },
            {
                "regex": r"(?:explore|traverse from)\s+(.+)",
                "command": "traverse \"{match_1}\" --depth 2",
                "description": "Explore from node"
            },

            # Code generation patterns (active LLM / local GGUF + code_kg)
            {
                "regex": r"(?:generate|write|create)\s+code\s+(?:for|to)\s+(.+)",
                "command": "code {match_1}",
                "description": "Generate code for task"
            },
            {
                "regex": r"(?:how do i|how to)\s+(.+)",
                "command": "code {match_1}",
                "description": "Code example for task"
            },

            # Session and replay patterns
            {
                "regex": r"(?:show|list)\s+(?:my\s+)?sessions",
                "command": "replay list",
                "description": "List recorded sessions"
            },
            {
                "regex": r"(?:replay|show)\s+session\s+(.+)",
                "command": "replay {match_1}",
                "description": "Replay a session"
            },

            # Pattern discovery
            {
                "regex": r"(?:what|show)\s+patterns",
                "command": "pattern show",
                "description": "Show discovered patterns"
            },
            {
                "regex": r"(?:update|mine|find)\s+patterns",
                "command": "pattern update",
                "description": "Mine new patterns"
            },

            # Prediction
            {
                "regex": r"(?:predict|suggest|what's next)",
                "command": "predict",
                "description": "Predict next nodes"
            },
            {
                "regex": r"(?:predict from|what follows)\s+(.+)",
                "command": "predict \"{match_1}\"",
                "description": "Predict from specific node"
            },

            # Visualization
            {
                "regex": r"(?:visualize|show\s+(?:me\s+)?(?:results|viz))",
                "command": "visualize",
                "description": "Visualize last query results"
            },

            # Stats and system
            {
                "regex": r"(?:show|display)\s+(?:stats|statistics)",
                "command": "stats",
                "description": "Show database statistics"
            },
            {
                "regex": r"(?:show|list)\s+errors",
                "command": "errors show",
                "description": "Show recent errors"
            }
        ]

    def parse(self, user_input: str) -> Optional[str]:
        """
        Parse natural language input to REPL command.

        Args:
            user_input: Natural language query

        Returns:
            REPL command string or None if no match
        """
        user_input = user_input.strip()

        # Try each pattern
        for pattern in self.patterns:
            match = re.match(pattern["regex"], user_input, re.IGNORECASE)

            if match:
                # Extract match groups
                groups = match.groups()

                # Build command from template
                command = pattern["command"]

                # Replace {match_N} placeholders
                for i, group in enumerate(groups, 1):
                    command = command.replace(f"{{match_{i}}}", group.strip())

                return command

        # No match found
        return None

    def get_suggestions(self, partial_input: str) -> List[Dict]:
        """
        Get command suggestions for partial input.

        Args:
            partial_input: Partial natural language query

        Returns:
            List of matching pattern descriptions
        """
        suggestions = []

        for pattern in self.patterns:
            # Check if pattern description contains any words from input
            words = partial_input.lower().split()
            desc = pattern["description"].lower()

            if any(word in desc for word in words):
                suggestions.append({
                    "description": pattern["description"],
                    "example": self._generate_example(pattern)
                })

        return suggestions[:5]  # Top 5 suggestions

    def _generate_example(self, pattern: Dict) -> str:
        """Generate example query for a pattern"""
        # Simple example generation based on pattern
        regex = pattern["regex"]

        # Extract first literal part
        first_part = regex.split(r"\s+")[0]
        first_part = first_part.replace("(?:", "").replace(")", "").split("|")[0]

        return f"{first_part} ..."

    def explain_command(self, command: str) -> Optional[str]:
        """
        Explain what a command does in natural language.

        Args:
            command: REPL command

        Returns:
            Natural language explanation
        """
        explanations = {
            "query": "Search for nodes in the knowledge graph",
            "visualize": "Display query results in interactive TUI",
            "traverse": "Explore nodes starting from a specific node",
            "focus": "Move to a specific node in the graph",
            "show": "See what's visible from your current position",
            "follow": "Navigate along a specific edge type",
            "back": "Return to the previous node",
            "path": "Find shortest path between two nodes",
            "code": "Generate code using active LLM or local GGUF with code_kg context",
            "predict": "Predict next likely nodes",
            "pattern": "Discover or display usage patterns",
            "replay": "Replay or list recorded sessions",
            "stats": "Show database statistics",
            "errors": "Display error logs"
        }

        command_type = command.split()[0] if command else None
        return explanations.get(command_type)


def main():
    """Test natural language parser"""
    parser = NaturalLanguageParser()

    test_queries = [
        "show me everything about caching",
        "find nodes related to optimization",
        "go to prompt caching",
        "what can I do from here",
        "navigate to requires",
        "go back",
        "find path from caching to batch processing",
        "how do i parse JSON",
        "generate code for file upload",
        "what patterns",
        "predict what's next",
        "visualize",
        "show stats"
    ]

    print("Natural Language Parser Test")
    print("=" * 70)

    for query in test_queries:
        command = parser.parse(query)
        if command:
            print(f"\nQuery:   {query}")
            print(f"Command: {command}")
            explanation = parser.explain_command(command)
            if explanation:
                print(f"Does:    {explanation}")
        else:
            print(f"\nQuery:   {query}")
            print(f"Command: [NO MATCH - passthrough]")

    print("\n" + "=" * 70)
    print("\nSuggestion Test:")
    suggestions = parser.get_suggestions("show")
    for i, sug in enumerate(suggestions, 1):
        print(f"{i}. {sug['description']}")


if __name__ == "__main__":
    main()
