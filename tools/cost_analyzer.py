#!/usr/bin/env python3
"""
Cost Opportunity Analyzer for Claude API Workloads

Analyzes workload characteristics to identify cost optimization opportunities:
- Prompt caching (90% savings on repeated content)
- Batch API (50% cost reduction with latency trade-off)
- Compound optimization (95% combined savings)
- Anti-pattern detection

Based on 26 synthesis rules from PLAYBOOK-1 (Cost Optimization) and 283 consolidated rules.

Author: Meta-Recursive Enhancement System
Date: November 30, 2025
"""

import json
import argparse
import sys
from typing import Dict, List, Any, Tuple
from dataclasses import dataclass, asdict
from enum import Enum


# ============================================================================
# Data Models
# ============================================================================

class OptimizationTechnique(Enum):
    """Supported optimization techniques."""
    PROMPT_CACHING = "prompt_caching"
    BATCH_API = "batch_api"
    COMPOUND_OPTIMIZATION = "compound_optimization"


@dataclass
class Recommendation:
    """Cost optimization recommendation."""
    technique: str
    applicable: bool
    reason: str
    estimated_savings: str
    monthly_savings_usd: float
    implementation_complexity: str
    rules_applied: List[str]


@dataclass
class AnalysisResult:
    """Complete cost optimization analysis."""
    recommendations: List[Dict[str, Any]]
    anti_patterns_detected: List[str]
    meta_insight: str
    analysis_metadata: Dict[str, Any]


# ============================================================================
# Constants and Pricing
# ============================================================================

# Claude API Pricing (per 1M tokens) - as of November 2025
PRICING = {
    "input_standard": 3.00,
    "output_standard": 15.00,
    "cache_read": 0.30,  # 90% savings on cache reads
    "cache_write": 3.75,  # 25% cost for cache writes
    "batch_discount": 0.50,  # 50% discount on batch API
}

# Token cost per request (million tokens)
TOKENS_PER_MILLION = 1_000_000

# Thresholds for optimization applicability
THRESHOLDS = {
    "min_cached_tokens_for_caching": 1000,  # Minimum cache value
    "min_requests_for_caching": 2,  # Minimum requests to benefit from cache
    "min_requests_for_batch": 10,  # Minimum requests to benefit from batch
    "batch_volume_threshold": 100,  # Minimum total requests
    "cache_lifetime_minutes": 5,  # Cache expires in 5 minutes (per API docs)
}

# Anti-pattern severity levels
ANTI_PATTERN_SEVERITY = {
    "cache_single_request": "critical",
    "batch_realtime": "critical",
    "batch_format_invalid": "high",
    "overcaching": "medium",
    "underbatching": "medium",
    "thinking_unbounded": "high",
}


# ============================================================================
# Function 1: Analyze Caching Opportunity
# ============================================================================

