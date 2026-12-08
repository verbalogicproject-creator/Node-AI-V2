#!/usr/bin/env python3
"""
Prompt Caching ROI Calculator

Calculate detailed return on investment for implementing prompt caching in Claude API.

Implements rules:
  - comp_001: Cache effectiveness scales with size × frequency
  - comp_004: Multipart caching requires breakpoint strategy
  - dep_002: Caching requires repeated requests (minimum 2)
  - anti_001: Detect caching anti-patterns
  - dep_004: Multiple breakpoints require independent updates

Pricing model (Claude 3.5 Sonnet):
  - Standard input: $3 per million tokens
  - Cached input: $0.30 per million tokens (90% savings)
  - Output: $15 per million tokens
  - Cache write: Same as standard input
  - Cache read: 10% of standard input cost
  - Cache TTL: 5 minutes (300 seconds)

Usage:
    # Single cached component
    python3 cache_roi_calculator.py --input scenario.json

    # With custom time horizon
    python3 cache_roi_calculator.py --input scenario.json --days 90

    # Pretty print output
    python3 cache_roi_calculator.py --input scenario.json --pretty

    # Multipart strategy analysis
    python3 cache_roi_calculator.py --input multipart.json --strategy-analysis

Examples:
    # Document Q&A scenario
    {
      "cacheable_content": {
        "system_prompt": {"tokens": 2000, "update_frequency": "weekly"},
        "document": {"tokens": 50000, "update_frequency": "never"},
        "examples": {"tokens": 3000, "update_frequency": "monthly"}
      },
      "requests_per_day": 500,
      "cache_strategy": "multipart",
      "time_horizon_days": 30
    }

    # Tool definitions caching
    {
      "cacheable_content": {
        "tool_definitions": {"tokens": 1500, "update_frequency": "daily"}
      },
      "requests_per_day": 2000,
      "cache_strategy": "static",
      "time_horizon_days": 30
    }

Created: November 30, 2025 (SET-1 Cost Optimization Toolkit)
"""

import json
import argparse
import sys
from typing import Dict, List, Tuple, Optional
from dataclasses import dataclass
from enum import Enum


# Pricing constants (Claude 3.5 Sonnet, USD per million tokens)
INPUT_COST_PER_MTK = 3.0
CACHED_INPUT_COST_PER_MTK = 0.30
OUTPUT_COST_PER_MTK = 15.0
CACHE_WRITE_COST_MULTIPLIER = 1.0  # Cache write costs same as standard input
CACHE_READ_COST_MULTIPLIER = 0.1   # Cache read costs 10% of standard input

# Cache mechanics
CACHE_TTL_SECONDS = 300  # 5 minutes
CACHE_SAVINGS_PERCENT = 0.90  # 90% savings on cached tokens

# Update frequencies
UPDATE_FREQUENCY_SECONDS = {
    "never": float('inf'),
    "yearly": 365 * 24 * 3600,
    "monthly": 30 * 24 * 3600,
    "weekly": 7 * 24 * 3600,
    "daily": 24 * 3600,
    "hourly": 3600,
    "frequent": 60,
}


class CacheStrategy(Enum):
    """Caching strategy types."""
    STATIC = "static"           # All content cached together
    GROWING = "growing"         # Progressive context growth
    MULTIPART = "multipart"     # Multiple independent caches
    HYBRID = "hybrid"           # Mix of strategies


@dataclass
class CacheableComponent:
    """Represents a cacheable content component."""
    name: str
    tokens: int
    update_frequency: str
    breakpoint_position: int = 0  # For multipart: position in cache hierarchy

    def get_update_interval_seconds(self) -> float:
        """Get update interval in seconds."""
        freq = self.update_frequency.lower()
        return UPDATE_FREQUENCY_SECONDS.get(freq, float('inf'))

    def is_valid_duration(self, duration_seconds: float) -> bool:
        """Check if component remains valid during analysis duration."""
        return duration_seconds < self.get_update_interval_seconds()


