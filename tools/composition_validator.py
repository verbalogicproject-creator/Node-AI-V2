#!/usr/bin/env python3
"""
composition_validator.py - Agent Composition Validator

Validates agent architectures against PLAYBOOK-3 safety rules and best practices.
Part of SET-3 (Agent Development Patterns) toolkit.

Implements synthesis rules:
  - comp_001_tool_registry_structure: Core components validation
  - anti_001_infinite_tool_loops: Infinite loop prevention
  - anti_002_silent_tool_failures: Error handling validation
  - anti_003_no_caching_implementation: Caching requirements
  - anti_004_unconstrained_thinking: Thinking budget validation
  - anti_005_missing_session_management: Session management validation
  - constr_002_max_iterations_safety: Max iterations constraints
  - comp_003_three_layer_caching_strategy: Caching strategy validation
  - compat_005_agent_tool_definitions: Tool definition requirements
  - compat_001_tool_caching_with_multi_calls: Tool caching compatibility

Cost: $0.00 (all validations are local, no API calls)
Speed: <100ms per validation

Usage:
    # Validate architecture from JSON file
    python3 composition_validator.py --validate /path/to/architecture.json

    # Validate from CLI JSON
    python3 composition_validator.py --validate-cli '{"agent_name": "research", "tools": ["search"], ...}'

    # Interactive mode
    python3 composition_validator.py --interactive

    # Generate test architecture
    python3 composition_validator.py --test-architecture simple

    # Run comprehensive analysis
    python3 composition_validator.py --analyze /path/to/architecture.json --output report.json

Created: December 1, 2025 (SET-3 Agent Development)
Author: Agent Validation Analysis
"""

import json
import argparse
import sys
from typing import Dict, List, Any, Optional, Tuple
from dataclasses import dataclass, asdict, field
from enum import Enum
from pathlib import Path
import re


class ValidationStatus(Enum):
    """Validation result status."""
    PASSED = "passed"
    WARNING = "warning"
    FAILED = "failed"
    INFO = "info"


class Severity(Enum):
    """Severity levels for findings."""
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"


@dataclass
class ValidationResult:
    """Individual validation result."""
    check_id: str
    check_name: str
    status: ValidationStatus
    rule_id: str
    message: str
    severity: Severity
    details: Optional[Dict[str, Any]] = None
    recommendation: Optional[str] = None


@dataclass
class CoreComponentsResult:
    """Validation result for core components."""
    status: ValidationStatus
    total_components: int
    present_components: List[str]
    missing_components: List[str]
    rule: str = "comp_001_tool_registry_structure"


@dataclass
class SafetyCheckResult:
    """Single safety check result."""
    check_name: str
    status: ValidationStatus
    rule_id: str
    finding: str
    severity: Severity


@dataclass
class AntiPatternDetection:
    """Detected anti-pattern."""
    pattern_id: str
    pattern_name: str
    severity: Severity
    rule_id: str
    description: str
    location: Optional[str] = None
    evidence: Optional[List[str]] = None
    recommendation: Optional[str] = None


@dataclass
class CachingValidationResult:
    """Caching strategy validation result."""
    status: ValidationStatus
    implemented_layers: List[str]
    missing_layers: List[str]
    cache_configuration: Optional[Dict[str, Any]] = None
    estimated_savings_percent: float = 0.0
    rule_id: str = "comp_003_three_layer_caching_strategy"


@dataclass
class RecommendationItem:
    """Actionable recommendation."""
    priority: str  # high, medium, low
    category: str  # caching, error_handling, safety, performance, thinking
    message: str
    estimated_benefit: Optional[str] = None
    implementation_complexity: Optional[str] = None
    related_rules: List[str] = field(default_factory=list)


@dataclass
class ValidationReport:
    """Complete validation report."""
    validation_status: str  # passed, passed_with_warnings, failed
    compliance_score: float  # 0.0-1.0
    agent_name: Optional[str]
    core_components: CoreComponentsResult
    safety_checks: List[SafetyCheckResult]
    anti_patterns: List[AntiPatternDetection]
    caching_validation: CachingValidationResult
    recommendations: List[RecommendationItem]
    estimated_improvements: Dict[str, Any]
    rules_applied: List[str]
    summary: str