def analyze_caching_opportunity(workload: Dict[str, Any]) -> Recommendation:
    """
    Analyze if prompt caching is applicable and estimate savings.

    Rules applied:
    - dep_002: Caching requires repeated requests
    - comp_001: Cache effectiveness scales with content size
    - cons_001: Cache lifetime constraints (5 minute expiration)
    - cons_002: Multiple breakpoints require independent updates
    - anti_001: Avoid caching for single requests

    Args:
        workload: Workload configuration with repeated_content info

    Returns:
        Recommendation with caching analysis
    """

    # Extract workload parameters
    requests_per_day = workload.get("requests_per_day", 0)
    repeated_content = workload.get("repeated_content", {})
    repeated_tokens = sum(repeated_content.values()) if repeated_content else 0
    avg_input_tokens = workload.get("avg_input_tokens", 0)

    # Applicability check
    applicable = True
    reasons = []
    rules_applied = []

    # Rule: dep_002_caching_requires_repeated_requests
    if requests_per_day < THRESHOLDS["min_requests_for_caching"]:
        applicable = False
        reasons.append(f"Less than {THRESHOLDS['min_requests_for_caching']} requests per day")
    rules_applied.append("dep_002_caching_requires_repeated_requests")

    # Rule: comp_001_cache_size_effectiveness
    if repeated_tokens < THRESHOLDS["min_cached_tokens_for_caching"]:
        applicable = False
        reasons.append(f"Repeated content < {THRESHOLDS['min_cached_tokens_for_caching']} tokens")
    rules_applied.append("comp_001_cache_size_effectiveness")

    # Rule: anti_001_cache_without_repetition
    if requests_per_day == 1:
        applicable = False
        reasons.append("Single request per day - caching provides no benefit")
    rules_applied.append("anti_001_cache_without_repetition")

    # Calculate savings if applicable
    if applicable and repeated_tokens > 0:
        # Formula from comp_001: Savings = Document_tokens × (num_queries - 1) / num_queries × 0.9
        # Simplified: Savings ≈ repeated_tokens × 0.9 per day (after first request)
        daily_cache_hits = max(0, requests_per_day - 1)

        # Baseline: All tokens at standard input rate
        baseline_daily_cost = (avg_input_tokens * requests_per_day) / TOKENS_PER_MILLION * PRICING["input_standard"]

        # With caching: First request pays cache_write, subsequent pay cache_read
        cache_write_cost = (repeated_tokens) / TOKENS_PER_MILLION * PRICING["cache_write"]
        cache_read_cost = (repeated_tokens * daily_cache_hits) / TOKENS_PER_MILLION * PRICING["cache_read"]
        non_cached_tokens = (avg_input_tokens - repeated_tokens) * requests_per_day
        non_cached_cost = (non_cached_tokens) / TOKENS_PER_MILLION * PRICING["input_standard"]

        # Assume cache hits per month (conservative: 20 days × requests_per_day)
        monthly_requests = requests_per_day * 20
        monthly_baseline = (avg_input_tokens * monthly_requests) / TOKENS_PER_MILLION * PRICING["input_standard"]

        # With caching: 5 cache writes per month, ~95 cache hits (5 days × 19 requests per day avg)
        monthly_cache_writes = 5 * (repeated_tokens / TOKENS_PER_MILLION) * PRICING["cache_write"]
        monthly_cache_reads = ((monthly_requests - 5) * repeated_tokens) / TOKENS_PER_MILLION * PRICING["cache_read"]
        monthly_non_cached = non_cached_tokens / TOKENS_PER_MILLION * PRICING["input_standard"] * 20
        monthly_with_caching = monthly_cache_writes + monthly_cache_reads + monthly_non_cached

        monthly_savings_usd = max(0, monthly_baseline - monthly_with_caching)
        savings_percent = (monthly_savings_usd / monthly_baseline * 100) if monthly_baseline > 0 else 0

        reason = f"{repeated_tokens} tokens repeated content ({', '.join([f'{k}' for k in repeated_content.keys()])})"
        estimated_savings = f"{savings_percent:.1f}% on cached portion"
    else:
        monthly_savings_usd = 0.0
        estimated_savings = "0% - Caching not applicable"
        if not reasons:
            reasons.append("Insufficient repeated content or request volume")
        reason = " | ".join(reasons)

    rules_applied.extend(["cons_001_cache_lifetime_constraint", "cons_002_multiple_breakpoints"])

    return Recommendation(
        technique=OptimizationTechnique.PROMPT_CACHING.value,
        applicable=applicable,
        reason=reason,
        estimated_savings=estimated_savings,
        monthly_savings_usd=monthly_savings_usd,
        implementation_complexity="low" if applicable else "N/A",
        rules_applied=rules_applied
    )


# ============================================================================
# Function 2: Analyze Batch Opportunity
# ============================================================================