def calculate_cache_effectiveness(
    content_size_tokens: int,
    requests_count: int,
    excluded_portion: float = 0.0
) -> Dict[str, float]:
    """
    Calculate cache effectiveness (rule comp_001).

    Cache savings scale with content size × frequency. Formula:
      Savings = content_size × (num_requests - 1) / num_requests × 0.9

    Examples:
      - 50K tokens, 20 requests: 42.75K tokens saved (85.5% efficiency)
      - 5K tokens, 20 requests: 4.275K tokens saved (85.5% efficiency)
      - 2K tokens, 2 requests: 0.9K tokens saved (45% efficiency)
      - Any tokens, 1 request: 0 tokens saved (0% - no benefit)

    Args:
        content_size_tokens: Size of cacheable content
        requests_count: Number of requests with this cache
        excluded_portion: Portion not cacheable (0.0-1.0)

    Returns:
        Dict with:
          - savings_tokens: Tokens saved by caching
          - efficiency_percent: Savings as percentage
          - per_request_saving: Average saving per request
          - rule_applied: comp_001
    """
    if requests_count < 1:
        return {
            "savings_tokens": 0,
            "efficiency_percent": 0,
            "per_request_saving": 0,
            "rule_applied": "comp_001",
            "note": "dep_002_violation: need >= 2 requests"
        }

    if requests_count == 1:
        # Single request: no benefit (rule dep_002)
        return {
            "savings_tokens": 0,
            "efficiency_percent": 0,
            "per_request_saving": 0,
            "rule_applied": "comp_001",
            "note": "Single request provides no cache benefit"
        }

    # For N requests, save 90% on N-1 repeated requests
    cacheable_tokens = content_size_tokens * (1.0 - excluded_portion)
    savings_tokens = cacheable_tokens * (requests_count - 1) / requests_count * CACHE_SAVINGS_PERCENT

    efficiency = (savings_tokens / (content_size_tokens * requests_count)) * 100 if requests_count > 0 else 0

    return {
        "savings_tokens": round(savings_tokens, 2),
        "efficiency_percent": round(efficiency, 2),
        "per_request_saving": round(savings_tokens / requests_count, 2),
        "rule_applied": "comp_001",
        "formula": f"({content_size_tokens} × {requests_count - 1}/{requests_count} × {CACHE_SAVINGS_PERCENT})"
    }


def validate_cache_applicability(scenario: Dict) -> Dict:
    """
    Validate if caching makes sense (rules dep_002, anti_001).

    Checks:
      - Minimum 2 requests (dep_002)
      - Cached content significant enough
      - Update frequency compatible with cache TTL
      - Cost-benefit analysis

    Args:
        scenario: Caching scenario dict

    Returns:
        Dict with validation results and detected issues
    """
    issues = []
    warnings = []
    recommendation = "applicable"

    cacheable_content = scenario.get("cacheable_content", {})
    requests_per_day = scenario.get("requests_per_day", 1)
    time_horizon_days = scenario.get("time_horizon_days", 30)

    total_cached_tokens = sum(c["tokens"] for c in cacheable_content.values())
    requests_in_horizon = requests_per_day * time_horizon_days

    # Rule dep_002: Minimum 2 requests required
    if requests_in_horizon < 2:
        issues.append({
            "rule": "dep_002",
            "severity": "critical",
            "message": f"Only {requests_in_horizon} total requests; caching requires ≥2",
            "fix": "Increase requests_per_day or time_horizon"
        })
        recommendation = "not_applicable"

    # Anti-pattern: Very small content (anti_001)
    if total_cached_tokens < 100:
        warnings.append({
            "rule": "anti_001",
            "severity": "medium",
            "message": f"Only {total_cached_tokens} tokens to cache; overhead may exceed benefit",
            "threshold": 100
        })

    # Anti-pattern: Cache write cost exceeds benefit
    cache_write_cost = (total_cached_tokens / 1_000_000) * INPUT_COST_PER_MTK
    estimated_savings = calculate_cache_effectiveness(
        total_cached_tokens,
        requests_in_horizon
    )["savings_tokens"]
    cache_read_savings = (estimated_savings / 1_000_000) * CACHED_INPUT_COST_PER_MTK

    if cache_write_cost > cache_read_savings:
        warnings.append({
            "rule": "anti_001",
            "severity": "high",
            "message": f"Write cost ${cache_write_cost:.4f} exceeds savings ${cache_read_savings:.4f}",
            "note": "Increase requests/day or cache size for positive ROI"
        })

    # Check update frequencies vs cache TTL
    for component_name, component in cacheable_content.items():
        freq = component.get("update_frequency", "never").lower()
        if freq == "frequent" or freq == "hourly":
            warnings.append({
                "rule": "cons_001",
                "severity": "medium",
                "component": component_name,
                "message": f"Update frequency '{freq}' may invalidate cache within TTL",
                "note": f"Cache TTL is {CACHE_TTL_SECONDS} seconds"
            })

    return {
        "applicable": recommendation == "applicable",
        "recommendation": recommendation,
        "total_cached_tokens": total_cached_tokens,
        "requests_in_horizon": requests_in_horizon,
        "cache_write_cost_usd": round(cache_write_cost, 4),
        "estimated_savings_usd": round(cache_read_savings, 4),
        "roi_positive": cache_read_savings > cache_write_cost,
        "issues": issues,
        "warnings": warnings,
        "rules_applied": ["dep_002", "anti_001", "cons_001"]
    }


