#!/usr/bin/env python3
"""
Extended Thinking Budget Optimizer

Calculates optimal thinking budgets for any task based on complexity indicators.
Implements budget allocation strategies across workflow phases with confidence scoring.

Implements synthesis rules (SET-2 + SET-1):
  - extended_thinking_002_budget_required
  - extended_thinking_004_complex_problems_use
  - extended_thinking_013_prevention_factor_by_complexity
  - extended_thinking_016_adaptive_workflows
  - extended_thinking_018_budget_formula
  - anti_004_unconstrained_thinking

Cost: $0.00 (all calculations, no API calls)
Speed: <5ms per analysis

Usage:
    # Calculate optimal budget for a task
    python3 thinking_budget_optimizer.py optimize \\
        --task-type architecture_design \\
        --decision-points 8 \\
        --dependencies 12 \\
        --novelty moderate

    # Get budget breakdown for specific task type
    python3 thinking_budget_optimizer.py breakdown \\
        --task-type code_debugging \\
        --budget 7000

    # Interactive mode (JSON input/output)
    cat task.json | python3 thinking_budget_optimizer.py optimize --stdin

    # Compare budget strategies
    python3 thinking_budget_optimizer.py compare-strategies \\
        --complexity-score 0.78 \\
        --constraints max_latency=critical

Created: November 30, 2025 (SET-2 Extended Thinking Workflows)
Author: Extended Thinking Budget Optimization
"""

import json
import argparse
import sys
from typing import Dict, List, Tuple
from dataclasses import dataclass, asdict, field
from enum import Enum
import math


# TIER 1 ENHANCEMENT: Pattern reference prompts from PLAYBOOK-9
PATTERN_PROMPT_REASONING = """

## Validated Reasoning & Budget Patterns (PLAYBOOK-9)
- Thinking budget: TRIVIAL=0, SIMPLE=1K, MODERATE=3K, COMPLEX=6K, VERY_COMPLEX=8K tokens
- Plateau at 8,000 tokens (diminishing returns beyond)
- ROI threshold: Allocate thinking if expected ROI ≥ 3.0x
- Expected ROI: 15-25x for COMPLEX tasks
- Constraint-first reasoning prevents 3-5x revisions
- Cascade reasoning: First decision = 2-3x multiplier
Reference these patterns when optimizing thinking budgets."""


class TaskType(Enum):
    """Task categories for thinking budget estimation."""
    REQUIREMENTS_ANALYSIS = "requirements_analysis"
    ARCHITECTURE_DESIGN = "architecture_design"
    API_DESIGN = "api_design"
    CODE_DEBUGGING = "code_debugging"
    RESEARCH_ANALYSIS = "research_analysis"
    SYSTEM_OPTIMIZATION = "system_optimization"
    DECISION_MAKING = "decision_making"
    CONTENT_CREATION = "content_creation"
    CODE_REVIEW = "code_review"
    PROBLEM_SOLVING = "problem_solving"


class ComplexityLevel(Enum):
    """Task complexity classification."""
    TRIVIAL = "trivial"           # 0.0-0.1
    SIMPLE = "simple"             # 0.1-0.3
    MODERATE = "moderate"         # 0.3-0.5
    COMPLEX = "complex"           # 0.5-0.7
    VERY_COMPLEX = "very_complex" # 0.7-1.0


@dataclass
class ComplexityIndicators:
    """Metrics for complexity scoring."""
    decision_points: int = 0
    dependencies: int = 0
    stakeholders: int = 1
    novelty: str = "low"  # low, moderate, high, very_high
    scope: str = "single_file"  # single_file, single_module, multi_module, system
    time_pressure: str = "normal"  # low, normal, high, critical

    def to_dict(self):
        """Convert to dictionary."""
        return asdict(self)


@dataclass
class BudgetConstraints:
    """Budget constraints and limits."""
    max_budget: int = 10000
    min_budget: int = 500
    latency_tolerance: str = "normal"  # low, normal, high
    cost_sensitivity: str = "normal"   # low, normal, high

    def to_dict(self):
        """Convert to dictionary."""
        return asdict(self)


@dataclass
class BudgetRecommendation:
    """Optimal budget recommendation with reasoning."""
    recommended_budget: int
    confidence: float
    reasoning: Dict
    expected_outcomes: Dict
    budget_breakdown: Dict
    rules_applied: List[str]
    anti_patterns: List[str] = field(default_factory=list)

    def to_dict(self):
        """Convert to JSON-serializable dictionary."""
        return asdict(self)


