#!/usr/bin/env python3
"""
tool_registry_builder.py - Tool Definition and Registry Manager

Builds and validates tool definitions for AI agents with comprehensive caching analysis.
Part of SET-3 (Agent Development Patterns) toolkit.

SYNTHESIS RULES APPLIED:
- constr_003_tool_description_clarity: Tool descriptions must be clear and specific
- compat_001_tool_caching_with_multi_calls: Tool caching works best with multiple calls
- compat_005_agent_tool_definitions: Agent tool definitions are excellent caching candidates
- comp_001_tool_registry_structure: Agent architecture requires four core components
- dep_003_tool_execution_requires_error_handling: Tool execution requires error handling
- anti_002_silent_tool_failures: Don't silently fail tools

COST OPTIMIZATION (reused from SET-1):
- comp_001: Cache effectiveness scales with size × frequency
  Formula: savings = size × (n-1)/n × 0.9
- Cache read cost: 10% of standard input cost ($0.30 vs $3.00 per million tokens)

Created: December 1, 2025 (SET-3 Agent Development Toolkit)
"""

import json
import argparse
import sys
import os
from typing import Dict, List, Any, Optional, Tuple
from dataclasses import dataclass, asdict, field
from enum import Enum
import re
from pathlib import Path


# Pricing constants (Claude 3.5 Sonnet, USD per million tokens)
INPUT_COST_PER_MTK = 3.0
CACHED_INPUT_COST_PER_MTK = 0.30
CACHE_SAVINGS_PERCENT = 0.90


class ToolCategory(Enum):
    """Tool category types."""
    SEARCH = "search"
    ANALYSIS = "analysis"
    GENERATION = "generation"
    RETRIEVAL = "retrieval"
    TRANSFORMATION = "transformation"
    EXECUTION = "execution"
    VALIDATION = "validation"
    COORDINATION = "coordination"


class CachingEligibility(Enum):
    """Tool caching eligibility levels."""
    HIGH = "high"           # Perfect caching candidate
    MEDIUM = "medium"       # Good but with limitations
    LOW = "low"             # Poor caching candidate
    NOT_CACHEABLE = "not_cacheable"  # Cannot be cached


@dataclass
class ToolParameter:
    """Tool parameter specification."""
    name: str
    type: str
    description: str
    required: bool = True
    default: Optional[Any] = None
    enum: Optional[List[str]] = None
    min_value: Optional[float] = None
    max_value: Optional[float] = None

    def to_json_schema(self) -> Dict[str, Any]:
        """Convert to JSON Schema parameter."""
        schema = {
            "type": self.type,
            "description": self.description
        }

        if self.enum:
            schema["enum"] = self.enum
        if self.min_value is not None:
            schema["minimum"] = self.min_value
        if self.max_value is not None:
            schema["maximum"] = self.max_value
        if self.default is not None:
            schema["default"] = self.default

        return schema


@dataclass
class ToolCachingConfig:
    """Tool caching configuration."""
    enabled: bool = True
    cache_control: str = "ephemeral"  # ephemeral, standard, or never
    ttl_minutes: int = 5
    invalidation_triggers: List[str] = field(default_factory=list)
    dependencies: List[str] = field(default_factory=list)

    def is_valid(self) -> Tuple[bool, List[str]]:
        """Validate caching configuration."""
        issues = []

        if self.cache_control not in ["ephemeral", "standard", "never"]:
            issues.append(f"Invalid cache_control: {self.cache_control}")

        if self.ttl_minutes < 1 or self.ttl_minutes > 3600:
            issues.append(f"TTL must be between 1 and 3600 minutes, got {self.ttl_minutes}")

        if self.cache_control == "never" and self.enabled:
            issues.append("cache_control='never' conflicts with enabled=True")

        return len(issues) == 0, issues


