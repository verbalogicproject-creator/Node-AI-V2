#!/usr/bin/env python3
"""
refactoring_analyzer.py - Code Analysis and Refactoring Tool

Analyzes code for refactoring opportunities and generates safe refactoring plans.
Part of SET-5 (Enhanced Coding Workflows) toolkit.

SYNTHESIS RULES APPLIED:
- antipattern_refactoring_without_tests: Tests required before refactoring
- dependency_code_context_refactoring_quality: Code context provision essential
- composition_analysis_before_refactoring: Analyze → Refactor → Test → Document
- compat_caching_batch_refactoring: Batch processing for large codebases
- constraint_test_coverage_diminishing_returns: Coverage ROI calc

The refactoring analyzer provides:
1. Code smell detection (long methods, duplication, complexity)
2. Complexity metrics calculation (cyclomatic complexity, LOC, maintainability)
3. Safe refactoring plan generation with prerequisite validation
4. ROI estimation for refactoring effort vs maintenance savings
5. Batch processing for large codebases

Pricing model for refactoring ROI:
  - Analysis cost: ~$0.035-0.056 per file (Claude analysis)
  - Refactoring time estimate: complexity_score * 15 minutes
  - Maintenance savings: ~$200-500 per year per simplified function
  - ROI calculation: (savings - cost) / cost

Usage:
    # Analyze a single file
    python3 refactoring_analyzer.py --file src/user_service.py --language python

    # Analyze with full refactoring plan
    python3 refactoring_analyzer.py --file src/user_service.py --generate-plan

    # Batch analyze directory
    python3 refactoring_analyzer.py --directory src/ --language python --output report.json

    # Validate refactoring safety
    python3 refactoring_analyzer.py --file src/utils.py --validate-safety --min-coverage 0.80

    # Full analysis with cost estimation
    python3 refactoring_analyzer.py --file src/app.py --full-analysis --estimate-roi

Examples:
    # Single file analysis
    {
      "target": "src/user_service.py",
      "analysis_focus": ["code_smells", "complexity_reduction"],
      "safety_requirements": {
        "require_tests": true,
        "test_coverage_minimum": 0.80
      }
    }

Created: December 1, 2025 (SET-5 Enhanced Coding Workflows)
"""

import json
import argparse
import sys
import re
import os
from typing import Dict, List, Any, Optional, Tuple
from dataclasses import dataclass, asdict
from enum import Enum
from pathlib import Path
import ast


# ============================================================================
# Data Classes and Enums
# ============================================================================

class CodeSmell(Enum):
    """Code smell types detected by analyzer."""
    LONG_METHOD = "long_method"
    LARGE_CLASS = "large_class"
    DUPLICATE_CODE = "duplicate_code"
    HIGH_COMPLEXITY = "high_complexity"
    FEATURE_ENVY = "feature_envy"
    LONG_PARAMETER_LIST = "long_parameter_list"
    MAGIC_NUMBERS = "magic_numbers"
    DEEP_NESTING = "deep_nesting"


class RefactoringType(Enum):
    """Refactoring technique types."""
    EXTRACT_METHOD = "extract_method"
    EXTRACT_CLASS = "extract_class"
    ELIMINATE_DUPLICATION = "eliminate_duplication"
    SIMPLIFY_CONDITIONAL = "simplify_conditional"
    REDUCE_PARAMETERS = "reduce_parameters"
    REPLACE_MAGIC_NUMBERS = "replace_magic_numbers"
    FLATTEN_NESTING = "flatten_nesting"
    BREAK_DEPENDENCY = "break_dependency"


class RiskLevel(Enum):
    """Risk assessment for refactoring."""
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


@dataclass
class SmellDetection:
    """Detected code smell."""
    smell_type: str
    location: str  # e.g., "file.py:45-120"
    severity: str  # low, medium, high
    metric_value: float
    metric_name: str
    description: str
    recommendation: str
    affected_lines: int


@dataclass
class ComplexityMetrics:
    """Code complexity metrics."""
    cyclomatic_complexity: float
    lines_of_code: int
    nesting_depth: int
    parameter_count: int
    method_count: int
    class_count: int
    maintainability_index: float
    cognitive_complexity: float


@dataclass
class RefactoringItem:
    """Refactoring recommendation."""
    priority: str  # high, medium, low
    refactoring_type: str
    target: str  # Location in code
    description: str
    estimated_time_minutes: int
    risk: str
    test_coverage_required: float
    steps: List[str]
    expected_impact: Dict[str, Any]