class CompositionValidator:
    """Validates agent architectures against PLAYBOOK-3 rules."""

    # Required core components (comp_001)
    CORE_COMPONENTS = [
        "agent_name",
        "tools",
        "max_iterations",
        "error_handling"
    ]

    # Three-layer caching strategy (comp_003)
    CACHING_LAYERS = ["system", "tools", "conversation"]

    # Max iteration safety limits by task complexity
    MAX_ITERATIONS_BY_COMPLEXITY = {
        "trivial": 3,
        "simple": 5,
        "moderate": 10,
        "complex": 15,
        "very_complex": 20
    }

    def __init__(self):
        """Initialize validator."""
        self.rules_applied = []
        self.validations = []

    def validate_architecture(self, architecture: Dict[str, Any]) -> ValidationReport:
        """
        Perform complete validation of agent architecture.

        Args:
            architecture: Agent architecture specification

        Returns:
            ValidationReport: Complete validation results
        """
        self.rules_applied = []
        self.validations = []

        # Validate core components
        core_components = self._validate_core_components(architecture)

        # Check safety rules
        safety_checks = self._check_safety_rules(architecture)

        # Detect anti-patterns
        anti_patterns = self._detect_anti_patterns(architecture)

        # Validate caching strategy
        caching_validation = self._validate_caching_strategy(architecture)

        # Generate recommendations
        recommendations = self._generate_recommendations(
            architecture, anti_patterns, caching_validation, safety_checks
        )

        # Calculate compliance score
        compliance_score = self._calculate_compliance_score(
            core_components, safety_checks, anti_patterns, caching_validation
        )

        # Determine overall status
        overall_status = self._determine_overall_status(
            core_components, safety_checks, anti_patterns
        )

        # Calculate estimated improvements
        estimated_improvements = self._calculate_estimated_improvements(
            architecture, anti_patterns, caching_validation
        )

        report = ValidationReport(
            validation_status=overall_status,
            compliance_score=compliance_score,
            agent_name=architecture.get("agent_name"),
            core_components=core_components,
            safety_checks=safety_checks,
            anti_patterns=anti_patterns,
            caching_validation=caching_validation,
            recommendations=recommendations,
            estimated_improvements=estimated_improvements,
            rules_applied=self.rules_applied,
            summary=self._generate_summary(architecture, overall_status, compliance_score)
        )

        return report

    def _validate_core_components(self, architecture: Dict[str, Any]) -> CoreComponentsResult:
        """Validate 4 core components are present (comp_001)."""
        self.rules_applied.append("comp_001_tool_registry_structure")

        present = []
        missing = []

        for component in self.CORE_COMPONENTS:
            if component in architecture and architecture[component]:
                present.append(component)
            else:
                missing.append(component)

        status = ValidationStatus.PASSED if not missing else ValidationStatus.FAILED

        result = CoreComponentsResult(
            status=status,
            total_components=len(self.CORE_COMPONENTS),
            present_components=present,
            missing_components=missing
        )

        return result

    def _check_safety_rules(self, architecture: Dict[str, Any]) -> List[SafetyCheckResult]:
        """Check all PLAYBOOK-3 safety rules."""
        checks = []

        # Check 1: Max iterations limit (constr_002, anti_001)
        checks.append(self._check_max_iterations(architecture))

        # Check 2: Error handling (anti_002)
        checks.append(self._check_error_handling(architecture))

        # Check 3: Infinite loop prevention (anti_001)
        checks.append(self._check_infinite_loop_prevention(architecture))

        # Check 4: Session management (anti_005)
        checks.append(self._check_session_management(architecture))

        # Check 5: Thinking budget constraint (anti_004)
        checks.append(self._check_thinking_budget(architecture))

        return checks

    def _check_max_iterations(self, architecture: Dict[str, Any]) -> SafetyCheckResult:
        """Validate max_iterations is properly set (constr_002_max_iterations_safety)."""
        self.rules_applied.append("constr_002_max_iterations_safety")

        max_iterations = architecture.get("max_iterations")

        if max_iterations is None:
            return SafetyCheckResult(
                check_name="max_iterations_limit",
                status=ValidationStatus.FAILED,
                rule_id="constr_002_max_iterations_safety",
                finding="max_iterations not specified",
                severity=Severity.CRITICAL
            )

        if not isinstance(max_iterations, int) or max_iterations <= 0:
            return SafetyCheckResult(
                check_name="max_iterations_limit",
                status=ValidationStatus.FAILED,
                rule_id="constr_002_max_iterations_safety",
                finding=f"max_iterations must be positive integer, got {max_iterations}",
                severity=Severity.CRITICAL
            )

        # Check if reasonable for task complexity
        task_complexity = architecture.get("task_complexity", "moderate")
        max_reasonable = self.MAX_ITERATIONS_BY_COMPLEXITY.get(task_complexity, 10)

        if max_iterations > max_reasonable * 1.5:
            return SafetyCheckResult(
                check_name="max_iterations_limit",
                status=ValidationStatus.WARNING,
                rule_id="constr_002_max_iterations_safety",
                finding=f"max_iterations ({max_iterations}) exceeds recommendation for {task_complexity} tasks ({max_reasonable})",
                severity=Severity.MEDIUM
            )

        return SafetyCheckResult(
            check_name="max_iterations_limit",
            status=ValidationStatus.PASSED,
            rule_id="constr_002_max_iterations_safety",
            finding=f"max_iterations set to {max_iterations}",
            severity=Severity.INFO
        )

    def _check_error_handling(self, architecture: Dict[str, Any]) -> SafetyCheckResult:
        """Validate explicit error handling (anti_002_silent_tool_failures)."""
        self.rules_applied.append("anti_002_silent_tool_failures")

        error_config = architecture.get("error_handling")

        if not error_config:
            return SafetyCheckResult(
                check_name="error_handling",
                status=ValidationStatus.FAILED,
                rule_id="anti_002_silent_tool_failures",
                finding="error_handling configuration missing",
                severity=Severity.CRITICAL
            )

        if isinstance(error_config, dict):
            required_fields = ["retry_policy", "fallback_strategy", "logging"]
            missing = [f for f in required_fields if f not in error_config]

            if missing:
                return SafetyCheckResult(
                    check_name="error_handling",
                    status=ValidationStatus.WARNING,
                    rule_id="anti_002_silent_tool_failures",
                    finding=f"error_handling missing fields: {', '.join(missing)}",
                    severity=Severity.HIGH
                )

        return SafetyCheckResult(
            check_name="error_handling",
            status=ValidationStatus.PASSED,
            rule_id="anti_002_silent_tool_failures",
            finding="error_handling properly configured",
            severity=Severity.INFO
        )

    def _check_infinite_loop_prevention(self, architecture: Dict[str, Any]) -> SafetyCheckResult:
        """Validate infinite loop prevention (anti_001_infinite_tool_loops)."""
        self.rules_applied.append("anti_001_infinite_tool_loops")

        max_iterations = architecture.get("max_iterations")
        termination_criteria = architecture.get("termination_criteria")

        if not max_iterations and not termination_criteria:
            return SafetyCheckResult(
                check_name="infinite_loop_prevention",
                status=ValidationStatus.FAILED,
                rule_id="anti_001_infinite_tool_loops",
                finding="neither max_iterations nor termination_criteria specified",
                severity=Severity.CRITICAL
            )

        if max_iterations and isinstance(max_iterations, int) and max_iterations > 0:
            return SafetyCheckResult(
                check_name="infinite_loop_prevention",
                status=ValidationStatus.PASSED,
                rule_id="anti_001_infinite_tool_loops",
                finding="infinite loop prevention enforced via max_iterations",
                severity=Severity.INFO
            )

        return SafetyCheckResult(
            check_name="infinite_loop_prevention",
            status=ValidationStatus.PASSED,
            rule_id="anti_001_infinite_tool_loops",
            finding="termination criteria properly defined",
            severity=Severity.INFO
        )

    def _check_session_management(self, architecture: Dict[str, Any]) -> SafetyCheckResult:
        """Validate session management for multi-turn agents (anti_005)."""
        self.rules_applied.append("anti_005_missing_session_management")

        agent_type = architecture.get("agent_type", "single_turn")

        # Only check if multi-turn
        if agent_type == "single_turn":
            return SafetyCheckResult(
                check_name="session_management",
                status=ValidationStatus.INFO,
                rule_id="anti_005_missing_session_management",
                finding="single-turn agent, session management not required",
                severity=Severity.INFO
            )

        session_config = architecture.get("session_management")

        if not session_config:
            return SafetyCheckResult(
                check_name="session_management",
                status=ValidationStatus.FAILED,
                rule_id="anti_005_missing_session_management",
                finding="multi-turn agent without session management",
                severity=Severity.CRITICAL
            )

        return SafetyCheckResult(
            check_name="session_management",
            status=ValidationStatus.PASSED,
            rule_id="anti_005_missing_session_management",
            finding="session management properly configured",
            severity=Severity.INFO
        )

    def _check_thinking_budget(self, architecture: Dict[str, Any]) -> SafetyCheckResult:
        """Validate thinking budget configuration (anti_004_unconstrained_thinking)."""
        self.rules_applied.append("anti_004_unconstrained_thinking")

        thinking_config = architecture.get("thinking_mode")

        if not thinking_config:
            return SafetyCheckResult(
                check_name="thinking_budget_constraint",
                status=ValidationStatus.PASSED,
                rule_id="anti_004_unconstrained_thinking",
                finding="no extended thinking configured",
                severity=Severity.INFO
            )

        budget = thinking_config.get("budget_tokens") if isinstance(thinking_config, dict) else None

        if not budget:
            return SafetyCheckResult(
                check_name="thinking_budget_constraint",
                status=ValidationStatus.WARNING,
                rule_id="anti_004_unconstrained_thinking",
                finding="extended thinking without explicit budget constraint",
                severity=Severity.HIGH
            )

        task_complexity = architecture.get("task_complexity", "moderate")
        complexity_budgets = {
            "trivial": 500,
            "simple": 1000,
            "moderate": 5000,
            "complex": 10000,
            "very_complex": 15000
        }
        recommended_budget = complexity_budgets.get(task_complexity, 5000)

        if budget < 100:
            return SafetyCheckResult(
                check_name="thinking_budget_constraint",
                status=ValidationStatus.WARNING,
                rule_id="anti_004_unconstrained_thinking",
                finding=f"thinking budget too small: {budget} (recommended minimum: 100)",
                severity=Severity.MEDIUM
            )

        return SafetyCheckResult(
            check_name="thinking_budget_constraint",
            status=ValidationStatus.PASSED,
            rule_id="anti_004_unconstrained_thinking",
            finding=f"thinking budget properly constrained: {budget} tokens",
            severity=Severity.INFO
        )

    def _detect_anti_patterns(self, architecture: Dict[str, Any]) -> List[AntiPatternDetection]:
        """Detect agent anti-patterns."""
        patterns = []

        # Anti-pattern 1: Missing caching (anti_003)
        if self._detect_missing_caching(architecture):
            patterns.append(AntiPatternDetection(
                pattern_id="missing_caching",
                pattern_name="Agent Without Caching Implementation",
                severity=Severity.HIGH,
                rule_id="anti_003_no_caching_implementation",
                description="Agents without caching waste 85-90% of costs",
                recommendation="Implement three-layer caching strategy"
            ))
            self.rules_applied.append("anti_003_no_caching_implementation")

        # Anti-pattern 2: Undefined tool registry (comp_001 violation)
        if self._detect_undefined_tools(architecture):
            patterns.append(AntiPatternDetection(
                pattern_id="undefined_tools",
                pattern_name="Undefined Tool Registry",
                severity=Severity.CRITICAL,
                rule_id="comp_001_tool_registry_structure",
                description="Tool registry not properly structured",
                recommendation="Define all tools with name, description, and parameters"
            ))

        # Anti-pattern 3: No rate limiting for high-frequency tools
        if self._detect_missing_rate_limiting(architecture):
            patterns.append(AntiPatternDetection(
                pattern_id="missing_rate_limiting",
                pattern_name="Missing Rate Limiting",
                severity=Severity.MEDIUM,
                rule_id="compat_001_tool_caching_with_multi_calls",
                description="High-frequency tools without rate limiting",
                recommendation="Add rate limiting configuration for external API tools"
            ))

        # Anti-pattern 4: Tool definitions without caching config
        if self._detect_uncached_tool_definitions(architecture):
            patterns.append(AntiPatternDetection(
                pattern_id="uncached_tool_definitions",
                pattern_name="Tool Definitions Not Cached",
                severity=Severity.HIGH,
                rule_id="compat_005_agent_tool_definitions",
                description="Tool definitions sent with every request",
                recommendation="Cache tool definitions in system prompt with cache_control: ephemeral"
            ))

        return patterns

    def _detect_missing_caching(self, architecture: Dict[str, Any]) -> bool:
        """Check if caching is missing."""
        caching = architecture.get("caching_layers")
        return not caching or (isinstance(caching, list) and len(caching) == 0)

    def _detect_undefined_tools(self, architecture: Dict[str, Any]) -> bool:
        """Check if tools are properly defined."""
        tools = architecture.get("tools", [])
        if not isinstance(tools, list):
            return True
        # Check if tools have required fields
        for tool in tools:
            if isinstance(tool, dict):
                if "name" not in tool or "description" not in tool:
                    return True
            elif isinstance(tool, str):
                # String tool names are acceptable if paired with a tool registry
                if "tool_registry" not in architecture:
                    return True
        return False

    def _detect_missing_rate_limiting(self, architecture: Dict[str, Any]) -> bool:
        """Check for missing rate limiting on external tools."""
        tools = architecture.get("tools", [])
        for tool in tools:
            if isinstance(tool, dict):
                if tool.get("type") in ["web_search", "api_call", "database_query"]:
                    if "rate_limiting" not in tool:
                        return True
        return False

    def _detect_uncached_tool_definitions(self, architecture: Dict[str, Any]) -> bool:
        """Check if tool definitions are cached."""
        caching_config = architecture.get("caching_layers", [])
        if not isinstance(caching_config, list):
            return True
        return "tools" not in caching_config

    def _validate_caching_strategy(self, architecture: Dict[str, Any]) -> CachingValidationResult:
        """Validate three-layer caching strategy (comp_003)."""
        self.rules_applied.append("comp_003_three_layer_caching_strategy")

        caching_config = architecture.get("caching_layers", [])

        if not caching_config:
            return CachingValidationResult(
                status=ValidationStatus.FAILED,
                implemented_layers=[],
                missing_layers=self.CACHING_LAYERS,
                estimated_savings_percent=0.0
            )

        implemented = []
        missing = []

        for layer in self.CACHING_LAYERS:
            if layer in caching_config:
                implemented.append(layer)
            else:
                missing.append(layer)

        # Calculate estimated savings
        savings = self._estimate_caching_savings(len(implemented))

        status = ValidationStatus.PASSED if not missing else (
            ValidationStatus.WARNING if len(implemented) > 0 else ValidationStatus.FAILED
        )

        return CachingValidationResult(
            status=status,
            implemented_layers=implemented,
            missing_layers=missing,
            cache_configuration=caching_config if isinstance(caching_config, dict) else None,
            estimated_savings_percent=savings
        )

    def _estimate_caching_savings(self, num_layers: int) -> float:
        """Estimate cost savings from caching layers."""
        # Each layer provides diminishing returns
        # 1 layer: 50% savings
        # 2 layers: 75% savings
        # 3 layers: 90% savings
        savings_map = {0: 0.0, 1: 0.50, 2: 0.75, 3: 0.90}
        return savings_map.get(num_layers, 0.0)

    def _generate_recommendations(
        self,
        architecture: Dict[str, Any],
        anti_patterns: List[AntiPatternDetection],
        caching_validation: CachingValidationResult,
        safety_checks: List[SafetyCheckResult]
    ) -> List[RecommendationItem]:
        """Generate actionable recommendations."""
        recommendations = []

        # Recommendation 1: Implement missing caching layers
        if caching_validation.missing_layers:
            missing_count = len(caching_validation.missing_layers)
            current_savings = self._estimate_caching_savings(len(caching_validation.implemented_layers))
            potential_savings = self._estimate_caching_savings(3)
            benefit = f"{(potential_savings - current_savings) * 100:.0f}% additional cost reduction"

            recommendations.append(RecommendationItem(
                priority="high",
                category="caching",
                message=f"Implement missing caching layers: {', '.join(caching_validation.missing_layers)}",
                estimated_benefit=benefit,
                implementation_complexity="medium",
                related_rules=["comp_003_three_layer_caching_strategy", "compat_001_tool_caching_with_multi_calls"]
            ))

        # Recommendation 2: Fix anti-patterns
        for pattern in anti_patterns:
            priority = "high" if pattern.severity == Severity.CRITICAL else (
                "medium" if pattern.severity == Severity.HIGH else "low"
            )
            recommendations.append(RecommendationItem(
                priority=priority,
                category="safety" if "caching" not in pattern.pattern_name.lower() else "caching",
                message=pattern.recommendation or f"Fix {pattern.pattern_name}",
                estimated_benefit="Improves reliability and reduces costs",
                implementation_complexity="medium",
                related_rules=[pattern.rule_id]
            ))

        # Recommendation 3: Optimize thinking budget
        thinking_config = architecture.get("thinking_mode")
        if thinking_config and isinstance(thinking_config, dict):
            budget = thinking_config.get("budget_tokens", 5000)
            task_complexity = architecture.get("task_complexity", "moderate")
            if task_complexity in ["trivial", "simple"] and budget > 2000:
                recommendations.append(RecommendationItem(
                    priority="medium",
                    category="thinking",
                    message=f"Reduce thinking budget from {budget} for {task_complexity} tasks",
                    estimated_benefit="10-20% latency reduction",
                    implementation_complexity="low",
                    related_rules=["anti_004_unconstrained_thinking"]
                ))

        # Sort by priority
        priority_order = {"high": 0, "medium": 1, "low": 2}
        recommendations.sort(key=lambda x: priority_order.get(x.priority, 3))

        return recommendations

    def _calculate_compliance_score(
        self,
        core_components: CoreComponentsResult,
        safety_checks: List[SafetyCheckResult],
        anti_patterns: List[AntiPatternDetection],
        caching_validation: CachingValidationResult
    ) -> float:
        """Calculate overall compliance score (0.0-1.0)."""
        score = 1.0

        # Deduct for missing core components
        if core_components.missing_components:
            score -= 0.2 * (len(core_components.missing_components) / len(self.CORE_COMPONENTS))

        # Deduct for failed/warning safety checks
        for check in safety_checks:
            if check.status == ValidationStatus.FAILED:
                score -= 0.15
            elif check.status == ValidationStatus.WARNING:
                score -= 0.05

        # Deduct for anti-patterns
        for pattern in anti_patterns:
            if pattern.severity == Severity.CRITICAL:
                score -= 0.25
            elif pattern.severity == Severity.HIGH:
                score -= 0.15
            elif pattern.severity == Severity.MEDIUM:
                score -= 0.10

        # Deduct for missing caching layers
        missing_cache_layers = len(caching_validation.missing_layers)
        score -= 0.10 * (missing_cache_layers / len(self.CACHING_LAYERS))

        return max(0.0, min(1.0, score))

    def _determine_overall_status(
        self,
        core_components: CoreComponentsResult,
        safety_checks: List[SafetyCheckResult],
        anti_patterns: List[AntiPatternDetection]
    ) -> str:
        """Determine overall validation status."""
        # Failed if critical issues
        if core_components.missing_components:
            return "failed"

        critical_failures = [c for c in safety_checks if c.status == ValidationStatus.FAILED]
        if critical_failures:
            return "failed"

        critical_patterns = [p for p in anti_patterns if p.severity == Severity.CRITICAL]
        if critical_patterns:
            return "failed"

        # Warnings if issues but not critical
        warnings = [c for c in safety_checks if c.status == ValidationStatus.WARNING]
        warnings += [p for p in anti_patterns if p.severity in [Severity.HIGH, Severity.MEDIUM]]

        if warnings:
            return "passed_with_warnings"

        return "passed"

    def _calculate_estimated_improvements(
        self,
        architecture: Dict[str, Any],
        anti_patterns: List[AntiPatternDetection],
        caching_validation: CachingValidationResult
    ) -> Dict[str, Any]:
        """Calculate estimated improvements from recommendations."""
        improvements = {
            "cost_reduction_percent": 0,
            "latency_reduction_percent": 0,
            "reliability_improvement": 0.0
        }

        # Cost reduction from caching
        current_savings = self._estimate_caching_savings(len(caching_validation.implemented_layers))
        potential_savings = self._estimate_caching_savings(3)
        improvements["cost_reduction_percent"] = int((potential_savings - current_savings) * 100)

        # Latency reduction from optimizations
        if "thinking_mode" in architecture:
            improvements["latency_reduction_percent"] = 15

        # Reliability improvement from fixing patterns
        reliability_gain = 0.0
        for pattern in anti_patterns:
            if "caching" in pattern.pattern_name.lower():
                reliability_gain += 0.1
            elif "error" in pattern.pattern_name.lower():
                reliability_gain += 0.15
            elif "loop" in pattern.pattern_name.lower():
                reliability_gain += 0.25

        improvements["reliability_improvement"] = min(1.0, reliability_gain)

        return improvements

    def _generate_summary(self, architecture: Dict[str, Any], status: str, score: float) -> str:
        """Generate human-readable summary."""
        agent_name = architecture.get("agent_name", "Unnamed Agent")
        summary = f"Agent '{agent_name}' validation: {status.replace('_', ' ').title()}"
        summary += f"\nCompliance Score: {score:.1%}"
        return summary