def analyze_batch_opportunity(workload: Dict[str, Any]) -> Recommendation:
    """
    Analyze if Batch API is applicable and estimate savings.

    Rules applied:
    - dep_001: Batch requires async compatibility
    - cons_003: Batch latency trade-off (1-24 hours)
    - anti_002: Batch incompatible with real-time
    - anti_005: Batch format validation

    Args:
        workload: Workload configuration with latency/volume info

    Returns:
        Recommendation with batch analysis
    """

    # Extract workload parameters
    requests_per_day = workload.get("requests_per_day", 0)
    latency_sensitive = workload.get("latency_sensitive", True)
    async_compatible = workload.get("async_compatible", False)
    avg_input_tokens = workload.get("avg_input_tokens", 0)
    avg_output_tokens = workload.get("avg_output_tokens", 0)

    # Applicability check
    applicable = True
    reasons = []
    rules_applied = []

    # Rule: dep_001_batch_requires_async_compatibility
    if not async_compatible:
        applicable = False
        reasons.append("Workload not async-compatible")
    rules_applied.append("dep_001_batch_requires_async_compatibility")

    # Rule: anti_002_batch_for_realtime
    if latency_sensitive:
        applicable = False
        reasons.append("Latency-sensitive (batch requires 1-24 hours)")
    rules_applied.append("anti_002_batch_for_realtime")

    # Rule: Volume threshold check
    if requests_per_day < THRESHOLDS["min_requests_for_batch"]:
        applicable = False
        reasons.append(f"Volume < {THRESHOLDS['min_requests_for_batch']} requests/day")
    rules_applied.append("cons_003_batch_latency_tradeoff")

    # Calculate savings if applicable
    if applicable:
        # Monthly volume
        monthly_requests = requests_per_day * 20

        # Baseline cost
        baseline_input_cost = (avg_input_tokens * monthly_requests) / TOKENS_PER_MILLION * PRICING["input_standard"]
        baseline_output_cost = (avg_output_tokens * monthly_requests) / TOKENS_PER_MILLION * PRICING["output_standard"]
        baseline_total = baseline_input_cost + baseline_output_cost

        # Batch cost (50% discount)
        batch_cost = baseline_total * PRICING["batch_discount"]

        monthly_savings_usd = baseline_total - batch_cost
        savings_percent = 50.0  # Fixed per API docs
        estimated_savings = f"{savings_percent:.0f}% base cost reduction (Batch API discount)"
        reason = f"Volume: {requests_per_day} requests/day, async-compatible, not latency-sensitive"
    else:
        monthly_savings_usd = 0.0
        estimated_savings = "0% - Batch not applicable"
        reason = " | ".join(reasons) if reasons else "Batch requirements not met"

    rules_applied.append("anti_005_batch_format_validation")

    return Recommendation(
        technique=OptimizationTechnique.BATCH_API.value,
        applicable=applicable,
        reason=reason,
        estimated_savings=estimated_savings,
        monthly_savings_usd=monthly_savings_usd,
        implementation_complexity="medium" if applicable else "N/A",
        rules_applied=rules_applied
    )


# ============================================================================
# Function 3: Analyze Compound Optimization Opportunity
# ============================================================================

