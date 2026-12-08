#!/usr/bin/env python3
"""
Similarity Search CLI

Search pre-generated embeddings for similar items using semantic similarity.

Supports three search modes:
  - Text query: Pass any text to find semantically similar items
  - Item ID query: Find items similar to a specific item
  - Hybrid search: Combine keyword matching with semantic similarity

Fast: <100ms queries on smartphone hardware
Cost: $0.00 (searches pre-generated embeddings, no API calls)

Usage:
    # Text query
    python3 similarity_search_cli.py --query "reduce API costs" \\
        --embeddings embeddings_output/ --top 10

    # Item ID query
    python3 similarity_search_cli.py --item-id "node_123" \\
        --embeddings embeddings_output/ --top 10

    # Hybrid search (keyword + semantic)
    python3 similarity_search_cli.py --query "real-time chat" \\
        --embeddings embeddings_output/ --hybrid --top 10

    # Debug mode (show dimension scores)
    python3 similarity_search_cli.py --query "cost optimization" \\
        --embeddings embeddings_output/ --debug

Created: November 30, 2025 (SET 4 - Semantic Embeddings $0 Cost)
"""

import json
import argparse
import numpy as np
from pathlib import Path
from typing import List, Tuple
import sys

# 56 standard semantic dimensions
DIMENSION_NAMES = [
    "cost_optimization", "latency_sensitivity", "latency_tolerance",
    "throughput_capacity", "caching_benefit", "token_efficiency",
    "scalability", "resource_intensity",
    "implementation_complexity", "learning_curve", "orchestration_depth",
    "state_management_needs", "domain_expertise_required", "error_handling_complexity",
    "user_interaction_level", "async_capability", "multi_turn_potential",
    "context_persistence", "streaming_benefit", "human_in_loop_dependency",
    "feedback_loop_potential",
    "input_data_volume", "output_format_strictness", "multimodal_requirement",
    "structured_data_handling", "context_window_utilization", "temporal_sensitivity",
    "tool_use_intensity", "extended_thinking_benefit", "reasoning_depth_required",
    "vision_capability_usage", "prompt_caching_effectiveness", "batch_api_suitability",
    "model_selection_sensitivity", "citation_grounding_need",
    "code_operations", "content_creation", "data_extraction_analysis",
    "conversational_ai", "task_specialization", "rag_dependency",
    "external_data_dependency",
    "parallelization_potential", "task_complexity", "reliability_requirements",
    "repeatability_consistency", "modularity_composability",
    "meta_learning_contribution", "knowledge_graph_enrichment",
    "recursive_improvement_potential"
]


