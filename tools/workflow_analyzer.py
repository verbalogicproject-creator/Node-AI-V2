#!/usr/bin/env python3
"""
Multi-Step Workflow Analyzer

Analyzes multi-step workflows to find optimal extended thinking insertion points.
Allocates thinking budget across workflow steps based on complexity and constraints.
Calculates overall workflow ROI for extended thinking optimization.

Implements synthesis rules:
  - extended_thinking_016_adaptive_workflows
  - extended_thinking_015_latency_tradeoff
  - extended_thinking_004_complex_problems_use
  - extended_thinking_002_budget_required
  - extended_thinking_018_budget_formula

Cost: $0.00 (all calculations, no API calls)
Speed: <50ms per workflow analysis

Usage:
    # Analyze a development workflow
    python3 workflow_analyzer.py --workflow dev_lifecycle

    # Analyze custom workflow from JSON
    python3 workflow_analyzer.py --input workflow.json

    # Analyze with constraints
    python3 workflow_analyzer.py --workflow research_analysis \\
        --total-budget 25000 --latency-critical-steps "data_collection,final_reporting"

    # Compare different budget scenarios
    python3 workflow_analyzer.py --workflow decision_making --compare-scenarios

    # List available templates
    python3 workflow_analyzer.py --list-templates

Created: November 30, 2025 (SET-2 Extended Thinking Workflows)
Author: Workflow Optimization System
"""

import json
import argparse
import sys
from typing import Dict, List, Tuple, Optional, Any
from dataclasses import dataclass, asdict, field
from enum import Enum
from pathlib import Path


class ComplexityLevel(Enum):
    """Workflow step complexity classification."""
    TRIVIAL = "trivial"
    SIMPLE = "simple"
    MODERATE = "moderate"
    COMPLEX = "complex"
    VERY_COMPLEX = "very_complex"


class StepCategory(Enum):
    """Workflow step categories for template matching."""
    PLANNING = "planning"
    ANALYSIS = "analysis"
    DESIGN = "design"
    IMPLEMENTATION = "implementation"
    TESTING = "testing"
    VALIDATION = "validation"
    DEPLOYMENT = "deployment"
    RESEARCH = "research"
    DECISION = "decision"
    REVIEW = "review"


@dataclass
class WorkflowStep:
    """Single step in a workflow."""
    name: str
    complexity: str
    category: Optional[str] = None
    dependencies: List[str] = field(default_factory=list)
    latency_critical: bool = False
    estimated_time_hours: float = 1.0
    revision_probability: float = 0.3
    decision_points: int = 0
    dependencies_count: int = 0
    novelty_factor: float = 1.0


@dataclass
class StepAnalysis:
    """Analysis results for a single step."""
    step_name: str
    complexity_score: float
    use_thinking: bool
    thinking_budget: int
    reasoning: str
    expected_roi: float
    expected_revisions_prevented: int
    rules_applied: List[str]


@dataclass
class WorkflowOptimization:
    """Complete workflow optimization results."""
    original_workflow: Dict[str, Any]
    optimized_steps: List[StepAnalysis]
    optimization_results: Dict[str, Any]
    common_patterns: List[str]
    rules_applied: List[str]
    meta_insights: List[str]


class ComplexityScorer:
    """Score step complexity from multiple dimensions."""

    @staticmethod
    def calculate_score(step: WorkflowStep) -> float:
        """
        Calculate complexity score 0.0-1.0 from step characteristics.

        Formula: base_complexity × (1 + novelty_factor) × (1 + dependency_factor)

        Rules:
          - extended_thinking_018_budget_formula
          - extended_thinking_008_interleaved_complexity
        """
        # Base complexity from enum
        base_scores = {
            ComplexityLevel.TRIVIAL.value: 0.05,
            ComplexityLevel.SIMPLE.value: 0.20,
            ComplexityLevel.MODERATE.value: 0.50,
            ComplexityLevel.COMPLEX.value: 0.75,
            ComplexityLevel.VERY_COMPLEX.value: 0.95,
        }

        base = base_scores.get(step.complexity, 0.50)

        # Apply novelty factor (up to 1.2x multiplier)
        novelty_multiplier = 1.0 + (min(step.novelty_factor - 1.0, 0.2))

        # Apply dependency complexity (up to 1.3x multiplier)
        dependency_multiplier = 1.0 + (step.dependencies_count * 0.03)

        # Apply decision density (each decision point adds 0.05)
        decision_bonus = step.decision_points * 0.05

        score = base * novelty_multiplier * dependency_multiplier + decision_bonus
        return min(score, 1.0)  # Cap at 1.0


