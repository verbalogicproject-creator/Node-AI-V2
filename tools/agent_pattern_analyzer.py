#!/usr/bin/env python3
"""
agent_pattern_analyzer.py - Agent Pattern Analyzer

Analyzes existing agent implementations to detect patterns, anti-patterns, and optimization opportunities.
Part of SET-3 (Agent Development toolkit).

SYNTHESIS RULES APPLIED:
- anti_001_infinite_tool_loops: Loop detection via iteration analysis
- anti_002_silent_tool_failures: Failure pattern detection
- comp_003_three_layer_caching_strategy: Caching analysis
- constr_002_max_iterations_safety: Iteration analysis and safety validation
- anti_005_missing_session_management: Session state tracking
- compat_005_agent_tool_definitions: Tool caching eligibility

Pricing model (Claude 3.5 Sonnet):
  - Standard input: $3 per million tokens
  - Cached input: $0.30 per million tokens (90% savings)
  - Output: $15 per million tokens

Usage:
    # Analyze agent logs
    python3 agent_pattern_analyzer.py --logs agent_execution.json

    # Analyze agent code
    python3 agent_pattern_analyzer.py --code agent.py

    # Generate optimization plan
    python3 agent_pattern_analyzer.py --logs agent_execution.json --plan

    # Pretty print output
    python3 agent_pattern_analyzer.py --logs agent_execution.json --pretty

Created: December 1, 2025 (SET-3 Agent Development Toolkit)
"""

import json
import argparse
import sys
import re
from typing import Dict, List, Any, Optional, Tuple
from dataclasses import dataclass, asdict
from collections import Counter
from enum import Enum
import statistics


# Pricing constants (Claude 3.5 Sonnet, USD per million tokens)
INPUT_COST_PER_MTK = 3.0
CACHED_INPUT_COST_PER_MTK = 0.30
OUTPUT_COST_PER_MTK = 15.0
CACHE_SAVINGS_PERCENT = 0.90


class PatternType(Enum):
    """Pattern detection types."""
    SEQUENTIAL_TOOL_COMPOSITION = "sequential_tool_composition"
    ADAPTIVE_THINKING_BUDGET = "adaptive_thinking_budget"
    TOOL_REUSE = "tool_reuse"
    EARLY_TERMINATION = "early_termination"
    FALLBACK_BEHAVIOR = "fallback_behavior"


class AntiPatternType(Enum):
    """Anti-pattern types."""
    INFINITE_LOOP_RISK = "infinite_loop_risk"
    SILENT_TOOL_FAILURES = "silent_tool_failures"
    NO_CACHING = "no_caching_implementation"
    MISSING_SESSION_MANAGEMENT = "missing_session_management"
    INEFFICIENT_TOOL_USAGE = "inefficient_tool_usage"


class CachingOpportunityType(Enum):
    """Types of caching opportunities."""
    TOOL_DEFINITION_CACHING = "tool_definition_caching"
    CONVERSATION_CACHING = "conversation_caching"
    SYSTEM_PROMPT_CACHING = "system_prompt_caching"
    RESULT_CACHING = "result_caching"


@dataclass
class PatternMatch:
    """Detected pattern in agent execution."""
    pattern_name: str
    frequency: float  # 0.0-1.0, how often detected
    description: str
    optimization_opportunity: Optional[str] = None
    quality_metric: Optional[str] = None


@dataclass
class AntiPatternMatch:
    """Detected anti-pattern in agent code/logs."""
    anti_pattern: str
    frequency: float  # 0.0-1.0
    severity: str  # critical, high, medium, low
    rule: str  # e.g., "anti_001_infinite_tool_loops"
    instances: int  # Number of times detected
    recommendation: str


@dataclass
class CachingOpportunity:
    """Identified caching opportunity."""
    opportunity_type: str
    description: str
    estimated_savings_usd: float
    rule: str
    implementation_effort: str  # low, medium, high