class ThinkingBudgetOptimizer:
    """Calculate optimal thinking budgets for tasks."""

    # Base budgets by task type (from SET-1 empirical validation)
    BASE_BUDGETS = {
        TaskType.REQUIREMENTS_ANALYSIS.value: 4000,
        TaskType.ARCHITECTURE_DESIGN.value: 8000,
        TaskType.API_DESIGN.value: 6000,
        TaskType.CODE_DEBUGGING.value: 6000,
        TaskType.RESEARCH_ANALYSIS.value: 7000,
        TaskType.SYSTEM_OPTIMIZATION.value: 10000,
        TaskType.DECISION_MAKING.value: 8000,
        TaskType.CONTENT_CREATION.value: 4000,
        TaskType.CODE_REVIEW.value: 5000,
        TaskType.PROBLEM_SOLVING.value: 7000,
    }

    # Prevention factors by complexity (SET-1 formula: extended_thinking_013)
    PREVENTION_FACTORS = {
        ComplexityLevel.TRIVIAL.value: 0.0,
        ComplexityLevel.SIMPLE.value: 0.0,
        ComplexityLevel.MODERATE.value: 0.4,
        ComplexityLevel.COMPLEX.value: 0.7,
        ComplexityLevel.VERY_COMPLEX.value: 0.85,
    }

    # Novelty multipliers
    NOVELTY_MULTIPLIERS = {
        "low": 1.0,
        "moderate": 1.2,
        "high": 1.5,
        "very_high": 1.8,
    }

    # Budget allocation by phase (for breakdown)
    PHASE_ALLOCATIONS = {
        "requirements_analysis": {
            "problem_analysis": 0.40,
            "requirement_clarification": 0.40,
            "edge_case_identification": 0.20,
        },
        "architecture_design": {
            "problem_analysis": 0.30,
            "solution_design": 0.45,
            "validation": 0.20,
            "edge_cases": 0.05,
        },
        "api_design": {
            "endpoint_design": 0.35,
            "schema_design": 0.30,
            "edge_cases": 0.25,
            "validation": 0.10,
        },
        "code_debugging": {
            "problem_analysis": 0.35,
            "root_cause_finding": 0.40,
            "solution_design": 0.25,
        },
        "system_optimization": {
            "baseline_analysis": 0.25,
            "optimization_strategy": 0.40,
            "tradeoff_analysis": 0.25,
            "validation": 0.10,
        },
        "default": {
            "problem_analysis": 0.30,
            "solution_design": 0.50,
            "validation": 0.20,
        },
    }

    def __init__(self):
        """Initialize optimizer."""
        self.version = "1.0"
        self.created_date = "November 30, 2025"

    def calculate_complexity_score(
        self,
        indicators: ComplexityIndicators
    ) -> Tuple[float, ComplexityLevel]:
        """
        Calculate complexity score (0.0-1.0) from indicators.

        Implements: extended_thinking_004, extended_thinking_018

        Args:
            indicators: ComplexityIndicators with decision points, dependencies, etc.

        Returns:
            (score: 0.0-1.0, complexity_level: TRIVIAL|SIMPLE|MODERATE|COMPLEX|VERY_COMPLEX)
        """
        # Decision points contribution (0-0.4)
        # 0 decisions = 0, 15+ decisions = 0.4
        decision_score = min(0.4, indicators.decision_points / 40.0)

        # Dependencies contribution (0-0.3)
        # 0 deps = 0, 30+ deps = 0.3
        dependency_score = min(0.3, indicators.dependencies / 100.0)

        # Stakeholders contribution (0-0.15)
        # 1 stakeholder = 0, 5+ = 0.15
        stakeholder_score = min(0.15, (indicators.stakeholders - 1) / 40.0)

        # Novelty contribution (0-0.15)
        novelty_score = 0.0
        if indicators.novelty == "low":
            novelty_score = 0.0
        elif indicators.novelty == "moderate":
            novelty_score = 0.05
        elif indicators.novelty == "high":
            novelty_score = 0.10
        else:  # very_high
            novelty_score = 0.15

        # Scope contribution (0-0.10)
        scope_scores = {
            "single_file": 0.0,
            "single_module": 0.03,
            "multi_module": 0.07,
            "system": 0.10,
        }
        scope_score = scope_scores.get(indicators.scope, 0.05)

        # Time pressure adjustment (negative multiplier)
        pressure_multiplier = 1.0
        if indicators.time_pressure == "high":
            pressure_multiplier = 0.95
        elif indicators.time_pressure == "critical":
            pressure_multiplier = 0.90

        # Combine components
        total_score = (
            decision_score +
            dependency_score +
            stakeholder_score +
            novelty_score +
            scope_score
        ) * pressure_multiplier

        # Clamp to valid range
        total_score = min(1.0, max(0.0, total_score))

        # Classify complexity level
        if total_score < 0.1:
            level = ComplexityLevel.TRIVIAL
        elif total_score < 0.3:
            level = ComplexityLevel.SIMPLE
        elif total_score < 0.5:
            level = ComplexityLevel.MODERATE
        elif total_score < 0.7:
            level = ComplexityLevel.COMPLEX
        else:
            level = ComplexityLevel.VERY_COMPLEX

        return total_score, level

    def calculate_optimal_budget(
        self,
        complexity_score: float,
        task_type: str,
        indicators: ComplexityIndicators,
        constraints: BudgetConstraints
    ) -> int:
        """
        Calculate optimal thinking budget for task.

        Formula: optimal_budget = base_budget × complexity_multiplier × novelty_factor

        Implements: extended_thinking_002, extended_thinking_011, extended_thinking_018

        Args:
            complexity_score: 0.0-1.0 complexity score
            task_type: Task type from TaskType enum
            indicators: ComplexityIndicators
            constraints: BudgetConstraints

        Returns:
            Optimal budget in tokens
        """
        # Get base budget for task type
        base_budget = self.BASE_BUDGETS.get(task_type, 6000)

        # Complexity multiplier: 0.0 → 0.5 (very small for trivial, larger for complex)
        # Non-linear: quadratic scaling emphasizes high complexity
        complexity_multiplier = complexity_score ** 0.8

        # Novelty multiplier
        novelty_factor = self.NOVELTY_MULTIPLIERS.get(
            indicators.novelty, 1.0
        )

        # Time pressure adjustment
        pressure_factor = 1.0
        if indicators.time_pressure == "critical":
            # Reduce budget for critical paths
            pressure_factor = 0.7

        # Dependencies scaling: more dependencies = need more thinking
        # Each 5 dependencies adds ~10% budget increase
        dependency_factor = 1.0 + (min(30, indicators.dependencies) / 300.0)

        # Calculate base optimal budget
        optimal_budget = int(
            base_budget *
            complexity_multiplier *
            novelty_factor *
            dependency_factor *
            pressure_factor
        )

        # Apply constraints
        constrained_budget = max(
            constraints.min_budget,
            min(constraints.max_budget, optimal_budget)
        )

        return constrained_budget

    def breakdown_budget_allocation(
        self,
        total_budget: int,
        task_type: str
    ) -> Dict[str, int]:
        """
        Allocate budget across workflow phases.

        Implements: extended_thinking_016_adaptive_workflows

        Args:
            total_budget: Total thinking token budget
            task_type: Type of task

        Returns:
            Dict mapping phase names to token allocations
        """
        # Get phase allocations for task type
        allocations = self.PHASE_ALLOCATIONS.get(
            task_type,
            self.PHASE_ALLOCATIONS["default"]
        )

        # Convert percentages to token counts
        breakdown = {}
        for phase, percentage in allocations.items():
            tokens = int(total_budget * percentage)
            breakdown[phase] = tokens

        return breakdown

    def estimate_expected_outcomes(
        self,
        complexity_score: float,
        complexity_level: ComplexityLevel,
        total_budget: int,
        task_type: str
    ) -> Dict:
        """
        Estimate expected outcomes from thinking.

        Reuses SET-1 formulas: revision prevention, time savings, quality improvement

        Args:
            complexity_score: 0.0-1.0
            complexity_level: TRIVIAL|SIMPLE|MODERATE|COMPLEX|VERY_COMPLEX
            total_budget: Thinking budget in tokens
            task_type: Type of task

        Returns:
            Dict with expected revisions prevented, time saved, quality improvement, ROI
        """
        # Get prevention factor for complexity level (SET-1 formula)
        prevention_factor = self.PREVENTION_FACTORS.get(
            complexity_level.value, 0.0
        )

        # Estimate expected revisions without thinking
        # Based on task type complexity
        estimated_revisions_map = {
            TaskType.REQUIREMENTS_ANALYSIS.value: 1,
            TaskType.ARCHITECTURE_DESIGN.value: 3,
            TaskType.API_DESIGN.value: 2,
            TaskType.CODE_DEBUGGING.value: 2,
            TaskType.RESEARCH_ANALYSIS.value: 2,
            TaskType.SYSTEM_OPTIMIZATION.value: 4,
            TaskType.DECISION_MAKING.value: 2,
            TaskType.CONTENT_CREATION.value: 1,
            TaskType.CODE_REVIEW.value: 1,
            TaskType.PROBLEM_SOLVING.value: 2,
        }

        estimated_revisions = estimated_revisions_map.get(task_type, 2)

        # Depth factor: how much thinking budget helps (SET-1)
        # Diminishing returns after 8000 tokens
        depth_factor = min(1.0, total_budget / 8000.0)

        # Revisions prevented = estimated × prevention_factor × depth_factor
        revisions_prevented = round(
            estimated_revisions * prevention_factor * depth_factor
        )

        # Time savings (SET-1)
        # ~0.75 hours per revision prevented
        time_per_revision = 0.75
        time_saved = revisions_prevented * time_per_revision

        # Quality improvement (SET-1)
        # Without thinking: 0.6 + (0.1 × revisions)
        # With thinking: 0.95
        quality_without = 0.6 + (0.1 * estimated_revisions)
        quality_with = 0.95
        quality_improvement = max(0, quality_with - quality_without)

        # Cost calculation (SET-1)
        # Input/thinking: $3/1M, Output: $15/1M
        # Estimate: 2000 input + thinking + 1000 output (with fewer iterations)
        base_cost = 0.045  # ~$0.045 for 2000+8000+1000 tokens
        cost_delta = base_cost * (total_budget / 8000.0)

        # ROI multiplier (time-focused, SET-1 formula)
        if cost_delta > 0:
            roi_multiplier = time_saved / cost_delta
        else:
            roi_multiplier = 0

        # Quality score improvement
        quality_delta = max(0, 0.95 - (0.6 + 0.1 * estimated_revisions))

        return {
            "revisions_prevented": revisions_prevented,
            "revisions_remaining": max(0, estimated_revisions - revisions_prevented),
            "time_saved_hours": round(time_saved, 2),
            "quality_improvement": round(quality_improvement, 3),
            "quality_delta_score": round(quality_delta, 3),
            "cost_delta_usd": round(cost_delta, 4),
            "roi_multiplier": round(roi_multiplier, 1) if roi_multiplier > 0 else 0,
            "formula_basis": "SET-1 revision prevention × depth factor"
        }

    def detect_anti_patterns(
        self,
        complexity_level: ComplexityLevel,
        recommended_budget: int,
        constraints: BudgetConstraints,
        outcomes: Dict
    ) -> List[str]:
        """
        Detect anti-patterns in budget recommendation.

        Implements: anti_004_unconstrained_thinking

        Args:
            complexity_level: Task complexity
            recommended_budget: Recommended budget
            constraints: Applied constraints
            outcomes: Expected outcomes

        Returns:
            List of detected anti-patterns
        """
        anti_patterns = []

        # Anti-pattern 1: Unconstrained budget on trivial/simple tasks
        if complexity_level in [ComplexityLevel.TRIVIAL, ComplexityLevel.SIMPLE]:
            if recommended_budget > 2000:
                anti_patterns.append(
                    "anti_004a_unconstrained_simple: Budget >2000 on SIMPLE task (limit to 0-1000)"
                )

        # Anti-pattern 2: Excessive budget on moderate tasks
        if complexity_level == ComplexityLevel.MODERATE:
            if recommended_budget > 4000:
                anti_patterns.append(
                    "anti_004b_over_budget_moderate: Budget >4000 on MODERATE task (2000-3000 optimal)"
                )

        # Anti-pattern 3: Negative ROI
        if outcomes.get("roi_multiplier", 0) < 2:
            if complexity_level not in [ComplexityLevel.TRIVIAL, ComplexityLevel.SIMPLE]:
                anti_patterns.append(
                    "anti_004c_negative_roi: ROI <2x suggests misclassification"
                )

        # Anti-pattern 4: Budget exceeds max constraint without justification
        if recommended_budget >= constraints.max_budget:
            if complexity_level != ComplexityLevel.VERY_COMPLEX:
                anti_patterns.append(
                    "anti_004d_max_constraint_hit: Budget at maximum without VERY_COMPLEX classification"
                )

        return anti_patterns

    def get_applicable_rules(
        self,
        complexity_level: ComplexityLevel,
        recommended_budget: int,
        task_type: str
    ) -> List[str]:
        """Get list of synthesis rules applied in this analysis."""
        rules = [
            "extended_thinking_002_budget_required",
            "extended_thinking_004_complex_problems_use",
            "extended_thinking_018_budget_formula",
        ]

        # Conditional rules
        if complexity_level in [ComplexityLevel.COMPLEX, ComplexityLevel.VERY_COMPLEX]:
            rules.append("extended_thinking_013_prevention_factor_by_complexity")
            rules.append("extended_thinking_016_adaptive_workflows")

        if recommended_budget > 0:
            rules.append("extended_thinking_011_max_tokens_requirement")

        if task_type in [
            TaskType.ARCHITECTURE_DESIGN.value,
            TaskType.SYSTEM_OPTIMIZATION.value,
            TaskType.DECISION_MAKING.value
        ]:
            rules.append("extended_thinking_010_structured_reasoning_pattern")

        return rules

    def optimize(
        self,
        task_type: str,
        indicators: ComplexityIndicators,
        constraints: BudgetConstraints = None
    ) -> BudgetRecommendation:
        """
        Calculate optimal thinking budget for a task.

        Complete optimization pipeline: classification → budget → breakdown → outcomes.

        Args:
            task_type: Task type from TaskType enum
            indicators: ComplexityIndicators
            constraints: BudgetConstraints (optional)

        Returns:
            BudgetRecommendation with full analysis
        """
        if constraints is None:
            constraints = BudgetConstraints()

        # Step 1: Calculate complexity score
        complexity_score, complexity_level = self.calculate_complexity_score(
            indicators
        )

        # Step 2: Calculate optimal budget
        recommended_budget = self.calculate_optimal_budget(
            complexity_score,
            task_type,
            indicators,
            constraints
        )

        # Step 3: Breakdown budget allocation
        breakdown = self.breakdown_budget_allocation(
            recommended_budget,
            task_type
        )

        # Step 4: Estimate expected outcomes
        outcomes = self.estimate_expected_outcomes(
            complexity_score,
            complexity_level,
            recommended_budget,
            task_type
        )

        # Step 5: Detect anti-patterns
        anti_patterns = self.detect_anti_patterns(
            complexity_level,
            recommended_budget,
            constraints,
            outcomes
        )

        # Step 6: Get applicable rules
        rules = self.get_applicable_rules(
            complexity_level,
            recommended_budget,
            task_type
        )

        # Calculate confidence
        # Higher for clear classifications, lower for edge cases
        base_confidence = 0.90
        if complexity_level == ComplexityLevel.MODERATE:
            base_confidence = 0.75  # Moderate is boundary case
        if anti_patterns:
            base_confidence *= 0.85

        # Build recommendation
        reasoning = {
            "complexity_score": round(complexity_score, 3),
            "complexity_level": complexity_level.value,
            "decision_density": f"{'high' if indicators.decision_points >= 8 else 'moderate' if indicators.decision_points >= 4 else 'low'} ({indicators.decision_points} points)",
            "dependency_complexity": f"{'high' if indicators.dependencies >= 15 else 'moderate' if indicators.dependencies >= 8 else 'low'} ({indicators.dependencies} deps)",
            "novelty_factor": self.NOVELTY_MULTIPLIERS.get(indicators.novelty, 1.0),
            "base_budget_for_type": self.BASE_BUDGETS.get(task_type, 6000),
        }

        return BudgetRecommendation(
            recommended_budget=recommended_budget,
            confidence=min(1.0, max(0.0, base_confidence)),
            reasoning=reasoning,
            expected_outcomes=outcomes,
            budget_breakdown=breakdown,
            rules_applied=rules,
            anti_patterns=anti_patterns
        )

    def compare_budget_strategies(
        self,
        complexity_score: float,
        base_budget: int = 8000
    ) -> Dict:
        """
        Compare different budget allocation strategies.

        Useful for understanding tradeoffs between budget amounts.

        Args:
            complexity_score: 0.0-1.0
            base_budget: Reference budget to compare against

        Returns:
            Dict comparing conservative, moderate, aggressive strategies
        """
        strategies = {}

        budgets_to_compare = [
            ("minimal", int(base_budget * 0.5)),
            ("conservative", int(base_budget * 0.75)),
            ("recommended", base_budget),
            ("aggressive", int(base_budget * 1.5)),
            ("maximum", int(base_budget * 2.0)),
        ]

        for strategy_name, budget in budgets_to_compare:
            depth_factor = min(1.0, budget / 8000.0)
            estimated_revisions = 3  # Assume complex task
            prevention_factor = 0.7

            revisions_prevented = round(
                estimated_revisions * prevention_factor * depth_factor
            )
            time_saved = revisions_prevented * 0.75
            cost_delta = 0.045 * (budget / 8000.0)
            roi = time_saved / cost_delta if cost_delta > 0 else 0

            strategies[strategy_name] = {
                "budget": budget,
                "revisions_prevented": revisions_prevented,
                "time_saved_hours": round(time_saved, 2),
                "cost_delta_usd": round(cost_delta, 4),
                "roi_multiplier": round(roi, 1),
            }

        return strategies


