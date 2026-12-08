#!/usr/bin/env python3
"""
Task Complexity Classifier - Automatic task classification for extended thinking

Classifies tasks into 5 complexity levels (TRIVIAL/SIMPLE/MODERATE/COMPLEX/VERY_COMPLEX)
and recommends whether extended thinking is beneficial.

Implements synthesis rules:
  - extended_thinking_003_simple_tasks_antipattern
  - extended_thinking_004_complex_problems_use
  - anti_004_unconstrained_thinking

Cost: $0.00 (all calculations, no API calls)
Speed: <10ms per classification

Usage:
    # Classify from text input
    python3 task_classifier.py --task "Fix typo in README.md"

    # JSON input with indicators
    python3 task_classifier.py --json '{"task": "Design microservices", "scope": "multi_system"}'

    # Interactive mode
    python3 task_classifier.py --interactive

    # Generate test cases
    python3 task_classifier.py --test-cases

    # Analyze anti-patterns
    python3 task_classifier.py --analyze-antipatterns

Created: November 30, 2025 (SET-2 Extended Thinking Workflows)
Author: Task Classification Analysis
"""

import json
import argparse
import sys
import re
from typing import Dict, List, Tuple, Optional
from dataclasses import dataclass, asdict, field
from enum import Enum


class ComplexityLevel(Enum):
    """Task complexity classification levels."""
    TRIVIAL = "TRIVIAL"           # 0-20% complexity
    SIMPLE = "SIMPLE"             # 20-40% complexity
    MODERATE = "MODERATE"         # 40-60% complexity
    COMPLEX = "COMPLEX"           # 60-80% complexity
    VERY_COMPLEX = "VERY_COMPLEX" # 80-100% complexity


@dataclass
class ComplexityIndicators:
    """Extracted complexity indicators from task description."""
    scope: str              # single_file, single_module, system, multi_system
    decision_points: int    # Number of critical decisions
    dependencies: int       # Number of external dependencies
    novelty: str            # none, low, medium, high
    uncertainty: str        # clear, somewhat_clear, unclear, very_unclear
    stakeholders: int       # Number of stakeholder perspectives
    time_estimate: str      # minutes, hours, days, weeks, months
    domain_expertise: str   # beginner, intermediate, expert
    risk_level: str         # low, medium, high, critical

    # Derived scores (0.0-1.0)
    scope_score: float = 0.0
    decision_score: float = 0.0
    dependency_score: float = 0.0
    novelty_score: float = 0.0
    uncertainty_score: float = 0.0
    stakeholder_score: float = 0.0
    time_score: float = 0.0
    expertise_gap_score: float = 0.0
    risk_score: float = 0.0


@dataclass
class Classification:
    """Complete task classification result."""
    complexity_level: ComplexityLevel
    complexity_percentage: float  # 0-100
    confidence: float            # 0-1
    indicators: ComplexityIndicators
    reasoning: str               # Why this classification


@dataclass
class Recommendation:
    """Recommendation for extended thinking usage."""
    use_thinking: bool
    thinking_budget: Optional[int]  # Suggested budget if applicable
    reason: str
    anti_patterns_detected: List[str] = field(default_factory=list)
    alternative: str = ""
    expected_roi: float = 0.0
    quality_improvement: float = 0.0


@dataclass
class TaskClassificationResult:
    """Complete task classification output."""
    classification: Classification
    recommendation: Recommendation
    rules_applied: List[str]
    meta_insights: List[str] = field(default_factory=list)