@dataclass
class IterationAnalysis:
    """Analysis of iteration patterns."""
    avg_iterations: float
    max_iterations_reached: int
    optimal_max_iterations: int
    exceeds_safety_limit: bool
    rule: str


@dataclass
class OptimizationRecommendation:
    """Actionable optimization recommendation."""
    priority: str  # high, medium, low
    category: str  # caching, thinking, tool_usage, session_management
    recommendation: str
    estimated_savings_percent: float
    implementation_effort: str  # low, medium, high
    roi_multiplier: float  # 1.0-10.0


def analyze_tool_usage_patterns(logs: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Identify tool usage patterns in agent execution logs.

    Detects:
    - Sequential tool composition (tools used in predictable order)
    - Tool reuse patterns
    - Adaptive thinking budget
    - Early termination patterns
    - Fallback behavior
    """
    patterns = []

    # Detect sequential tool composition
    tool_sequences = []
    for log_entry in logs:
        if "tools_used" in log_entry:
            tool_sequences.append(log_entry["tools_used"])

    if tool_sequences:
        # Check if sequences repeat
        sequence_counts = Counter([tuple(seq) for seq in tool_sequences])
        total_sequences = len(tool_sequences)

        if sequence_counts:
            most_common_seq, count = sequence_counts.most_common(1)[0]
            frequency = count / total_sequences if total_sequences > 0 else 0

            if frequency > 0.6:  # Pattern if occurs >60% of time
                patterns.append(PatternMatch(
                    pattern_name="sequential_tool_composition",
                    frequency=frequency,
                    description="Agent uses tools in predictable sequence",
                    optimization_opportunity="Cache intermediate results between tool calls"
                ))

    # Detect tool reuse
    all_tools = []
    for log_entry in logs:
        if "tools_used" in log_entry:
            all_tools.extend(log_entry["tools_used"])

    if all_tools:
        tool_counts = Counter(all_tools)
        unique_tools = len(tool_counts)
        total_uses = len(all_tools)

        # If few tools used many times, reuse pattern exists
        if unique_tools > 0 and total_uses / unique_tools > 2.5:
            patterns.append(PatternMatch(
                pattern_name="tool_reuse",
                frequency=total_uses / unique_tools / 5,  # Normalize to 0-1
                description="Agent reuses same tools across multiple iterations",
                optimization_opportunity="Cache tool definitions and results"
            ))

    # Detect adaptive thinking budget
    thinking_budgets = []
    for log_entry in logs:
        if "thinking_budget" in log_entry:
            thinking_budgets.append(log_entry["thinking_budget"])

    if thinking_budgets:
        std_dev = statistics.stdev(thinking_budgets) if len(thinking_budgets) > 1 else 0
        avg = statistics.mean(thinking_budgets)

        if std_dev > avg * 0.2:  # High variation = adaptation
            patterns.append(PatternMatch(
                pattern_name="adaptive_thinking_budget",
                frequency=0.7,
                description="Thinking budget adapts to task complexity",
                quality_metric="Good - aligns with extended_thinking principles"
            ))

    # Detect early termination
    early_terminations = sum(1 for log in logs if log.get("early_exit", False))
    if logs:
        early_term_freq = early_terminations / len(logs)
        if early_term_freq > 0.15:
            patterns.append(PatternMatch(
                pattern_name="early_termination",
                frequency=early_term_freq,
                description="Agent terminates early when task is complete",
                optimization_opportunity="Train model to recognize completion criteria"
            ))

    # Detect fallback behavior
    fallback_uses = sum(1 for log in logs if log.get("fallback_triggered", False))
    if logs:
        fallback_freq = fallback_uses / len(logs)
        if fallback_freq > 0.1:
            patterns.append(PatternMatch(
                pattern_name="fallback_behavior",
                frequency=fallback_freq,
                description="Agent falls back to alternative tools on failure"
            ))

    return {
        "patterns_detected": [asdict(p) for p in patterns],
        "total_patterns": len(patterns),
        "logs_analyzed": len(logs)
    }


def detect_anti_patterns_in_code(agent_code: str) -> List[Dict[str, Any]]:
    """
    Static code analysis to detect anti-patterns.

    Detects:
    - Infinite loop risks (unbounded loops, recursive calls)
    - Silent failures (try-except without logging)
    - Missing session management
    - Missing error handling for tools
    - No caching implementation
    """
    anti_patterns = []
    lines = agent_code.split('\n')

    # Pattern: Infinite loop risk
    # Look for while True, for with large range, recursive calls without depth limits
    for i, line in enumerate(lines):
        if 'while True' in line or 'while 1' in line:
            anti_patterns.append(AntiPatternMatch(
                anti_pattern="infinite_loop_risk",
                frequency=0.5,
                severity="critical",
                rule="anti_001_infinite_tool_loops",
                instances=1,
                recommendation="Add explicit iteration limit with max_iterations guard"
            ))
            break

        # Check for unbounded recursion
        if 'def ' in line and 'self' in line and '_recursive' in line:
            if 'max_depth' not in agent_code and 'depth_limit' not in agent_code:
                anti_patterns.append(AntiPatternMatch(
                    anti_pattern="infinite_loop_risk",
                    frequency=0.3,
                    severity="high",
                    rule="anti_001_infinite_tool_loops",
                    instances=1,
                    recommendation="Add depth limit to recursive function"
                ))
                break

    # Pattern: Silent tool failures
    # Look for try-except blocks without logging or re-raising
    try_except_pattern = r'except\s*[\w\s,]*:\s*(?!.*(?:log|raise|print|error))'
    matches = re.findall(try_except_pattern, agent_code)
    if matches:
        # Count silent exception handlers
        silent_count = 0
        for i, line in enumerate(lines):
            if 'except' in line:
                # Check if next lines have logging/raise
                next_lines = '\n'.join(lines[i:min(i+3, len(lines))])
                if 'pass' in next_lines or (i+1 < len(lines) and lines[i+1].strip().startswith('#')):
                    silent_count += 1

        if silent_count > 0:
            anti_patterns.append(AntiPatternMatch(
                anti_pattern="silent_tool_failures",
                frequency=silent_count / max(1, len([l for l in lines if 'except' in l])),
                severity="high",
                rule="anti_002_silent_tool_failures",
                instances=silent_count,
                recommendation="Add explicit error logging and handling to all exception blocks"
            ))

    # Pattern: Missing session management
    if 'session' not in agent_code.lower() and 'context' not in agent_code.lower():
        anti_patterns.append(AntiPatternMatch(
            anti_pattern="missing_session_management",
            frequency=0.8,
            severity="high",
            rule="anti_005_missing_session_management",
            instances=1,
            recommendation="Implement session state tracking for multi-turn conversations"
        ))

    # Pattern: No caching implementation
    if 'cache' not in agent_code.lower() and 'prompt_caching' not in agent_code.lower():
        anti_patterns.append(AntiPatternMatch(
            anti_pattern="no_caching_implementation",
            frequency=0.9,
            severity="medium",
            rule="anti_003_no_caching_implementation",
            instances=1,
            recommendation="Implement three-layer caching: system prompt, tool definitions, conversation"
        ))

    # Pattern: Missing error handling for tools
    tool_call_pattern = r'tool\.(?:call|execute|run)\('
    tool_calls = re.findall(tool_call_pattern, agent_code)
    if tool_calls:
        # Check if wrapped in try-except
        if agent_code.count('try') < len(tool_calls) / 2:
            anti_patterns.append(AntiPatternMatch(
                anti_pattern="inefficient_tool_usage",
                frequency=0.7,
                severity="high",
                rule="dep_003_tool_execution_requires_error_handling",
                instances=len(tool_calls),
                recommendation="Wrap all tool calls in try-except with proper error handling"
            ))

    return [asdict(ap) for ap in anti_patterns]


def analyze_caching_efficiency(logs: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Analyze caching efficiency and identify opportunities.

    Calculates:
    - Current cache hit rate
    - Potential cache hit rate
    - Missed opportunities
    - Estimated savings
    """
    opportunities = []

    # Current cache statistics
    total_requests = len(logs)
    cache_hits = sum(1 for log in logs if log.get("cache_hit", False))
    current_hit_rate = cache_hits / total_requests if total_requests > 0 else 0

    # Analyze tool definition reuse
    all_tools = []
    for log in logs:
        if "tools_used" in log:
            all_tools.extend(log["tools_used"])

    if all_tools:
        tool_counts = Counter(all_tools)
        total_tool_uses = len(all_tools)

        # If tools reused significantly, caching would help
        if total_tool_uses > 10 and len(tool_counts) < total_tool_uses / 3:
            tool_def_reuses = sum(count - 1 for count in tool_counts.values())
            # Estimate tokens per tool definition: ~500 tokens average
            tool_def_tokens = len(tool_counts) * 500
            savings_usd = (tool_def_tokens * tool_def_reuses * INPUT_COST_PER_MTK / 1e6) * CACHE_SAVINGS_PERCENT

            opportunities.append(CachingOpportunity(
                opportunity_type="tool_definition_caching",
                description=f"Cache {len(tool_counts)} tool definitions reused {tool_def_reuses} times",
                estimated_savings_usd=savings_usd,
                rule="compat_005_agent_tool_definitions",
                implementation_effort="low"
            ))

    # Analyze conversation caching opportunities
    # Multi-turn conversations benefit from caching
    multi_turn_conversations = sum(1 for log in logs if log.get("turn_number", 0) > 1)
    if multi_turn_conversations > 0:
        # Estimate conversation context tokens: ~2000 per conversation
        conversation_tokens = 2000
        reuse_factor = max(1, multi_turn_conversations / max(1, total_requests))
        savings_usd = (conversation_tokens * multi_turn_conversations * INPUT_COST_PER_MTK / 1e6) * CACHE_SAVINGS_PERCENT * 0.5

        opportunities.append(CachingOpportunity(
            opportunity_type="conversation_caching",
            description=f"Cache conversation context for {multi_turn_conversations} multi-turn sessions",
            estimated_savings_usd=savings_usd,
            rule="comp_004_multipart_caching_strategy",
            implementation_effort="medium"
        ))

    # Analyze system prompt caching
    # System prompt is usually constant but significant (~500-1000 tokens)
    system_prompt_tokens = 800
    system_prompt_savings = (system_prompt_tokens * total_requests * INPUT_COST_PER_MTK / 1e6) * CACHE_SAVINGS_PERCENT * 0.3

    opportunities.append(CachingOpportunity(
        opportunity_type="system_prompt_caching",
        description="Cache agent system prompt across all requests",
        estimated_savings_usd=system_prompt_savings,
        rule="comp_003_three_layer_caching_strategy",
        implementation_effort="low"
    ))

    # Calculate potential hit rate
    potential_savings = sum(o.estimated_savings_usd for o in opportunities)
    potential_hit_rate = min(0.95, current_hit_rate + 0.30)  # Conservative estimate

    return {
        "current_cache_hit_rate": current_hit_rate,
        "potential_cache_hit_rate": potential_hit_rate,
        "total_requests_analyzed": total_requests,
        "missed_opportunities": [asdict(o) for o in opportunities],
        "total_opportunities": len(opportunities),
        "estimated_total_savings_usd": potential_savings
    }


def analyze_iteration_patterns(logs: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Analyze iteration behavior to detect loop risks and optimize limits.

    Analyzes:
    - Average iterations per execution
    - Max iterations reached
    - Optimal iteration limit
    - Safety violations
    """
    iterations = []
    max_iterations_exceeded = 0

    for log in logs:
        if "iterations" in log:
            iterations.append(log["iterations"])
            if log.get("max_iterations_limit"):
                if log["iterations"] >= log["max_iterations_limit"]:
                    max_iterations_exceeded += 1

    if not iterations:
        return {
            "avg_iterations": 0,
            "max_iterations_reached": 0,
            "optimal_max_iterations": 10,
            "exceeds_safety_limit": False,
            "rule": "constr_002_max_iterations_safety"
        }

    avg_iterations = statistics.mean(iterations)
    max_iterations = max(iterations)
    std_dev = statistics.stdev(iterations) if len(iterations) > 1 else 0

    # Optimal limit: mean + 2*std_dev (handles 95% of cases)
    optimal_limit = int(avg_iterations + 2 * std_dev) if std_dev > 0 else int(avg_iterations) + 2
    optimal_limit = max(3, min(optimal_limit, 20))  # Clamp to reasonable range

    exceeds_limit = max_iterations_exceeded > 0

    return {
        "avg_iterations": avg_iterations,
        "max_iterations_detected": max_iterations,
        "std_dev_iterations": std_dev,
        "optimal_max_iterations": optimal_limit,
        "max_iterations_exceeded_count": max_iterations_exceeded,
        "exceeds_safety_limit": exceeds_limit,
        "rule": "constr_002_max_iterations_safety",
        "recommendation": f"Set max_iterations to {optimal_limit} to handle 95% of cases"
    }


def analyze_cost_and_performance(logs: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Analyze execution cost and performance metrics.
    """
    if not logs:
        return {}

    costs = []
    tokens_input = []
    tokens_output = []
    latencies = []

    for log in logs:
        if "cost_usd" in log:
            costs.append(log["cost_usd"])
        if "tokens_input" in log:
            tokens_input.append(log["tokens_input"])
        if "tokens_output" in log:
            tokens_output.append(log["tokens_output"])
        if "latency_seconds" in log:
            latencies.append(log["latency_seconds"])

    result = {
        "total_requests": len(logs),
        "logs_with_cost": len(costs)
    }

    if costs:
        result["total_cost_usd"] = sum(costs)
        result["avg_cost_usd"] = statistics.mean(costs)
        result["max_cost_usd"] = max(costs)

    if tokens_input:
        result["total_tokens_input"] = sum(tokens_input)
        result["avg_tokens_input"] = statistics.mean(tokens_input)

    if tokens_output:
        result["total_tokens_output"] = sum(tokens_output)
        result["avg_tokens_output"] = statistics.mean(tokens_output)

    if latencies:
        result["total_latency_seconds"] = sum(latencies)
        result["avg_latency_seconds"] = statistics.mean(latencies)
        result["max_latency_seconds"] = max(latencies)

    if logs:
        success_count = sum(1 for log in logs if log.get("success", True))
        result["success_rate"] = success_count / len(logs)

    return result


def generate_optimization_plan(analysis: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Generate prioritized optimization recommendations based on analysis.
    """
    recommendations = []

    # Anti-patterns -> recommendations
    if "anti_patterns_detected" in analysis:
        for ap in analysis["anti_patterns_detected"]:
            if ap["anti_pattern"] == "silent_tool_failures":
                recommendations.append(OptimizationRecommendation(
                    priority="high",
                    category="error_handling",
                    recommendation="Add comprehensive error logging and retry logic to tool calls",
                    estimated_savings_percent=20,
                    implementation_effort="medium",
                    roi_multiplier=2.5
                ))
            elif ap["anti_pattern"] == "no_caching_implementation":
                recommendations.append(OptimizationRecommendation(
                    priority="high",
                    category="caching",
                    recommendation="Implement three-layer caching: system prompt, tool definitions, conversation",
                    estimated_savings_percent=75,
                    implementation_effort="medium",
                    roi_multiplier=8.0
                ))
            elif ap["anti_pattern"] == "missing_session_management":
                recommendations.append(OptimizationRecommendation(
                    priority="high",
                    category="session_management",
                    recommendation="Implement session state tracking for multi-turn conversations",
                    estimated_savings_percent=30,
                    implementation_effort="medium",
                    roi_multiplier=3.0
                ))

    # Caching opportunities -> recommendations
    if "missed_opportunities" in analysis:
        for opp in analysis["missed_opportunities"]:
            if opp["opportunity_type"] == "tool_definition_caching":
                recommendations.append(OptimizationRecommendation(
                    priority="high",
                    category="caching",
                    recommendation="Implement tool definition caching to reuse definitions across calls",
                    estimated_savings_percent=35,
                    implementation_effort="low",
                    roi_multiplier=7.0
                ))
            elif opp["opportunity_type"] == "conversation_caching":
                recommendations.append(OptimizationRecommendation(
                    priority="high",
                    category="caching",
                    recommendation="Add conversation caching for multi-turn sessions",
                    estimated_savings_percent=55,
                    implementation_effort="medium",
                    roi_multiplier=5.5
                ))

    # Iteration analysis -> recommendations
    if "iteration_analysis" in analysis:
        iter_data = analysis["iteration_analysis"]
        if iter_data.get("exceeds_safety_limit"):
            recommendations.append(OptimizationRecommendation(
                priority="critical",
                category="safety",
                recommendation="Enforce max_iterations limit to prevent infinite loops",
                estimated_savings_percent=0,
                implementation_effort="low",
                roi_multiplier=1.0
            ))

        if iter_data.get("avg_iterations", 0) > 8:
            recommendations.append(OptimizationRecommendation(
                priority="medium",
                category="efficiency",
                recommendation="Reduce average iterations by improving tool usage patterns",
                estimated_savings_percent=20,
                implementation_effort="high",
                roi_multiplier=2.5
            ))

    # Sort by priority and ROI
    priority_order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    recommendations.sort(key=lambda r: (priority_order.get(r.priority, 4), -r.roi_multiplier))

    return [asdict(r) for r in recommendations]


def create_agent_summary(logs: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Create summary statistics about the agent."""
    if not logs:
        return {
            "name": "unknown_agent",
            "total_executions": 0,
            "avg_iterations": 0,
            "avg_cost_usd": 0,
            "success_rate": 0
        }

    iterations = [log.get("iterations", 0) for log in logs if "iterations" in log]
    costs = [log.get("cost_usd", 0) for log in logs if "cost_usd" in log]

    return {
        "name": logs[0].get("agent_name", "unnamed_agent"),
        "total_executions": len(logs),
        "avg_iterations": statistics.mean(iterations) if iterations else 0,
        "avg_cost_usd": statistics.mean(costs) if costs else 0,
        "success_rate": sum(1 for log in logs if log.get("success", True)) / len(logs) if logs else 0
    }


def analyze_agent_logs(log_file: str) -> Dict[str, Any]:
    """Analyze agent execution logs and generate comprehensive report."""
    try:
        with open(log_file, 'r') as f:
            logs = json.load(f)
            if not isinstance(logs, list):
                logs = [logs]
    except (json.JSONDecodeError, FileNotFoundError) as e:
        print(f"Error reading log file: {e}", file=sys.stderr)
        return {}

    # Run all analyses
    agent_summary = create_agent_summary(logs)
    tool_patterns = analyze_tool_usage_patterns(logs)
    caching_analysis = analyze_caching_efficiency(logs)
    iteration_analysis = analyze_iteration_patterns(logs)
    cost_analysis = analyze_cost_and_performance(logs)

    # Combine results
    analysis = {
        "agent_summary": agent_summary,
        "patterns_detected": tool_patterns,
        "caching_analysis": caching_analysis,
        "iteration_analysis": iteration_analysis,
        "cost_analysis": cost_analysis
    }

    # Generate recommendations
    optimization_plan = generate_optimization_plan(analysis)

    final_report = {
        "agent_summary": agent_summary,
        "patterns_detected": tool_patterns.get("patterns_detected", []),
        "anti_patterns_detected": [],  # Will be filled from code analysis if available
        "caching_analysis": {
            "current_cache_hit_rate": caching_analysis.get("current_cache_hit_rate", 0),
            "potential_cache_hit_rate": caching_analysis.get("potential_cache_hit_rate", 0),
            "missed_opportunities": caching_analysis.get("missed_opportunities", [])
        },
        "iteration_analysis": {
            "avg_iterations": iteration_analysis.get("avg_iterations", 0),
            "max_iterations_reached": iteration_analysis.get("max_iterations_detected", 0),
            "optimal_max_iterations": iteration_analysis.get("optimal_max_iterations", 10),
            "rule": "constr_002_max_iterations_safety"
        },
        "cost_optimization_recommendations": optimization_plan,
        "rules_applied": [
            "anti_001_infinite_tool_loops",
            "anti_002_silent_tool_failures",
            "comp_003_three_layer_caching_strategy",
            "constr_002_max_iterations_safety",
            "anti_005_missing_session_management",
            "compat_005_agent_tool_definitions"
        ]
    }

    return final_report


def analyze_agent_code(code_file: str) -> Dict[str, Any]:
    """Analyze agent source code for anti-patterns."""
    try:
        with open(code_file, 'r') as f:
            code = f.read()
    except FileNotFoundError as e:
        print(f"Error reading code file: {e}", file=sys.stderr)
        return {}

    anti_patterns = detect_anti_patterns_in_code(code)

    return {
        "code_file": code_file,
        "anti_patterns_detected": anti_patterns,
        "rules_applied": [
            "anti_001_infinite_tool_loops",
            "anti_002_silent_tool_failures",
            "anti_003_no_caching_implementation",
            "anti_005_missing_session_management",
            "dep_003_tool_execution_requires_error_handling"
        ]
    }


def main():
    """CLI interface for agent pattern analyzer."""
    parser = argparse.ArgumentParser(
        description="Agent Pattern Analyzer - Detect patterns and optimization opportunities",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Analyze execution logs
  python3 agent_pattern_analyzer.py --logs agent_logs.json

  # Analyze source code
  python3 agent_pattern_analyzer.py --code agent.py

  # Generate optimization plan
  python3 agent_pattern_analyzer.py --logs agent_logs.json --plan

  # Pretty print JSON output
  python3 agent_pattern_analyzer.py --logs agent_logs.json --pretty
        """
    )

    parser.add_argument('--logs', type=str, help='Path to agent execution logs (JSON)')
    parser.add_argument('--code', type=str, help='Path to agent source code (Python)')
    parser.add_argument('--plan', action='store_true', help='Generate optimization plan')
    parser.add_argument('--pretty', action='store_true', help='Pretty print JSON output')
    parser.add_argument('--output', type=str, help='Output file (default: stdout)')

    args = parser.parse_args()

    result = {}

    # Analyze logs if provided
    if args.logs:
        log_analysis = analyze_agent_logs(args.logs)
        result.update(log_analysis)

    # Analyze code if provided
    if args.code:
        code_analysis = analyze_agent_code(args.code)
        if result:
            result["anti_patterns_detected"] = code_analysis.get("anti_patterns_detected", [])
        else:
            result = code_analysis

    # If no input provided, show help
    if not args.logs and not args.code:
        parser.print_help()
        sys.exit(1)

    # Output results
    output = json.dumps(result, indent=2 if args.pretty else None)

    if args.output:
        with open(args.output, 'w') as f:
            f.write(output)
        print(f"Analysis saved to {args.output}")
    else:
        print(output)


if __name__ == "__main__":
    main()