def analyze_compound_opportunity(workload: Dict[str, Any],
                                  caching_rec: Recommendation,
                                  batch_rec: Recommendation) -> Recommendation:
    """
    Analyze if compound optimization (caching + batch) is applicable.

    Rules applied:
    - dep_003: Compound requires both features
    - compat_003: Batch/caching synergy creates 95% savings
    - anti_007: Compound doesn't work for single-request batches

    Args:
        workload: Original workload configuration
        caching_rec: Caching recommendation result
        batch_rec: Batch recommendation result

    Returns:
        Recommendation with compound analysis
    """

    applicable = caching_rec.applicable and batch_rec.applicable
    rules_applied = [
        "dep_003_compound_requires_both_features",
        "compat_003_batch_caching_synergy",
        "anti_007_compound_single_request"
    ]

    if applicable:
        # Synergistic savings: batch (50%) × cache (90% on portion)
        # Formula: baseline × 0.5 × (1 - (cache_tokens / total_tokens) × 0.9)

        repeated_tokens = sum(workload.get("repeated_content", {}).values()) or 0
        avg_input_tokens = workload.get("avg_input_tokens", 0)
        requests_per_day = workload.get("requests_per_day", 0)
        avg_output_tokens = workload.get("avg_output_tokens", 0)

        monthly_requests = requests_per_day * 20

        # Baseline
        baseline_input = (avg_input_tokens * monthly_requests) / TOKENS_PER_MILLION * PRICING["input_standard"]
        baseline_output = (avg_output_tokens * monthly_requests) / TOKENS_PER_MILLION * PRICING["output_standard"]
        baseline_total = baseline_input + baseline_output

        # Compound: batch discount (50%) + cache discount on repeated portion
        batch_discounted = baseline_total * PRICING["batch_discount"]

        # Cache portion of batch cost
        if repeated_tokens > 0:
            cache_portion = (repeated_tokens / avg_input_tokens) if avg_input_tokens > 0 else 0
            # Cache creates 90% savings on that portion
            compound_cost = batch_discounted * (1 - cache_portion * 0.9)
        else:
            compound_cost = batch_discounted

        monthly_savings_usd = baseline_total - compound_cost
        savings_percent = (monthly_savings_usd / baseline_total * 100) if baseline_total > 0 else 0

        # Cap at 95% per rules
        savings_percent = min(savings_percent, 95.0)

        reason = f"Both caching and batch applicable - synergistic optimization"
        estimated_savings = f"{savings_percent:.0f}% combined (Batch 50% + Cache 90% on repeated)"
        complexity = "medium"
    else:
        monthly_savings_usd = 0.0
        estimated_savings = "N/A - Requires both caching and batch applicability"
        reason = "Compound optimization not applicable"
        complexity = "N/A"

    return Recommendation(
        technique="compound_optimization",
        applicable=applicable,
        reason=reason,
        estimated_savings=estimated_savings,
        monthly_savings_usd=monthly_savings_usd,
        implementation_complexity=complexity,
        rules_applied=rules_applied
    )


# ============================================================================
# Function 4: Detect Anti-Patterns
# ============================================================================