def load_architecture(file_path: str) -> Dict[str, Any]:
    """Load agent architecture from JSON file."""
    try:
        with open(file_path, 'r') as f:
            return json.load(f)
    except FileNotFoundError:
        print(f"Error: File {file_path} not found", file=sys.stderr)
        sys.exit(1)
    except json.JSONDecodeError as e:
        print(f"Error: Invalid JSON in {file_path}: {e}", file=sys.stderr)
        sys.exit(1)


def save_report(report: ValidationReport, output_path: str) -> None:
    """Save validation report to JSON file."""
    report_dict = {
        "validation_status": report.validation_status,
        "compliance_score": report.compliance_score,
        "agent_name": report.agent_name,
        "core_components": {
            "status": report.core_components.status.value,
            "total_components": report.core_components.total_components,
            "present_components": report.core_components.present_components,
            "missing_components": report.core_components.missing_components,
            "rule": report.core_components.rule
        },
        "safety_checks": [
            {
                "check_name": check.check_name,
                "status": check.status.value,
                "rule_id": check.rule_id,
                "finding": check.finding,
                "severity": check.severity.value
            }
            for check in report.safety_checks
        ],
        "anti_patterns": [
            {
                "pattern_id": pattern.pattern_id,
                "pattern_name": pattern.pattern_name,
                "severity": pattern.severity.value,
                "rule_id": pattern.rule_id,
                "description": pattern.description,
                "recommendation": pattern.recommendation
            }
            for pattern in report.anti_patterns
        ],
        "caching_validation": {
            "status": report.caching_validation.status.value,
            "implemented_layers": report.caching_validation.implemented_layers,
            "missing_layers": report.caching_validation.missing_layers,
            "estimated_savings_percent": report.caching_validation.estimated_savings_percent,
            "rule_id": report.caching_validation.rule_id
        },
        "recommendations": [
            {
                "priority": rec.priority,
                "category": rec.category,
                "message": rec.message,
                "estimated_benefit": rec.estimated_benefit,
                "implementation_complexity": rec.implementation_complexity,
                "related_rules": rec.related_rules
            }
            for rec in report.recommendations
        ],
        "estimated_improvements": report.estimated_improvements,
        "rules_applied": report.rules_applied,
        "summary": report.summary
    }

    with open(output_path, 'w') as f:
        json.dump(report_dict, f, indent=2)
    print(f"Report saved to {output_path}")