@dataclass
class SafetyValidation:
    """Refactoring safety validation result."""
    current_test_coverage: float
    tests_passing: bool
    refactoring_safe: bool
    warnings: List[str]
    blockers: List[str]
    recommendations: List[str]


@dataclass
class ROIEstimate:
    """ROI estimation for refactoring."""
    estimated_refactoring_hours: float
    estimated_implementation_cost_usd: float
    estimated_maintenance_savings_yearly_usd: float
    complexity_reduction_percent: float
    roi_multiplier: float
    break_even_months: float
    payback_period_analysis: Dict[str, Any]


# ============================================================================
# Code Analyzer Class
# ============================================================================

class RefactoringAnalyzer:
    """Main code analyzer for refactoring opportunities."""

    # Thresholds for code smell detection
    LONG_METHOD_THRESHOLD = 30  # lines
    HIGH_COMPLEXITY_THRESHOLD = 15  # cyclomatic complexity
    LARGE_CLASS_THRESHOLD = 200  # lines
    MAX_NESTING_DEPTH = 4
    MAX_PARAMETERS = 5
    MAGIC_NUMBER_THRESHOLD = 5  # occurrence count

    # Refactoring effort estimates (minutes per unit)
    EFFORT_PER_COMPLEXITY_POINT = 15  # minutes per complexity point
    EFFORT_EXTRACTION_BASE = 20  # base minutes for extraction
    EFFORT_DUPLICATION_BASE = 15  # base minutes for deduplication
    EFFORT_SIMPLIFICATION_BASE = 10  # base minutes for simplification

    # Cost estimation
    HOURLY_RATE_IMPLEMENTATION = 100  # USD per developer hour
    HOURLY_RATE_THINKING = 0.048  # Claude thinking token cost rate
    ANNUAL_MAINTENANCE_RATE = 250  # base USD savings per simplified function

    def __init__(self):
        """Initialize the analyzer."""
        self.file_path: Optional[str] = None
        self.code: Optional[str] = None
        self.language: str = "python"
        self.smells: List[SmellDetection] = []
        self.metrics: Optional[ComplexityMetrics] = None

    def load_file(self, file_path: str) -> bool:
        """Load code from file."""
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                self.code = f.read()
            self.file_path = file_path
            # Detect language from extension
            if file_path.endswith('.py'):
                self.language = 'python'
            elif file_path.endswith('.js'):
                self.language = 'javascript'
            elif file_path.endswith('.ts'):
                self.language = 'typescript'
            elif file_path.endswith('.java'):
                self.language = 'java'
            return True
        except Exception as e:
            print(f"Error loading file: {e}")
            return False

    def load_code(self, code: str, language: str = "python") -> bool:
        """Load code from string."""
        try:
            self.code = code
            self.language = language
            return True
        except Exception as e:
            print(f"Error loading code: {e}")
            return False

    # ========================================================================
    # Code Smell Detection
    # ========================================================================

    def analyze_code_smells(self) -> List[SmellDetection]:
        """Detect code smells in the loaded code."""
        if not self.code:
            return []

        self.smells = []

        # Detect different types of smells
        self._detect_long_methods()
        self._detect_duplicate_code()
        self._detect_high_complexity()
        self._detect_long_parameter_lists()
        self._detect_magic_numbers()
        self._detect_deep_nesting()
        self._detect_large_classes()

        return self.smells

    def _detect_long_methods(self) -> None:
        """Detect long methods that should be refactored."""
        lines = self.code.split('\n')
        current_function = None
        function_start = 0
        indent_level = 0

        for i, line in enumerate(lines):
            stripped = line.strip()

            # Detect function definitions
            if self.language == 'python' and (stripped.startswith('def ') or stripped.startswith('async def ')):
                # If we have a previous function, check its length
                if current_function and i - function_start > self.LONG_METHOD_THRESHOLD:
                    self.smells.append(SmellDetection(
                        smell_type=CodeSmell.LONG_METHOD.value,
                        location=f"{self.file_path}:{function_start+1}-{i}",
                        severity="high" if i - function_start > 50 else "medium",
                        metric_value=i - function_start,
                        metric_name="lines_of_code",
                        description=f"Method '{current_function}' is too long ({i - function_start} lines)",
                        recommendation="Extract helper methods to reduce method length",
                        affected_lines=i - function_start
                    ))

                # Extract function name
                match = re.search(r'def\s+(\w+)', stripped)
                if match:
                    current_function = match.group(1)
                    function_start = i

    def _detect_duplicate_code(self) -> None:
        """Detect duplicated code segments."""
        lines = self.code.split('\n')

        # Look for duplicate code blocks (simplified detection)
        code_segments = {}

        for i in range(len(lines) - 4):
            # Create a segment of 5 lines
            segment = tuple(lines[i:i+5])
            segment_stripped = tuple(line.strip() for line in segment if line.strip())

            if len(segment_stripped) >= 3:  # Only track meaningful segments
                if segment_stripped in code_segments:
                    first_loc = code_segments[segment_stripped]
                    # Report duplication
                    self.smells.append(SmellDetection(
                        smell_type=CodeSmell.DUPLICATE_CODE.value,
                        location=f"{self.file_path}:{first_loc+1},{i+1}",
                        severity="medium",
                        metric_value=5,
                        metric_name="duplicated_lines",
                        description="Duplicated code block detected",
                        recommendation="Extract to shared utility function or module",
                        affected_lines=5
                    ))
                else:
                    code_segments[segment_stripped] = i

    def _detect_high_complexity(self) -> None:
        """Detect methods with high cyclomatic complexity."""
        # For Python, try AST-based complexity analysis
        if self.language == 'python':
            try:
                tree = ast.parse(self.code)
                threshold = self.HIGH_COMPLEXITY_THRESHOLD

                class ComplexityVisitor(ast.NodeVisitor):
                    def __init__(self):
                        self.functions = []
                        self.current_complexity = 0
                        self.current_function = None
                        self.current_line = 0

                    def visit_FunctionDef(self, node):
                        old_complexity = self.current_complexity
                        old_function = self.current_function

                        self.current_complexity = 1
                        self.current_function = node.name
                        self.current_line = node.lineno

                        self.generic_visit(node)

                        if self.current_complexity > threshold:
                            self.functions.append({
                                'name': self.current_function,
                                'complexity': self.current_complexity,
                                'line': self.current_line,
                                'end_line': node.end_lineno or node.lineno
                            })

                        self.current_complexity = old_complexity
                        self.current_function = old_function

                    visit_AsyncFunctionDef = visit_FunctionDef

                    def visit_If(self, node):
                        self.current_complexity += 1
                        self.generic_visit(node)

                    def visit_While(self, node):
                        self.current_complexity += 1
                        self.generic_visit(node)

                    def visit_For(self, node):
                        self.current_complexity += 1
                        self.generic_visit(node)

                    def visit_ExceptHandler(self, node):
                        self.current_complexity += 1
                        self.generic_visit(node)

                    def visit_BoolOp(self, node):
                        self.current_complexity += len(node.values) - 1
                        self.generic_visit(node)

                visitor = ComplexityVisitor()
                visitor.visit(tree)

                for func in visitor.functions:
                    self.smells.append(SmellDetection(
                        smell_type=CodeSmell.HIGH_COMPLEXITY.value,
                        location=f"{self.file_path}:{func['line']}-{func['end_line']}",
                        severity="high",
                        metric_value=func['complexity'],
                        metric_name="cyclomatic_complexity",
                        description=f"High cyclomatic complexity: {func['complexity']}",
                        recommendation="Break down into smaller functions with single responsibility",
                        affected_lines=func['end_line'] - func['line'] + 1
                    ))

            except SyntaxError:
                pass

    def _detect_long_parameter_lists(self) -> None:
        """Detect functions with too many parameters."""
        if self.language == 'python':
            try:
                tree = ast.parse(self.code)
                max_params = self.MAX_PARAMETERS

                class ParameterVisitor(ast.NodeVisitor):
                    def __init__(self):
                        self.functions = []

                    def visit_FunctionDef(self, node):
                        param_count = len(node.args.args) + len(node.args.kwonlyargs)

                        if param_count > max_params:
                            self.functions.append({
                                'name': node.name,
                                'param_count': param_count,
                                'line': node.lineno
                            })

                        self.generic_visit(node)

                    visit_AsyncFunctionDef = visit_FunctionDef

                visitor = ParameterVisitor()
                visitor.visit(tree)

                for func in visitor.functions:
                    self.smells.append(SmellDetection(
                        smell_type=CodeSmell.LONG_PARAMETER_LIST.value,
                        location=f"{self.file_path}:{func['line']}",
                        severity="medium",
                        metric_value=func['param_count'],
                        metric_name="parameter_count",
                        description=f"Function '{func['name']}' has too many parameters ({func['param_count']})",
                        recommendation="Use object/dict parameter or break function into smaller pieces",
                        affected_lines=1
                    ))

            except SyntaxError:
                pass

    def _detect_magic_numbers(self) -> None:
        """Detect magic numbers that should be constants."""
        lines = self.code.split('\n')
        magic_numbers = {}

        for i, line in enumerate(lines):
            # Find all numbers in the code
            numbers = re.findall(r'\b\d+\b', line)
            for num in numbers:
                if num not in ['0', '1']:  # Don't flag common loop indices
                    magic_numbers[num] = magic_numbers.get(num, 0) + 1

        # Report frequently used magic numbers
        for num, count in magic_numbers.items():
            if count >= self.MAGIC_NUMBER_THRESHOLD:
                self.smells.append(SmellDetection(
                    smell_type=CodeSmell.MAGIC_NUMBERS.value,
                    location=f"{self.file_path}",
                    severity="low",
                    metric_value=count,
                    metric_name="occurrences",
                    description=f"Magic number '{num}' appears {count} times",
                    recommendation="Extract to named constant for clarity",
                    affected_lines=count
                ))

    def _detect_deep_nesting(self) -> None:
        """Detect deeply nested code blocks."""
        lines = self.code.split('\n')

        for i, line in enumerate(lines):
            if line.strip():
                indent = len(line) - len(line.lstrip())
                indent_level = indent // 4  # Assuming 4-space indentation

                if indent_level > self.MAX_NESTING_DEPTH:
                    self.smells.append(SmellDetection(
                        smell_type=CodeSmell.DEEP_NESTING.value,
                        location=f"{self.file_path}:{i+1}",
                        severity="medium",
                        metric_value=indent_level,
                        metric_name="nesting_depth",
                        description=f"Code nested {indent_level} levels deep",
                        recommendation="Extract to separate function or flatten conditional logic",
                        affected_lines=1
                    ))

    def _detect_large_classes(self) -> None:
        """Detect classes with too many lines."""
        if self.language == 'python':
            try:
                tree = ast.parse(self.code)
                large_class_threshold = self.LARGE_CLASS_THRESHOLD

                class ClassVisitor(ast.NodeVisitor):
                    def __init__(self):
                        self.classes = []

                    def visit_ClassDef(self, node):
                        loc = node.end_lineno - node.lineno if node.end_lineno else 0

                        if loc > large_class_threshold:
                            self.classes.append({
                                'name': node.name,
                                'loc': loc,
                                'line': node.lineno
                            })

                        self.generic_visit(node)

                visitor = ClassVisitor()
                visitor.visit(tree)

                for cls in visitor.classes:
                    self.smells.append(SmellDetection(
                        smell_type=CodeSmell.LARGE_CLASS.value,
                        location=f"{self.file_path}:{cls['line']}",
                        severity="medium",
                        metric_value=cls['loc'],
                        metric_name="lines_of_code",
                        description=f"Class '{cls['name']}' is too large ({cls['loc']} lines)",
                        recommendation="Consider splitting into smaller focused classes",
                        affected_lines=cls['loc']
                    ))

            except SyntaxError:
                pass

    # ========================================================================
    # Complexity Metrics
    # ========================================================================

    def calculate_complexity_metrics(self) -> ComplexityMetrics:
        """Calculate code complexity metrics."""
        if not self.code:
            return ComplexityMetrics(0, 0, 0, 0, 0, 0, 0, 0)

        lines = self.code.split('\n')
        loc = len([line for line in lines if line.strip() and not line.strip().startswith('#')])

        # Calculate cyclomatic complexity
        cc = self._calculate_cyclomatic_complexity()

        # Calculate nesting depth
        nesting = self._calculate_nesting_depth()

        # Calculate maintainability index
        maintainability = self._calculate_maintainability_index(loc, cc)

        # Count methods and classes
        method_count, class_count, max_params = self._count_code_elements()

        # Calculate cognitive complexity (simplified)
        cognitive = self._calculate_cognitive_complexity()

        self.metrics = ComplexityMetrics(
            cyclomatic_complexity=cc,
            lines_of_code=loc,
            nesting_depth=nesting,
            parameter_count=max_params,
            method_count=method_count,
            class_count=class_count,
            maintainability_index=maintainability,
            cognitive_complexity=cognitive
        )

        return self.metrics

    def _calculate_cyclomatic_complexity(self) -> float:
        """Calculate cyclomatic complexity for Python code."""
        if self.language != 'python':
            return 0.0

        try:
            tree = ast.parse(self.code)

            class ComplexityCounter(ast.NodeVisitor):
                def __init__(self):
                    self.complexity = 0

                def generic_visit(self, node):
                    if isinstance(node, (ast.If, ast.While, ast.For, ast.ExceptHandler)):
                        self.complexity += 1
                    elif isinstance(node, ast.BoolOp):
                        self.complexity += len(node.values) - 1
                    super().generic_visit(node)

            counter = ComplexityCounter()
            counter.visit(tree)
            return float(counter.complexity) + 1.0  # Base complexity is 1

        except SyntaxError:
            return 0.0

    def _calculate_nesting_depth(self) -> int:
        """Calculate maximum nesting depth."""
        lines = self.code.split('\n')
        max_depth = 0
        current_depth = 0

        for line in lines:
            if line.strip():
                indent = len(line) - len(line.lstrip())
                depth = indent // 4
                max_depth = max(max_depth, depth)

        return max_depth

    def _calculate_maintainability_index(self, loc: int, cc: float) -> float:
        """Calculate maintainability index (0-100 scale)."""
        # Simplified Maintainability Index formula
        # Based on: MI = 171 - 5.2 * ln(Halstead_volume) - 0.23 * CC - 16.2 * ln(LOC)

        if loc < 1:
            return 100.0

        # Simplified version without Halstead metrics
        mi = 171 - (0.23 * cc) - (16.2 * (loc / 10))
        mi = max(0, min(100, mi))  # Clamp to 0-100

        return mi

    def _count_code_elements(self) -> Tuple[int, int, int]:
        """Count methods, classes, and max parameter count."""
        if self.language != 'python':
            return 0, 0, 0

        try:
            tree = ast.parse(self.code)

            class ElementCounter(ast.NodeVisitor):
                def __init__(self):
                    self.methods = 0
                    self.classes = 0
                    self.max_params = 0

                def visit_FunctionDef(self, node):
                    self.methods += 1
                    param_count = len(node.args.args) + len(node.args.kwonlyargs)
                    self.max_params = max(self.max_params, param_count)
                    self.generic_visit(node)

                def visit_AsyncFunctionDef(self, node):
                    self.visit_FunctionDef(node)

                def visit_ClassDef(self, node):
                    self.classes += 1
                    self.generic_visit(node)

            counter = ElementCounter()
            counter.visit(tree)
            return counter.methods, counter.classes, counter.max_params

        except SyntaxError:
            return 0, 0, 0

    def _calculate_cognitive_complexity(self) -> float:
        """Calculate cognitive complexity (simplified)."""
        # Cognitive complexity considers nesting and decision complexity
        if not self.metrics:
            return 0.0

        # Base: cyclomatic complexity + nesting depth bonus
        cognitive = self.metrics.cyclomatic_complexity + (self.metrics.nesting_depth * 1.5)

        return cognitive

    # ========================================================================
    # Refactoring Plan Generation
    # ========================================================================

    def generate_refactoring_plan(self, test_coverage: float = 0.80) -> Dict[str, Any]:
        """Generate prioritized refactoring plan."""
        if not self.smells:
            self.analyze_code_smells()

        if not self.metrics:
            self.calculate_complexity_metrics()

        refactorings = []

        # Generate refactoring for each smell
        for i, smell in enumerate(self.smells):
            refactoring = self._create_refactoring_item(smell, test_coverage)
            if refactoring:
                refactorings.append(refactoring)

        # Sort by priority (high > medium > low) and estimated effort
        priority_order = {'high': 0, 'medium': 1, 'low': 2}
        refactorings.sort(key=lambda x: (priority_order.get(x.priority, 3), x.estimated_time_minutes))

        return {
            'total_refactorings': len(refactorings),
            'estimated_time_hours': sum(r.estimated_time_minutes for r in refactorings) / 60,
            'risk_level': self._assess_overall_risk(refactorings),
            'refactorings': [asdict(r) for r in refactorings]
        }

    def _create_refactoring_item(self, smell: SmellDetection, test_coverage: float) -> Optional[RefactoringItem]:
        """Create a refactoring recommendation for a code smell."""
        smell_type = smell.smell_type

        if smell_type == CodeSmell.LONG_METHOD.value:
            return RefactoringItem(
                priority="high",
                refactoring_type=RefactoringType.EXTRACT_METHOD.value,
                target=smell.location,
                description="Extract validation/processing logic to separate methods",
                estimated_time_minutes=int(self.EFFORT_EXTRACTION_BASE + smell.affected_lines / 10),
                risk=RiskLevel.LOW.value,
                test_coverage_required=0.90,
                steps=[
                    "1. Ensure test coverage ≥90%",
                    "2. Identify cohesive logical blocks in method",
                    "3. Extract each block to separate method with clear name",
                    "4. Run tests to verify no regressions",
                    "5. Update documentation"
                ],
                expected_impact={
                    'complexity_reduction': 0.25,
                    'maintainability_improvement': 0.15,
                    'test_coverage_change': 0.05
                }
            )

        elif smell_type == CodeSmell.DUPLICATE_CODE.value:
            return RefactoringItem(
                priority="medium",
                refactoring_type=RefactoringType.ELIMINATE_DUPLICATION.value,
                target=smell.location,
                description="Extract shared logic to utility function",
                estimated_time_minutes=self.EFFORT_DUPLICATION_BASE,
                risk=RiskLevel.LOW.value,
                test_coverage_required=0.85,
                steps=[
                    "1. Create new utility module/function",
                    "2. Extract duplicated logic with clear naming",
                    "3. Update all call sites to use shared function",
                    "4. Run tests to ensure no behavioral changes",
                    "5. Remove duplicated code"
                ],
                expected_impact={
                    'code_size_reduction': 0.20,
                    'maintainability_improvement': 0.10,
                    'duplication_percent_reduction': 0.80
                }
            )

        elif smell_type == CodeSmell.HIGH_COMPLEXITY.value:
            return RefactoringItem(
                priority="high",
                refactoring_type=RefactoringType.SIMPLIFY_CONDITIONAL.value,
                target=smell.location,
                description="Reduce cyclomatic complexity through decomposition",
                estimated_time_minutes=int(self.EFFORT_PER_COMPLEXITY_POINT * smell.metric_value),
                risk=RiskLevel.MEDIUM.value,
                test_coverage_required=0.95,
                steps=[
                    "1. Achieve ≥95% test coverage with edge cases",
                    "2. Identify complex conditional branches",
                    "3. Extract branches to helper methods with descriptive names",
                    "4. Consider guard clauses for early returns",
                    "5. Replace complex conditions with strategy pattern if applicable",
                    "6. Run comprehensive tests"
                ],
                expected_impact={
                    'complexity_reduction': 0.40,
                    'maintainability_improvement': 0.25,
                    'readability_improvement': 0.20
                }
            )

        elif smell_type == CodeSmell.LARGE_CLASS.value:
            return RefactoringItem(
                priority="medium",
                refactoring_type=RefactoringType.EXTRACT_CLASS.value,
                target=smell.location,
                description="Split large class into smaller focused classes",
                estimated_time_minutes=45,
                risk=RiskLevel.MEDIUM.value,
                test_coverage_required=0.90,
                steps=[
                    "1. Ensure test coverage ≥90%",
                    "2. Identify cohesive groups of methods/attributes",
                    "3. Extract group into separate class",
                    "4. Update dependency injection if needed",
                    "5. Run full test suite"
                ],
                expected_impact={
                    'class_size_reduction': 0.50,
                    'maintainability_improvement': 0.20,
                    'testability_improvement': 0.15
                }
            )

        elif smell_type == CodeSmell.LONG_PARAMETER_LIST.value:
            return RefactoringItem(
                priority="medium",
                refactoring_type=RefactoringType.REDUCE_PARAMETERS.value,
                target=smell.location,
                description="Group parameters into object/dict or reduce scope",
                estimated_time_minutes=20,
                risk=RiskLevel.LOW.value,
                test_coverage_required=0.85,
                steps=[
                    "1. Create parameter object or use dataclass",
                    "2. Group related parameters together",
                    "3. Update function signature",
                    "4. Update all call sites",
                    "5. Run tests"
                ],
                expected_impact={
                    'parameter_count_reduction': 0.60,
                    'readability_improvement': 0.15
                }
            )

        elif smell_type == CodeSmell.MAGIC_NUMBERS.value:
            return RefactoringItem(
                priority="low",
                refactoring_type=RefactoringType.REPLACE_MAGIC_NUMBERS.value,
                target=smell.location,
                description="Replace magic numbers with named constants",
                estimated_time_minutes=10,
                risk=RiskLevel.LOW.value,
                test_coverage_required=0.80,
                steps=[
                    "1. Identify magic number value and usage",
                    "2. Create constant with descriptive name at module/class level",
                    "3. Replace all occurrences with constant reference",
                    "4. Run tests"
                ],
                expected_impact={
                    'readability_improvement': 0.10,
                    'maintainability_improvement': 0.05
                }
            )

        elif smell_type == CodeSmell.DEEP_NESTING.value:
            return RefactoringItem(
                priority="medium",
                refactoring_type=RefactoringType.FLATTEN_NESTING.value,
                target=smell.location,
                description="Reduce nesting depth through extraction or guard clauses",
                estimated_time_minutes=15,
                risk=RiskLevel.LOW.value,
                test_coverage_required=0.85,
                steps=[
                    "1. Identify nested blocks",
                    "2. Use guard clauses for early returns",
                    "3. Extract nested logic to separate methods",
                    "4. Flatten conditional structure",
                    "5. Run tests"
                ],
                expected_impact={
                    'nesting_depth_reduction': 0.50,
                    'readability_improvement': 0.20,
                    'cognitive_complexity_reduction': 0.15
                }
            )

        return None

    def _assess_overall_risk(self, refactorings: List[RefactoringItem]) -> str:
        """Assess overall risk of refactoring plan."""
        if not refactorings:
            return RiskLevel.LOW.value

        high_risk_count = sum(1 for r in refactorings if r.risk == RiskLevel.HIGH.value)
        medium_risk_count = sum(1 for r in refactorings if r.risk == RiskLevel.MEDIUM.value)

        if high_risk_count > len(refactorings) * 0.3:
            return RiskLevel.HIGH.value
        elif medium_risk_count > len(refactorings) * 0.5:
            return RiskLevel.MEDIUM.value

        return RiskLevel.LOW.value

    # ========================================================================
    # Safety Validation
    # ========================================================================

    def validate_refactoring_safety(self, test_coverage: float = 0.80,
                                   tests_passing: bool = True) -> SafetyValidation:
        """Validate if refactoring is safe to proceed."""
        warnings = []
        blockers = []
        recommendations = []

        # Check test coverage
        if test_coverage < 0.80:
            warnings.append(f"Test coverage ({test_coverage:.0%}) is below recommended 80%")
            if test_coverage < 0.60:
                blockers.append("Test coverage below 60% - increase before refactoring")
                recommendations.append("Add tests to reach at least 80% coverage")

        # Check test status
        if not tests_passing:
            blockers.append("Existing tests are failing - fix before refactoring")
            recommendations.append("Fix failing tests first to establish baseline")

        # Check complexity metrics
        if self.metrics and self.metrics.cyclomatic_complexity > 20:
            warnings.append(f"High cyclomatic complexity ({self.metrics.cyclomatic_complexity:.1f})")
            recommendations.append("Prioritize complexity reduction refactorings")

        if self.metrics and self.metrics.maintainability_index < 40:
            blockers.append("Low maintainability index - code quality concerns")
            recommendations.append("Focus on extracting methods and reducing complexity")

        # Determine if refactoring is safe
        is_safe = len(blockers) == 0 and (test_coverage >= 0.75 or tests_passing)

        return SafetyValidation(
            current_test_coverage=test_coverage,
            tests_passing=tests_passing,
            refactoring_safe=is_safe,
            warnings=warnings,
            blockers=blockers,
            recommendations=recommendations
        )

    # ========================================================================
    # ROI Estimation
    # ========================================================================

    def estimate_refactoring_roi(self, refactorings: List[Dict[str, Any]]) -> ROIEstimate:
        """Estimate ROI for refactoring effort."""
        if not self.metrics:
            self.calculate_complexity_metrics()

        total_minutes = sum(r.get('estimated_time_minutes', 0) for r in refactorings)
        total_hours = total_minutes / 60

        # Estimate implementation cost
        implementation_cost = total_hours * self.HOURLY_RATE_IMPLEMENTATION

        # Estimate complexity reduction
        complexity_reduction_percent = 0.0
        for r in refactorings:
            impact = r.get('expected_impact', {})
            complexity_reduction_percent = max(complexity_reduction_percent,
                                               impact.get('complexity_reduction', 0.0))

        # Estimate maintenance savings
        # Base: number of functions simplified × annual rate × complexity reduction
        if self.metrics:
            function_count = max(1, self.metrics.method_count)
            base_savings = function_count * self.ANNUAL_MAINTENANCE_RATE
            annual_savings = base_savings * (1 + complexity_reduction_percent)
        else:
            annual_savings = 0

        # Calculate break-even and payback period
        if annual_savings > 0:
            break_even_months = (implementation_cost / annual_savings) * 12
        else:
            break_even_months = float('inf')

        roi_multiplier = annual_savings / implementation_cost if implementation_cost > 0 else 0

        # Generate payback analysis
        payback_analysis = {
            'monthly_savings': annual_savings / 12,
            'break_even_months': break_even_months,
            'annual_savings': annual_savings,
            'three_year_total': annual_savings * 3 - implementation_cost,
            'five_year_total': annual_savings * 5 - implementation_cost
        }

        return ROIEstimate(
            estimated_refactoring_hours=total_hours,
            estimated_implementation_cost_usd=implementation_cost,
            estimated_maintenance_savings_yearly_usd=annual_savings,
            complexity_reduction_percent=complexity_reduction_percent * 100,
            roi_multiplier=roi_multiplier,
            break_even_months=break_even_months,
            payback_period_analysis=payback_analysis
        )