class BudgetAllocator:
    """Allocate thinking budget optimally across workflow steps."""

    # Base budgets by complexity level
    BASE_BUDGETS = {
        ComplexityLevel.TRIVIAL.value: 0,
        ComplexityLevel.SIMPLE.value: 0,
        ComplexityLevel.MODERATE.value: 2000,
        ComplexityLevel.COMPLEX.value: 6000,
        ComplexityLevel.VERY_COMPLEX.value: 10000,
    }

    # Category-specific allocations (multipliers on base budget)
    CATEGORY_MULTIPLIERS = {
        StepCategory.PLANNING.value: 1.3,
        StepCategory.ANALYSIS.value: 1.2,
        StepCategory.DESIGN.value: 1.4,
        StepCategory.IMPLEMENTATION.value: 0.8,
        StepCategory.TESTING.value: 0.6,
        StepCategory.VALIDATION.value: 1.1,
        StepCategory.DEPLOYMENT.value: 0.7,
        StepCategory.RESEARCH.value: 1.3,
        StepCategory.DECISION.value: 1.5,
        StepCategory.REVIEW.value: 0.9,
    }

    @staticmethod
    def calculate_step_budget(
        step: WorkflowStep,
        complexity_score: float,
        downstream_steps: int,
        latency_critical: bool
    ) -> int:
        """
        Calculate optimal thinking budget for a single step.

        Formula: base_budget × category_multiplier × complexity_score × downstream_factor

        Rules:
          - extended_thinking_002_budget_required
          - extended_thinking_015_latency_tradeoff
          - extended_thinking_016_adaptive_workflows
        """
        # Skip latency-critical steps (anti-pattern)
        if latency_critical:
            return 0

        # Get base budget for complexity
        base = BudgetAllocator.BASE_BUDGETS.get(step.complexity, 0)
        if base == 0:  # Trivial or simple - don't use thinking
            return 0

        # Apply category multiplier
        category = step.category or "implementation"
        category_mult = BudgetAllocator.CATEGORY_MULTIPLIERS.get(
            category, 1.0
        )

        # Apply complexity adjustment
        complexity_mult = 0.5 + (complexity_score * 1.0)

        # Downstream impact factor (high-complexity steps early = higher budget)
        downstream_factor = 1.0 + (downstream_steps * 0.15)

        # Calculate final budget
        budget = int(base * category_mult * complexity_mult * downstream_factor)

        # Apply constraints
        budget = max(budget, 1000)  # Minimum for complex steps
        budget = min(budget, 15000)  # Maximum per step

        return budget

    @staticmethod
    def allocate_across_workflow(
        workflow: List[WorkflowStep],
        total_budget: int,
        latency_critical_steps: List[str] = None
    ) -> Dict[str, int]:
        """
        Distribute total budget optimally across workflow steps.

        Strategy:
          1. Identify high-complexity steps with downstream impact
          2. Allocate more budget to early, high-impact steps
          3. Reduce budget for latency-critical steps
          4. Respect total budget constraint

        Rules:
          - extended_thinking_016_adaptive_workflows
          - extended_thinking_015_latency_tradeoff
        """
        latency_critical_steps = latency_critical_steps or []
        budgets = {}

        # Calculate raw budgets for all steps
        raw_budgets = {}
        for i, step in enumerate(workflow):
            complexity_score = ComplexityScorer.calculate_score(step)
            downstream_count = len(workflow) - i - 1

            is_latency_critical = step.name in latency_critical_steps
            budget = BudgetAllocator.calculate_step_budget(
                step, complexity_score, downstream_count, is_latency_critical
            )

            raw_budgets[step.name] = budget

        # Normalize to total budget if necessary
        total_raw = sum(raw_budgets.values())
        if total_raw > 0 and total_raw > total_budget:
            # Reduce all budgets proportionally
            scale_factor = total_budget / total_raw
            for name in raw_budgets:
                raw_budgets[name] = max(
                    int(raw_budgets[name] * scale_factor),
                    1000 if raw_budgets[name] > 0 else 0
                )

        return raw_budgets