def format_recommendation(rec: BudgetRecommendation) -> str:
    """Format recommendation for CLI output."""
    output = []
    output.append("\n" + "="*80)
    output.append("THINKING BUDGET OPTIMIZATION ANALYSIS")
    output.append("="*80)

    # Recommendation
    output.append("\n[OPTIMAL BUDGET RECOMMENDATION]")
    output.append(f"  Recommended Budget: {rec.recommended_budget:,} tokens")
    output.append(f"  Confidence: {rec.confidence:.1%}")

    # Reasoning
    output.append("\n[COMPLEXITY ANALYSIS]")
    for key, value in rec.reasoning.items():
        if key != "base_budget_for_type":
            output.append(f"  {key}: {value}")

    # Expected Outcomes
    output.append("\n[EXPECTED OUTCOMES]")
    for key, value in rec.expected_outcomes.items():
        if key != "formula_basis":
            output.append(f"  {key}: {value}")

    # Budget Breakdown
    output.append("\n[BUDGET BREAKDOWN BY PHASE]")
    for phase, tokens in rec.budget_breakdown.items():
        percentage = (tokens / rec.recommended_budget * 100) if rec.recommended_budget > 0 else 0
        output.append(f"  {phase}: {tokens:,} tokens ({percentage:.1f}%)")

    # Rules Applied
    output.append("\n[SYNTHESIS RULES APPLIED]")
    for rule in rec.rules_applied:
        output.append(f"  ✓ {rule}")

    # Anti-patterns
    if rec.anti_patterns:
        output.append("\n[ANTI-PATTERNS DETECTED]")
        for pattern in rec.anti_patterns:
            output.append(f"  ⚠ {pattern}")
    else:
        output.append("\n[ANTI-PATTERNS]")
        output.append("  None detected - budget is well-aligned")

    output.append("\n" + "="*80 + "\n")
    return "\n".join(output)


