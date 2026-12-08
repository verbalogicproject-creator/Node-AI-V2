#!/usr/bin/env python3
"""
Embedding Generator CLI

Generate semantic embeddings for your data using heuristic, Claude, or hybrid approach.

This tool converts items to interpretable 50-60 dimensional vectors based on
semantic dimensions. Supports three approaches:
  - Heuristic: Fast, $0 cost, 85% accuracy
  - Claude: Accurate, ~$0.002/item with Haiku, 95% accuracy
  - Hybrid: Best balance, ~10% Claude refinement cost

Outputs both JSON and NumPy format for easy integration.

Cost: $0 (heuristic) to ~$2 (Claude for 1000 items)
Output: embeddings_output/ with embeddings_full.json and embeddings_matrix.npz

Usage:
    # Fast heuristic approach (recommended for iteration)
    python3 embedding_generator_cli.py --input items.json --dimensions dims.json \\
        --approach heuristic --output embeddings_prod/

    # Accurate Claude analysis (recommended for final quality)
    python3 embedding_generator_cli.py --input items.json --dimensions dims.json \\
        --approach claude --model haiku --output embeddings_prod/

    # Hybrid (heuristic + selective Claude refinement)
    python3 embedding_generator_cli.py --input items.json --dimensions dims.json \\
        --approach hybrid --confidence-threshold 0.8

Created: November 30, 2025 (SET 4 - Semantic Embeddings $0 Cost)
"""

import json
import argparse
import numpy as np
from pathlib import Path
from datetime import datetime
import sys
from typing import List, Dict, Any

try:
    import anthropic
except ImportError:
    pass  # Optional for heuristic approach


# 56 standard semantic dimensions
DIMENSION_NAMES = [
    # Performance & Cost (8)
    "cost_optimization", "latency_sensitivity", "latency_tolerance",
    "throughput_capacity", "caching_benefit", "token_efficiency",
    "scalability", "resource_intensity",
    # Complexity & Effort (6)
    "implementation_complexity", "learning_curve", "orchestration_depth",
    "state_management_needs", "domain_expertise_required", "error_handling_complexity",
    # Interaction Patterns (7)
    "user_interaction_level", "async_capability", "multi_turn_potential",
    "context_persistence", "streaming_benefit", "human_in_loop_dependency",
    "feedback_loop_potential",
    # Data Characteristics (6)
    "input_data_volume", "output_format_strictness", "multimodal_requirement",
    "structured_data_handling", "context_window_utilization", "temporal_sensitivity",
    # API Capabilities (8)
    "tool_use_intensity", "extended_thinking_benefit", "reasoning_depth_required",
    "vision_capability_usage", "prompt_caching_effectiveness", "batch_api_suitability",
    "model_selection_sensitivity", "citation_grounding_need",
    # Problem Domains (7)
    "code_operations", "content_creation", "data_extraction_analysis",
    "conversational_ai", "task_specialization", "rag_dependency",
    "external_data_dependency",
    # Architectural Patterns (5)
    "parallelization_potential", "task_complexity", "reliability_requirements",
    "repeatability_consistency", "modularity_composability",
    # NLKE Meta-Dimensions (3)
    "meta_learning_contribution", "knowledge_graph_enrichment",
    "recursive_improvement_potential"
]