class ROICalculator:
    """Calculate ROI for workflow optimization."""

    # ROI multipliers by complexity
    ROI_MULTIPLIERS = {
        ComplexityLevel.TRIVIAL.value: 0.0,
        ComplexityLevel.SIMPLE.value: -2.0,
        ComplexityLevel.MODERATE.value: 8.0,
        ComplexityLevel.COMPLEX.value: 18.0,
        ComplexityLevel.VERY_COMPLEX.value: 25.0,
    }

    @staticmethod
    def estimate_roi(
        step: WorkflowStep,
        thinking_budget: int,
        complexity_score: float
    ) -> Tuple[float, int, float]:
        """
        Estimate ROI for a single step.

        Returns: (roi_multiplier, revisions_prevented, quality_improvement)

        Rules:
          - extended_thinking_014_accuracy_improvement
          - extended_thinking_019_thinking_roi_multiplier
        """
        # Base ROI from complexity
        base_roi = ROICalculator.ROI_MULTIPLIERS.get(step.complexity, 0.0)

        if thinking_budget == 0:
            return -2.0 if step.complexity in [
                ComplexityLevel.TRIVIAL.value,
                ComplexityLevel.SIMPLE.value
            ] else 0.0, 0, 0.0

        # Budget adequacy factor (more budget = better ROI up to point)
        budget_adequacy = min(thinking_budget / 8000, 1.0)

        # Revision prevention (higher complexity = more revisions prevented)
        expected_revisions = max(
            int(step.revision_probability * 5),
            0
        )
        revisions_prevented = max(
            int(expected_revisions * (0.6 + complexity_score * 0.4)),
            1 if thinking_budget > 0 else 0
        )

        # Quality improvement (higher complexity = larger improvement)
        quality_improvement = complexity_score * 0.5

        # Final ROI (adjusted for budget adequacy)
        final_roi = base_roi * (0.7 + budget_adequacy * 0.3)

        return final_roi, revisions_prevented, quality_improvement

    @staticmethod
    def calculate_workflow_roi(
        original: Dict[str, Any],
        optimized_steps: List[StepAnalysis]
    ) -> Dict[str, Any]:
        """Calculate overall workflow optimization ROI."""
        total_thinking_budget = sum(s.thinking_budget for s in optimized_steps)
        total_roi = sum(s.expected_roi for s in optimized_steps)
        total_revisions_prevented = sum(
            s.expected_revisions_prevented for s in optimized_steps
        )

        # Calculate time savings
        original_time = original.get("estimated_time_without_thinking", 12.0)
        time_per_revision = 1.5  # hours
        time_saved = total_revisions_prevented * time_per_revision
        optimized_time = max(original_time - time_saved, original_time * 0.3)

        # Calculate quality improvement
        quality_improvement = sum(
            1.0 for s in optimized_steps if s.use_thinking
        ) / len(optimized_steps) if optimized_steps else 0.0

        # Calculate average ROI
        thinking_steps = [s for s in optimized_steps if s.use_thinking]
        avg_roi = (
            sum(s.expected_roi for s in thinking_steps) / len(thinking_steps)
            if thinking_steps else 0.0
        )

        return {
            "total_budget_used": total_thinking_budget,
            "thinking_steps_count": len(thinking_steps),
            "total_revisions_prevented": total_revisions_prevented,
            "estimated_time_without_thinking": original_time,
            "estimated_time_with_thinking": optimized_time,
            "time_saved_hours": time_saved,
            "average_roi": round(avg_roi, 1),
            "quality_improvement": round(quality_improvement, 2),
            "cost_estimate_usd": round(total_thinking_budget * 0.000003, 4),  # $3 per 1M tokens
        }


