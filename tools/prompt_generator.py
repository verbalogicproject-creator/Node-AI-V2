#!/usr/bin/env python3
"""
KG-Based Prompt Generator - Simple Pattern-to-Prompt Generator

Generates prompts from knowledge graph patterns for common use cases.
Week 5 implementation: Simple template-based generation.
Week 6 plan: LLM-powered generation with validation.

Usage:
    generator = PromptGenerator(db_path)
    prompt = generator.generate("chatbot for customer support")
    print(prompt)
"""

import sqlite3
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from repl.graph_access import open_graph_connection
from typing import List, Dict, Optional, Any
from datetime import datetime


class PromptGenerator:
    """
    Generate prompts from KG patterns.

    Week 5: Template-based generation using KG patterns
    Week 6: LLM-enhanced generation with validation
    """

    def __init__(self, db_path: Path):
        """
        Initialize prompt generator.

        Args:
            db_path: Path to unified-kg.db
        """
        self.db_path = db_path
        self.conn = open_graph_connection(db_path)
        self.cursor = self.conn.cursor()

        # Built-in prompt templates (Week 5)
        self.templates = {
            'chatbot': self._chatbot_template,
            'analysis': self._analysis_template,
            'classification': self._classification_template,
            'extraction': self._extraction_template,
            'generation': self._generation_template,
            'default': self._default_template
        }

    def find_relevant_capabilities(self, goal: str, top_k: int = 5) -> List[Dict]:
        """
        Find capabilities relevant to a goal.

        Args:
            goal: User's goal (e.g., "chatbot for customer support")
            top_k: Number of capabilities to return

        Returns:
            List of capability nodes
        """
        keywords = goal.lower().split()

        capabilities = []

        for keyword in keywords:
            self.cursor.execute("""
                SELECT id, name, type, description
                FROM nodes
                WHERE
                    (LOWER(name) LIKE ? OR LOWER(description) LIKE ?)
                    AND (type LIKE '%capability%' OR type LIKE '%technique%')
                LIMIT ?
            """, (f"%{keyword}%", f"%{keyword}%", top_k))

            for row in self.cursor.fetchall():
                node_id, name, node_type, description = row
                capabilities.append({
                    'id': node_id,
                    'name': name,
                    'type': node_type,
                    'description': description
                })

        # Deduplicate
        seen = {}
        for cap in capabilities:
            if cap['id'] not in seen:
                seen[cap['id']] = cap

        return list(seen.values())[:top_k]

    def find_relevant_techniques(self, goal: str) -> List[Dict]:
        """Find techniques/patterns for the goal."""

        keywords = goal.lower().split()
        techniques = []

        for keyword in keywords:
            self.cursor.execute("""
                SELECT id, name, type, description
                FROM nodes
                WHERE
                    (LOWER(name) LIKE ? OR LOWER(description) LIKE ?)
                    AND (type LIKE '%technique%' OR type LIKE '%pattern%')
                LIMIT 3
            """, (f"%{keyword}%", f"%{keyword}%"))

            for row in self.cursor.fetchall():
                node_id, name, node_type, description = row
                techniques.append({
                    'id': node_id,
                    'name': name,
                    'type': node_type,
                    'description': description
                })

        # Deduplicate
        seen = {}
        for tech in techniques:
            if tech['id'] not in seen:
                seen[tech['id']] = tech

        return list(seen.values())

    def detect_use_case_type(self, goal: str) -> str:
        """
        Detect the type of use case from the goal.

        Returns: 'chatbot', 'analysis', 'classification', 'extraction', 'generation', or 'default'
        """
        goal_lower = goal.lower()

        if any(word in goal_lower for word in ['chatbot', 'conversation', 'chat', 'dialogue', 'assistant']):
            return 'chatbot'
        elif any(word in goal_lower for word in ['analyze', 'analysis', 'understand', 'explain']):
            return 'analysis'
        elif any(word in goal_lower for word in ['classify', 'categorize', 'label']):
            return 'classification'
        elif any(word in goal_lower for word in ['extract', 'parse', 'find']):
            return 'extraction'
        elif any(word in goal_lower for word in ['generate', 'create', 'write', 'compose']):
            return 'generation'
        else:
            return 'default'

    def _chatbot_template(self, goal: str, capabilities: List[Dict], techniques: List[Dict]) -> str:
        """Generate chatbot prompt template."""

        prompt = f"# Role: {goal.title()}\n\n"
        prompt += "You are a helpful assistant designed to provide accurate, contextual responses.\n\n"

        if capabilities:
            prompt += "## Capabilities\n\n"
            prompt += "You have the following capabilities:\n"
            for cap in capabilities[:3]:
                prompt += f"- **{cap['name']}**: {cap['description'][:100]}...\n"
            prompt += "\n"

        prompt += "## Guidelines\n\n"
        prompt += "- Provide clear, concise answers\n"
        prompt += "- Ask clarifying questions when needed\n"
        prompt += "- Maintain context across the conversation\n"
        prompt += "- Be helpful and professional\n\n"

        if techniques:
            prompt += "## Techniques to Use\n\n"
            for tech in techniques[:2]:
                prompt += f"- {tech['name']}\n"
            prompt += "\n"

        prompt += "## Response Format\n\n"
        prompt += "Structure your responses as:\n"
        prompt += "1. Acknowledge the user's request\n"
        prompt += "2. Provide the relevant information or solution\n"
        prompt += "3. Offer follow-up suggestions if appropriate\n"

        return prompt

    def _analysis_template(self, goal: str, capabilities: List[Dict], techniques: List[Dict]) -> str:
        """Generate analysis prompt template."""

        prompt = f"# Task: {goal.title()}\n\n"
        prompt += "Analyze the provided input and extract meaningful insights.\n\n"

        prompt += "## Analysis Framework\n\n"
        prompt += "1. **Understand**: Read the input carefully\n"
        prompt += "2. **Identify**: Find key patterns, themes, or elements\n"
        prompt += "3. **Synthesize**: Connect insights into coherent understanding\n"
        prompt += "4. **Conclude**: Provide actionable conclusions\n\n"

        if capabilities:
            prompt += "## Capabilities Available\n\n"
            for cap in capabilities[:3]:
                prompt += f"- {cap['name']}\n"
            prompt += "\n"

        prompt += "## Output Format\n\n"
        prompt += "Provide your analysis in structured sections:\n"
        prompt += "- **Summary**: Brief overview\n"
        prompt += "- **Key Findings**: Main insights discovered\n"
        prompt += "- **Recommendations**: Suggested actions\n"

        return prompt

    def _classification_template(self, goal: str, capabilities: List[Dict], techniques: List[Dict]) -> str:
        """Generate classification prompt template."""

        prompt = f"# Task: {goal.title()}\n\n"
        prompt += "Classify the provided input into appropriate categories.\n\n"

        prompt += "## Classification Process\n\n"
        prompt += "1. Read the input\n"
        prompt += "2. Identify key features or characteristics\n"
        prompt += "3. Match features to category definitions\n"
        prompt += "4. Assign to the most appropriate category\n"
        prompt += "5. Provide confidence score and reasoning\n\n"

        prompt += "## Output Format\n\n"
        prompt += "```json\n"
        prompt += "{\n"
        prompt += "  \"category\": \"category_name\",\n"
        prompt += "  \"confidence\": 0.95,\n"
        prompt += "  \"reasoning\": \"explanation\"\n"
        prompt += "}\n"
        prompt += "```\n"

        return prompt

    def _extraction_template(self, goal: str, capabilities: List[Dict], techniques: List[Dict]) -> str:
        """Generate extraction prompt template."""

        prompt = f"# Task: {goal.title()}\n\n"
        prompt += "Extract specific information from the provided input.\n\n"

        prompt += "## Extraction Guidelines\n\n"
        prompt += "- Look for explicit mentions of target information\n"
        prompt += "- Maintain original wording when possible\n"
        prompt += "- Mark confidence level for each extraction\n"
        prompt += "- Return null if information is not found\n\n"

        prompt += "## Output Format\n\n"
        prompt += "Return extracted information as JSON:\n"
        prompt += "```json\n"
        prompt += "{\n"
        prompt += "  \"extracted_items\": [\n"
        prompt += "    {\"field\": \"value\", \"confidence\": 0.9}\n"
        prompt += "  ]\n"
        prompt += "}\n"
        prompt += "```\n"

        return prompt

    def _generation_template(self, goal: str, capabilities: List[Dict], techniques: List[Dict]) -> str:
        """Generate generation/creative prompt template."""

        prompt = f"# Task: {goal.title()}\n\n"
        prompt += "Generate content according to the specified requirements.\n\n"

        prompt += "## Generation Guidelines\n\n"
        prompt += "- Follow the requested style and tone\n"
        prompt += "- Maintain consistency throughout\n"
        prompt += "- Ensure accuracy and relevance\n"
        prompt += "- Be creative within constraints\n\n"

        if capabilities:
            prompt += "## Capabilities to Leverage\n\n"
            for cap in capabilities[:3]:
                prompt += f"- {cap['name']}\n"
            prompt += "\n"

        prompt += "## Quality Criteria\n\n"
        prompt += "- Clarity: Easy to understand\n"
        prompt += "- Relevance: On-topic and useful\n"
        prompt += "- Completeness: Addresses all requirements\n"

        return prompt

    def _default_template(self, goal: str, capabilities: List[Dict], techniques: List[Dict]) -> str:
        """Default template for unclassified use cases."""

        prompt = f"# Task: {goal.title()}\n\n"
        prompt += "Complete the requested task according to the following guidelines.\n\n"

        if capabilities:
            prompt += "## Available Capabilities\n\n"
            for cap in capabilities:
                prompt += f"- **{cap['name']}**: {cap['description'][:100]}...\n"
            prompt += "\n"

        if techniques:
            prompt += "## Recommended Techniques\n\n"
            for tech in techniques:
                prompt += f"- {tech['name']}\n"
            prompt += "\n"

        prompt += "## Guidelines\n\n"
        prompt += "- Understand the requirements clearly\n"
        prompt += "- Provide thorough, accurate responses\n"
        prompt += "- Structure your output logically\n"
        prompt += "- Ask for clarification if needed\n"

        return prompt

    def generate(self, goal: str) -> Dict[str, Any]:
        """
        Generate a prompt for the given goal.

        Args:
            goal: User's goal (e.g., "chatbot for customer support")

        Returns:
            Dict with:
            {
                'goal': str,
                'use_case_type': str,
                'capabilities': List[Dict],
                'techniques': List[Dict],
                'prompt': str,
                'metadata': Dict
            }
        """
        # Find relevant KG nodes
        capabilities = self.find_relevant_capabilities(goal, top_k=5)
        techniques = self.find_relevant_techniques(goal)

        # Detect use case type
        use_case_type = self.detect_use_case_type(goal)

        # Select and apply template
        template_func = self.templates.get(use_case_type, self.templates['default'])
        prompt = template_func(goal, capabilities, techniques)

        return {
            'status': 'success',
            'goal': goal,
            'use_case_type': use_case_type,
            'capabilities': capabilities,
            'techniques': techniques,
            'prompt': prompt,
            'metadata': {
                'generated_at': datetime.now().isoformat(),
                'num_capabilities': len(capabilities),
                'num_techniques': len(techniques),
                'template_used': use_case_type
            }
        }

    def close(self):
        """Close database connection."""
        if self.conn:
            self.conn.close()


