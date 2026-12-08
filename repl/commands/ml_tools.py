#!/usr/bin/env python3
"""
ML Tools Commands - Week 5 Tool Integration

Integrates Markov predictor, agent composer, and prompt generator
as REPL commands.

Week 7 Priority 2 Implementation.
"""

import sys
from pathlib import Path
from typing import Dict, Any, List

# Import Week 5 tools
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "tools"))


def execute_predict(
    db_path: Path,
    node_id: str,
    top_k: int = 5,
    history_db_path: Path = None
) -> Dict[str, Any]:
    """
    Predict next likely nodes using hybrid multi-level fallback.

    Uses 4-level prediction strategy:
    - Level 1: Markov (personalized history)
    - Level 2: Global patterns (aggregate behavior)
    - Level 3: Semantic similarity (content-based)
    - Level 4: Graph structure (topology-based)

    Args:
        db_path: Path to database
        node_id: Current node to predict from
        top_k: Number of predictions to return

    Returns:
        Dict with predictions and metadata
    """
    from hybrid_predictor import HybridPredictor

    predictor = HybridPredictor(db_path, history_db_path=history_db_path)

    try:
        # Get hybrid predictions
        result = predictor.predict(node_id, top_k=top_k)

        # Get statistics
        stats = predictor.get_statistics()

        return {
            'success': result['success'],
            'current_node': node_id,
            'predictions': result['predictions'],
            'level': result['level'],
            'source': result['source'],
            'source_description': result['source_description'],
            'stats': stats
        }

    finally:
        predictor.close()


def execute_compose(
    db_path: Path,
    use_case: str
) -> Dict[str, Any]:
    """
    Compose agent configuration from use case.

    Args:
        db_path: Path to database
        use_case: Use case description

    Returns:
        Dict with agent configuration
    """
    from agent_composer import AgentComposer

    composer = AgentComposer(db_path)

    try:
        # Compose agent
        result = composer.compose(use_case)

        return result

    finally:
        composer.close()


def execute_generate(
    db_path: Path,
    goal: str,
    prompt_only: bool = False
) -> Dict[str, Any]:
    """
    Generate prompt from goal description.

    Args:
        db_path: Path to database
        goal: Goal or use case description
        prompt_only: Return only prompt text (no metadata)

    Returns:
        Dict with generated prompt and metadata
    """
    from prompt_generator import PromptGenerator

    generator = PromptGenerator(db_path)

    try:
        # Generate prompt
        result = generator.generate(goal)

        if prompt_only and result.get('status') == 'success':
            return {
                'success': True,
                'prompt': result['prompt']
            }

        return result

    finally:
        generator.close()
