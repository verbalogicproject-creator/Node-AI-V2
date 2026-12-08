#!/usr/bin/env python3
"""
Dimension Inspector CLI

Inspect and explain embedding dimensions for items in your corpus.

Provides detailed analysis of:
  - Individual item dimension scores (why does this item score high/low?)
  - Dimension distributions across the corpus
  - Item-to-item comparisons (how do two items differ?)
  - Dimension statistics (which dimensions are most variable?)

Cost: $0.00 (analyzes pre-generated embeddings)
Speed: Instant (<10ms per analysis)

Usage:
    # Inspect specific item
    python3 dimension_inspector_cli.py --item-id "node_123" \\
        --embeddings embeddings_output/

    # Compare two items dimension-by-dimension
    python3 dimension_inspector_cli.py --compare "node_123" "node_456" \\
        --embeddings embeddings_output/

    # Show distribution statistics
    python3 dimension_inspector_cli.py --stats \\
        --embeddings embeddings_output/ --top-variable 20

    # Export dimension data to CSV
    python3 dimension_inspector_cli.py --item-id "node_123" \\
        --embeddings embeddings_output/ --export csv

Created: November 30, 2025 (SET 4 - Semantic Embeddings $0 Cost)
"""

import json
import argparse
import numpy as np
from pathlib import Path
from typing import List, Dict, Tuple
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

# Dimension categories
DIMENSION_CATEGORIES = {
    "Performance & Cost": [
        "cost_optimization", "latency_sensitivity", "latency_tolerance",
        "throughput_capacity", "caching_benefit", "token_efficiency",
        "scalability", "resource_intensity"
    ],
    "Complexity & Effort": [
        "implementation_complexity", "learning_curve", "orchestration_depth",
        "state_management_needs", "domain_expertise_required", "error_handling_complexity"
    ],
    "Interaction Patterns": [
        "user_interaction_level", "async_capability", "multi_turn_potential",
        "context_persistence", "streaming_benefit", "human_in_loop_dependency",
        "feedback_loop_potential"
    ],
    "Data Characteristics": [
        "input_data_volume", "output_format_strictness", "multimodal_requirement",
        "structured_data_handling", "context_window_utilization", "temporal_sensitivity"
    ],
    "API Capabilities": [
        "tool_use_intensity", "extended_thinking_benefit", "reasoning_depth_required",
        "vision_capability_usage", "prompt_caching_effectiveness", "batch_api_suitability",
        "model_selection_sensitivity", "citation_grounding_need"
    ],
    "Problem Domains": [
        "code_operations", "content_creation", "data_extraction_analysis",
        "conversational_ai", "task_specialization", "rag_dependency",
        "external_data_dependency"
    ],
    "Architectural Patterns": [
        "parallelization_potential", "task_complexity", "reliability_requirements",
        "repeatability_consistency", "modularity_composability"
    ],
    "NLKE Meta-Dimensions": [
        "meta_learning_contribution", "knowledge_graph_enrichment",
        "recursive_improvement_potential"
    ]
}