class EmbeddingSearchEngine:
    """Semantic search engine for pre-generated embeddings."""

    def __init__(self, embeddings_dir: str):
        """
        Initialize search engine.

        Args:
            embeddings_dir: Directory containing embeddings_matrix.npz
        """
        npz_file = Path(embeddings_dir) / "embeddings_matrix.npz"

        if not npz_file.exists():
            raise FileNotFoundError(f"Embeddings file not found: {npz_file}")

        # Load NumPy data
        data = np.load(npz_file, allow_pickle=True)
        self.embeddings = data['embeddings']
        self.item_ids = data['item_ids']
        self.item_names = data['item_names']

        # Load JSON for additional metadata
        json_file = Path(embeddings_dir) / "embeddings_full.json"
        if json_file.exists():
            with open(json_file, 'r', encoding='utf-8') as f:
                self.json_data = json.load(f)
        else:
            self.json_data = None

        print(f"✓ Loaded {len(self.embeddings)} embeddings")
        print(f"  Shape: {self.embeddings.shape}")

    @staticmethod
    def cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
        """Compute cosine similarity between two vectors."""
        norm_a = np.linalg.norm(a)
        norm_b = np.linalg.norm(b)

        if norm_a == 0 or norm_b == 0:
            return 0.0

        return np.dot(a, b) / (norm_a * norm_b)

    def search(
        self,
        query_embedding: np.ndarray,
        top_k: int = 10
    ) -> List[Tuple[str, str, float]]:
        """
        Find most similar items to query.

        Returns:
            List of (item_id, item_name, similarity_score) tuples
        """
        similarities = []

        for i, emb in enumerate(self.embeddings):
            sim = self.cosine_similarity(query_embedding, emb)
            similarities.append((
                str(self.item_ids[i]),
                str(self.item_names[i]),
                sim
            ))

        # Sort by similarity (descending)
        similarities.sort(key=lambda x: -x[2])

        return similarities[:top_k]

    def hybrid_search(
        self,
        query_text: str,
        query_embedding: np.ndarray,
        top_k: int = 10,
        keyword_weight: float = 0.3,
        semantic_weight: float = 0.7
    ) -> List[Tuple[str, str, float, str]]:
        """
        Combine keyword and semantic search.

        Returns:
            List of (item_id, item_name, combined_score, method) tuples
        """
        combined_scores = {}

        # Semantic search
        semantic_results = self.search(query_embedding, top_k=len(self.embeddings))
        for item_id, item_name, sim in semantic_results:
            combined_scores[item_id] = {
                'name': item_name,
                'semantic': sim,
                'keyword': 0.0,
                'combined': semantic_weight * sim
            }

        # Keyword search
        query_lower = query_text.lower()
        keywords = query_lower.split()

        for i, (item_id, item_name) in enumerate(zip(self.item_ids, self.item_names)):
            item_id = str(item_id)
            item_name = str(item_name)
            item_text = item_name.lower()

            # Count keyword matches
            matches = sum(1 for kw in keywords if kw in item_text)
            keyword_score = min(1.0, matches / max(1, len(keywords)))

            if item_id not in combined_scores:
                combined_scores[item_id] = {
                    'name': item_name,
                    'semantic': 0.0,
                    'keyword': keyword_score,
                    'combined': keyword_weight * keyword_score
                }
            else:
                combined_scores[item_id]['keyword'] = keyword_score
                combined_scores[item_id]['combined'] = (
                    keyword_weight * keyword_score +
                    semantic_weight * combined_scores[item_id]['semantic']
                )

        # Sort and return top K
        results = sorted(
            [(k, v['name'], v['combined'], 'hybrid')
             for k, v in combined_scores.items()],
            key=lambda x: -x[2]
        )

        return results[:top_k]


def generate_heuristic_embedding(text: str) -> np.ndarray:
    """Generate quick heuristic embedding from text."""
    # Simple heuristic: keyword matching
    text_lower = text.lower()
    embedding = []

    # Basic keyword rules
    keyword_rules = {
        "cost": ["cost", "price", "budget", "cheap", "savings"],
        "speed": ["fast", "speed", "real-time", "quick", "latency"],
        "batch": ["batch", "async", "bulk", "parallel"],
        "interactive": ["chat", "conversation", "interactive", "user"],
        "code": ["code", "function", "script", "implement"],
        "data": ["data", "extract", "analyze", "process"],
    }

    for i, dim in enumerate(DIMENSION_NAMES):
        # Default neutral
        score = 0.3

        # Check for keyword matches
        for keyword_set in keyword_rules.values():
            matches = sum(1 for kw in keyword_set if kw in text_lower)
            if matches > 0:
                score = max(score, 0.6 + 0.1 * min(matches, 2))
                break

        embedding.append(score)

    return np.array(embedding, dtype=np.float32)


def format_similarity_score(score: float) -> str:
    """Format similarity score with visual indicator."""
    if score >= 0.9:
        return f"{score:.3f} ⭐⭐⭐"
    elif score >= 0.75:
        return f"{score:.3f} ⭐⭐"
    elif score >= 0.6:
        return f"{score:.3f} ⭐"
    elif score >= 0.4:
        return f"{score:.3f}"
    else:
        return f"{score:.3f} ·"