@dataclass
class ToolImplementation:
    """Tool implementation details."""
    handler: str
    timeout_seconds: int = 30
    retry_policy: str = "exponential_backoff"  # none, linear_backoff, exponential_backoff
    max_retries: int = 3
    fallback_handler: Optional[str] = None
    error_handling_required: bool = True

    def is_valid(self) -> Tuple[bool, List[str]]:
        """Validate implementation configuration."""
        issues = []

        if not self.handler:
            issues.append("handler is required")

        if self.timeout_seconds < 1 or self.timeout_seconds > 600:
            issues.append(f"timeout_seconds must be between 1 and 600, got {self.timeout_seconds}")

        if self.retry_policy not in ["none", "linear_backoff", "exponential_backoff"]:
            issues.append(f"Invalid retry_policy: {self.retry_policy}")

        if self.max_retries < 0 or self.max_retries > 10:
            issues.append(f"max_retries must be between 0 and 10, got {self.max_retries}")

        return len(issues) == 0, issues


@dataclass
class ToolSpec:
    """Complete tool specification."""
    tool_name: str
    description: str
    category: str
    parameters: List[ToolParameter] = field(default_factory=list)
    implementation: Optional[ToolImplementation] = None
    caching: Optional[ToolCachingConfig] = None
    tags: List[str] = field(default_factory=list)
    example_usage: Optional[str] = None
    expected_output_tokens: int = 500

    def is_valid(self) -> Tuple[bool, List[str]]:
        """Validate tool specification."""
        issues = []

        # Name validation
        if not self.tool_name:
            issues.append("tool_name is required")
        elif not re.match(r'^[a-z_][a-z0-9_]*$', self.tool_name):
            issues.append(f"tool_name must match [a-z_][a-z0-9_]*, got {self.tool_name}")

        # Description validation (rule constr_003)
        if not self.description:
            issues.append("description is required")
        elif len(self.description) < 10:
            issues.append(f"description too short ({len(self.description)} chars); minimum 10 chars required")
        elif len(self.description) > 500:
            issues.append(f"description too long ({len(self.description)} chars); maximum 500 chars")

        # Category validation
        if self.category not in [c.value for c in ToolCategory]:
            valid_categories = [c.value for c in ToolCategory]
            issues.append(f"Invalid category '{self.category}'; valid: {valid_categories}")

        # Parameter validation
        param_names = set()
        for param in self.parameters:
            if param.name in param_names:
                issues.append(f"Duplicate parameter name: {param.name}")
            param_names.add(param.name)

        # Implementation validation
        if self.implementation:
            valid, impl_issues = self.implementation.is_valid()
            issues.extend(impl_issues)

        # Caching validation
        if self.caching:
            valid, cache_issues = self.caching.is_valid()
            issues.extend(cache_issues)

        return len(issues) == 0, issues


def build_tool_definition(spec: ToolSpec) -> Dict[str, Any]:
    """
    Build Claude-compatible tool definition from specification.

    Rule constr_003: Tool descriptions must be clear and specific.
    Rule compat_005: Agent tool definitions are excellent caching candidates.

    Args:
        spec: Tool specification

    Returns:
        Claude-compatible tool definition dict
    """
    is_valid, issues = spec.is_valid()

    if not is_valid:
        return {
            "status": "invalid",
            "errors": issues,
            "tool_name": spec.tool_name
        }

    # Build input schema
    properties = {}
    required = []

    for param in spec.parameters:
        properties[param.name] = param.to_json_schema()
        if param.required:
            required.append(param.name)

    input_schema = {
        "type": "object",
        "properties": properties,
        "required": required
    }

    # Build tool definition
    tool_def = {
        "type": "function",
        "function": {
            "name": spec.tool_name,
            "description": spec.description,
            "input_schema": input_schema
        },
        "metadata": {
            "category": spec.category,
            "tags": spec.tags,
            "implementation": asdict(spec.implementation) if spec.implementation else None,
            "caching": asdict(spec.caching) if spec.caching else None,
            "expected_output_tokens": spec.expected_output_tokens
        }
    }

    if spec.example_usage:
        tool_def["example_usage"] = spec.example_usage

    return {
        "status": "valid",
        "tool_definition": tool_def,
        "validation_score": 1.0,
        "rules_applied": ["constr_003_tool_description_clarity", "compat_005_agent_tool_definitions"]
    }