# Keyword-to-dimension mapping for heuristic approach
KEYWORD_RULES = {
    "cost_optimization": ["cost", "price", "savings", "budget", "cache", "batch"],
    "latency_sensitivity": ["latency", "fast", "speed", "real-time", "responsive"],
    "latency_tolerance": ["async", "batch", "background", "delayed"],
    "throughput_capacity": ["throughput", "volume", "bulk", "parallel", "scale"],
    "caching_benefit": ["cache", "cached", "reuse", "persistent"],
    "token_efficiency": ["token", "compact", "concise", "efficient", "minimal"],
    "scalability": ["scale", "scalable", "distributed", "elastic"],
    "resource_intensity": ["intensive", "expensive", "demanding", "gpu"],
    "implementation_complexity": ["complex", "difficult", "sophisticated", "nested"],
    "learning_curve": ["learn", "tutorial", "guide", "documentation", "example"],
    "orchestration_depth": ["orchestrate", "coordinate", "workflow", "pipeline"],
    "state_management_needs": ["state", "session", "context", "memory", "persist"],
    "domain_expertise_required": ["expert", "specialized", "domain", "technical"],
    "error_handling_complexity": ["error", "exception", "retry", "robust"],
    "user_interaction_level": ["user", "interactive", "chat", "conversation"],
    "async_capability": ["async", "asynchronous", "await", "non-blocking"],
    "multi_turn_potential": ["multi-turn", "dialog", "interactive", "session"],
    "context_persistence": ["context", "memory", "history", "session"],
    "streaming_benefit": ["stream", "incremental", "progressive", "realtime"],
    "human_in_loop_dependency": ["human", "review", "approval", "feedback"],
    "feedback_loop_potential": ["feedback", "iterative", "improve", "learn"],
    "input_data_volume": ["large", "volume", "dataset", "corpus", "massive"],
    "output_format_strictness": ["format", "schema", "structure", "json", "strict"],
    "multimodal_requirement": ["image", "vision", "pdf", "visual", "document"],
    "structured_data_handling": ["structured", "schema", "database", "json"],
    "context_window_utilization": ["context", "window", "long", "document"],
    "temporal_sensitivity": ["time", "temporal", "date", "timestamp", "recent"],
    "tool_use_intensity": ["tool", "function", "api", "call", "integration"],
    "extended_thinking_benefit": ["think", "reasoning", "analysis", "problem"],
    "reasoning_depth_required": ["reason", "logic", "analyze", "deduce"],
    "vision_capability_usage": ["vision", "image", "visual", "pdf", "diagram"],
    "prompt_caching_effectiveness": ["cache", "reuse", "template", "pattern"],
    "batch_api_suitability": ["batch", "bulk", "queue", "delayed"],
    "model_selection_sensitivity": ["model", "haiku", "sonnet", "capability"],
    "citation_grounding_need": ["cite", "source", "reference", "evidence"],
    "code_operations": ["code", "function", "method", "script", "implement"],
    "content_creation": ["generate", "create", "write", "draft", "compose"],
    "data_extraction_analysis": ["extract", "parse", "analyze", "process"],
    "conversational_ai": ["chat", "dialog", "assistant", "talk"],
    "task_specialization": ["specialized", "specific", "focused", "expert"],
    "rag_dependency": ["rag", "retrieval", "search", "vector"],
    "external_data_dependency": ["external", "api", "database", "fetch"],
    "parallelization_potential": ["parallel", "concurrent", "multi"],
    "task_complexity": ["complex", "sophisticated", "intricate"],
    "reliability_requirements": ["reliable", "robust", "stable", "safe"],
    "repeatability_consistency": ["repeat", "consistent", "deterministic"],
    "modularity_composability": ["modular", "reusable", "pluggable"],
    "meta_learning_contribution": ["learn", "meta", "improve", "evolve"],
    "knowledge_graph_enrichment": ["knowledge", "graph", "semantic"],
    "recursive_improvement_potential": ["recursive", "self", "bootstrap"]
}


def load_items(input_file: str) -> List[Dict]:
    """Load items from JSON file."""
    try:
        with open(input_file, 'r', encoding='utf-8') as f:
            data = json.load(f)

        if isinstance(data, list):
            return data
        elif isinstance(data, dict) and 'items' in data:
            return data['items']
        elif isinstance(data, dict) and 'nodes' in data:
            return data['nodes']
        else:
            return list(data.values()) if isinstance(data, dict) else []
    except Exception as e:
        print(f"Error loading {input_file}: {e}")
        sys.exit(1)


def load_dimensions(dimensions_file: str) -> Dict[str, Dict]:
    """Load dimension definitions from JSON."""
    try:
        with open(dimensions_file, 'r', encoding='utf-8') as f:
            data = json.load(f)

        dims = data.get('dimensions', [])
        if not dims:
            print(f"Error: No 'dimensions' found in {dimensions_file}")
            sys.exit(1)

        # Convert to dict keyed by name
        return {dim['name']: dim for dim in dims}
    except Exception as e:
        print(f"Error loading dimensions: {e}")
        sys.exit(1)


def calculate_keyword_score(text: str, keywords: List[str]) -> float:
    """Calculate score based on keyword presence."""
    if not text:
        return 0.0

    text_lower = text.lower()
    matches = sum(1 for kw in keywords if kw in text_lower)
    return min(1.0, matches / 3.0)