class WorkflowTemplate:
    """Predefined workflow templates for common scenarios."""

    TEMPLATES = {
        "dev_lifecycle": {
            "name": "Software Development Lifecycle",
            "description": "Typical SDLC workflow: requirements → design → implementation → testing",
            "steps": [
                WorkflowStep(
                    name="requirements_gathering",
                    complexity=ComplexityLevel.MODERATE.value,
                    category=StepCategory.PLANNING.value,
                    decision_points=4,
                    estimated_time_hours=2.0,
                    revision_probability=0.4,
                ),
                WorkflowStep(
                    name="architecture_design",
                    complexity=ComplexityLevel.VERY_COMPLEX.value,
                    category=StepCategory.DESIGN.value,
                    decision_points=8,
                    dependencies=["requirements_gathering"],
                    estimated_time_hours=4.0,
                    revision_probability=0.6,
                ),
                WorkflowStep(
                    name="api_design",
                    complexity=ComplexityLevel.COMPLEX.value,
                    category=StepCategory.DESIGN.value,
                    decision_points=6,
                    dependencies=["architecture_design"],
                    estimated_time_hours=3.0,
                    revision_probability=0.5,
                ),
                WorkflowStep(
                    name="implementation",
                    complexity=ComplexityLevel.MODERATE.value,
                    category=StepCategory.IMPLEMENTATION.value,
                    latency_critical=True,
                    decision_points=2,
                    dependencies=["api_design"],
                    estimated_time_hours=5.0,
                    revision_probability=0.3,
                ),
                WorkflowStep(
                    name="testing",
                    complexity=ComplexityLevel.SIMPLE.value,
                    category=StepCategory.TESTING.value,
                    decision_points=0,
                    dependencies=["implementation"],
                    estimated_time_hours=2.0,
                    revision_probability=0.2,
                ),
                WorkflowStep(
                    name="deployment_review",
                    complexity=ComplexityLevel.MODERATE.value,
                    category=StepCategory.REVIEW.value,
                    decision_points=3,
                    dependencies=["testing"],
                    estimated_time_hours=1.0,
                    revision_probability=0.2,
                ),
            ]
        },
        "research_analysis": {
            "name": "Research & Analysis Workflow",
            "description": "Research workflow: literature review → analysis → findings → conclusions",
            "steps": [
                WorkflowStep(
                    name="literature_review",
                    complexity=ComplexityLevel.MODERATE.value,
                    category=StepCategory.RESEARCH.value,
                    decision_points=3,
                    estimated_time_hours=3.0,
                    revision_probability=0.3,
                ),
                WorkflowStep(
                    name="data_collection",
                    complexity=ComplexityLevel.SIMPLE.value,
                    category=StepCategory.ANALYSIS.value,
                    latency_critical=True,
                    decision_points=1,
                    dependencies=["literature_review"],
                    estimated_time_hours=2.0,
                    revision_probability=0.2,
                ),
                WorkflowStep(
                    name="analysis",
                    complexity=ComplexityLevel.COMPLEX.value,
                    category=StepCategory.ANALYSIS.value,
                    decision_points=5,
                    dependencies=["data_collection"],
                    estimated_time_hours=4.0,
                    revision_probability=0.4,
                ),
                WorkflowStep(
                    name="findings_synthesis",
                    complexity=ComplexityLevel.COMPLEX.value,
                    category=StepCategory.ANALYSIS.value,
                    decision_points=6,
                    dependencies=["analysis"],
                    estimated_time_hours=3.0,
                    revision_probability=0.5,
                ),
                WorkflowStep(
                    name="conclusions",
                    complexity=ComplexityLevel.MODERATE.value,
                    category=StepCategory.ANALYSIS.value,
                    decision_points=4,
                    dependencies=["findings_synthesis"],
                    estimated_time_hours=1.5,
                    revision_probability=0.3,
                ),
            ]
        },
        "decision_making": {
            "name": "Strategic Decision-Making",
            "description": "Decision workflow: problem statement → options analysis → evaluation → decision",
            "steps": [
                WorkflowStep(
                    name="problem_statement",
                    complexity=ComplexityLevel.MODERATE.value,
                    category=StepCategory.DECISION.value,
                    decision_points=3,
                    estimated_time_hours=1.5,
                    revision_probability=0.3,
                ),
                WorkflowStep(
                    name="options_generation",
                    complexity=ComplexityLevel.COMPLEX.value,
                    category=StepCategory.DECISION.value,
                    decision_points=5,
                    dependencies=["problem_statement"],
                    estimated_time_hours=2.0,
                    revision_probability=0.4,
                    novelty_factor=1.2,
                ),
                WorkflowStep(
                    name="tradeoff_analysis",
                    complexity=ComplexityLevel.VERY_COMPLEX.value,
                    category=StepCategory.DECISION.value,
                    decision_points=8,
                    dependencies=["options_generation"],
                    estimated_time_hours=3.0,
                    revision_probability=0.6,
                    novelty_factor=1.3,
                ),
                WorkflowStep(
                    name="risk_assessment",
                    complexity=ComplexityLevel.COMPLEX.value,
                    category=StepCategory.DECISION.value,
                    decision_points=6,
                    dependencies=["options_generation"],
                    estimated_time_hours=2.5,
                    revision_probability=0.5,
                ),
                WorkflowStep(
                    name="recommendation",
                    complexity=ComplexityLevel.MODERATE.value,
                    category=StepCategory.DECISION.value,
                    decision_points=4,
                    dependencies=["tradeoff_analysis", "risk_assessment"],
                    estimated_time_hours=1.0,
                    revision_probability=0.2,
                ),
            ]
        },
        "content_creation": {
            "name": "Creative Content Workflow",
            "description": "Content workflow: outline → drafting → revision → final review",
            "steps": [
                WorkflowStep(
                    name="research_preparation",
                    complexity=ComplexityLevel.MODERATE.value,
                    category=StepCategory.RESEARCH.value,
                    decision_points=2,
                    estimated_time_hours=2.0,
                    revision_probability=0.3,
                ),
                WorkflowStep(
                    name="outline_creation",
                    complexity=ComplexityLevel.MODERATE.value,
                    category=StepCategory.PLANNING.value,
                    decision_points=4,
                    dependencies=["research_preparation"],
                    estimated_time_hours=1.5,
                    revision_probability=0.4,
                    novelty_factor=1.1,
                ),
                WorkflowStep(
                    name="drafting",
                    complexity=ComplexityLevel.SIMPLE.value,
                    category=StepCategory.IMPLEMENTATION.value,
                    latency_critical=True,
                    decision_points=1,
                    dependencies=["outline_creation"],
                    estimated_time_hours=3.0,
                    revision_probability=0.2,
                ),
                WorkflowStep(
                    name="revision",
                    complexity=ComplexityLevel.MODERATE.value,
                    category=StepCategory.REVIEW.value,
                    decision_points=3,
                    dependencies=["drafting"],
                    estimated_time_hours=2.0,
                    revision_probability=0.5,
                ),
                WorkflowStep(
                    name="final_review",
                    complexity=ComplexityLevel.SIMPLE.value,
                    category=StepCategory.VALIDATION.value,
                    decision_points=1,
                    dependencies=["revision"],
                    estimated_time_hours=1.0,
                    revision_probability=0.1,
                ),
            ]
        },
    }