def detect_anti_patterns(workload: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Detect cost optimization anti-patterns in workload.

    Rules applied (anti-patterns 1-8):
    - anti_001: Caching without repetition
    - anti_002: Batch for real-time
    - anti_003: Incorrect batch format
    - anti_004: Unbounded extended thinking
    - anti_005: Batch format validation
    - anti_006: Over-caching (TTL issues)
    - anti_007: Compound with single requests
    - anti_008: Premature optimization

    Args:
        workload: Workload configuration

    Returns:
        List of detected anti-patterns
    """

    anti_patterns = []

    # Anti-pattern 1: Caching without repetition
    requests_per_day = workload.get("requests_per_day", 0)
    if requests_per_day == 1:
        anti_patterns.append({
            "pattern": "cache_without_repetition",
            "severity": ANTI_PATTERN_SEVERITY["cache_single_request"],
            "message": "Single request per day makes caching ineffective",
            "rule": "anti_001_cache_without_repetition",
            "recommendation": "Skip caching implementation for single-request workloads"
        })

    # Anti-pattern 2: Batch for real-time
    if workload.get("latency_sensitive", False) and workload.get("async_compatible", False):
        anti_patterns.append({
            "pattern": "batch_for_realtime",
            "severity": ANTI_PATTERN_SEVERITY["batch_realtime"],
            "message": "Batch API incompatible with latency-sensitive workloads (1-24 hour delay)",
            "rule": "anti_002_batch_for_realtime",
            "recommendation": "Use standard API instead of batch for real-time applications"
        })

    # Anti-pattern 3: Over-caching (content that changes frequently)
    repeated_content = workload.get("repeated_content", {})
    if repeated_content:
        # Check for content update frequencies that don't align with cache TTL
        for content_type, tokens in repeated_content.items():
            update_freq = workload.get(f"{content_type}_update_frequency")
            if update_freq and update_freq in ["hourly", "per_request"]:
                anti_patterns.append({
                    "pattern": "over_caching",
                    "severity": ANTI_PATTERN_SEVERITY["overcaching"],
                    "message": f"Caching {content_type} that updates {update_freq} defeats cache benefit",
                    "rule": "anti_006_cache_ttl_mismatch",
                    "recommendation": f"Only cache static content. {content_type} updates too frequently."
                })

    # Anti-pattern 4: Unbounded extended thinking
    thinking_budget = workload.get("thinking_budget", 0)
    if thinking_budget > 20000:
        anti_patterns.append({
            "pattern": "thinking_unbounded",
            "severity": ANTI_PATTERN_SEVERITY["thinking_unbounded"],
            "message": f"Extended thinking budget ({thinking_budget} tokens) exceeds recommended maximum (20K)",
            "rule": "anti_004_unconstrained_thinking",
            "recommendation": "Cap extended thinking budget at 15-20K tokens for cost efficiency"
        })

    # Anti-pattern 5: Under-optimization (small volume with high cost sensitivity)
    volume = workload.get("requests_per_day", 0)
    cost_sensitive = workload.get("cost_sensitive", False)
    if volume < 10 and cost_sensitive:
        anti_patterns.append({
            "pattern": "premature_optimization",
            "severity": ANTI_PATTERN_SEVERITY["underbatching"],
            "message": f"Low volume ({volume} requests/day) may not justify optimization complexity",
            "rule": "anti_008_premature_optimization",
            "recommendation": "Focus on optimization when volume exceeds 100+ requests per day"
        })

    return anti_patterns


# ============================================================================
# Main Analysis Function
# ============================================================================

def analyze_cost_opportunities(workload: Dict[str, Any]) -> AnalysisResult:
    """
    Comprehensive cost optimization analysis for a workload.

    Orchestrates all four analysis functions and synthesizes results.

    Args:
        workload: Complete workload configuration

    Returns:
        AnalysisResult with all recommendations and insights
    """

    # Analyze individual techniques
    caching_rec = analyze_caching_opportunity(workload)
    batch_rec = analyze_batch_opportunity(workload)
    compound_rec = analyze_compound_opportunity(workload, caching_rec, batch_rec)

    # Detect anti-patterns
    anti_patterns = detect_anti_patterns(workload)
    anti_pattern_names = [ap["pattern"] for ap in anti_patterns]

    # Generate meta-insight
    applicable_techniques = []
    if caching_rec.applicable:
        applicable_techniques.append("caching")
    if batch_rec.applicable:
        applicable_techniques.append("batch")
    if compound_rec.applicable:
        applicable_techniques.append("compound optimization")

    if not applicable_techniques:
        meta_insight = "No optimization techniques applicable to this workload"
    elif len(applicable_techniques) == 3:
        meta_insight = f"Workload ideal for compound optimization (batch + caching combined for maximum savings)"
    elif len(applicable_techniques) == 2:
        meta_insight = f"Both {' and '.join(applicable_techniques)} are beneficial - consider using both together"
    else:
        meta_insight = f"Primary opportunity: {applicable_techniques[0].capitalize()}"

    # Calculate total potential savings
    total_monthly_savings = (
        caching_rec.monthly_savings_usd +
        batch_rec.monthly_savings_usd +
        (compound_rec.monthly_savings_usd - caching_rec.monthly_savings_usd - batch_rec.monthly_savings_usd)
        if compound_rec.applicable else
        max(caching_rec.monthly_savings_usd, batch_rec.monthly_savings_usd)
    )

    if compound_rec.applicable:
        # Compound supersedes individual recommendations
        recommendations = [asdict(compound_rec)]
    else:
        # Return applicable individual recommendations
        recommendations = []
        if caching_rec.applicable:
            recommendations.append(asdict(caching_rec))
        if batch_rec.applicable:
            recommendations.append(asdict(batch_rec))
        if not recommendations:
            # Return all for reference even if not applicable
            recommendations = [asdict(caching_rec), asdict(batch_rec)]

    return AnalysisResult(
        recommendations=recommendations,
        anti_patterns_detected=anti_pattern_names,
        meta_insight=meta_insight,
        analysis_metadata={
            "workload_summary": {
                "requests_per_day": workload.get("requests_per_day", 0),
                "avg_input_tokens": workload.get("avg_input_tokens", 0),
                "avg_output_tokens": workload.get("avg_output_tokens", 0),
                "repeated_content_tokens": sum(workload.get("repeated_content", {}).values()),
                "latency_sensitive": workload.get("latency_sensitive", False),
                "async_compatible": workload.get("async_compatible", False),
            },
            "potential_monthly_savings_usd": total_monthly_savings,
            "anti_patterns_count": len(anti_patterns),
            "anti_patterns": anti_patterns,
        }
    )


# ============================================================================
# CLI Interface
# ============================================================================

def parse_arguments():
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        description="Cost Opportunity Analyzer - Analyze Claude API workloads for cost optimization",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:

  # Analyze a workload from JSON file
  python3 cost_analyzer.py --workload workload.json

  # Analyze from stdin
  cat workload.json | python3 cost_analyzer.py

  # Generate example workload and analyze
  python3 cost_analyzer.py --example large-document-qa

  # Pretty-print results
  python3 cost_analyzer.py --workload workload.json --pretty

Workload Format:
{
  "requests_per_day": 1000,
  "avg_input_tokens": 5000,
  "avg_output_tokens": 500,
  "repeated_content": {
    "system_prompt": 2000,
    "tool_definitions": 1500,
    "conversation_history": 3000
  },
  "latency_sensitive": false,
  "async_compatible": true,
  "task_complexity": "medium"
}
        """
    )

    parser.add_argument(
        "--workload",
        type=str,
        help="Path to workload JSON file"
    )
    parser.add_argument(
        "--example",
        type=str,
        choices=["large-document-qa", "batch-evaluation", "realtime-chatbot", "low-volume"],
        help="Analyze a built-in example workload"
    )
    parser.add_argument(
        "--pretty",
        action="store_true",
        help="Pretty-print JSON output"
    )
    parser.add_argument(
        "--detailed",
        action="store_true",
        help="Include detailed anti-pattern information"
    )
    parser.add_argument(
        "--summary",
        action="store_true",
        help="Print summary-only format"
    )

    return parser.parse_args()