def print_report(report: ValidationReport) -> None:
    """Print validation report to console."""
    print("\n" + "=" * 70)
    print("AGENT COMPOSITION VALIDATION REPORT")
    print("=" * 70)

    print(f"\nAgent: {report.agent_name or 'Unknown'}")
    print(f"Overall Status: {report.validation_status.upper()}")
    print(f"Compliance Score: {report.compliance_score:.1%}")

    print("\n[CORE COMPONENTS]")
    print(f"Status: {report.core_components.status.value}")
    print(f"Present: {', '.join(report.core_components.present_components) or 'None'}")
    if report.core_components.missing_components:
        print(f"Missing: {', '.join(report.core_components.missing_components)}")

    print("\n[SAFETY CHECKS]")
    for check in report.safety_checks:
        symbol = "✓" if check.status == ValidationStatus.PASSED else (
            "⚠" if check.status == ValidationStatus.WARNING else "✗"
        )
        print(f"{symbol} {check.check_name}: {check.status.value} ({check.rule_id})")

    if report.anti_patterns:
        print("\n[ANTI-PATTERNS DETECTED]")
        for pattern in report.anti_patterns:
            print(f"- {pattern.pattern_name} ({pattern.severity.value})")
            print(f"  Rule: {pattern.rule_id}")
            print(f"  Recommendation: {pattern.recommendation}")

    print("\n[CACHING VALIDATION]")
    print(f"Status: {report.caching_validation.status.value}")
    print(f"Implemented Layers: {', '.join(report.caching_validation.implemented_layers) or 'None'}")
    print(f"Missing Layers: {', '.join(report.caching_validation.missing_layers) or 'None'}")
    print(f"Estimated Savings: {report.caching_validation.estimated_savings_percent:.0%}")

    if report.recommendations:
        print("\n[RECOMMENDATIONS]")
        for i, rec in enumerate(report.recommendations, 1):
            print(f"{i}. [{rec.priority.upper()}] {rec.message}")
            if rec.estimated_benefit:
                print(f"   Benefit: {rec.estimated_benefit}")

    print("\n[ESTIMATED IMPROVEMENTS]")
    print(f"Cost Reduction: {report.estimated_improvements['cost_reduction_percent']}%")
    print(f"Latency Reduction: {report.estimated_improvements['latency_reduction_percent']}%")
    print(f"Reliability Improvement: {report.estimated_improvements['reliability_improvement']:.1%}")

    print(f"\n[RULES APPLIED] ({len(report.rules_applied)} total)")
    for rule in sorted(set(report.rules_applied)):
        print(f"- {rule}")

    print("\n" + "=" * 70)