def calculate_multipart_strategy(
    cacheable_parts: Dict[str, Dict]
) -> Dict:
    """
    Analyze multipart caching strategy (rule comp_004).

    Multiple cacheable parts require independent breakpoints and TTL tracking.
    Determines optimal caching order and dependency structure.

    Rule comp_004: Multiple breakpoints require independent update strategies.
    Rule dep_004: Multiple breakpoints require independent updates.

    Strategy types:
      - Static: All parts cached together (lowest overhead)
      - Growing: Parts cached progressively (higher cost, better granularity)
      - Hybrid: Mix based on update frequency

    Args:
        cacheable_parts: Dict of component_name -> {tokens, update_frequency}

    Returns:
        Dict with strategy analysis and recommendations
    """
    components = []

    # Analyze each component
    for name, spec in cacheable_parts.items():
        update_interval = UPDATE_FREQUENCY_SECONDS.get(
            spec.get("update_frequency", "never").lower(),
            float('inf')
        )

        components.append({
            "name": name,
            "tokens": spec["tokens"],
            "update_frequency": spec.get("update_frequency", "never"),
            "update_interval_seconds": update_interval,
            "is_static": update_interval == float('inf')
        })

    # Sort by update frequency (static first)
    components.sort(key=lambda c: c["update_interval_seconds"])

    # Determine strategy
    static_components = [c for c in components if c["is_static"]]
    dynamic_components = [c for c in components if not c["is_static"]]

    total_tokens = sum(c["tokens"] for c in components)
    static_tokens = sum(c["tokens"] for c in static_components)

    # Strategy recommendation
    if len(dynamic_components) == 0:
        recommended_strategy = "static"
        strategy_description = "All content is static; cache together"
    elif len(dynamic_components) == 1:
        recommended_strategy = "multipart"
        strategy_description = f"1 dynamic component; separate cache breakpoint recommended"
    else:
        # Multiple dynamic: growing context may be better
        strategy_description = "Multiple dynamic components; growing context strategy minimizes invalidation"
        if max(c["update_interval_seconds"] for c in dynamic_components) > CACHE_TTL_SECONDS:
            recommended_strategy = "multipart"
            strategy_description += " (each has own breakpoint)"
        else:
            recommended_strategy = "growing"
            strategy_description += " (progressive cache growth)"

    # Calculate breakpoints
    breakpoints = []
    cumulative_tokens = 0

    for i, component in enumerate(components):
        cumulative_tokens += component["tokens"]
        breakpoints.append({
            "position": i + 1,
            "component": component["name"],
            "cumulative_tokens": cumulative_tokens,
            "tokens": component["tokens"],
            "update_frequency": component["update_frequency"],
            "cache_control_position": len(components) - i  # Reverse for API placement
        })

    return {
        "strategy": recommended_strategy,
        "strategy_description": strategy_description,
        "breakpoints": len(components),
        "breakpoint_details": breakpoints,
        "static_percent": round((static_tokens / total_tokens * 100), 1) if total_tokens > 0 else 0,
        "dynamic_components": len(dynamic_components),
        "recommendations": [
            f"Cache all {len(static_components)} static components together (lowest cost)",
            f"Manage {len(dynamic_components)} dynamic components separately" if dynamic_components else None,
            "Monitor cache hit rates per breakpoint",
            "Plan cache invalidation strategy for dynamic components"
        ],
        "rules_applied": ["comp_004", "dep_004", "cons_001"],
        "implementation_notes": [
            "For API calls: Place cache_control on the LAST tool/component",
            "Cache is retroactive to all preceding components",
            "Each breakpoint resets lower cache layers",
            f"Cache TTL is {CACHE_TTL_SECONDS} seconds; plan updates accordingly"
        ]
    }