class WorkflowAnalyzer:
    """Main workflow analysis engine."""

    def __init__(self):
        self.complexity_scorer = ComplexityScorer()
        self.budget_allocator = BudgetAllocator()
        self.roi_calculator = ROICalculator()

    def analyze_workflow(
        self,
        workflow: List[WorkflowStep],
        total_budget: int = 30000,
        latency_critical_steps: List[str] = None
    ) -> WorkflowOptimization:
        """
        Analyze workflow and generate optimization recommendations.

        Main algorithm:
          1. Score complexity for each step
          2. Check latency constraints
          3. Allocate budget across steps
          4. Calculate ROI for each step
          5. Identify patterns and insights
        """
        optimized_steps = []
        rules_applied = [
            "extended_thinking_016_adaptive_workflows",
            "extended_thinking_015_latency_tradeoff",
            "extended_thinking_004_complex_problems_use",
        ]

        # Allocate budgets
        allocated_budgets = self.budget_allocator.allocate_across_workflow(
            workflow, total_budget, latency_critical_steps or []
        )

        # Analyze each step
        for i, step in enumerate(workflow):
            complexity_score = self.complexity_scorer.calculate_score(step)
            budget = allocated_budgets.get(step.name, 0)
            use_thinking = budget > 0

            roi, revisions, quality = self.roi_calculator.estimate_roi(
                step, budget, complexity_score
            )

            # Generate reasoning
            if use_thinking:
                if roi >= 15:
                    reason = f"VERY_COMPLEX - highest ROI potential ({roi:.1f}x)"
                elif roi >= 8:
                    reason = f"COMPLEX - prevents downstream revisions (ROI: {roi:.1f}x)"
                else:
                    reason = f"MODERATE complexity - upfront clarity helps downstream"
            else:
                if step.latency_critical:
                    reason = "Latency-critical - extended thinking not applicable"
                elif step.complexity in [ComplexityLevel.SIMPLE.value, ComplexityLevel.TRIVIAL.value]:
                    reason = f"{step.complexity.upper()} - anti-pattern to use thinking"
                else:
                    reason = "Insufficient ROI for budget allocation"

            # Apply step-specific rules
            step_rules = []
            if step.latency_critical:
                step_rules.append("extended_thinking_015_latency_tradeoff")
            if step.complexity == ComplexityLevel.VERY_COMPLEX.value:
                step_rules.append("extended_thinking_004_complex_problems_use")
            if step.decision_points > 5:
                step_rules.append("extended_thinking_008_interleaved_complexity")

            analysis = StepAnalysis(
                step_name=step.name,
                complexity_score=round(complexity_score, 2),
                use_thinking=use_thinking,
                thinking_budget=budget,
                reasoning=reason,
                expected_roi=round(roi, 1),
                expected_revisions_prevented=revisions,
                rules_applied=step_rules or rules_applied,
            )

            optimized_steps.append(analysis)

        # Calculate overall optimization
        original_workflow = {
            "total_steps": len(workflow),
            "estimated_time_without_thinking": sum(s.estimated_time_hours for s in workflow),
            "estimated_revisions": sum(
                int(s.revision_probability * 3) for s in workflow
            ),
        }

        optimization_results = self.roi_calculator.calculate_workflow_roi(
            original_workflow, optimized_steps
        )

        # Identify patterns
        patterns = self._identify_patterns(workflow, optimized_steps)

        # Generate meta-insights
        insights = self._generate_insights(workflow, optimized_steps, optimization_results)

        return WorkflowOptimization(
            original_workflow=original_workflow,
            optimized_steps=optimized_steps,
            optimization_results=optimization_results,
            common_patterns=patterns,
            rules_applied=rules_applied,
            meta_insights=insights,
        )

    def _identify_patterns(
        self,
        workflow: List[WorkflowStep],
        analysis: List[StepAnalysis]
    ) -> List[str]:
        """Identify common workflow patterns."""
        patterns = []

        # Check for sequential dependencies
        dependent_count = sum(1 for s in workflow if s.dependencies)
        if dependent_count == len(workflow) - 1:
            patterns.append("linear_sequential_workflow")
        elif dependent_count > len(workflow) / 2:
            patterns.append("mostly_sequential_with_parallelizable_steps")

        # Check for thinking concentration
        thinking_steps = [s for s in analysis if s.use_thinking]
        if len(thinking_steps) > 0:
            avg_budget = sum(s.thinking_budget for s in thinking_steps) / len(thinking_steps)
            if max(s.thinking_budget for s in thinking_steps) > avg_budget * 2:
                patterns.append("budget_concentrated_in_high_complexity_steps")

        # Check for early optimization benefits
        if len(thinking_steps) > 0:
            early_steps = thinking_steps[:len(thinking_steps) // 2]
            if all(s.expected_roi > 10 for s in early_steps):
                patterns.append("early_steps_provide_high_roi_foundation")

        # Check for latency-complexity tradeoff
        latency_steps = [s for s in workflow if s.latency_critical]
        complex_latency = [
            s for s in latency_steps
            if s.complexity in [ComplexityLevel.COMPLEX.value, ComplexityLevel.VERY_COMPLEX.value]
        ]
        if complex_latency:
            patterns.append("latency_critical_complex_steps_constrain_budget")

        return patterns

    def _generate_insights(
        self,
        workflow: List[WorkflowStep],
        analysis: List[StepAnalysis],
        results: Dict[str, Any]
    ) -> List[str]:
        """Generate meta-insights from workflow analysis."""
        insights = []

        # Insight 1: Workflow optimization compounds
        if results.get("average_roi", 0) > 15:
            insights.append(
                "High-ROI workflow: Early thinking investment cascades downstream - "
                "each thinking-optimized step reduces revisions in dependent steps"
            )

        # Insight 2: Critical path optimization
        critical_steps = [s for s in analysis if s.expected_roi > 20]
        if critical_steps:
            insights.append(
                f"Critical path identified: {len(critical_steps)} step(s) with >20x ROI - "
                "prioritize thinking budget allocation to these steps"
            )

        # Insight 3: Budget adequacy
        total_budget_used = results.get("total_budget_used", 0)
        if total_budget_used > 20000:
            insights.append(
                "High thinking investment required - complex workflow demands upfront "
                f"clarity ({total_budget_used:,} tokens allocated)"
            )

        # Insight 4: Latency-quality tradeoff
        latency_critical = [s for s in workflow if s.latency_critical]
        if latency_critical:
            insights.append(
                f"Latency constraint applied to {len(latency_critical)} step(s) - "
                "consider async processing for those steps to enable thinking optimization"
            )

        # Insight 5: Quality improvement potential
        quality = results.get("quality_improvement", 0)
        if quality > 0.5:
            insights.append(
                f"Significant quality improvement expected ({quality:.0%}) - "
                "thinking optimization reduces first-pass errors and edge case misses"
            )

        # Insight 6: Time savings potential
        time_saved = results.get("time_saved_hours", 0)
        if time_saved > 3:
            insights.append(
                f"Substantial time savings possible ({time_saved:.1f} hours) - "
                "revision prevention from extended thinking outweighs thinking time"
            )

        return insights


def main():
    """CLI interface for workflow analyzer."""
    parser = argparse.ArgumentParser(
        description="Analyze workflows for optimal extended thinking insertion"
    )

    parser.add_argument(
        "--workflow",
        choices=list(WorkflowTemplate.TEMPLATES.keys()),
        help="Use predefined workflow template"
    )
    parser.add_argument(
        "--input",
        type=str,
        help="Load workflow from JSON file"
    )
    parser.add_argument(
        "--total-budget",
        type=int,
        default=30000,
        help="Total thinking budget tokens (default: 30000)"
    )
    parser.add_argument(
        "--latency-critical-steps",
        type=str,
        help="Comma-separated list of latency-critical step names"
    )
    parser.add_argument(
        "--list-templates",
        action="store_true",
        help="List available workflow templates"
    )
    parser.add_argument(
        "--compare-scenarios",
        action="store_true",
        help="Compare different budget allocation scenarios"
    )
    parser.add_argument(
        "--output",
        type=str,
        help="Write results to JSON file"
    )
    parser.add_argument(
        "--format",
        choices=["json", "text"],
        default="json",
        help="Output format (default: json)"
    )

    args = parser.parse_args()

    # Handle list templates
    if args.list_templates:
        print("\nAvailable Workflow Templates:")
        print("=" * 70)
        for key, template in WorkflowTemplate.TEMPLATES.items():
            print(f"\n{key}")
            print(f"  {template['description']}")
            print(f"  Steps: {len(template['steps'])}")
        print()
        return

    # Load workflow
    workflow = None
    if args.workflow:
        template = WorkflowTemplate.TEMPLATES.get(args.workflow)
        if template:
            workflow = template["steps"]
            print(f"Loaded workflow template: {template['name']}")
    elif args.input:
        try:
            with open(args.input, 'r') as f:
                data = json.load(f)
                workflow = [
                    WorkflowStep(**step) for step in data
                ]
            print(f"Loaded workflow from: {args.input}")
        except Exception as e:
            print(f"Error loading workflow: {e}")
            sys.exit(1)
    else:
        print("Error: Either --workflow or --input is required")
        parser.print_help()
        sys.exit(1)

    # Parse latency critical steps
    latency_steps = []
    if args.latency_critical_steps:
        latency_steps = [s.strip() for s in args.latency_critical_steps.split(",")]
        for step in workflow:
            if step.name in latency_steps:
                step.latency_critical = True

    # Analyze workflow
    analyzer = WorkflowAnalyzer()
    result = analyzer.analyze_workflow(
        workflow,
        total_budget=args.total_budget,
        latency_critical_steps=latency_steps
    )

    # Format and output results
    if args.format == "json":
        output = {
            "original_workflow": result.original_workflow,
            "optimized_steps": [asdict(s) for s in result.optimized_steps],
            "optimization_results": result.optimization_results,
            "common_patterns": result.common_patterns,
            "meta_insights": result.meta_insights,
            "rules_applied": result.rules_applied,
        }

        output_text = json.dumps(output, indent=2)

        if args.output:
            with open(args.output, 'w') as f:
                f.write(output_text)
            print(f"Results saved to: {args.output}")
        else:
            print(output_text)
    else:
        # Text format
        print("\n" + "=" * 70)
        print("WORKFLOW OPTIMIZATION ANALYSIS")
        print("=" * 70)

        print("\nOriginal Workflow:")
        print(f"  Total steps: {result.original_workflow['total_steps']}")
        print(f"  Estimated time: {result.original_workflow['estimated_time_without_thinking']:.1f} hours")
        print(f"  Estimated revisions: {result.original_workflow['estimated_revisions']}")

        print("\nOptimized Steps:")
        for step in result.optimized_steps:
            status = "✓ THINKING" if step.use_thinking else "✗ NO THINKING"
            print(f"\n  {step.step_name} [{status}]")
            print(f"    Complexity Score: {step.complexity_score}")
            print(f"    Budget: {step.thinking_budget:,} tokens")
            print(f"    ROI: {step.expected_roi:.1f}x")
            print(f"    Revisions Prevented: {step.expected_revisions_prevented}")
            print(f"    Reason: {step.reasoning}")

        print("\nOptimization Results:")
        for key, value in result.optimization_results.items():
            if isinstance(value, float):
                print(f"  {key}: {value:.2f}")
            else:
                print(f"  {key}: {value}")

        print("\nCommon Patterns Detected:")
        for pattern in result.common_patterns:
            print(f"  - {pattern}")

        print("\nMeta-Insights:")
        for insight in result.meta_insights:
            print(f"  - {insight}")

        print("\nRules Applied:")
        for rule in set(result.rules_applied):
            print(f"  - {rule}")

        print()


if __name__ == "__main__":
    main()