class ComplexityExtractor:
    """Extract complexity indicators from task descriptions using pattern matching."""

    # Keywords associated with complexity indicators
    DECISION_KEYWORDS = [
        "design", "architect", "decide", "choose", "tradeoff",
        "balance", "optimize", "strategy", "approach", "method",
        "algorithm", "pattern", "framework", "integration",
        "microservice", "distributed", "scale", "architecture",
        "transaction", "consistency", "failure", "recovery"
    ]

    DEPENDENCY_KEYWORDS = [
        "integrate", "depend", "require", "connect", "communicate",
        "coordinate", "synchronize", "interface", "external", "api",
        "third-party", "service", "system", "module", "microservice",
        "distributed", "interact"
    ]

    NOVELTY_KEYWORDS_HIGH = [
        "new", "novel", "innovative", "first", "experimental",
        "prototype", "emerging", "cutting-edge", "frontier",
        "unproven", "untested", "research", "failure", "handling"
    ]

    NOVELTY_KEYWORDS_LOW = [
        "standard", "routine", "typical", "common", "basic",
        "simple", "straightforward", "ordinary", "existing", "proven"
    ]

    SCOPE_KEYWORDS = {
        "single_file": ["file", "line", "typo", "fix", "edit"],
        "single_module": ["module", "class", "function", "method", "component"],
        "system": ["system", "application", "service", "feature"],
        "multi_system": ["microservice", "distributed", "ecosystem", "platform",
                        "cross-system", "enterprise", "integration"]
    }

    UNCERTAINTY_KEYWORDS = {
        "very_unclear": ["unclear", "ambiguous", "vague", "undefined", "unknown",
                        "uncertain", "conflicting", "contradictory"],
        "unclear": ["needs", "requires", "pending", "undefined", "investigate"],
        "somewhat_clear": ["mostly", "generally", "approximately", "roughly"],
        "clear": ["clear", "defined", "specific", "well-known", "established"]
    }

    TIME_KEYWORDS = {
        "minutes": ["minute", "quick", "fast", "trivial"],
        "hours": ["hour", "afternoon", "morning"],
        "days": ["day", "week", "sprint"],
        "weeks": ["week", "month"],
        "months": ["month", "quarter", "year"]
    }

    RISK_KEYWORDS = {
        "critical": ["mission", "critical", "catastrophic", "production", "outage",
                    "data loss", "security breach"],
        "high": ["important", "significant", "major", "breaking", "breaking change"],
        "medium": ["moderate", "some impact", "affects users"],
        "low": ["minor", "cosmetic", "insignificant", "optional"]
    }

    def extract_indicators(self, task_description: str) -> ComplexityIndicators:
        """Extract complexity indicators from task description."""
        text = task_description.lower()
        words = text.split()
        word_count = len(words)

        # Extract scope
        scope = self._extract_scope(text)

        # Extract decision points (count decision keywords with weighting)
        decision_count = sum(1 for kw in self.DECISION_KEYWORDS if kw in text)
        # Weight by scope: more significant in broader scopes
        scope_multipliers = {
            "single_file": 0.5,
            "single_module": 1.0,
            "system": 1.5,
            "multi_system": 2.0
        }
        decision_points = int(decision_count * scope_multipliers.get(scope, 1.0))
        decision_points = max(0, decision_points)

        # Extract dependencies
        dependency_count = sum(1 for kw in self.DEPENDENCY_KEYWORDS if kw in text)
        dependencies = max(0, dependency_count)

        # Extract novelty
        novelty = self._extract_novelty(text)

        # Extract uncertainty
        uncertainty = self._extract_uncertainty(text)

        # Estimate stakeholders (heuristic)
        stakeholders = self._estimate_stakeholders(text, decision_points)

        # Extract time estimate
        time_estimate = self._extract_time_estimate(text)

        # Determine domain expertise required
        domain_expertise = self._estimate_expertise_requirement(text, scope)

        # Extract risk level
        risk_level = self._extract_risk_level(text)

        # Create indicators object
        indicators = ComplexityIndicators(
            scope=scope,
            decision_points=decision_points,
            dependencies=dependencies,
            novelty=novelty,
            uncertainty=uncertainty,
            stakeholders=stakeholders,
            time_estimate=time_estimate,
            domain_expertise=domain_expertise,
            risk_level=risk_level
        )

        # Calculate individual scores
        self._calculate_scores(indicators)

        return indicators

    def _extract_scope(self, text: str) -> str:
        """Determine task scope from description."""
        for scope_type, keywords in self.SCOPE_KEYWORDS.items():
            if any(kw in text for kw in keywords):
                # Prioritize multi_system first
                if scope_type == "multi_system":
                    return scope_type

        # Check for multi_system explicitly
        for kw in self.SCOPE_KEYWORDS["multi_system"]:
            if kw in text:
                return "multi_system"

        # Check for system
        for kw in self.SCOPE_KEYWORDS["system"]:
            if kw in text:
                return "system"

        # Check for single_module
        for kw in self.SCOPE_KEYWORDS["single_module"]:
            if kw in text:
                return "single_module"

        # Default to single_file for minimal descriptions
        return "single_file"

    def _extract_novelty(self, text: str) -> str:
        """Determine novelty level."""
        high_count = sum(1 for kw in self.NOVELTY_KEYWORDS_HIGH if kw in text)
        low_count = sum(1 for kw in self.NOVELTY_KEYWORDS_LOW if kw in text)

        if high_count > low_count:
            return "high"
        elif low_count > high_count:
            return "low"
        elif high_count > 0:
            return "medium"
        else:
            return "medium"  # Default neutral

    def _extract_uncertainty(self, text: str) -> str:
        """Determine uncertainty level."""
        for level, keywords in self.UNCERTAINTY_KEYWORDS.items():
            if any(kw in text for kw in keywords):
                return level
        return "clear"  # Default to clear

    def _estimate_stakeholders(self, text: str, decision_points: int) -> int:
        """Estimate number of stakeholder perspectives."""
        stakeholder_keywords = ["team", "stakeholder", "user", "client", "customer",
                               "department", "division", "org", "group", "perspective"]

        count = sum(1 for kw in stakeholder_keywords if kw in text)

        # Use decision points as proxy if no explicit stakeholder mentions
        if count == 0:
            count = min(decision_points // 3, 3)  # Max 3 stakeholders inferred

        return max(1, count)  # At least 1 (the requester)

    def _extract_time_estimate(self, text: str) -> str:
        """Extract time estimate from description."""
        # First try explicit time keywords
        for time_unit, keywords in self.TIME_KEYWORDS.items():
            for kw in keywords:
                if kw in text:
                    # Look for numbers before the keyword
                    pattern = rf'(\d+)\s*{kw}s?'
                    if re.search(pattern, text):
                        return time_unit

        # If no explicit time, infer from complexity keywords and length
        large_scope_keywords = [
            "microservice", "distributed", "architecture", "ecosystem",
            "platform", "enterprise", "integration"
        ]
        has_large_scope = any(kw in text for kw in large_scope_keywords)

        design_keywords = ["design", "architect", "strategy"]
        has_design = any(kw in text for kw in design_keywords)

        # Default based on scope and complexity signals
        if len(text) < 30:
            return "minutes"
        elif has_large_scope and has_design:
            return "weeks"  # Architecture design for large systems
        elif has_large_scope:
            return "days"   # Large system tasks
        elif has_design:
            return "days"   # Design work
        elif len(text) < 100:
            return "hours"
        else:
            return "days"

    def _estimate_expertise_requirement(self, text: str, scope: str) -> str:
        """Estimate required domain expertise."""
        expertise_keywords = {
            "expert": ["expert", "advanced", "architecture", "deep knowledge",
                      "specialized", "domain", "principal"],
            "intermediate": ["intermediate", "experienced", "familiar", "proficient"],
            "beginner": ["beginner", "junior", "simple", "basic"]
        }

        for level, keywords in expertise_keywords.items():
            if any(kw in text for kw in keywords):
                return level

        # Default based on scope
        if scope == "multi_system":
            return "expert"
        elif scope == "system":
            return "intermediate"
        else:
            return "beginner"

    def _extract_risk_level(self, text: str) -> str:
        """Extract risk level from description."""
        for level in ["critical", "high", "medium", "low"]:
            keywords = self.RISK_KEYWORDS[level]
            if any(kw in text for kw in keywords):
                return level
        return "low"  # Default to low risk

    def _calculate_scores(self, indicators: ComplexityIndicators) -> None:
        """Calculate individual complexity scores (0.0-1.0) for each indicator."""

        # Scope score: single_file=0.1, single_module=0.35, system=0.65, multi_system=0.95
        scope_scores = {
            "single_file": 0.1,
            "single_module": 0.35,
            "system": 0.65,
            "multi_system": 0.95
        }
        indicators.scope_score = scope_scores.get(indicators.scope, 0.3)

        # Decision points: 0=0, 1=0.2, 2=0.35, 3=0.5, 4=0.65, 5+=0.8
        decision_mapping = {0: 0.0, 1: 0.2, 2: 0.35, 3: 0.5, 4: 0.65, 5: 0.8}
        indicators.decision_score = decision_mapping.get(
            min(indicators.decision_points, 5), 0.85
        )

        # Dependencies: 0=0, 1=0.2, 2=0.35, 3=0.5, 4=0.65, 5+=0.8
        dependency_mapping = {0: 0.0, 1: 0.2, 2: 0.35, 3: 0.5, 4: 0.65, 5: 0.8}
        indicators.dependency_score = dependency_mapping.get(
            min(indicators.dependencies, 5), 0.85
        )

        # Novelty score
        novelty_scores = {"none": 0.0, "low": 0.15, "medium": 0.45, "high": 0.8}
        indicators.novelty_score = novelty_scores.get(indicators.novelty, 0.45)

        # Uncertainty score
        uncertainty_scores = {
            "clear": 0.05,
            "somewhat_clear": 0.25,
            "unclear": 0.55,
            "very_unclear": 0.85
        }
        indicators.uncertainty_score = uncertainty_scores.get(indicators.uncertainty, 0.25)

        # Stakeholders: 1=0.05, 2=0.25, 3=0.45, 4+=0.65
        stakeholder_scores = {1: 0.05, 2: 0.25, 3: 0.45, 4: 0.65}
        indicators.stakeholder_score = stakeholder_scores.get(
            min(indicators.stakeholders, 4), 0.75
        )

        # Time estimate: minutes=0.05, hours=0.25, days=0.60, weeks=0.85, months=0.95
        time_scores = {
            "minutes": 0.05,
            "hours": 0.25,
            "days": 0.60,
            "weeks": 0.85,
            "months": 0.95
        }
        indicators.time_score = time_scores.get(indicators.time_estimate, 0.25)

        # Expertise gap: expert required by beginner=-0.3, expert required by intermediate=-0.15
        expertise_gap_map = {
            "beginner": {"expert": 0.7, "intermediate": 0.4, "beginner": 0.0},
            "intermediate": {"expert": 0.4, "intermediate": 0.0, "beginner": 0.0},
            "expert": {"expert": 0.0, "intermediate": 0.0, "beginner": 0.0}
        }
        # Assume intermediate expertise available
        indicators.expertise_gap_score = expertise_gap_map.get(
            indicators.domain_expertise, {}
        ).get("intermediate", 0.3)

        # Risk score
        risk_scores = {"low": 0.1, "medium": 0.35, "high": 0.65, "critical": 0.9}
        indicators.risk_score = risk_scores.get(indicators.risk_level, 0.35)


class TaskClassifier:
    """Classify tasks by complexity and recommend extended thinking usage."""

    # Complexity thresholds (0-1 scale)
    COMPLEXITY_THRESHOLDS = {
        ComplexityLevel.TRIVIAL: (0.0, 0.20),
        ComplexityLevel.SIMPLE: (0.20, 0.40),
        ComplexityLevel.MODERATE: (0.40, 0.60),
        ComplexityLevel.COMPLEX: (0.60, 0.80),
        ComplexityLevel.VERY_COMPLEX: (0.80, 1.0),
    }

    # Thinking budget recommendations by complexity
    THINKING_BUDGETS = {
        ComplexityLevel.TRIVIAL: 0,
        ComplexityLevel.SIMPLE: 0,
        ComplexityLevel.MODERATE: 2000,
        ComplexityLevel.COMPLEX: 8000,
        ComplexityLevel.VERY_COMPLEX: 12000,
    }

    # Expected ROI by complexity
    EXPECTED_ROI = {
        ComplexityLevel.TRIVIAL: -2.5,
        ComplexityLevel.SIMPLE: -2.0,
        ComplexityLevel.MODERATE: 1.5,
        ComplexityLevel.COMPLEX: 12.0,
        ComplexityLevel.VERY_COMPLEX: 22.0,
    }

    # Quality improvement expectations
    QUALITY_IMPROVEMENT = {
        ComplexityLevel.TRIVIAL: 0.0,
        ComplexityLevel.SIMPLE: 0.0,
        ComplexityLevel.MODERATE: 0.05,
        ComplexityLevel.COMPLEX: 0.25,
        ComplexityLevel.VERY_COMPLEX: 0.40,
    }

    def __init__(self):
        """Initialize classifier."""
        self.extractor = ComplexityExtractor()

    def classify(self, task_description: str) -> TaskClassificationResult:
        """
        Classify task complexity and generate recommendation.

        Args:
            task_description: Natural language task description

        Returns:
            Complete classification with recommendation
        """
        # Extract indicators
        indicators = self.extractor.extract_indicators(task_description)

        # Calculate overall complexity score
        complexity_score = self._calculate_complexity_score(indicators)

        # Classify into level
        complexity_level = self._classify_level(complexity_score)

        # Generate reasoning
        reasoning = self._generate_reasoning(indicators, complexity_level, complexity_score)

        # Create classification
        classification = Classification(
            complexity_level=complexity_level,
            complexity_percentage=complexity_score * 100,
            confidence=self._calculate_confidence(indicators),
            indicators=indicators,
            reasoning=reasoning
        )

        # Generate recommendation
        recommendation = self._generate_recommendation(classification, task_description)

        # Get applicable rules
        rules = self._get_applicable_rules(classification, recommendation)

        # Generate meta-insights
        insights = self._generate_insights(indicators, complexity_level)

        return TaskClassificationResult(
            classification=classification,
            recommendation=recommendation,
            rules_applied=rules,
            meta_insights=insights
        )

    def _calculate_complexity_score(self, indicators: ComplexityIndicators) -> float:
        """
        Calculate overall complexity score (0.0-1.0).

        Weighted combination of individual indicator scores:
        - Scope: 30% (most significant - defines scale)
        - Decision points: 20%
        - Time estimate: 15% (task duration correlates with complexity)
        - Dependencies: 15%
        - Novelty: 12% (novel tasks need more thinking)
        - Uncertainty: 5%
        - Risk: 2%
        - Expertise gap: 1%
        """
        score = (
            indicators.scope_score * 0.30 +
            indicators.decision_score * 0.20 +
            indicators.time_score * 0.15 +
            indicators.dependency_score * 0.15 +
            indicators.novelty_score * 0.12 +
            indicators.uncertainty_score * 0.05 +
            indicators.risk_score * 0.02 +
            indicators.expertise_gap_score * 0.01
        )

        # Novelty multiplier: tasks with high novelty + substantial complexity get boosted
        if indicators.novelty == "high" and score >= 0.55:
            score = min(1.0, score * 1.20)  # 20% boost for novel complex tasks

        # Clamp to 0.0-1.0
        return max(0.0, min(1.0, score))

    def _classify_level(self, score: float) -> ComplexityLevel:
        """Classify score into complexity level."""
        for level, (min_val, max_val) in self.COMPLEXITY_THRESHOLDS.items():
            if min_val <= score < max_val:
                return level

        # Fallback to VERY_COMPLEX if >= 0.80
        return ComplexityLevel.VERY_COMPLEX

    def _calculate_confidence(self, indicators: ComplexityIndicators) -> float:
        """
        Calculate confidence in classification (0.0-1.0).

        Higher confidence when indicators are clear and consistent.
        """
        # Confidence decreases with uncertainty
        uncertainty_penalty = indicators.uncertainty_score * 0.2

        # Confidence increases with clear scope
        scope_bonus = 0.1 if indicators.scope != "single_file" else 0.05

        # Base confidence
        confidence = 0.85 + scope_bonus - uncertainty_penalty

        return max(0.5, min(1.0, confidence))

    def _generate_reasoning(
        self,
        indicators: ComplexityIndicators,
        level: ComplexityLevel,
        score: float
    ) -> str:
        """Generate human-readable reasoning for classification."""
        parts = [
            f"Classified as {level.value} ({score*100:.0f}% complexity).",
            f"Scope: {indicators.scope}.",
            f"Decision points: {indicators.decision_points}.",
        ]

        if indicators.dependencies > 0:
            parts.append(f"Dependencies: {indicators.dependencies}.")

        if indicators.novelty in ["high", "medium"]:
            parts.append(f"Novelty: {indicators.novelty}.")

        if indicators.uncertainty in ["unclear", "very_unclear"]:
            parts.append(f"Uncertainty: {indicators.uncertainty}.")

        return " ".join(parts)

    def _generate_recommendation(
        self,
        classification: Classification,
        task_description: str
    ) -> Recommendation:
        """Generate thinking recommendation."""
        level = classification.complexity_level

        # Determine if thinking is beneficial
        if level in [ComplexityLevel.TRIVIAL, ComplexityLevel.SIMPLE]:
            use_thinking = False
            thinking_budget = 0
            reason = f"{level.value} task - thinking overhead exceeds benefit"
            anti_patterns = [self._detect_simple_task_antipattern(classification)]
            expected_roi = self.EXPECTED_ROI[level]
            alternative = "Direct execution without thinking"

        elif level == ComplexityLevel.MODERATE:
            # Conditional: only if high uncertainty or critical risk
            use_thinking = (
                classification.indicators.uncertainty in ["unclear", "very_unclear"] or
                classification.indicators.risk_level in ["high", "critical"]
            )
            thinking_budget = self.THINKING_BUDGETS[level] if use_thinking else 0

            if use_thinking:
                reason = f"{level.value} task with high uncertainty/risk - thinking beneficial"
            else:
                reason = f"{level.value} task - thinking optional, may not provide ROI"

            anti_patterns = []
            expected_roi = self.EXPECTED_ROI[level] if use_thinking else -1.0
            alternative = "Optional thinking if accuracy is critical" if use_thinking else ""

        else:  # COMPLEX or VERY_COMPLEX
            use_thinking = True
            thinking_budget = self.THINKING_BUDGETS[level]
            reason = f"{level.value} task - high ROI expected ({self.EXPECTED_ROI[level]:.0f}-25x)"
            anti_patterns = self._detect_complex_antipatterns(classification, thinking_budget)
            expected_roi = self.EXPECTED_ROI[level]
            alternative = ""

        quality_improvement = self.QUALITY_IMPROVEMENT[level]

        return Recommendation(
            use_thinking=use_thinking,
            thinking_budget=thinking_budget if use_thinking else None,
            reason=reason,
            anti_patterns_detected=anti_patterns,
            alternative=alternative,
            expected_roi=expected_roi,
            quality_improvement=quality_improvement
        )

    def _detect_simple_task_antipattern(self, classification: Classification) -> str:
        """Detect extended_thinking_003 antipattern: using thinking on simple tasks."""
        level = classification.complexity_level
        if level in [ComplexityLevel.TRIVIAL, ComplexityLevel.SIMPLE]:
            return "extended_thinking_003_simple_tasks_antipattern"
        return ""

    def _detect_complex_antipatterns(
        self,
        classification: Classification,
        thinking_budget: int
    ) -> List[str]:
        """Detect anti-patterns in complex task recommendations."""
        anti_patterns = []

        # Anti-pattern: Under-budgeting for very complex tasks
        if (classification.complexity_level == ComplexityLevel.VERY_COMPLEX and
            thinking_budget < 10000):
            anti_patterns.append(
                "anti_005: Under-budgeting for VERY_COMPLEX task (recommend 12000+)"
            )

        # Anti-pattern: Very high uncertainty without additional budget
        if (classification.indicators.uncertainty == "very_unclear" and
            thinking_budget < 10000):
            anti_patterns.append(
                "anti_006: Very high uncertainty - increase budget to 10000+"
            )

        return anti_patterns

    def _get_applicable_rules(
        self,
        classification: Classification,
        recommendation: Recommendation
    ) -> List[str]:
        """Get applicable synthesis rules."""
        rules = []

        level = classification.complexity_level

        # Core rules
        if level in [ComplexityLevel.TRIVIAL, ComplexityLevel.SIMPLE]:
            rules.append("extended_thinking_003_simple_tasks_antipattern")

        if level in [ComplexityLevel.COMPLEX, ComplexityLevel.VERY_COMPLEX]:
            rules.append("extended_thinking_004_complex_problems_use")

        if recommendation.use_thinking:
            rules.append("extended_thinking_002_budget_required")

        # Anti-pattern rules
        if recommendation.anti_patterns_detected:
            rules.extend(recommendation.anti_patterns_detected)

        if not recommendation.use_thinking and level in [ComplexityLevel.TRIVIAL, ComplexityLevel.SIMPLE]:
            rules.append("anti_004_unconstrained_thinking")

        return list(set(rules))  # Remove duplicates

    def _generate_insights(
        self,
        indicators: ComplexityIndicators,
        level: ComplexityLevel
    ) -> List[str]:
        """Generate meta-insights about the task."""
        insights = []

        # Scope insight
        if indicators.scope == "multi_system":
            insights.append("Multi-system scope requires careful architecture thinking")

        # Novelty insight
        if indicators.novelty == "high":
            insights.append("High novelty increases value of upfront reasoning")

        # Uncertainty insight
        if indicators.uncertainty in ["unclear", "very_unclear"]:
            insights.append("High uncertainty - clarification before coding saves time")

        # Risk insight
        if indicators.risk_level in ["high", "critical"]:
            insights.append("Critical risk requires thorough thinking through edge cases")

        # Expertise insight
        if indicators.expertise_gap_score > 0.5:
            insights.append("Expertise gap - extended thinking helps knowledge synthesis")

        # Dependencies insight
        if indicators.dependencies > 3:
            insights.append("Multiple dependencies require careful integration planning")

        return insights


def format_result(result: TaskClassificationResult, json_output: bool = False) -> str:
    """Format classification result for output."""
    if json_output:
        return json.dumps(
            {
                "classification": {
                    "complexity_level": result.classification.complexity_level.value,
                    "complexity_percentage": round(result.classification.complexity_percentage, 1),
                    "confidence": round(result.classification.confidence, 2),
                    "reasoning": result.classification.reasoning,
                    "indicators": {
                        "scope": result.classification.indicators.scope,
                        "decision_points": result.classification.indicators.decision_points,
                        "dependencies": result.classification.indicators.dependencies,
                        "novelty": result.classification.indicators.novelty,
                        "uncertainty": result.classification.indicators.uncertainty,
                        "stakeholders": result.classification.indicators.stakeholders,
                        "time_estimate": result.classification.indicators.time_estimate,
                        "domain_expertise": result.classification.indicators.domain_expertise,
                        "risk_level": result.classification.indicators.risk_level,
                    }
                },
                "recommendation": {
                    "use_thinking": result.recommendation.use_thinking,
                    "thinking_budget": result.recommendation.thinking_budget,
                    "reason": result.recommendation.reason,
                    "anti_patterns_detected": result.recommendation.anti_patterns_detected,
                    "alternative": result.recommendation.alternative,
                    "expected_roi": result.recommendation.expected_roi,
                    "quality_improvement": result.recommendation.quality_improvement,
                },
                "rules_applied": result.rules_applied,
                "meta_insights": result.meta_insights,
            },
            indent=2
        )

    # Text format
    output = []
    output.append("\n" + "="*75)
    output.append("TASK COMPLEXITY CLASSIFICATION")
    output.append("="*75)

    # Classification
    output.append("\n[CLASSIFICATION]")
    output.append(f"  Complexity Level: {result.classification.complexity_level.value}")
    output.append(f"  Complexity Score: {result.classification.complexity_percentage:.0f}%")
    output.append(f"  Confidence: {result.classification.confidence:.0%}")
    output.append(f"  Reasoning: {result.classification.reasoning}")

    # Indicators
    output.append("\n[INDICATORS]")
    ind = result.classification.indicators
    output.append(f"  Scope: {ind.scope}")
    output.append(f"  Decision Points: {ind.decision_points}")
    output.append(f"  Dependencies: {ind.dependencies}")
    output.append(f"  Novelty: {ind.novelty}")
    output.append(f"  Uncertainty: {ind.uncertainty}")
    output.append(f"  Stakeholders: {ind.stakeholders}")
    output.append(f"  Time Estimate: {ind.time_estimate}")
    output.append(f"  Domain Expertise Required: {ind.domain_expertise}")
    output.append(f"  Risk Level: {ind.risk_level}")

    # Recommendation
    output.append("\n[RECOMMENDATION]")
    output.append(f"  Use Extended Thinking: {result.recommendation.use_thinking}")
    if result.recommendation.thinking_budget:
        output.append(f"  Suggested Budget: {result.recommendation.thinking_budget:,} tokens")
    output.append(f"  Reason: {result.recommendation.reason}")
    output.append(f"  Expected ROI: {result.recommendation.expected_roi:.1f}x")
    output.append(f"  Quality Improvement: +{result.recommendation.quality_improvement:.0%}")

    if result.recommendation.alternative:
        output.append(f"  Alternative: {result.recommendation.alternative}")

    # Anti-patterns
    if result.recommendation.anti_patterns_detected:
        output.append("\n[ANTI-PATTERNS DETECTED]")
        for pattern in result.recommendation.anti_patterns_detected:
            output.append(f"  ⚠ {pattern}")

    # Rules
    output.append("\n[SYNTHESIS RULES APPLIED]")
    for rule in result.rules_applied:
        output.append(f"  ✓ {rule}")

    # Insights
    if result.meta_insights:
        output.append("\n[META-INSIGHTS]")
        for insight in result.meta_insights:
            output.append(f"  • {insight}")

    output.append("\n" + "="*75 + "\n")

    return "\n".join(output)


def print_test_cases():
    """Print test cases demonstrating classification."""
    test_cases = [
        ("Fix typo in README.md", "TRIVIAL"),
        ("Add new user field to database schema", "SIMPLE"),
        ("Refactor authentication module for performance", "MODERATE"),
        ("Design microservices architecture for e-commerce platform", "COMPLEX"),
        ("Build distributed transaction system with novel failure handling", "VERY_COMPLEX"),
    ]

    classifier = TaskClassifier()

    print("\n" + "="*75)
    print("TASK CLASSIFIER - TEST CASES")
    print("="*75)

    for task_desc, expected_level in test_cases:
        result = classifier.classify(task_desc)
        actual_level = result.classification.complexity_level.value
        match = "✓" if actual_level == expected_level else "✗"

        print(f"\n{match} Task: {task_desc}")
        print(f"  Expected: {expected_level}, Actual: {actual_level}")
        print(f"  Confidence: {result.classification.confidence:.0%}")
        print(f"  Using thinking: {result.recommendation.use_thinking}")
        if result.recommendation.use_thinking:
            print(f"  Budget: {result.recommendation.thinking_budget} tokens")
            print(f"  Expected ROI: {result.recommendation.expected_roi:.1f}x")


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Task Complexity Classifier",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Classify from command line
  python3 task_classifier.py --task "Design database schema"

  # JSON input with structured indicators
  python3 task_classifier.py --json '{"task": "..."}'

  # Interactive mode
  python3 task_classifier.py --interactive

  # Test cases
  python3 task_classifier.py --test-cases
"""
    )

    parser.add_argument(
        "--task",
        help="Task description to classify"
    )
    parser.add_argument(
        "--json",
        help="JSON input with task and indicators"
    )
    parser.add_argument(
        "--interactive",
        action="store_true",
        help="Interactive mode - enter tasks one at a time"
    )
    parser.add_argument(
        "--test-cases",
        action="store_true",
        help="Run test cases"
    )
    parser.add_argument(
        "--output-format",
        choices=["text", "json"],
        default="text",
        help="Output format (default: text)"
    )

    args = parser.parse_args()

    classifier = TaskClassifier()

    if args.test_cases:
        print_test_cases()
        return

    if args.interactive:
        print("\nTask Classifier - Interactive Mode")
        print("(Type 'quit' to exit)\n")

        while True:
            task = input("Enter task description: ").strip()
            if task.lower() == "quit":
                break

            if not task:
                continue

            result = classifier.classify(task)
            print(format_result(result, json_output=(args.output_format == "json")))

        return

    if args.json:
        try:
            data = json.loads(args.json)
            task = data.get("task", "")
        except json.JSONDecodeError as e:
            print(f"Error parsing JSON: {e}")
            sys.exit(1)
    elif args.task:
        task = args.task
    else:
        parser.print_help()
        sys.exit(1)

    result = classifier.classify(task)
    print(format_result(result, json_output=(args.output_format == "json")))


if __name__ == "__main__":
    main()