def load_example_workload(example_name: str) -> Dict[str, Any]:
    """Load a built-in example workload."""
    examples = {
        "large-document-qa": {
            "name": "Large Document Q&A System",
            "description": "50K-token document with 20 follow-up questions per session",
            "requests_per_day": 100,
            "avg_input_tokens": 52000,
            "avg_output_tokens": 500,
            "repeated_content": {
                "document": 50000,
                "system_prompt": 500,
            },
            "latency_sensitive": False,
            "async_compatible": True,
            "task_complexity": "medium",
        },
        "batch-evaluation": {
            "name": "Batch Evaluation Framework",
            "description": "10,000 test cases evaluated against shared framework",
            "requests_per_day": 10000,
            "avg_input_tokens": 8000,
            "avg_output_tokens": 200,
            "repeated_content": {
                "test_framework": 5000,
                "evaluation_criteria": 2000,
            },
            "latency_sensitive": False,
            "async_compatible": True,
            "task_complexity": "high",
        },
        "realtime-chatbot": {
            "name": "Real-Time Customer Chat",
            "description": "Customer-facing chatbot with strict latency requirements",
            "requests_per_day": 500,
            "avg_input_tokens": 3000,
            "avg_output_tokens": 200,
            "repeated_content": {
                "system_prompt": 1000,
                "customer_context": 1500,
            },
            "latency_sensitive": True,
            "async_compatible": False,
            "task_complexity": "low",
        },
        "low-volume": {
            "name": "Low-Volume API",
            "description": "Small team using API for occasional analysis",
            "requests_per_day": 5,
            "avg_input_tokens": 4000,
            "avg_output_tokens": 300,
            "repeated_content": {
                "system_prompt": 1000,
            },
            "latency_sensitive": False,
            "async_compatible": True,
            "task_complexity": "low",
            "cost_sensitive": True,
        },
    }

    if example_name not in examples:
        raise ValueError(f"Unknown example: {example_name}")

    return examples[example_name]