def calculate_break_even(
    total_cached_tokens: int,
    requests_per_day: int,
    requests_per_hour: Optional[int] = None
) -> Dict:
    """
    Calculate break-even point for caching.

    When does the cost of the first cache write get recovered through
    subsequent read cost savings?

    Args:
        total_cached_tokens: Size of cached content
        requests_per_day: Request frequency
        requests_per_hour: Optional hourly frequency (if available)

    Returns:
        Dict with break-even analysis
    """
    if requests_per_day < 1:
        return {
            "break_even_requests": float('inf'),
            "break_even_hours": float('inf'),
            "achievable": False,
            "note": "Zero or negative requests_per_day"
        }

    # Cost of initial cache write
    cache_write_cost_usd = (total_cached_tokens / 1_000_000) * INPUT_COST_PER_MTK

    # Savings per request (on cache read)
    # Each subsequent request pays 10% of what non-cached would cost
    savings_per_request = (total_cached_tokens / 1_000_000) * (INPUT_COST_PER_MTK - CACHED_INPUT_COST_PER_MTK)

    if savings_per_request <= 0:
        return {
            "break_even_requests": float('inf'),
            "break_even_hours": float('inf'),
            "achievable": False,
            "note": "No cost savings per request"
        }

    # How many requests to break even?
    break_even_requests = cache_write_cost_usd / savings_per_request
    break_even_hours = (break_even_requests / requests_per_day) * 24

    return {
        "break_even_requests": round(break_even_requests, 1),
        "break_even_hours": round(break_even_hours, 2),
        "cache_write_cost_usd": round(cache_write_cost_usd, 4),
        "savings_per_request_usd": round(savings_per_request, 4),
        "achievable": break_even_requests < 1000,  # Arbitrary threshold
        "formula": f"Break-even = Write Cost / Savings Per Request = ${cache_write_cost_usd:.4f} / ${savings_per_request:.4f}"
    }


def calculate_roi(scenario: Dict) -> Dict:
    """
    Calculate comprehensive caching ROI.

    Compares baseline (no caching) vs with caching scenario.

    Args:
        scenario: Dict with:
          - cacheable_content: {component_name: {tokens, update_frequency}}
          - requests_per_day: int
          - cache_strategy: str (static, multipart, growing, hybrid)
          - time_horizon_days: int (default 30)

    Returns:
        Comprehensive ROI analysis matching design spec
    """
    # Parse input
    cacheable_content = scenario.get("cacheable_content", {})
    requests_per_day = scenario.get("requests_per_day", 1)
    cache_strategy = scenario.get("cache_strategy", "static")
    time_horizon_days = scenario.get("time_horizon_days", 30)

    # Total cacheable content
    total_cached_tokens = sum(c["tokens"] for c in cacheable_content.values())
    non_cached_tokens = scenario.get("non_cached_tokens", 500)  # Typically queries, output

    total_tokens_per_request = total_cached_tokens + non_cached_tokens

    # Time horizon calculations
    total_requests = requests_per_day * time_horizon_days

    # Baseline cost (no caching)
    baseline_cost_daily = (
        (total_tokens_per_request * requests_per_day / 1_000_000) * INPUT_COST_PER_MTK
    )
    baseline_cost_monthly = baseline_cost_daily * 30

    # With caching
    # Cost 1: Initial cache write
    cache_write_cost = (total_cached_tokens / 1_000_000) * INPUT_COST_PER_MTK

    # Cost 2: Per-request costs with caching
    # First request: full cache write + non-cached tokens
    first_request_cost = cache_write_cost + (non_cached_tokens / 1_000_000) * INPUT_COST_PER_MTK

    # Subsequent requests: cached portion at 10%, non-cached at full
    subsequent_request_cost = (
        (total_cached_tokens / 1_000_000) * CACHED_INPUT_COST_PER_MTK +
        (non_cached_tokens / 1_000_000) * INPUT_COST_PER_MTK
    )

    # Total cost with caching over horizon
    cached_cost_total = first_request_cost + (total_requests - 1) * subsequent_request_cost

    cached_cost_daily = cached_cost_total / time_horizon_days
    cached_cost_monthly = cached_cost_daily * 30

    # Savings calculations
    total_savings_usd = baseline_cost_daily * 30 - cached_cost_monthly
    savings_percent = (total_savings_usd / (baseline_cost_daily * 30)) * 100 if baseline_cost_daily > 0 else 0

    # Cache effectiveness
    cache_effectiveness = calculate_cache_effectiveness(
        total_cached_tokens,
        total_requests
    )

    # Validation
    validation = validate_cache_applicability(scenario)

    # Multipart analysis if applicable
    multipart_info = {}
    if cache_strategy == "multipart" and len(cacheable_content) > 1:
        multipart_info = calculate_multipart_strategy(cacheable_content)

    # Break-even analysis
    break_even = calculate_break_even(total_cached_tokens, requests_per_day)

    # Compile final response
    return {
        "scenario": {
            "cacheable_content_tokens": total_cached_tokens,
            "non_cached_tokens": non_cached_tokens,
            "requests_per_day": requests_per_day,
            "time_horizon_days": time_horizon_days,
            "total_requests_in_horizon": total_requests,
            "cache_strategy": cache_strategy
        },
        "baseline_cost": {
            "daily_usd": round(baseline_cost_daily, 2),
            "monthly_usd": round(baseline_cost_monthly, 2),
            "formula": f"({total_tokens_per_request} tokens × {requests_per_day} req/day × ${INPUT_COST_PER_MTK}/MTK / 1M)"
        },
        "with_caching": {
            "daily_usd": round(cached_cost_daily, 2),
            "monthly_usd": round(cached_cost_monthly, 2),
            "cache_write_cost": round(cache_write_cost, 4),
            "cache_read_savings_monthly": round((baseline_cost_monthly - cached_cost_monthly), 2),
            "first_request_cost": round(first_request_cost, 4),
            "subsequent_request_cost": round(subsequent_request_cost, 4)
        },
        "roi": {
            "savings_percent": round(savings_percent, 1),
            "monthly_savings_usd": round(total_savings_usd, 2),
            "break_even_requests": break_even["break_even_requests"],
            "break_even_hours": break_even["break_even_hours"]
        },
        "cache_efficiency": {
            "hit_rate_expected": round((total_requests - 1) / total_requests, 3) if total_requests > 1 else 0,
            "avg_cache_lifetime_seconds": CACHE_TTL_SECONDS,
            "effectiveness_percent": cache_effectiveness["efficiency_percent"],
            "breakpoints": len(cacheable_content),
            "strategy": cache_strategy,
            **(multipart_info if multipart_info else {})
        },
        "validation": validation,
        "break_even": break_even,
        "rules_applied": [
            "comp_001_cache_size_effectiveness",
            "dep_002_caching_requires_repeated_requests",
            "dep_004_multiple_breakpoints_require_independent_updates" if len(cacheable_content) > 1 else None,
            "anti_001_detect_anti_patterns",
            "cons_001_cache_lifetime_constraint"
        ],
        "meta_insights": [
            f"Cache effectiveness: {cache_effectiveness['efficiency_percent']}% of tokens saved",
            f"Monthly ROI: ${total_savings_usd:.2f} (request frequency is critical factor)",
            f"Break-even in {break_even['break_even_hours']:.1f} hours with {requests_per_day} req/day",
            "Larger cached content yields exponentially better ROI",
            f"Validation: {'✓ APPLICABLE' if validation['applicable'] else '✗ NOT APPLICABLE'}"
        ]
    }