# ============================================================================
# CLI Interface
# ============================================================================

def main():
    """Main CLI interface."""
    parser = argparse.ArgumentParser(
        description="Code Analysis and Refactoring Tool"
    )

    parser.add_argument('--file', type=str,
                       help='Path to code file to analyze')
    parser.add_argument('--directory', type=str,
                       help='Directory to analyze recursively')
    parser.add_argument('--language', type=str, default='python',
                       choices=['python', 'javascript', 'typescript', 'java'],
                       help='Programming language')
    parser.add_argument('--output', type=str,
                       help='Output file for results (JSON)')

    # Analysis options
    parser.add_argument('--smells', action='store_true',
                       help='Detect code smells')
    parser.add_argument('--metrics', action='store_true',
                       help='Calculate complexity metrics')
    parser.add_argument('--generate-plan', action='store_true',
                       help='Generate refactoring plan')
    parser.add_argument('--full-analysis', action='store_true',
                       help='Run all analysis options')

    # Safety validation
    parser.add_argument('--validate-safety', action='store_true',
                       help='Validate refactoring safety')
    parser.add_argument('--min-coverage', type=float, default=0.80,
                       help='Minimum test coverage required')
    parser.add_argument('--test-passing', action='store_true', default=False,
                       help='Indicate that tests are passing')

    # Cost analysis
    parser.add_argument('--estimate-roi', action='store_true',
                       help='Estimate ROI for refactoring')

    # Batch processing
    parser.add_argument('--batch', action='store_true',
                       help='Process directory in batch mode')

    args = parser.parse_args()

    # Validate arguments
    if not args.file and not args.directory:
        parser.print_help()
        sys.exit(1)

    # Create analyzer
    analyzer = RefactoringAnalyzer()

    # Load code
    if args.file:
        if not analyzer.load_file(args.file):
            sys.exit(1)

        # Run analysis
        results = {}

        if args.smells or args.full_analysis:
            results['code_smells'] = [asdict(smell) for smell in analyzer.analyze_code_smells()]

        if args.metrics or args.full_analysis:
            metrics = analyzer.calculate_complexity_metrics()
            results['complexity_metrics'] = asdict(metrics)

        if args.generate_plan or args.full_analysis:
            plan = analyzer.generate_refactoring_plan(test_coverage=args.min_coverage)
            results['refactoring_plan'] = plan

        if args.validate_safety or args.full_analysis:
            safety = analyzer.validate_refactoring_safety(
                test_coverage=args.min_coverage,
                tests_passing=args.test_passing
            )
            results['safety_validation'] = asdict(safety)

        if args.estimate_roi and 'refactoring_plan' in results:
            roi = analyzer.estimate_refactoring_roi(results['refactoring_plan'].get('refactorings', []))
            results['roi_estimate'] = asdict(roi)

        # Output results
        if args.output:
            with open(args.output, 'w') as f:
                json.dump(results, f, indent=2, default=str)
            print(f"Results written to {args.output}")
        else:
            print(json.dumps(results, indent=2, default=str))

    elif args.directory:
        # Batch analysis
        print(f"Analyzing directory: {args.directory}")
        results = {}
        file_count = 0

        for root, dirs, files in os.walk(args.directory):
            for file in files:
                if file.endswith(('.py', '.js', '.ts', '.java')):
                    file_path = os.path.join(root, file)
                    print(f"  Analyzing {file_path}...")

                    analyzer = RefactoringAnalyzer()
                    if analyzer.load_file(file_path):
                        file_results = {
                            'file': file_path,
                            'code_smells': [asdict(smell) for smell in analyzer.analyze_code_smells()],
                            'metrics': asdict(analyzer.calculate_complexity_metrics())
                        }
                        results[file_path] = file_results
                        file_count += 1

        print(f"Analyzed {file_count} files")

        if args.output:
            with open(args.output, 'w') as f:
                json.dump(results, f, indent=2, default=str)
            print(f"Results written to {args.output}")


if __name__ == '__main__':
    main()