def generate_example_architecture(arch_type: str) -> Dict[str, Any]:
    """Generate example agent architecture."""
    examples = {
        "simple": {
            "agent_name": "simple_research_agent",
            "agent_type": "single_turn",
            "tools": [
                {"name": "web_search", "description": "Search the web", "parameters": {}}
            ],
            "max_iterations": 5,
            "error_handling": {"retry_policy": "exponential_backoff"},
            "caching_layers": ["system"],
            "thinking_mode": {"enabled": False},
            "task_complexity": "simple"
        },
        "complex": {
            "agent_name": "complex_research_assistant",
            "agent_type": "multi_turn",
            "tools": [
                {"name": "web_search", "description": "Search the web", "parameters": {}},
                {"name": "document_reader", "description": "Read documents", "parameters": {}},
                {"name": "code_executor", "description": "Execute code", "parameters": {}}
            ],
            "max_iterations": 15,
            "error_handling": {
                "retry_policy": "exponential_backoff",
                "fallback_strategy": "skip_tool",
                "logging": True
            },
            "caching_layers": ["system", "tools", "conversation"],
            "session_management": {"type": "database", "ttl_hours": 24},
            "thinking_mode": {"enabled": True, "budget_tokens": 8000},
            "task_complexity": "complex",
            "termination_criteria": "user_satisfied"
        },
        "production": {
            "agent_name": "production_support_agent",
            "agent_type": "multi_turn",
            "tools": [
                {"name": "knowledge_base_search", "description": "Search KB", "type": "api_call", "rate_limiting": {"requests_per_minute": 100}},
                {"name": "ticket_system", "description": "Create tickets", "type": "api_call", "rate_limiting": {"requests_per_minute": 50}},
                {"name": "email_sender", "description": "Send emails", "parameters": {}}
            ],
            "max_iterations": 10,
            "error_handling": {
                "retry_policy": "exponential_backoff",
                "fallback_strategy": "escalate_to_human",
                "logging": True
            },
            "caching_layers": ["system", "tools"],
            "session_management": {"type": "database", "ttl_hours": 48},
            "thinking_mode": {"enabled": True, "budget_tokens": 5000},
            "task_complexity": "moderate",
            "safety_config": {
                "max_cost_usd": 1.0,
                "timeout_seconds": 300,
                "rate_limiting": True
            }
        }
    }
    return examples.get(arch_type, examples["simple"])