class DimensionInspector:
    """Inspector for analyzing semantic dimensions."""

    def __init__(self, embeddings_dir: str):
        """Initialize inspector."""
        npz_file = Path(embeddings_dir) / "embeddings_matrix.npz"

        if not npz_file.exists():
            raise FileNotFoundError(f"Embeddings not found: {npz_file}")

        data = np.load(npz_file, allow_pickle=True)
        self.embeddings = data['embeddings']
        self.item_ids = data['item_ids']
        self.item_names = data['item_names']

        # Load JSON for metadata
        json_file = Path(embeddings_dir) / "embeddings_full.json"
        self.json_data = None
        if json_file.exists():
            with open(json_file, 'r', encoding='utf-8') as f:
                self.json_data = json.load(f)

        print(f"✓ Loaded {len(self.embeddings)} embeddings ({self.embeddings.shape[1]} dimensions)")

    def get_item_embedding(self, item_id: str) -> Tuple[int, np.ndarray]:
        """Get embedding for specific item."""
        try:
            idx = list(self.item_ids).index(item_id)
            return idx, self.embeddings[idx]
        except ValueError:
            return None, None

    def interpret_score(self, score: float) -> str:
        """Convert numeric score to human-readable interpretation."""
        if score >= 0.9:
            return "Extreme/Critical ⭐⭐⭐"
        elif score >= 0.7:
            return "High ⭐⭐"
        elif score >= 0.5:
            return "Moderate ⭐"
        elif score >= 0.3:
            return "Low"
        else:
            return "Minimal ·"

    def inspect_item(self, item_id: str, top_n: int = 15) -> bool:
        """Display dimension breakdown for an item."""
        idx, embedding = self.get_item_embedding(item_id)

        if embedding is None:
            print(f"Error: Item '{item_id}' not found")
            return False

        item_name = str(self.item_names[idx])

        print(f"\n{'='*80}")
        print(f"Dimension Analysis: {item_name}")
        print(f"Item ID: {item_id}")
        print(f"{'='*80}\n")

        # Get dimension scores
        dims_with_scores = list(zip(DIMENSION_NAMES, embedding))
        dims_sorted = sorted(dims_with_scores, key=lambda x: -x[1])

        # Show top N
        print(f"Top {top_n} Dimensions (by score):\n")
        print(f"{'#':<3} {'Dimension':<35} {'Score':<10} {'Interpretation':<30}")
        print("-" * 80)

        for i, (dim_name, score) in enumerate(dims_sorted[:top_n], 1):
            interpretation = self.interpret_score(score)
            print(f"{i:<3} {dim_name:<35} {score:<10.3f} {interpretation:<30}")

        # Show by category
        print(f"\n{'='*80}")
        print("Dimension Scores by Category")
        print(f"{'='*80}\n")

        for category, dims in DIMENSION_CATEGORIES.items():
            category_scores = [score for dim, score in dims_with_scores if dim in dims]
            if category_scores:
                avg_score = np.mean(category_scores)
                max_score = np.max(category_scores)

                print(f"{category}:")
                print(f"  Average: {avg_score:.3f}  Max: {max_score:.3f}")

                # Show top 2 in category
                category_dims = [(d, s) for d, s in dims_with_scores if d in dims]
                category_dims.sort(key=lambda x: -x[1])

                for dim_name, score in category_dims[:2]:
                    bar_len = int(score * 25)
                    bar = "█" * bar_len + "░" * (25 - bar_len)
                    print(f"    {dim_name:<32} {score:.3f} {bar}")
                print()

        # Top characteristics summary
        print(f"{'='*80}")
        print("Item Characteristics (Top 5)")
        print(f"{'='*80}\n")

        for i, (dim_name, score) in enumerate(dims_sorted[:5], 1):
            explanation = f"{dim_name.replace('_', ' ').title()}: {score:.1%}"
            print(f"{i}. {explanation}")

        return True

    def compare_items(self, item_id_1: str, item_id_2: str) -> bool:
        """Compare two items dimension-by-dimension."""
        idx1, emb1 = self.get_item_embedding(item_id_1)
        idx2, emb2 = self.get_item_embedding(item_id_2)

        if emb1 is None or emb2 is None:
            print(f"Error: One or both items not found")
            return False

        name1 = str(self.item_names[idx1])
        name2 = str(self.item_names[idx2])

        print(f"\n{'='*80}")
        print(f"Item Comparison")
        print(f"{'='*80}\n")
        print(f"Item 1: {name1} ({item_id_1})")
        print(f"Item 2: {name2} ({item_id_2})\n")

        # Get differences
        diffs = [(dim, emb1[i], emb2[i], abs(emb1[i] - emb2[i]))
                 for i, dim in enumerate(DIMENSION_NAMES)]

        # Sort by difference magnitude
        diffs.sort(key=lambda x: -x[3])

        print(f"Biggest Differences:\n")
        print(f"{'Dimension':<35} {'Item 1':<10} {'Item 2':<10} {'Diff':<10}")
        print("-" * 80)

        for dim, s1, s2, diff in diffs[:15]:
            marker = "→" if s1 < s2 else "←" if s1 > s2 else "="
            print(f"{dim:<35} {s1:.3f}{' '*4} {s2:.3f}{' '*4} {diff:.3f}  {marker}")

        # Similarity score
        similarity = np.dot(emb1, emb2) / (np.linalg.norm(emb1) * np.linalg.norm(emb2))
        print(f"\nOverall Similarity: {similarity:.3f} {'(Very Similar)' if similarity > 0.8 else '(Similar)' if similarity > 0.6 else '(Moderately Similar)' if similarity > 0.4 else '(Different)'}")

        return True

    def show_statistics(self, top_variable: int = 20) -> bool:
        """Show dimension statistics across corpus."""
        print(f"\n{'='*80}")
        print(f"Dimension Statistics (Corpus-wide)")
        print(f"{'='*80}\n")

        print(f"Total Items: {len(self.embeddings)}")
        print(f"Total Dimensions: {len(DIMENSION_NAMES)}\n")

        # Calculate statistics for each dimension
        stats = []
        for i, dim in enumerate(DIMENSION_NAMES):
            values = self.embeddings[:, i]
            stats.append({
                'dimension': dim,
                'mean': np.mean(values),
                'std': np.std(values),
                'min': np.min(values),
                'max': np.max(values),
                'variance': np.var(values)
            })

        # Sort by variance (most variable first)
        stats.sort(key=lambda x: -x['variance'])

        print(f"Most Variable Dimensions (by standard deviation):\n")
        print(f"{'#':<3} {'Dimension':<35} {'Mean':<10} {'Std Dev':<10} {'Range':<20}")
        print("-" * 80)

        for i, stat in enumerate(stats[:top_variable], 1):
            range_str = f"[{stat['min']:.2f}, {stat['max']:.2f}]"
            print(f"{i:<3} {stat['dimension']:<35} {stat['mean']:<10.3f} {stat['std']:<10.3f} {range_str:<20}")

        # Summary statistics
        print(f"\n{'='*80}")
        print("Overall Statistics")
        print(f"{'='*80}\n")

        all_values = self.embeddings.flatten()
        print(f"Mean score across all dimensions: {np.mean(all_values):.3f}")
        print(f"Median score: {np.median(all_values):.3f}")
        print(f"Std Dev: {np.std(all_values):.3f}")
        print(f"Range: [{np.min(all_values):.3f}, {np.max(all_values):.3f}]")

        return True

    def export_to_csv(self, item_id: str, output_file: str) -> bool:
        """Export dimension scores to CSV."""
        idx, embedding = self.get_item_embedding(item_id)

        if embedding is None:
            print(f"Error: Item '{item_id}' not found")
            return False

        item_name = str(self.item_names[idx])

        # Create CSV
        csv_lines = [
            "dimension,score,category,interpretation",
        ]

        # Find category for each dimension
        dim_to_category = {}
        for category, dims in DIMENSION_CATEGORIES.items():
            for dim in dims:
                dim_to_category[dim] = category

        for dim, score in zip(DIMENSION_NAMES, embedding):
            category = dim_to_category.get(dim, "Unknown")
            interpretation = self.interpret_score(score).split()[0]
            csv_lines.append(f'"{dim}",{score:.4f},"{category}","{interpretation}"')

        # Write file
        with open(output_file, 'w') as f:
            f.write("\n".join(csv_lines))

        print(f"✓ Exported to {output_file}")
        return True