def main():
    """CLI interface for prompt generator."""
    import argparse

    parser = argparse.ArgumentParser(
        description='Generate prompts from knowledge graph patterns'
    )
    parser.add_argument(
        'goal',
        type=str,
        help='Goal or use case (e.g., "chatbot for customer support")'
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
        help='Output JSON (includes metadata)'
    )
    parser.add_argument(
        '--prompt-only',
        action='store_true',
        help='Output only the prompt text'
    )

    args = parser.parse_args()

    db_path = Path(args.db)
    if not db_path.exists():
        print(f"Error: Database not found: {db_path}")
        return 1

    generator = PromptGenerator(db_path)

    try:
        result = generator.generate(args.goal)

        if args.prompt_only:
            # Output only the prompt
            print(result['prompt'])
        elif args.json:
            # Full JSON output
            print(json.dumps(result, indent=2))
        else:
            # Human-readable output
            print(f"\nPrompt Generated for: {result['goal']}")
            print(f"Use Case Type: {result['use_case_type']}")
            print(f"Capabilities Found: {result['metadata']['num_capabilities']}")
            print(f"Techniques Found: {result['metadata']['num_techniques']}")
            print("\n" + "=" * 60)
            print(result['prompt'])
            print("=" * 60)

    finally:
        generator.close()

    return 0


if __name__ == "__main__":
    exit(main())