def main():
    """Main CLI interface."""
    parser = argparse.ArgumentParser(
        description="Agent Composition Validator - Validates agent architectures against PLAYBOOK-3 rules"
    )

    parser.add_argument(
        "--validate",
        type=str,
        help="Validate architecture from JSON file"
    )
    parser.add_argument(
        "--validate-cli",
        type=str,
        help="Validate architecture from JSON string"
    )
    parser.add_argument(
        "--output",
        type=str,
        help="Save report to JSON file"
    )
    parser.add_argument(
        "--test-architecture",
        type=str,
        choices=["simple", "complex", "production"],
        help="Generate and validate example architecture"
    )
    parser.add_argument(
        "--analyze",
        type=str,
        help="Run comprehensive analysis and save report"
    )
    parser.add_argument(
        "--interactive",
        action="store_true",
        help="Run in interactive mode"
    )

    args = parser.parse_args()

    validator = CompositionValidator()

    if args.validate:
        architecture = load_architecture(args.validate)
    elif args.validate_cli:
        try:
            architecture = json.loads(args.validate_cli)
        except json.JSONDecodeError as e:
            print(f"Error: Invalid JSON: {e}", file=sys.stderr)
            sys.exit(1)
    elif args.test_architecture:
        architecture = generate_example_architecture(args.test_architecture)
        print(f"Generated {args.test_architecture} example architecture")
    elif args.analyze:
        architecture = load_architecture(args.analyze)
    else:
        parser.print_help()
        sys.exit(1)

    # Validate
    report = validator.validate_architecture(architecture)

    # Print report
    print_report(report)

    # Save if requested
    if args.output:
        save_report(report, args.output)
    elif args.analyze:
        default_output = args.analyze.replace(".json", "_validation_report.json")
        save_report(report, default_output)

    # Exit with code based on status
    if report.validation_status == "failed":
        sys.exit(1)
    elif report.validation_status == "passed_with_warnings":
        sys.exit(0)
    else:
        sys.exit(0)


if __name__ == "__main__":
    main()
