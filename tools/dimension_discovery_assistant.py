#!/usr/bin/env python3
"""
Dimension Discovery Assistant

Analyzes sample data to suggest semantic dimensions using Claude analysis.

This tool uses Claude Sonnet to analyze representative samples and generate
production-ready semantic dimension definitions. Results in an interpretable
set of dimensions customized for your domain.

Cost: ~$0.05 per discovery session (vs ongoing $0.0001+ per query with external APIs)
Output: Production-ready dimensions.json with 20-60 interpretable dimensions

Usage:
    # Discover dimensions from samples
    python3 dimension_discovery_assistant.py --samples samples.json --num-dimensions 20

    # With custom output location
    python3 dimension_discovery_assistant.py --samples samples.json \\
        --num-dimensions 30 --output my_dimensions.json

    # Analyze specific domain (code, documents, products, etc.)
    python3 dimension_discovery_assistant.py --samples samples.json \\
        --num-dimensions 25 --domain code_analysis

Created: November 30, 2025 (SET 4 - Semantic Embeddings $0 Cost)
"""

import json
import argparse
from pathlib import Path
from datetime import datetime
import sys

try:
    import anthropic
except ImportError:
    print("Error: anthropic package not found. Install with: pip install anthropic")
    sys.exit(1)


def load_samples(samples_file: str) -> list:
    """Load sample data from JSON file."""
    try:
        with open(samples_file, 'r', encoding='utf-8') as f:
            data = json.load(f)

        # Handle both array and object with 'samples' key
        if isinstance(data, list):
            return data
        elif isinstance(data, dict) and 'samples' in data:
            return data['samples']
        else:
            print(f"Error: samples.json must contain array or 'samples' key")
            sys.exit(1)
    except FileNotFoundError:
        print(f"Error: {samples_file} not found")
        sys.exit(1)
    except json.JSONDecodeError as e:
        print(f"Error: Invalid JSON in {samples_file}: {e}")
        sys.exit(1)


def format_samples_for_prompt(samples: list, max_samples: int = 30) -> str:
    """Format samples for analysis prompt."""
    # Limit samples to avoid excessive context
    samples_to_analyze = samples[:max_samples]

    formatted = []
    for i, sample in enumerate(samples_to_analyze, 1):
        if isinstance(sample, dict):
            # Format as key-value pairs
            sample_text = json.dumps(sample, indent=2)
        else:
            sample_text = str(sample)

        formatted.append(f"Sample {i}:\n{sample_text}")

    return "\n\n".join(formatted)


def discover_dimensions_with_claude(
    samples: list,
    num_dimensions: int = 20,
    domain: str = None
) -> dict:
    """
    Use Claude Sonnet to analyze samples and discover semantic dimensions.

    Args:
        samples: List of sample items from the domain
        num_dimensions: Target number of dimensions (20-60 recommended)
        domain: Optional domain specification (code, documents, products, etc.)

    Returns:
        Dictionary with dimension definitions
    """
    client = anthropic.Anthropic()

    # Format samples
    samples_text = format_samples_for_prompt(samples)

    # Build prompt
    domain_context = f" for {domain}" if domain else ""

    prompt = f"""Analyze these {len(samples)} representative samples{domain_context} and identify {num_dimensions} semantic dimensions that would effectively distinguish between them.

SAMPLES TO ANALYZE:
{samples_text}

TASK:
For each dimension, provide:
1. **name**: lowercase_underscore (e.g., "cost_optimization")
2. **category**: Group (e.g., "Performance", "Complexity", "Domain-Specific", "Architecture", "Meta")
3. **range**: Clear 0.0 → 1.0 description (e.g., "0.0 (no optimization) → 1.0 (extreme cost savings)")
4. **description**: Clear explanation of what this dimension measures
5. **high_examples**: 2-3 examples from the samples that score high (close to 1.0)
6. **low_examples**: 2-3 examples from the samples that score low (close to 0.0)
7. **related_dimensions**: List other dimension names that correlate with this one

REQUIREMENTS:
- Dimensions should be orthogonal (not redundant)
- Each dimension should capture a meaningful distinction
- Use {num_dimensions} dimensions total
- Balance across different aspects of the domain
- Avoid highly correlated dimensions (>0.9 correlation)
- Each dimension score should range from 0.0 to 1.0

OUTPUT FORMAT:
Return ONLY a valid JSON object with this structure:
{{
  "dimensions": [
    {{
      "name": "dimension_name",
      "category": "Category Name",
      "range": "0.0 (description) → 1.0 (description)",
      "description": "Clear explanation of what this measures",
      "high_examples": ["example1", "example2", "example3"],
      "low_examples": ["example1", "example2", "example3"],
      "related_dimensions": ["related_dim1", "related_dim2"]
    }},
    ...
  ],
  "summary": {{
    "total_dimensions": {num_dimensions},
    "categories": {{"Performance": 5, "Complexity": 4, ...}},
    "coverage": "Brief explanation of what these dimensions capture"
  }}
}}"""

    # Call Claude
    print(f"Analyzing {len(samples)} samples with Claude Sonnet...")
    print(f"Requesting {num_dimensions} semantic dimensions...")

    message = client.messages.create(
        model="claude-sonnet-4-5",
        max_tokens=4000,
        messages=[
            {
                "role": "user",
                "content": prompt
            }
        ]
    )

    # Extract and parse response
    response_text = message.content[0].text

    # Try to parse JSON from response
    try:
        # Look for JSON in the response
        json_start = response_text.find('{')
        json_end = response_text.rfind('}') + 1

        if json_start >= 0 and json_end > json_start:
            json_text = response_text[json_start:json_end]
            result = json.loads(json_text)
        else:
            raise ValueError("No valid JSON found in response")
    except json.JSONDecodeError as e:
        print(f"Error parsing Claude response: {e}")
        print("Raw response:")
        print(response_text)
        sys.exit(1)

    return result