def main():
    parser = argparse.ArgumentParser(
        description="Inspect and explain embedding dimensions",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Inspect specific item
  python3 dimension_inspector_cli.py --item-id "node_123" \\
      --embeddings embeddings_output/

  # Compare two items
  python3 dimension_inspector_cli.py --compare "node_123" "node_456" \\
      --embeddings embeddings_output/

  # Show statistics
  python3 dimension_inspector_cli.py --stats \\
      --embeddings embeddings_output/ --top-variable 20

  # Export to CSV
  python3 dimension_inspector_cli.py --item-id "node_123" \\
      --embeddings embeddings_output/ --export scores.csv

Cost: $0.00 (local analysis)
Speed: <10ms per analysis
""",
    )

    parser.add_argument('--embeddings', required=True,
                       help='Directory containing embeddings_matrix.npz')
    parser.add_argument('--item-id', help='Item ID to inspect')
    parser.add_argument('--compare', nargs=2, metavar=('ID1', 'ID2'),
                       help='Two item IDs to compare')
    parser.add_argument('--stats', action='store_true',
                       help='Show corpus-wide dimension statistics')
    parser.add_argument('--top-variable', type=int, default=20,
                       help='Number of most variable dimensions to show')
    parser.add_argument('--export', help='Export dimension scores to CSV file')
    parser.add_argument('--top-n', type=int, default=15,
                       help='Number of top dimensions to show (default: 15)')

    args = parser.parse_args()

    # Validation
    if not any([args.item_id, args.compare, args.stats]):
        print("Error: Provide --item-id, --compare, or --stats")
        sys.exit(1)

    try:
        # Initialize inspector
        print(f"Loading embeddings from {args.embeddings}...\n")
        inspector = DimensionInspector(args.embeddings)

        # Execute command
        success = False

        if args.stats:
            success = inspector.show_statistics(top_variable=args.top_variable)
        elif args.item_id:
            success = inspector.inspect_item(args.item_id, top_n=args.top_n)
            if success and args.export:
                inspector.export_to_csv(args.item_id, args.export)
        elif args.compare:
            success = inspector.compare_items(args.compare[0], args.compare[1])

        if not success:
            sys.exit(1)

    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