def validate_tool_schema(tool: Dict[str, Any]) -> Dict[str, Any]:
    """
    Validate tool JSON schema for completeness and correctness.

    Checks:
    - Required fields present
    - Parameter definitions valid
    - Description clarity (rule constr_003)
    - Error handling configured (rule dep_003)

    Args:
        tool: Tool definition dict

    Returns:
        Validation results with score and issues
    """
    issues = []
    warnings = []
    validation_score = 1.0

    # Check required fields
    required_fields = ["tool_name", "description", "parameters"]
    for field_name in required_fields:
        if field_name not in tool:
            issues.append(f"Missing required field: {field_name}")

    # Validate description clarity (rule constr_003)
    if "description" in tool:
        desc = tool["description"]
        if len(desc) < 10:
            issues.append(f"Description too short ({len(desc)} chars); must be >= 10")
        elif len(desc) > 500:
            issues.append(f"Description too long ({len(desc)} chars); must be <= 500")

        # Check for clarity indicators
        clarity_indicators = ["action", "search", "analyze", "retrieve", "generate", "validate"]
        has_clarity = any(indicator in desc.lower() for indicator in clarity_indicators)
        if not has_clarity:
            warnings.append("Description lacks clear action verb; consider adding 'search', 'analyze', etc.")
            validation_score -= 0.1

    # Validate parameters
    if "parameters" in tool:
        params = tool["parameters"]
        if not isinstance(params, dict):
            issues.append("parameters must be a dict")
        else:
            for param_name, param_spec in params.items():
                if "type" not in param_spec:
                    issues.append(f"Parameter '{param_name}' missing 'type'")
                if "description" not in param_spec:
                    issues.append(f"Parameter '{param_name}' missing 'description'")

    # Check for error handling (rule dep_003)
    if "implementation" in tool:
        impl = tool["implementation"]
        if impl and not impl.get("error_handling_required", False):
            warnings.append("Tool implementation should include error_handling_required=True (rule dep_003)")
            validation_score -= 0.15

    # Ensure no silent failures (rule anti_002)
    if not tool.get("implementation", {}).get("error_handling_required", True):
        issues.append("error_handling_required must be True to prevent silent failures (rule anti_002)")

    # Adjust score based on issues
    validation_score = max(0.0, validation_score - len(issues) * 0.2)

    return {
        "valid": len(issues) == 0,
        "validation_score": round(validation_score, 2),
        "issues": issues,
        "warnings": warnings,
        "rules_applied": [
            "constr_003_tool_description_clarity",
            "dep_003_tool_execution_requires_error_handling",
            "anti_002_silent_tool_failures"
        ]
    }