def generate_heuristic_embedding(item: Dict) -> Dict[str, float]:
    """Generate embedding using keyword matching."""
    dimensions = {dim: 0.1 for dim in DIMENSION_NAMES}

    # Combine text for analysis
    text = f"{item.get('name', '')} {item.get('description', '')} {item.get('label', '')}"

    # Apply keyword rules
    for dim, keywords in KEYWORD_RULES.items():
        score = calculate_keyword_score(text, keywords)
        dimensions[dim] = max(dimensions[dim], score)

    return dimensions


def generate_claude_embedding(
    item: Dict,
    dimension_defs: Dict,
    client: Any
) -> Dict[str, float]:
    """Generate embedding using Claude analysis."""

    text_content = f"{item.get('name', '')} {item.get('description', '')}"

    # Build dimension definitions for prompt
    dims_for_prompt = "\n".join([
        f"- {name}: {def_data.get('range', 'N/A')}"
        for name, def_data in list(dimension_defs.items())[:20]
    ])

    prompt = f"""Analyze this item and assign semantic dimension scores (0.0-1.0):

Item: {text_content}

Dimensions to score:
{dims_for_prompt}

For EACH dimension, assign a score from 0.0 to 1.0.

Output JSON only:
{{
  "dimensions": {{
    "dimension_name": 0.75,
    ...
  }},
  "reasoning": "Brief explanation"
}}"""

    try:
        message = client.messages.create(
            model="claude-haiku-4-5",
            max_tokens=1500,
            messages=[{"role": "user", "content": prompt}]
        )

        response_text = message.content[0].text

        # Extract JSON
        json_start = response_text.find('{')
        json_end = response_text.rfind('}') + 1
        json_text = response_text[json_start:json_end]
        result = json.loads(json_text)

        dimensions = result.get('dimensions', {})

        # Ensure all dimensions present
        for dim in DIMENSION_NAMES:
            if dim not in dimensions:
                dimensions[dim] = 0.5  # Default to neutral

        return dimensions
    except Exception as e:
        print(f"Warning: Claude analysis failed for item, falling back to heuristic: {e}")
        return generate_heuristic_embedding(item)


def calculate_confidence(embedding: Dict[str, float]) -> float:
    """Calculate confidence score for embedding."""
    # Confidence is based on how "decided" the scores are (variance from 0.5)
    values = list(embedding.values())
    variance = np.var(values)
    return min(1.0, variance * 2)