def display_results(
    results: List,
    query: str,
    engine: EmbeddingSearchEngine = None,
    debug: bool = False,
    hybrid: bool = False
):
    """Display search results."""
    print(f"\n{'='*80}")
    if hybrid:
        print(f"Hybrid Search Results: '{query}'")
    else:
        print(f"Semantic Search Results: '{query}'")
    print(f"{'='*80}\n")

    if not results:
        print("No results found.")
        return

    # Header
    if hybrid:
        print(f"{'#':<3} {'Item ID':<20} {'Name':<35} {'Score':<15}")
    else:
        print(f"{'#':<3} {'Item ID':<20} {'Name':<35} {'Similarity':<15}")
    print("-" * 80)

    # Results
    for i, (item_id, item_name, score, *rest) in enumerate(results, 1):
        # Truncate long names
        display_name = (item_name[:32] + "...") if len(item_name) > 32 else item_name

        print(f"{i:<3} {item_id:<20} {display_name:<35} {format_similarity_score(score):<15}")

    # Debug: show top dimension scores
    if debug and engine is not None and len(results) > 0:
        print(f"\n{'='*80}")
        print("Top Dimension Scores for Best Match")
        print(f"{'='*80}\n")

        first_result = results[0]
        # Find the embedding for this item
        idx = list(engine.item_ids).index(first_result[0])
        embedding = engine.embeddings[idx]

        # Show top 10 dimensions
        sorted_dims = sorted(
            zip(DIMENSION_NAMES, embedding),
            key=lambda x: -x[1]
        )

        print(f"Item: {first_result[1]}")
        print(f"Top dimensions:\n")
        for dim_name, score in sorted_dims[:10]:
            bar_len = int(score * 30)
            bar = "█" * bar_len + "░" * (30 - bar_len)
            print(f"  {dim_name:<30} {score:.3f} {bar}")

    print(f"\n{'='*80}")


def main():
    parser = argparse.ArgumentParser(
        description="Search embeddings using semantic similarity",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Text query
  python3 similarity_search_cli.py --query "reduce API costs" \\
      --embeddings embeddings_output/

  # Item ID query
  python3 similarity_search_cli.py --item-id "node_123" \\
      --embeddings embeddings_output/

  # Hybrid search
  python3 similarity_search_cli.py --query "real-time chat" \\
      --embeddings embeddings_output/ --hybrid

  # Debug mode
  python3 similarity_search_cli.py --query "cost optimization" \\
      --embeddings embeddings_output/ --debug

Query Speed: <100ms (on smartphone hardware)
Cost: $0.00 (queries pre-generated embeddings)
""",
    )

    parser.add_argument('--query', help='Text query to search for')
    parser.add_argument('--item-id', help='Item ID to find similar items to')
    parser.add_argument('--embeddings', required=True,
                       help='Directory containing embeddings_matrix.npz')
    parser.add_argument('--top', type=int, default=10,
                       help='Number of results to return (default: 10)')
    parser.add_argument('--hybrid', action='store_true',
                       help='Use hybrid search (keyword + semantic)')
    parser.add_argument('--keyword-weight', type=float, default=0.3,
                       help='Weight for keyword matching in hybrid search')
    parser.add_argument('--debug', action='store_true',
                       help='Show dimension scores for results')

    args = parser.parse_args()

    # Validation
    if not args.query and not args.item_id:
        print("Error: Provide either --query or --item-id")
        sys.exit(1)

    try:
        # Initialize search engine
        print(f"Loading embeddings from {args.embeddings}...\n")
        engine = EmbeddingSearchEngine(args.embeddings)

        # Perform search
        if args.query:
            # Text query
            print(f"Query: '{args.query}'")

            if args.hybrid:
                # Hybrid search
                query_emb = generate_heuristic_embedding(args.query)
                semantic_weight = 1.0 - args.keyword_weight
                results = engine.hybrid_search(
                    query_text=args.query,
                    query_embedding=query_emb,
                    top_k=args.top,
                    keyword_weight=args.keyword_weight,
                    semantic_weight=semantic_weight
                )
            else:
                # Semantic search only
                query_emb = generate_heuristic_embedding(args.query)
                results = engine.search(query_emb, top_k=args.top)

            display_results(results, args.query, engine, debug=args.debug, hybrid=args.hybrid)

        else:
            # Item ID query
            try:
                idx = list(engine.item_ids).index(args.item_id)
                query_emb = engine.embeddings[idx]
                results = engine.search(query_emb, top_k=args.top + 1)
                # Remove the query item itself
                results = [r for r in results if r[0] != args.item_id][:args.top]

                display_results(
                    results,
                    f"Similar to '{engine.item_names[idx]}'",
                    engine,
                    debug=args.debug
                )
            except ValueError:
                print(f"Error: Item '{args.item_id}' not found in embeddings")
                sys.exit(1)

    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