def main():
    """CLI interface for budget optimizer."""
    parser = argparse.ArgumentParser(
        description="Extended Thinking Budget Optimizer"
    )

    subparsers = parser.add_subparsers(dest="command", help="Command to run")

    # Optimize command
    optimize_cmd = subparsers.add_parser(
        "optimize",
        help="Calculate optimal thinking budget"
    )
    optimize_cmd.add_argument(
        "--task-type",
        choices=[t.value for t in TaskType],
        required=True,
        help="Type of task"
    )
    optimize_cmd.add_argument(
        "--decision-points",
        type=int,
        default=0,
        help="Number of decision points"
    )
    optimize_cmd.add_argument(
        "--dependencies",
        type=int,
        default=0,
        help="Number of dependencies"
    )
    optimize_cmd.add_argument(
        "--stakeholders",
        type=int,
        default=1,
        help="Number of stakeholders"
    )
    optimize_cmd.add_argument(
        "--novelty",
        choices=["low", "moderate", "high", "very_high"],
        default="moderate",
        help="Task novelty level"
    )
    optimize_cmd.add_argument(
        "--scope",
        choices=["single_file", "single_module", "multi_module", "system"],
        default="single_module",
        help="Task scope"
    )
    optimize_cmd.add_argument(
        "--time-pressure",
        choices=["low", "normal", "high", "critical"],
        default="normal",
        help="Time pressure"
    )
    optimize_cmd.add_argument(
        "--max-budget",
        type=int,
        default=10000,
        help="Maximum budget constraint"
    )
    optimize_cmd.add_argument(
        "--min-budget",
        type=int,
        default=500,
        help="Minimum budget"
    )
    optimize_cmd.add_argument(
        "--output",
        choices=["text", "json"],
        default="text",
        help="Output format"
    )
    optimize_cmd.add_argument(
        "--stdin",
        action="store_true",
        help="Read JSON input from stdin"
    )

    # Breakdown command
    breakdown_cmd = subparsers.add_parser(
        "breakdown",
        help="Get budget breakdown for task type"
    )
    breakdown_cmd.add_argument(
        "--task-type",
        choices=[t.value for t in TaskType],
        required=True,
        help="Type of task"
    )
    breakdown_cmd.add_argument(
        "--budget",
        type=int,
        required=True,
        help="Total budget to allocate"
    )

    # Compare strategies
    compare_cmd = subparsers.add_parser(
        "compare-strategies",
        help="Compare different budget strategies"
    )
    compare_cmd.add_argument(
        "--base-budget",
        type=int,
        default=8000,
        help="Reference budget to compare"
    )
    compare_cmd.add_argument(
        "--complexity-score",
        type=float,
        default=0.6,
        help="Complexity score (0.0-1.0)"
    )

    args = parser.parse_args()

    optimizer = ThinkingBudgetOptimizer()

    if args.command == "optimize":
        if args.stdin:
            # Read JSON from stdin
            input_json = json.load(sys.stdin)
            task_type = input_json["task_type"]
            indicators = ComplexityIndicators(**input_json.get("indicators", {}))
            constraints = BudgetConstraints(**input_json.get("constraints", {}))
        else:
            # Use CLI arguments
            task_type = args.task_type
            indicators = ComplexityIndicators(
                decision_points=args.decision_points,
                dependencies=args.dependencies,
                stakeholders=args.stakeholders,
                novelty=args.novelty,
                scope=args.scope,
                time_pressure=args.time_pressure,
            )
            constraints = BudgetConstraints(
                max_budget=args.max_budget,
                min_budget=args.min_budget,
            )

        recommendation = optimizer.optimize(task_type, indicators, constraints)

        if args.output == "json":
            print(json.dumps(recommendation.to_dict(), indent=2))
        else:
            print(format_recommendation(recommendation))
            print(json.dumps(recommendation.to_dict(), indent=2))

    elif args.command == "breakdown":
        breakdown = optimizer.breakdown_budget_allocation(
            args.budget,
            args.task_type
        )
        print("\n" + "="*60)
        print(f"BUDGET BREAKDOWN FOR {args.task_type.upper()}")
        print("="*60)
        total = 0
        for phase, tokens in breakdown.items():
            percentage = (tokens / args.budget * 100) if args.budget > 0 else 0
            print(f"{phase:<30} {tokens:>6} tokens ({percentage:>5.1f}%)")
            total += tokens
        print("-"*60)
        print(f"{'Total':<30} {total:>6} tokens")
        print("="*60 + "\n")

    elif args.command == "compare-strategies":
        strategies = optimizer.compare_budget_strategies(
            args.complexity_score,
            args.base_budget
        )
        print("\n" + "="*100)
        print("BUDGET STRATEGY COMPARISON")
        print("="*100)
        print(f"{'Strategy':<15} {'Budget':<10} {'Rev.Prev':<10} {'Time Saved':<12} {'Cost Δ':<10} {'ROI':<8}")
        print("-"*100)

        for strategy_name, metrics in strategies.items():
            print(
                f"{strategy_name:<15} {metrics['budget']:<10} "
                f"{metrics['revisions_prevented']:<10} "
                f"{metrics['time_saved_hours']:<11.2f}h "
                f"${metrics['cost_delta_usd']:<9.4f} "
                f"{metrics['roi_multiplier']:<7.1f}x"
            )

        print("="*100 + "\n")

    else:
        # Default: show usage
        print("Extended Thinking Budget Optimizer")
        print("\nUsage:")
        print("  python3 thinking_budget_optimizer.py optimize --task-type <type> [options]")
        print("  python3 thinking_budget_optimizer.py breakdown --task-type <type> --budget <tokens>")
        print("  python3 thinking_budget_optimizer.py compare-strategies [options]")
        print("\nTask types:")
        for task_type in TaskType:
            print(f"  - {task_type.value}")


if __name__ == "__main__":
    main()