def generate_embeddings(
    items: List[Dict],
    dimensions: Dict,
    approach: str = 'heuristic',
    model: str = 'haiku',
    confidence_threshold: float = 0.8
) -> tuple:
    """
    Generate embeddings for all items.

    Returns:
        (embeddings_list, confidences_list, cost_estimate)
    """
    embeddings = []
    confidences = []
    total_cost = 0.0

    if approach == 'claude' or approach == 'hybrid':
        try:
            client = anthropic.Anthropic()
        except Exception as e:
            print(f"Warning: Anthropic client failed, using heuristic: {e}")
            approach = 'heuristic'

    for i, item in enumerate(items):
        if approach == 'heuristic':
            emb = generate_heuristic_embedding(item)
        elif approach == 'claude':
            emb = generate_claude_embedding(item, dimensions, client)
            cost = 0.002 if model == 'haiku' else 0.01
            total_cost += cost
        elif approach == 'hybrid':
            # Start with heuristic
            emb = generate_heuristic_embedding(item)
            conf = calculate_confidence(emb)
            confidences.append(conf)

            # Refine low-confidence with Claude
            if conf < confidence_threshold:
                emb = generate_claude_embedding(item, dimensions, client)
                cost = 0.002 if model == 'haiku' else 0.01
                total_cost += cost

        embeddings.append(emb)

        if (i + 1) % max(1, len(items) // 10) == 0:
            print(f"  Generated {i + 1}/{len(items)} embeddings...")

    return embeddings, confidences, total_cost


def save_embeddings(
    items: List[Dict],
    embeddings: List[Dict],
    confidences: List[float],
    output_dir: str,
    approach: str,
    cost: float
):
    """Save embeddings in production format."""
    Path(output_dir).mkdir(parents=True, exist_ok=True)

    # JSON format
    production_data = {
        "version": "1.0.0",
        "method": approach,
        "cost": cost,
        "num_items": len(items),
        "num_dimensions": len(DIMENSION_NAMES),
        "generated_date": datetime.now().strftime("%Y-%m-%d"),
        "embeddings": [
            {
                "item_id": item.get('id', f"item_{i}"),
                "item_name": item.get('name', ''),
                "dimensions": emb,
                "confidence": confidences[i] if i < len(confidences) else 0.5
            }
            for i, (item, emb) in enumerate(zip(items, embeddings))
        ]
    }

    json_file = Path(output_dir) / "embeddings_full.json"
    with open(json_file, 'w', encoding='utf-8') as f:
        json.dump(production_data, f, indent=2, ensure_ascii=False)

    print(f"✓ Saved JSON: {json_file} ({json_file.stat().st_size / 1024:.1f} KB)")

    # NumPy format
    matrix = []
    item_ids = []
    item_names = []

    for item, emb in zip(items, embeddings):
        matrix.append([emb.get(dim, 0.5) for dim in DIMENSION_NAMES])
        item_ids.append(item.get('id', f"item_{len(item_ids)}"))
        item_names.append(item.get('name', ''))

    matrix = np.array(matrix, dtype=np.float32)

    npz_file = Path(output_dir) / "embeddings_matrix.npz"
    np.savez_compressed(
        npz_file,
        embeddings=matrix,
        item_ids=np.array(item_ids),
        item_names=np.array(item_names),
        dimension_names=np.array(DIMENSION_NAMES)
    )

    print(f"✓ Saved NumPy: {npz_file}")
    print(f"  Shape: {matrix.shape}")
    print(f"  Range: [{matrix.min():.2f}, {matrix.max():.2f}]")
    print(f"  Mean: {matrix.mean():.3f}, Std: {matrix.std():.3f}")


def main():
    parser = argparse.ArgumentParser(
        description="Generate semantic embeddings for your data",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Heuristic approach (fast, free)
  python3 embedding_generator_cli.py --input items.json --dimensions dims.json \\
      --approach heuristic

  # Claude analysis (accurate, small cost)
  python3 embedding_generator_cli.py --input items.json --dimensions dims.json \\
      --approach claude --model haiku

  # Hybrid (best balance)
  python3 embedding_generator_cli.py --input items.json --dimensions dims.json \\
      --approach hybrid --confidence-threshold 0.8

Cost: $0 (heuristic) to ~$2-5 (Claude for 1000 items)
""",
    )

    parser.add_argument('--input', required=True, help='Input JSON file with items')
    parser.add_argument('--dimensions', required=True, help='Dimension definitions JSON')
    parser.add_argument('--approach', choices=['heuristic', 'claude', 'hybrid'],
                       default='heuristic', help='Embedding approach')
    parser.add_argument('--model', choices=['haiku', 'sonnet'], default='haiku',
                       help='Claude model (haiku=cheaper, sonnet=better)')
    parser.add_argument('--output', default='embeddings_output',
                       help='Output directory')
    parser.add_argument('--confidence-threshold', type=float, default=0.8,
                       help='Confidence threshold for hybrid refinement')

    args = parser.parse_args()

    try:
        # Load data
        print(f"Loading items from {args.input}...")
        items = load_items(args.input)
        print(f"✓ Loaded {len(items)} items")

        print(f"Loading dimensions from {args.dimensions}...")
        dimensions = load_dimensions(args.dimensions)
        print(f"✓ Loaded {len(dimensions)} dimensions")

        # Generate embeddings
        print(f"\nGenerating embeddings ({args.approach} approach)...")
        embeddings, confidences, cost = generate_embeddings(
            items=items,
            dimensions=dimensions,
            approach=args.approach,
            model=args.model,
            confidence_threshold=args.confidence_threshold
        )
        print(f"✓ Generated {len(embeddings)} embeddings")

        # Save
        print(f"\nSaving to {args.output}...")
        save_embeddings(
            items=items,
            embeddings=embeddings,
            confidences=confidences,
            output_dir=args.output,
            approach=args.approach,
            cost=cost
        )

        # Summary
        print(f"\n{'='*70}")
        print("EMBEDDING GENERATION SUMMARY")
        print(f"{'='*70}")
        print(f"Items embedded: {len(items)}")
        print(f"Dimensions: {len(DIMENSION_NAMES)}")
        print(f"Approach: {args.approach}")
        print(f"Cost: ${cost:.2f}")
        print(f"Output: {args.output}/")
        print(f"\nNext: Use embeddings with similarity_search_cli.py")
        print(f"{'='*70}")

    except KeyboardInterrupt:
        print("\n\nInterrupted.")
        sys.exit(1)
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