def validate_dimensions(dimensions_data: dict) -> bool:
    """Validate dimension definitions."""
    errors = []

    if 'dimensions' not in dimensions_data:
        errors.append("Missing 'dimensions' key")
        return False

    dims = dimensions_data['dimensions']

    if not isinstance(dims, list):
        errors.append("'dimensions' must be an array")
        return False

    seen_names = set()
    for i, dim in enumerate(dims):
        # Check required fields
        required = ['name', 'category', 'range', 'description']
        for field in required:
            if field not in dim:
                errors.append(f"Dimension {i}: missing '{field}'")

        # Check name format
        name = dim.get('name', '')
        if not name.replace('_', '').isalnum():
            errors.append(f"Dimension {i}: invalid name format '{name}'")

        if name in seen_names:
            errors.append(f"Dimension {i}: duplicate name '{name}'")
        seen_names.add(name)

        # Check high/low examples
        if 'high_examples' not in dim or not isinstance(dim['high_examples'], list):
            errors.append(f"Dimension {i} ({name}): invalid 'high_examples'")
        if 'low_examples' not in dim or not isinstance(dim['low_examples'], list):
            errors.append(f"Dimension {i} ({name}): invalid 'low_examples'")

    if errors:
        print("Validation errors:")
        for error in errors:
            print(f"  - {error}")
        return False

    return True


def save_dimensions(dimensions_data: dict, output_file: str):
    """Save dimension definitions to JSON file."""
    # Add metadata
    output_data = {
        "version": "1.0.0",
        "generated": datetime.now().strftime("%Y-%m-%d"),
        "method": "Claude Sonnet analysis",
        "model": "claude-sonnet-4-5",
        "cost": 0.05,  # Approximate cost
        **dimensions_data
    }

    # Save to file
    output_path = Path(output_file)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(output_data, f, indent=2, ensure_ascii=False)

    print(f"\n✓ Saved dimensions to: {output_path}")
    print(f"  File size: {output_path.stat().st_size / 1024:.1f} KB")

    # Print summary
    dims = dimensions_data.get('dimensions', [])
    print(f"\n{'='*70}")
    print("DISCOVERY SUMMARY")
    print(f"{'='*70}")
    print(f"Total dimensions: {len(dims)}")

    # Count by category
    categories = {}
    for dim in dims:
        cat = dim.get('category', 'Uncategorized')
        categories[cat] = categories.get(cat, 0) + 1

    print(f"\nDimensions by category:")
    for cat, count in sorted(categories.items()):
        print(f"  - {cat}: {count}")

    print(f"\nDimension names:")
    for i, dim in enumerate(dims, 1):
        print(f"  {i:2d}. {dim['name']:<30} ({dim.get('category', 'Unknown')})")

    print(f"\n{'='*70}")
    print(f"Next: Use these dimensions with embedding_generator_cli.py")
    print(f"Command: python3 embedding_generator_cli.py --dimensions {output_file} \\")
    print(f"         --input items.json --approach heuristic")
    print(f"{'='*70}")


def main():
    parser = argparse.ArgumentParser(
        description="Discover semantic dimensions for your domain",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Discover 20 dimensions from samples
  python3 dimension_discovery_assistant.py --samples samples.json --num-dimensions 20

  # Specify domain for better results
  python3 dimension_discovery_assistant.py --samples code_samples.json \\
      --num-dimensions 25 --domain code_analysis

  # Custom output location
  python3 dimension_discovery_assistant.py --samples samples.json \\
      --output /path/to/my_dimensions.json --num-dimensions 30

Cost: ~$0.05 per discovery (one-time only)
""",
    )

    parser.add_argument(
        '--samples',
        required=True,
        help='JSON file with sample data (array or {samples: [...]})'
    )
    parser.add_argument(
        '--num-dimensions',
        type=int,
        default=20,
        help='Target number of dimensions (20-60 recommended, default: 20)'
    )
    parser.add_argument(
        '--output',
        default='dimensions_discovered.json',
        help='Output file for dimension definitions (default: dimensions_discovered.json)'
    )
    parser.add_argument(
        '--domain',
        help='Optional domain specification (e.g., "code", "documents", "products")'
    )

    args = parser.parse_args()

    # Validate num_dimensions
    if args.num_dimensions < 5 or args.num_dimensions > 100:
        print("Error: num_dimensions must be between 5 and 100")
        sys.exit(1)

    try:
        # Load samples
        print(f"Loading samples from {args.samples}...")
        samples = load_samples(args.samples)
        print(f"✓ Loaded {len(samples)} samples")

        if len(samples) < 5:
            print(f"Warning: Only {len(samples)} samples. Recommend at least 10-20 for better results.")

        # Discover dimensions
        print(f"\nDiscovering {args.num_dimensions} semantic dimensions...")
        dimensions = discover_dimensions_with_claude(
            samples=samples,
            num_dimensions=args.num_dimensions,
            domain=args.domain
        )

        # Validate
        print(f"\nValidating dimension definitions...")
        if not validate_dimensions(dimensions):
            print("Validation failed. Please review the response above.")
            sys.exit(1)
        print(f"✓ Validation passed")

        # Save
        print(f"\nSaving dimensions...")
        save_dimensions(dimensions, args.output)

    except KeyboardInterrupt:
        print("\n\nInterrupted by user.")
        sys.exit(1)
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
