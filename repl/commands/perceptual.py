#!/usr/bin/env python3
"""
Perceptual KG Commands - Local Graph Reasoning Interface

Implements Insight #29: Perceptual reasoning (local over global)
Commands for navigating KG like human 3D perception:
- focus: Move to node (camera position)
- show: View neighbors (what's visible)
- follow: Navigate along edge (movement)
- back: Return to previous (undo movement)

Week 7 Implementation: REPL integration
"""

import sys
from pathlib import Path
from typing import Dict, Any, Optional

# Import perceptual reasoner
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "tools"))
from perceptual_kg_reasoner import PerceptualKGReasoner


def execute_focus(
    reasoner: PerceptualKGReasoner,
    node_id: str
) -> Dict[str, Any]:
    """
    Move perception to a new node.

    Args:
        reasoner: PerceptualKGReasoner instance
        node_id: Node to focus on (ID or name)

    Returns:
        Dict with result and current node info
    """
    result = reasoner.focus(node_id)
    return result


def execute_show(
    reasoner: PerceptualKGReasoner,
    depth: Optional[int] = None
) -> Dict[str, Any]:
    """
    Show what's visible from current position.

    Args:
        reasoner: PerceptualKGReasoner instance
        depth: Optional depth override

    Returns:
        Dict with visible nodes grouped by distance
    """
    result = reasoner.show_neighbors(depth=depth)
    return result


def execute_follow(
    reasoner: PerceptualKGReasoner,
    edge_type: str
) -> Dict[str, Any]:
    """
    Move perception along an edge type.

    Args:
        reasoner: PerceptualKGReasoner instance
        edge_type: Type of edge to follow

    Returns:
        Dict with new focused node
    """
    result = reasoner.follow(edge_type)
    return result


def execute_back(
    reasoner: PerceptualKGReasoner
) -> Dict[str, Any]:
    """
    Return to previous node.

    Args:
        reasoner: PerceptualKGReasoner instance

    Returns:
        Dict with previous focused node
    """
    result = reasoner.back()
    return result


def execute_search_local(
    reasoner: PerceptualKGReasoner,
    query: str
) -> list:
    """
    Search only in current view (local neighborhood).

    Args:
        reasoner: PerceptualKGReasoner instance
        query: Search query

    Returns:
        List of matching nodes in current view
    """
    return reasoner.search_local(query)


def get_perceptual_stats(
    reasoner: PerceptualKGReasoner
) -> Dict[str, Any]:
    """
    Get current perceptual state statistics.

    Args:
        reasoner: PerceptualKGReasoner instance

    Returns:
        Dict with perceptual state stats
    """
    return reasoner.get_stats()