def main():
    """CLI entry point."""
    parser = argparse.ArgumentParser(
        description="Calculate prompt caching ROI",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Basic scenario
  %(prog)s --input scenario.json

  # Pretty print
  %(prog)s --input scenario.json --pretty

  # Custom time horizon
  %(prog)s --input scenario.json --days 90

  # With strategy analysis
  %(prog)s --input scenario.json --strategy-analysis
        """
    )

    parser.add_argument(
        "--input",
        required=True,
        help="Input JSON file with caching scenario"
    )
    parser.add_argument(
        "--output",
        help="Output JSON file (default: stdout)"
    )
    parser.add_argument(
        "--pretty",
        action="store_true",
        help="Pretty print JSON output"
    )
    parser.add_argument(
        "--days",
        type=int,
        default=30,
        help="Time horizon in days (default: 30)"
    )
    parser.add_argument(
        "--strategy-analysis",
        action="store_true",
        help="Include multipart strategy analysis"
    )

    args = parser.parse_args()

    try:
        # Load input
        with open(args.input, 'r', encoding='utf-8') as f:
            scenario = json.load(f)

        # Add time horizon if not present
        if "time_horizon_days" not in scenario:
            scenario["time_horizon_days"] = args.days

        # Calculate ROI
        result = calculate_roi(scenario)

        # Output
        indent = 2 if args.pretty else None
        output_json = json.dumps(result, indent=indent)

        if args.output:
            with open(args.output, 'w', encoding='utf-8') as f:
                f.write(output_json)
            print(f"✓ Results written to {args.output}", file=sys.stderr)
        else:
            print(output_json)

    except FileNotFoundError as e:
        print(f"✗ File not found: {e}", file=sys.stderr)
        sys.exit(1)
    except json.JSONDecodeError as e:
        print(f"✗ Invalid JSON: {e}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"✗ Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