def analyze_caching_eligibility(tool: Dict[str, Any], usage_pattern: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Analyze if tool is a good caching candidate.

    Rules:
    - compat_005: Agent tool definitions are excellent caching candidates
    - compat_001: Tool caching works best with multiple tool calls

    Factors considered:
    - Input/output stability (deterministic?)
    - Call frequency
    - Tool definition size
    - Side effects

    Args:
        tool: Tool definition dict
        usage_pattern: Optional dict with call_frequency, avg_calls_per_session, etc.

    Returns:
        Caching eligibility analysis
    """
    if usage_pattern is None:
        usage_pattern = {
            "calls_per_day": 100,
            "avg_calls_per_session": 3,
            "time_horizon_days": 30
        }

    eligibility_score = 0.0
    factors = {}

    # Factor 1: Tool definition size (tool defs are ~1-3KB = ~500-1500 tokens)
    tool_def_tokens = estimate_tokens_from_dict(tool)
    factors["tool_definition_tokens"] = tool_def_tokens

    if tool_def_tokens < 100:
        factors["definition_size_score"] = 0.3
        factors["definition_size_reason"] = "Too small; caching overhead not justified"
    elif tool_def_tokens < 500:
        factors["definition_size_score"] = 0.7
        factors["definition_size_reason"] = "Small but reasonable for caching"
    elif tool_def_tokens < 2000:
        factors["definition_size_score"] = 1.0
        factors["definition_size_reason"] = "Ideal size for tool definition caching"
    else:
        factors["definition_size_score"] = 0.8
        factors["definition_size_reason"] = "Large; ensure truly needed across calls"

    eligibility_score += factors["definition_size_score"] * 0.3

    # Factor 2: Call frequency (rule compat_001)
    total_calls = usage_pattern.get("calls_per_day", 100) * usage_pattern.get("time_horizon_days", 30)
    factors["total_calls_30day"] = total_calls

    if total_calls < 2:
        factors["frequency_score"] = 0.0
        factors["frequency_reason"] = "Insufficient calls; need >= 2 (rule dep_002)"
    elif total_calls < 10:
        factors["frequency_score"] = 0.4
        factors["frequency_reason"] = "Low frequency; marginal benefit"
    elif total_calls < 100:
        factors["frequency_score"] = 0.7
        factors["frequency_reason"] = "Moderate frequency; good caching candidate"
    else:
        factors["frequency_score"] = 1.0
        factors["frequency_reason"] = "High frequency; excellent caching candidate"

    eligibility_score += factors["frequency_score"] * 0.4

    # Factor 3: Determinism (tools are generally deterministic)
    # Assume tools are deterministic unless specified otherwise
    is_deterministic = not tool.get("metadata", {}).get("non_deterministic", False)
    factors["is_deterministic"] = is_deterministic
    factors["determinism_score"] = 1.0 if is_deterministic else 0.0
    factors["determinism_reason"] = "Tool definitions are static" if is_deterministic else "Marked as non-deterministic"

    eligibility_score += factors["determinism_score"] * 0.3

    # Determine eligibility level
    if eligibility_score >= 0.85:
        eligibility_level = CachingEligibility.HIGH
        recommendation = "Highly recommended for caching (rule compat_005)"
    elif eligibility_score >= 0.65:
        eligibility_level = CachingEligibility.MEDIUM
        recommendation = "Good caching candidate with considerations"
    elif eligibility_score >= 0.35:
        eligibility_level = CachingEligibility.LOW
        recommendation = "Marginal caching benefit"
    else:
        eligibility_level = CachingEligibility.NOT_CACHEABLE
        recommendation = "Not recommended for caching"

    return {
        "tool_name": tool.get("tool_name", "unknown"),
        "caching_eligibility": eligibility_level.value,
        "eligibility_score": round(eligibility_score, 2),
        "factors": factors,
        "recommendation": recommendation,
        "rules_applied": ["compat_005_agent_tool_definitions", "compat_001_tool_caching_with_multi_calls"]
    }


def estimate_cache_benefit(tool: Dict[str, Any], usage_pattern: Dict[str, Any]) -> Dict[str, Any]:
    """
    Estimate cache benefit for this tool using SET-1 formulas.

    Formula (from cache_roi_calculator):
      Savings = size × (n-1)/n × 0.9

    Cost model:
      - Cache write: $3 per million tokens
      - Cache read: $0.30 per million tokens (90% savings)
      - Cache hit benefit: Write once, save 90% on N-1 reads

    Args:
        tool: Tool definition dict
        usage_pattern: Dict with calls_per_day, time_horizon_days, etc.

    Returns:
        Cache benefit estimation with ROI analysis
    """
    # Get tool definition size in tokens
    tool_def_tokens = estimate_tokens_from_dict(tool)

    # Calculate number of requests
    calls_per_day = usage_pattern.get("calls_per_day", 100)
    time_horizon_days = usage_pattern.get("time_horizon_days", 30)
    total_requests = calls_per_day * time_horizon_days

    # Apply cache effectiveness formula (rule comp_001 from SET-1)
    if total_requests < 2:
        savings_tokens = 0
        efficiency_percent = 0
    else:
        # Cache write cost (first request pays full price)
        # Subsequent requests: 90% of tokens cost only 10% (cached)
        savings_tokens = tool_def_tokens * (total_requests - 1) / total_requests * CACHE_SAVINGS_PERCENT
        efficiency_percent = (savings_tokens / (tool_def_tokens * total_requests)) * 100

    # Calculate costs
    cache_write_cost = (tool_def_tokens / 1_000_000) * INPUT_COST_PER_MTK
    cached_reads_tokens = savings_tokens
    cache_read_savings = (cached_reads_tokens / 1_000_000) * CACHED_INPUT_COST_PER_MTK

    # Calculate total costs
    without_caching_cost = (tool_def_tokens * total_requests / 1_000_000) * INPUT_COST_PER_MTK
    with_caching_cost = cache_write_cost + cache_read_savings  # Inverted logic: savings are subtracted
    total_savings_cost = without_caching_cost - with_caching_cost

    # ROI analysis
    roi_positive = total_savings_cost > 0
    break_even_requests = 2 if tool_def_tokens > 100 else float('inf')

    return {
        "tool_name": tool.get("tool_name", "unknown"),
        "tool_definition_tokens": tool_def_tokens,
        "usage_pattern": {
            "calls_per_day": calls_per_day,
            "time_horizon_days": time_horizon_days,
            "total_requests_horizon": int(total_requests)
        },
        "cache_effectiveness": {
            "savings_tokens": round(savings_tokens, 0),
            "efficiency_percent": round(efficiency_percent, 1),
            "formula": f"({tool_def_tokens} × {total_requests - 1}/{total_requests} × {CACHE_SAVINGS_PERCENT})"
        },
        "cost_analysis": {
            "without_caching_usd": round(without_caching_cost, 4),
            "cache_write_cost_usd": round(cache_write_cost, 4),
            "cache_read_savings_usd": round(cache_read_savings, 4),
            "with_caching_net_cost_usd": round(with_caching_cost, 4),
            "total_savings_usd": round(total_savings_cost, 4),
            "roi_positive": roi_positive
        },
        "break_even_analysis": {
            "minimum_requests_for_roi": int(break_even_requests),
            "current_requests": int(total_requests),
            "roi_status": "positive" if total_requests >= break_even_requests and roi_positive else "marginal"
        },
        "recommendation": "Cache this tool" if roi_positive and efficiency_percent > 30 else "Marginal caching benefit",
        "rules_applied": ["comp_001_cache_effectiveness_formula"]
    }


def generate_registry(tools: List[Dict[str, Any]], usage_pattern: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Generate complete tool registry for agent.

    Rule comp_001: Agent architecture requires four core components.

    The registry includes:
    1. All tool definitions
    2. Caching strategy for each tool
    3. Overall registry metrics
    4. Cost and performance analysis

    Args:
        tools: List of tool specification dicts
        usage_pattern: Optional usage pattern for cache analysis

    Returns:
        Complete tool registry with analysis
    """
    if usage_pattern is None:
        usage_pattern = {
            "calls_per_day": 100,
            "time_horizon_days": 30
        }

    tool_registry = {
        "total_tools": len(tools),
        "tools": [],
        "validation_results": {
            "total_valid": 0,
            "total_invalid": 0,
            "validation_issues": []
        },
        "caching_analysis": {
            "cacheable_tools": 0,
            "non_cacheable_tools": 0,
            "high_eligibility": 0,
            "medium_eligibility": 0,
            "low_eligibility": 0,
            "not_cacheable": 0
        },
        "cost_analysis": {
            "total_tool_def_tokens": 0,
            "estimated_savings_usd": 0.0,
            "estimated_cost_usd": 0.0
        }
    }

    total_savings = 0.0
    total_cost = 0.0

    for i, tool_spec in enumerate(tools):
        # Build tool definition
        if isinstance(tool_spec, ToolSpec):
            tool_def = build_tool_definition(tool_spec)
            tool_dict = tool_spec.__dict__
        else:
            tool_dict = tool_spec
            # Validate existing tool
            validation = validate_tool_schema(tool_dict)
            tool_def = {"status": "valid" if validation["valid"] else "invalid"}

        # Validate schema
        validation = validate_tool_schema(tool_dict)

        # Analyze caching eligibility
        caching_analysis = analyze_caching_eligibility(tool_dict, usage_pattern)

        # Estimate cache benefit
        cache_benefit = estimate_cache_benefit(tool_dict, usage_pattern)

        # Add to registry
        tool_entry = {
            "tool_id": i + 1,
            "tool_name": tool_dict.get("tool_name", f"tool_{i}"),
            "description": tool_dict.get("description", ""),
            "category": tool_dict.get("category", "unknown"),
            "validation_status": "valid" if validation["valid"] else "invalid",
            "validation_score": validation["validation_score"],
            "caching": {
                "eligibility": caching_analysis["caching_eligibility"],
                "eligibility_score": caching_analysis["eligibility_score"],
                "recommendation": caching_analysis["recommendation"]
            },
            "estimated_benefit": cache_benefit["cost_analysis"]
        }

        tool_registry["tools"].append(tool_entry)

        # Update metrics
        if validation["valid"]:
            tool_registry["validation_results"]["total_valid"] += 1
        else:
            tool_registry["validation_results"]["total_invalid"] += 1

        # Update caching metrics
        eligibility = caching_analysis["caching_eligibility"]
        if eligibility == "high":
            tool_registry["caching_analysis"]["high_eligibility"] += 1
            tool_registry["caching_analysis"]["cacheable_tools"] += 1
        elif eligibility == "medium":
            tool_registry["caching_analysis"]["medium_eligibility"] += 1
            tool_registry["caching_analysis"]["cacheable_tools"] += 1
        elif eligibility == "low":
            tool_registry["caching_analysis"]["low_eligibility"] += 1
        else:
            tool_registry["caching_analysis"]["not_cacheable"] += 1

        # Update cost analysis
        tool_registry["cost_analysis"]["total_tool_def_tokens"] += cache_benefit["tool_definition_tokens"]
        total_savings += cache_benefit["cost_analysis"]["total_savings_usd"]
        total_cost += cache_benefit["cost_analysis"]["with_caching_net_cost_usd"]

    tool_registry["cost_analysis"]["estimated_savings_usd"] = round(total_savings, 4)
    tool_registry["cost_analysis"]["estimated_cost_usd"] = round(total_cost, 4)

    # Calculate overall metrics
    if tool_registry["total_tools"] > 0:
        cacheable_percent = (tool_registry["caching_analysis"]["cacheable_tools"] / tool_registry["total_tools"]) * 100
        tool_registry["caching_analysis"]["cacheable_percent"] = round(cacheable_percent, 1)

    tool_registry["rules_applied"] = [
        "comp_001_tool_registry_structure",
        "compat_005_agent_tool_definitions",
        "constr_003_tool_description_clarity"
    ]

    return tool_registry


def estimate_tokens_from_dict(obj: Dict[str, Any], base_tokens: int = 50) -> int:
    """
    Estimate token count from a dictionary (rough heuristic).

    Assumes:
    - ~4 characters per token
    - Dict overhead: 50 tokens for structure

    Args:
        obj: Dictionary to estimate tokens for
        base_tokens: Base tokens for structure

    Returns:
        Estimated token count
    """
    json_str = json.dumps(obj)
    estimated_tokens = base_tokens + len(json_str) // 4
    return estimated_tokens


def load_tools_from_file(file_path: str) -> List[Dict[str, Any]]:
    """Load tool definitions from JSON file."""
    try:
        with open(file_path, 'r') as f:
            data = json.load(f)
            if isinstance(data, list):
                return data
            elif isinstance(data, dict) and "tools" in data:
                return data["tools"]
            else:
                print(f"Error: Expected list of tools or dict with 'tools' key")
                return []
    except Exception as e:
        print(f"Error loading tools from {file_path}: {e}")
        return []


def save_registry_to_file(registry: Dict[str, Any], output_path: str) -> bool:
    """Save tool registry to JSON file."""
    try:
        with open(output_path, 'w') as f:
            json.dump(registry, f, indent=2)
        return True
    except Exception as e:
        print(f"Error saving registry to {output_path}: {e}")
        return False


def main():
    """CLI interface for tool registry builder."""
    parser = argparse.ArgumentParser(
        description="Tool Definition and Registry Manager for AI Agents",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Build tool from JSON spec
  python3 tool_registry_builder.py --spec tool_spec.json --validate

  # Generate registry from multiple tools
  python3 tool_registry_builder.py --tools tools.json --output registry.json

  # Analyze caching eligibility
  python3 tool_registry_builder.py --tools tools.json --analyze-caching

  # Estimate cache benefit
  python3 tool_registry_builder.py --tools tools.json --estimate-benefit --calls-per-day 200

  # Full validation report
  python3 tool_registry_builder.py --tools tools.json --full-report
        """
    )

    parser.add_argument("--spec", help="Path to single tool specification JSON")
    parser.add_argument("--tools", help="Path to tools JSON file (list or {tools: [...]})")
    parser.add_argument("--output", help="Output path for tool registry JSON")
    parser.add_argument("--validate", action="store_true", help="Validate tool specification")
    parser.add_argument("--analyze-caching", action="store_true", help="Analyze caching eligibility")
    parser.add_argument("--estimate-benefit", action="store_true", help="Estimate cache benefit")
    parser.add_argument("--calls-per-day", type=int, default=100, help="Expected calls per day (default: 100)")
    parser.add_argument("--time-horizon-days", type=int, default=30, help="Analysis time horizon in days (default: 30)")
    parser.add_argument("--full-report", action="store_true", help="Generate comprehensive report")
    parser.add_argument("--pretty", action="store_true", help="Pretty print JSON output")

    args = parser.parse_args()

    # Build usage pattern
    usage_pattern = {
        "calls_per_day": args.calls_per_day,
        "time_horizon_days": args.time_horizon_days
    }

    # Process single tool spec
    if args.spec:
        try:
            with open(args.spec, 'r') as f:
                spec_data = json.load(f)

            if args.validate:
                # Validate specification
                validation = validate_tool_schema(spec_data)
                print(json.dumps(validation, indent=2 if args.pretty else None))

            if args.analyze_caching:
                # Analyze caching
                caching = analyze_caching_eligibility(spec_data, usage_pattern)
                print(json.dumps(caching, indent=2 if args.pretty else None))

            if args.estimate_benefit:
                # Estimate benefit
                benefit = estimate_cache_benefit(spec_data, usage_pattern)
                print(json.dumps(benefit, indent=2 if args.pretty else None))

            if not (args.validate or args.analyze_caching or args.estimate_benefit):
                # Default: build tool definition
                tool_def = build_tool_definition(spec_data)
                print(json.dumps(tool_def, indent=2 if args.pretty else None))

        except Exception as e:
            print(f"Error processing spec: {e}", file=sys.stderr)
            sys.exit(1)

    # Process multiple tools
    elif args.tools:
        tools = load_tools_from_file(args.tools)
        if not tools:
            sys.exit(1)

        if args.full_report:
            # Generate full registry
            registry = generate_registry(tools, usage_pattern)
            print(json.dumps(registry, indent=2 if args.pretty else None))

            # Save if output specified
            if args.output:
                if save_registry_to_file(registry, args.output):
                    print(f"Registry saved to {args.output}", file=sys.stderr)

        elif args.analyze_caching:
            # Analyze caching for all tools
            results = {
                "analysis_date": "2025-12-01",
                "total_tools": len(tools),
                "tools": []
            }
            for tool in tools:
                caching = analyze_caching_eligibility(tool, usage_pattern)
                results["tools"].append(caching)
            print(json.dumps(results, indent=2 if args.pretty else None))

        elif args.estimate_benefit:
            # Estimate benefit for all tools
            results = {
                "analysis_date": "2025-12-01",
                "total_tools": len(tools),
                "usage_pattern": usage_pattern,
                "tools": []
            }
            total_savings = 0.0
            for tool in tools:
                benefit = estimate_cache_benefit(tool, usage_pattern)
                results["tools"].append(benefit)
                total_savings += benefit["cost_analysis"]["total_savings_usd"]

            results["total_estimated_savings_usd"] = round(total_savings, 4)
            print(json.dumps(results, indent=2 if args.pretty else None))

        else:
            # Default: generate registry
            registry = generate_registry(tools, usage_pattern)
            print(json.dumps(registry, indent=2 if args.pretty else None))

            if args.output:
                if save_registry_to_file(registry, args.output):
                    print(f"Registry saved to {args.output}", file=sys.stderr)

    else:
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()