def format_summary(result: AnalysisResult) -> str:
    """Format analysis result as summary."""
    lines = []

    workload = result.analysis_metadata["workload_summary"]
    lines.append("=" * 80)
    lines.append("COST OPTIMIZATION ANALYSIS SUMMARY")
    lines.append("=" * 80)
    lines.append("")

    lines.append("WORKLOAD PROFILE:")
    lines.append(f"  Requests/day:        {workload['requests_per_day']:,}")
    lines.append(f"  Avg input tokens:    {workload['avg_input_tokens']:,}")
    lines.append(f"  Avg output tokens:   {workload['avg_output_tokens']:,}")
    lines.append(f"  Repeated content:    {workload['repeated_content_tokens']:,} tokens")
    lines.append(f"  Latency sensitive:   {'Yes' if workload['latency_sensitive'] else 'No'}")
    lines.append(f"  Async compatible:    {'Yes' if workload['async_compatible'] else 'No'}")
    lines.append("")

    lines.append("RECOMMENDATIONS:")
    for i, rec in enumerate(result.recommendations, 1):
        lines.append(f"  {i}. {rec['technique'].upper().replace('_', ' ')}")
        lines.append(f"     Applicable:  {rec['applicable']}")
        lines.append(f"     Savings:     {rec['estimated_savings']}")
        if rec['applicable']:
            lines.append(f"     Monthly $:   ${rec['monthly_savings_usd']:.2f}")
        lines.append(f"     Complexity:  {rec['implementation_complexity']}")
        lines.append("")

    lines.append("INSIGHT:")
    lines.append(f"  {result.meta_insight}")
    lines.append("")

    if result.anti_patterns_detected:
        lines.append("ANTI-PATTERNS DETECTED:")
        for pattern in result.anti_patterns_detected:
            lines.append(f"  - {pattern}")
        lines.append("")

    lines.append(f"TOTAL POTENTIAL SAVINGS: ${result.analysis_metadata['potential_monthly_savings_usd']:.2f}/month")
    lines.append("=" * 80)

    return "\n".join(lines)


def main():
    """Main CLI entry point."""
    args = parse_arguments()

    # Load workload
    workload = None

    if args.example:
        example = load_example_workload(args.example)
        workload = {k: v for k, v in example.items() if k not in ["name", "description"]}
        print(f"Example: {example['name']}")
        print(f"Description: {example['description']}")
        print("")
    elif args.workload:
        try:
            with open(args.workload, 'r') as f:
                workload = json.load(f)
        except FileNotFoundError:
            print(f"Error: File not found: {args.workload}", file=sys.stderr)
            sys.exit(1)
        except json.JSONDecodeError as e:
            print(f"Error: Invalid JSON in {args.workload}: {e}", file=sys.stderr)
            sys.exit(1)
    else:
        # Try to read from stdin
        try:
            workload = json.load(sys.stdin)
        except json.JSONDecodeError:
            print("Error: No workload provided (use --workload, --example, or pipe JSON to stdin)")
            print("Use --help for usage information")
            sys.exit(1)

    # Perform analysis
    result = analyze_cost_opportunities(workload)

    # Output results
    if args.summary:
        print(format_summary(result))
    else:
        indent = 2 if args.pretty else None
        output = json.dumps(asdict(result), indent=indent, default=str)
        print(output)

        if args.detailed and result.analysis_metadata.get("anti_patterns"):
            print("\nDETAILED ANTI-PATTERN ANALYSIS:")
            for ap in result.analysis_metadata["anti_patterns"]:
                print(f"\n  Pattern: {ap['pattern']}")
                print(f"  Severity: {ap['severity']}")
                print(f"  Message: {ap['message']}")
                print(f"  Rule: {ap['rule']}")
                print(f"  Recommendation: {ap['recommendation']}")


if __name__ == "__main__":
    main()
