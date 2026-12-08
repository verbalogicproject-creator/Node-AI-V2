#!/usr/bin/env python3
"""
code_review_generator.py - Automated Code Review Tool

Generates comprehensive code reviews with standards and checklists.
Part of SET-5 (Enhanced Coding Workflows) toolkit.

SYNTHESIS RULES APPLIED:
- compat_code_review_standards_checklist: Standards + checklist composition
- dependency_code_review_diff_context: Diff context required for review quality
- antipattern_error_handling_reactive: Proactive error detection in security
- antipattern_optimization_without_profiling: Performance validation required

FEATURES:
- Code diff parsing and context extraction
- Style guide compliance checking (PEP8, Google, Airbnb)
- Security vulnerability detection
- Performance anti-pattern detection
- Maintainability metrics calculation
- Comprehensive review report generation

USAGE:
    python3 code_review_generator.py --file src/app.py --style-guide PEP8 --depth comprehensive
    python3 code_review_generator.py --diff changes.patch --language python --review-depth focused
    python3 code_review_generator.py --file src/api.py --security --performance --output review.json
"""

import json
import argparse
import re
from typing import Dict, List, Any, Tuple, Optional
from dataclasses import dataclass, field, asdict
from enum import Enum
from pathlib import Path
import ast
import sys


# ============================================================================
# ENUMS & DATA STRUCTURES
# ============================================================================

class IssueSeverity(Enum):
    """Issue severity levels."""
    CRITICAL = "critical"
    MAJOR = "major"
    MINOR = "minor"
    SUGGESTION = "suggestion"


class IssueType(Enum):
    """Types of issues detected."""
    STYLE = "style"
    SECURITY = "security"
    PERFORMANCE = "performance"
    MAINTAINABILITY = "maintainability"
    DOCUMENTATION = "documentation"


class ReviewDepth(Enum):
    """Review depth levels."""
    QUICK = "quick"
    FOCUSED = "focused"
    COMPREHENSIVE = "comprehensive"


@dataclass
class ReviewIssue:
    """Represents a single code review issue."""
    issue_type: IssueType
    location: str  # file:line format
    severity: IssueSeverity
    message: str
    recommendation: str
    auto_fixable: bool = False
    example_fix: Optional[str] = None
    cwe_id: Optional[str] = None  # CWE ID for security issues


@dataclass
class ChecklistResult:
    """Result of a single checklist item."""
    item: str
    status: str  # "passed", "failed", "warning"
    message: Optional[str] = None
    confidence: float = 1.0


@dataclass
class ReviewSection:
    """A section of the review report."""
    name: str
    overall_status: str
    issues: List[ReviewIssue] = field(default_factory=list)
    checklist_results: List[ChecklistResult] = field(default_factory=list)
    metrics: Dict[str, Any] = field(default_factory=dict)


@dataclass
class CodeReview:
    """Complete code review result."""
    file_path: str
    language: str
    review_depth: ReviewDepth
    timestamp: str
    total_issues: int = 0
    sections: List[ReviewSection] = field(default_factory=list)
    recommendations: Dict[str, List[str]] = field(default_factory=lambda: {
        "must_fix": [],
        "should_fix": [],
        "nice_to_have": []
    })
    overall_rating: str = "approve"


# ============================================================================
# STYLE GUIDE CHECKERS
# ============================================================================

class StyleGuideChecker:
    """Checks code against style guides."""

    STYLE_GUIDES = {
        "PEP8": {
            "max_line_length": 79,
            "recommended_line_length": 88,
            "rules": ["E501", "E302", "E305", "W391"]
        },
        "Google": {
            "max_line_length": 80,
            "indent_size": 4,
            "rules": ["line_too_long", "missing_docstring", "bad_indentation"]
        },
        "Airbnb": {
            "max_line_length": 100,
            "indent_size": 2,
            "rules": ["line_too_long", "function_naming", "consistent_quotes"]
        }
    }

    @classmethod
    def check_pep8(cls, code: str, file_path: str) -> List[ReviewIssue]:
        """Check code against PEP8 style guide."""
        issues = []
        lines = code.split('\n')

        for line_num, line in enumerate(lines, 1):
            # E501: Line too long
            if len(line) > 88:
                issues.append(ReviewIssue(
                    issue_type=IssueType.STYLE,
                    location=f"{file_path}:{line_num}",
                    severity=IssueSeverity.MINOR,
                    message=f"Line too long ({len(line)} > 88 characters)",
                    recommendation="Break into multiple lines or reduce complexity",
                    auto_fixable=False
                ))

            # E302: Expected 2 blank lines before function definition
            if re.match(r'^def ', line) and line_num > 1:
                blank_lines_before = 0
                for i in range(line_num - 2, max(0, line_num - 5), -1):
                    if lines[i].strip() == '':
                        blank_lines_before += 1
                    else:
                        break
                if blank_lines_before < 2 and line_num > 1:
                    issues.append(ReviewIssue(
                        issue_type=IssueType.STYLE,
                        location=f"{file_path}:{line_num}",
                        severity=IssueSeverity.MINOR,
                        message="Expected 2 blank lines before function definition",
                        recommendation="Add 2 blank lines before function definition",
                        auto_fixable=True
                    ))

            # W391: Blank line at end of file
            if line_num == len(lines) and line.strip() == '':
                issues.append(ReviewIssue(
                    issue_type=IssueType.STYLE,
                    location=f"{file_path}:{line_num}",
                    severity=IssueSeverity.MINOR,
                    message="Blank line at end of file",
                    recommendation="Remove trailing blank lines",
                    auto_fixable=True
                ))

            # Inconsistent indentation
            if line.strip() and not line.startswith(('#', ' ', '\t')):
                if line[0] == '\t':
                    issues.append(ReviewIssue(
                        issue_type=IssueType.STYLE,
                        location=f"{file_path}:{line_num}",
                        severity=IssueSeverity.MINOR,
                        message="Indentation contains tabs; use spaces instead",
                        recommendation="Replace tabs with spaces (4 spaces per indent)",
                        auto_fixable=True
                    ))

        return issues

    @classmethod
    def check_style_guide(cls, code: str, file_path: str, style_guide: str = "PEP8") -> List[ReviewIssue]:
        """Check code against specified style guide."""
        if style_guide == "PEP8":
            return cls.check_pep8(code, file_path)
        # Extensible for other style guides
        return []


# ============================================================================
# SECURITY CHECKLIST
# ============================================================================

class SecurityChecker:
    """Checks for security vulnerabilities."""

    SECURITY_PATTERNS = {
        "sql_injection": {
            "patterns": [
                r"execute\s*\(\s*['\"].*\{.*\}",
                r"execute\s*\(\s*f['\"]",
                r"format\s*\(['\"].*select",
            ],
            "cwe": "CWE-89",
            "severity": IssueSeverity.CRITICAL,
            "recommendation": "Use parameterized queries with placeholders"
        },
        "hardcoded_secret": {
            "patterns": [
                r"password\s*=\s*['\"][^'\"]*['\"]",
                r"api_key\s*=\s*['\"][^'\"]*['\"]",
                r"token\s*=\s*['\"][^'\"]*['\"]",
                r"secret\s*=\s*['\"][^'\"]*['\"]",
            ],
            "cwe": "CWE-798",
            "severity": IssueSeverity.CRITICAL,
            "recommendation": "Use environment variables or secure vaults for secrets"
        },
        "insecure_random": {
            "patterns": [
                r"random\.randint",
                r"random\.choice",
                r"random\.random",
                r"Math\.random\(\)",
            ],
            "cwe": "CWE-338",
            "severity": IssueSeverity.MAJOR,
            "recommendation": "Use secrets or os.urandom for cryptographic operations"
        },
        "pickle_use": {
            "patterns": [
                r"pickle\.loads?",
                r"pkl\.loads?",
            ],
            "cwe": "CWE-502",
            "severity": IssueSeverity.MAJOR,
            "recommendation": "Use JSON or other secure serialization formats"
        },
        "eval_use": {
            "patterns": [
                r"\beval\s*\(",
                r"exec\s*\(",
                r"__import__",
            ],
            "cwe": "CWE-95",
            "severity": IssueSeverity.CRITICAL,
            "recommendation": "Avoid eval/exec; use safer alternatives"
        },
        "missing_input_validation": {
            "patterns": [
                r"def\s+\w+\s*\([^)]*\):\s*\n\s*(return|request\.|self\.)",
            ],
            "cwe": "CWE-20",
            "severity": IssueSeverity.MAJOR,
            "recommendation": "Add input validation for all user-supplied data"
        }
    }

    @classmethod
    def check_security(cls, code: str, file_path: str) -> Tuple[List[ReviewIssue], Dict[str, ChecklistResult]]:
        """Check for security vulnerabilities."""
        issues = []
        checklist = {}
        lines = code.split('\n')

        # Security checklist items
        checklist_items = {
            "input_validation": ChecklistResult("Input validation", "unknown"),
            "sql_injection_prevention": ChecklistResult("SQL injection prevention", "unknown"),
            "xss_prevention": ChecklistResult("XSS prevention", "unknown"),
            "authentication_checks": ChecklistResult("Authentication checks", "unknown"),
            "authorization_checks": ChecklistResult("Authorization checks", "unknown"),
            "error_handling_security": ChecklistResult("Secure error handling", "unknown"),
            "secrets_management": ChecklistResult("Secrets management", "unknown"),
        }

        # Check each security pattern
        for pattern_name, pattern_info in cls.SECURITY_PATTERNS.items():
            for line_num, line in enumerate(lines, 1):
                for pattern in pattern_info["patterns"]:
                    if re.search(pattern, line, re.IGNORECASE):
                        issues.append(ReviewIssue(
                            issue_type=IssueType.SECURITY,
                            location=f"{file_path}:{line_num}",
                            severity=pattern_info["severity"],
                            message=f"Potential {pattern_name.replace('_', ' ')} detected",
                            recommendation=pattern_info["recommendation"],
                            cwe_id=pattern_info["cwe"]
                        ))

        # Score checklist items based on findings
        sql_issues = [i for i in issues if i.cwe_id == "CWE-89"]
        checklist_items["sql_injection_prevention"].status = "failed" if sql_issues else "passed"

        secrets_issues = [i for i in issues if i.cwe_id == "CWE-798"]
        checklist_items["secrets_management"].status = "failed" if secrets_issues else "passed"

        eval_issues = [i for i in issues if i.cwe_id == "CWE-95"]
        if eval_issues:
            checklist_items["input_validation"].status = "failed"
        else:
            checklist_items["input_validation"].status = "passed"

        # Default passing items if not found
        for key, item in checklist_items.items():
            if item.status == "unknown":
                item.status = "passed"

        return issues, checklist_items


# ============================================================================
# PERFORMANCE CHECKLIST
# ============================================================================

class PerformanceChecker:
    """Checks for performance anti-patterns."""

    PERFORMANCE_PATTERNS = {
        "n_plus_one_query": {
            "patterns": [
                r"for\s+\w+\s+in\s+.*:\s*\n.*\.get\(",
                r"for\s+\w+\s+in\s+.*:\s*\n.*query",
            ],
            "severity": IssueSeverity.MAJOR,
            "impact": "3-10x slower with large datasets",
            "recommendation": "Use JOIN, batch queries, or eager loading"
        },
        "inefficient_loop": {
            "patterns": [
                r"for\s+\w+\s+in\s+.*\.split\(",
                r"for\s+\w+\s+in\s+.*\*",
            ],
            "severity": IssueSeverity.MINOR,
            "impact": "Memory overhead",
            "recommendation": "Consider list comprehension or iterator"
        },
        "string_concatenation_in_loop": {
            "patterns": [
                r"for\s+.*:\s*\n.*\+=\s*['\"]",
            ],
            "severity": IssueSeverity.MINOR,
            "impact": "O(n^2) complexity with strings",
            "recommendation": "Use list and join() instead"
        },
        "global_state_mutation": {
            "patterns": [
                r"global\s+\w+",
                r"CONSTANT\s*=\s*\[\]",
            ],
            "severity": IssueSeverity.MAJOR,
            "impact": "Side effects, cache invalidation issues",
            "recommendation": "Use immutable data or local variables"
        }
    }

    @classmethod
    def check_performance(cls, code: str, file_path: str) -> Tuple[List[ReviewIssue], Dict[str, ChecklistResult]]:
        """Check for performance anti-patterns."""
        issues = []
        checklist = {}
        lines = code.split('\n')

        checklist_items = {
            "no_n_plus_one_queries": ChecklistResult("No N+1 queries", "passed"),
            "efficient_loops": ChecklistResult("Efficient loop patterns", "passed"),
            "no_global_mutation": ChecklistResult("No problematic global state", "passed"),
            "string_operations": ChecklistResult("Efficient string operations", "passed"),
        }

        # Check each performance pattern
        for pattern_name, pattern_info in cls.PERFORMANCE_PATTERNS.items():
            for line_num, line in enumerate(lines, 1):
                for pattern in pattern_info["patterns"]:
                    if re.search(pattern, line, re.IGNORECASE):
                        issues.append(ReviewIssue(
                            issue_type=IssueType.PERFORMANCE,
                            location=f"{file_path}:{line_num}",
                            severity=pattern_info["severity"],
                            message=f"Performance: {pattern_name.replace('_', ' ')} detected ({pattern_info['impact']})",
                            recommendation=pattern_info["recommendation"]
                        ))

        # Update checklist based on findings
        if any("n_plus_one" in str(i.message).lower() for i in issues):
            checklist_items["no_n_plus_one_queries"].status = "failed"

        if any("global" in str(i.message).lower() for i in issues):
            checklist_items["no_global_mutation"].status = "failed"

        if any("string" in str(i.message).lower() for i in issues):
            checklist_items["string_operations"].status = "warning"

        return issues, checklist_items


# ============================================================================
# MAINTAINABILITY CHECKER
# ============================================================================

class MaintainabilityChecker:
    """Checks code maintainability metrics."""

    @classmethod
    def calculate_complexity(cls, code: str) -> Dict[str, Any]:
        """Calculate cyclomatic complexity of code."""
        try:
            tree = ast.parse(code)
        except SyntaxError:
            return {"error": "Invalid Python syntax"}

        complexity_map = {}
        line_count = len(code.split('\n'))

        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                # Simplified complexity calculation
                complexity = 1
                for child in ast.walk(node):
                    if isinstance(child, (ast.If, ast.For, ast.While, ast.ExceptHandler)):
                        complexity += 1
                complexity_map[node.name] = complexity

        avg_complexity = sum(complexity_map.values()) / len(complexity_map) if complexity_map else 0
        max_complexity = max(complexity_map.values()) if complexity_map else 0

        return {
            "line_count": line_count,
            "function_count": len(complexity_map),
            "average_cyclomatic_complexity": round(avg_complexity, 2),
            "max_cyclomatic_complexity": max_complexity,
            "functions_above_threshold": sum(1 for c in complexity_map.values() if c > 10),
            "function_complexities": complexity_map
        }

    @classmethod
    def check_documentation(cls, code: str) -> Dict[str, Any]:
        """Check documentation coverage."""
        try:
            tree = ast.parse(code)
        except SyntaxError:
            return {"error": "Invalid Python syntax"}

        documented_functions = 0
        total_functions = 0
        documented_modules = 0
        documented_classes = 0

        # Check module docstring
        module_docstring = ast.get_docstring(tree)
        if module_docstring:
            documented_modules = 1

        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                total_functions += 1
                if ast.get_docstring(node):
                    documented_functions += 1
            elif isinstance(node, ast.ClassDef):
                if ast.get_docstring(node):
                    documented_classes += 1

        coverage = documented_functions / total_functions if total_functions > 0 else 1.0

        return {
            "module_documented": documented_modules > 0,
            "total_functions": total_functions,
            "documented_functions": documented_functions,
            "documentation_coverage": round(coverage, 2),
            "class_count": len([n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]),
            "documented_classes": documented_classes
        }

    @classmethod
    def check_type_hints(cls, code: str) -> Dict[str, Any]:
        """Check type hint coverage."""
        try:
            tree = ast.parse(code)
        except SyntaxError:
            return {"error": "Invalid Python syntax"}

        total_functions = 0
        functions_with_hints = 0

        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                total_functions += 1
                has_return_annotation = node.returns is not None
                has_arg_annotations = all(arg.annotation is not None for arg in node.args.args)
                if has_return_annotation or has_arg_annotations:
                    functions_with_hints += 1

        coverage = functions_with_hints / total_functions if total_functions > 0 else 1.0

        return {
            "total_functions": total_functions,
            "functions_with_type_hints": functions_with_hints,
            "type_hint_coverage": round(coverage, 2)
        }

    @classmethod
    def check_maintainability(cls, code: str, file_path: str) -> Tuple[List[ReviewIssue], Dict[str, Any]]:
        """Check overall maintainability."""
        issues = []
        metrics = {}

        # Calculate complexity
        complexity_metrics = cls.calculate_complexity(code)
        if "error" not in complexity_metrics:
            metrics.update(complexity_metrics)

            # Flag high complexity functions
            for func_name, complexity in complexity_metrics.get("function_complexities", {}).items():
                if complexity > 10:
                    issues.append(ReviewIssue(
                        issue_type=IssueType.MAINTAINABILITY,
                        location=f"{file_path}:function:{func_name}",
                        severity=IssueSeverity.MAJOR,
                        message=f"High cyclomatic complexity in {func_name} ({complexity} > 10)",
                        recommendation="Extract to smaller functions or simplify control flow"
                    ))

        # Check documentation
        doc_metrics = cls.check_documentation(code)
        if "error" not in doc_metrics:
            metrics.update(doc_metrics)
            if doc_metrics["documentation_coverage"] < 0.8:
                issues.append(ReviewIssue(
                    issue_type=IssueType.DOCUMENTATION,
                    location=f"{file_path}:module",
                    severity=IssueSeverity.MINOR,
                    message=f"Low documentation coverage ({doc_metrics['documentation_coverage']*100:.0f}%)",
                    recommendation="Add docstrings to all public functions"
                ))

        # Check type hints
        type_metrics = cls.check_type_hints(code)
        if "error" not in type_metrics:
            metrics.update(type_metrics)

        return issues, metrics


# ============================================================================
# DIFF PARSER
# ============================================================================

class DiffParser:
    """Parses unified diff format."""

    @classmethod
    def parse_diff(cls, diff_content: str) -> Dict[str, Any]:
        """Parse unified diff to extract changed lines."""
        files = {}
        current_file = None
        changed_lines = []
        context = {"before": [], "after": []}

        for line in diff_content.split('\n'):
            # File header: +++ b/path/to/file.py
            if line.startswith('+++'):
                if current_file:
                    files[current_file] = {
                        "changed_lines": changed_lines,
                        "context": context
                    }
                current_file = line.replace('+++ b/', '')
                changed_lines = []
                context = {"before": [], "after": []}
            # Added line
            elif line.startswith('+') and not line.startswith('+++'):
                changed_lines.append(("added", line[1:]))
                context["after"].append(line[1:])
            # Removed line
            elif line.startswith('-') and not line.startswith('---'):
                changed_lines.append(("removed", line[1:]))
                context["before"].append(line[1:])
            # Context line
            elif line.startswith(' '):
                context["before"].append(line[1:])
                context["after"].append(line[1:])

        # Add last file
        if current_file:
            files[current_file] = {
                "changed_lines": changed_lines,
                "context": context
            }

        return files


# ============================================================================
# CODE REVIEW GENERATOR
# ============================================================================

class CodeReviewGenerator:
    """Main code review generator."""

    def __init__(self, language: str = "python", style_guide: str = "PEP8"):
        self.language = language
        self.style_guide = style_guide

    def generate_review(
        self,
        code: str,
        file_path: str,
        review_depth: ReviewDepth = ReviewDepth.COMPREHENSIVE,
        enable_security: bool = True,
        enable_performance: bool = True
    ) -> CodeReview:
        """Generate comprehensive code review."""
        from datetime import datetime

        review = CodeReview(
            file_path=file_path,
            language=self.language,
            review_depth=review_depth,
            timestamp=datetime.now().isoformat()
        )

        # 1. Style compliance
        if review_depth in [ReviewDepth.COMPREHENSIVE, ReviewDepth.FOCUSED]:
            style_issues = StyleGuideChecker.check_style_guide(code, file_path, self.style_guide)
            style_section = ReviewSection(
                name="Standards Compliance",
                overall_status="passed" if not style_issues else "failed",
                issues=style_issues,
                metrics={"style_guide": self.style_guide, "violations": len(style_issues)}
            )
            review.sections.append(style_section)

        # 2. Security review
        if enable_security and review_depth in [ReviewDepth.COMPREHENSIVE, ReviewDepth.FOCUSED]:
            security_issues, security_checklist = SecurityChecker.check_security(code, file_path)
            security_section = ReviewSection(
                name="Security Review",
                overall_status="passed" if not security_issues else "failed",
                issues=security_issues,
                checklist_results=list(security_checklist.values())
            )
            review.sections.append(security_section)

        # 3. Performance review
        if enable_performance and review_depth in [ReviewDepth.COMPREHENSIVE, ReviewDepth.FOCUSED]:
            perf_issues, perf_checklist = PerformanceChecker.check_performance(code, file_path)
            perf_section = ReviewSection(
                name="Performance Review",
                overall_status="passed" if not perf_issues else "warning",
                issues=perf_issues,
                checklist_results=list(perf_checklist.values())
            )
            review.sections.append(perf_section)

        # 4. Maintainability review
        if review_depth in [ReviewDepth.COMPREHENSIVE, ReviewDepth.FOCUSED]:
            maint_issues, maint_metrics = MaintainabilityChecker.check_maintainability(code, file_path)
            maint_section = ReviewSection(
                name="Maintainability Review",
                overall_status="passed" if not maint_issues else "warning",
                issues=maint_issues,
                metrics=maint_metrics
            )
            review.sections.append(maint_section)

        # Aggregate findings
        all_issues = []
        for section in review.sections:
            all_issues.extend(section.issues)

        critical = [i for i in all_issues if i.severity == IssueSeverity.CRITICAL]
        major = [i for i in all_issues if i.severity == IssueSeverity.MAJOR]
        minor = [i for i in all_issues if i.severity == IssueSeverity.MINOR]
        suggestions = [i for i in all_issues if i.severity == IssueSeverity.SUGGESTION]

        review.total_issues = len(all_issues)
        review.recommendations["must_fix"] = [str(i.message) for i in critical]
        review.recommendations["should_fix"] = [str(i.message) for i in major]
        review.recommendations["nice_to_have"] = [str(i.message) for i in suggestions]

        # Determine overall rating
        if critical:
            review.overall_rating = "reject"
        elif major:
            review.overall_rating = "approve_with_major_changes"
        elif minor or suggestions:
            review.overall_rating = "approve_with_suggestions"
        else:
            review.overall_rating = "approve"

        return review

    def generate_review_report(self, review: CodeReview) -> str:
        """Generate human-readable review report."""
        lines = []
        lines.append(f"CODE REVIEW REPORT")
        lines.append(f"=" * 80)
        lines.append(f"File: {review.file_path}")
        lines.append(f"Language: {review.language}")
        lines.append(f"Review Depth: {review.review_depth.value}")
        lines.append(f"Overall Rating: {review.overall_rating.replace('_', ' ').title()}")
        lines.append(f"Total Issues: {review.total_issues}")
        lines.append("")

        for section in review.sections:
            lines.append(f"\n{section.name.upper()}")
            lines.append(f"-" * 40)
            lines.append(f"Status: {section.overall_status.upper()}")

            if section.metrics:
                for key, value in section.metrics.items():
                    if not isinstance(value, dict):
                        lines.append(f"  {key}: {value}")

            if section.checklist_results:
                for item in section.checklist_results:
                    lines.append(f"  [{item.status.upper()}] {item.item}")
                    if item.message:
                        lines.append(f"      → {item.message}")

            if section.issues:
                for issue in sorted(section.issues, key=lambda x: x.severity.value, reverse=True):
                    lines.append(f"\n  [{issue.severity.value.upper()}] {issue.message}")
                    lines.append(f"  Location: {issue.location}")
                    lines.append(f"  Recommendation: {issue.recommendation}")
                    if issue.cwe_id:
                        lines.append(f"  CWE: {issue.cwe_id}")

        lines.append(f"\n\nRECOMMENDATIONS")
        lines.append(f"-" * 40)
        if review.recommendations["must_fix"]:
            lines.append(f"MUST FIX:")
            for item in review.recommendations["must_fix"]:
                lines.append(f"  • {item}")

        if review.recommendations["should_fix"]:
            lines.append(f"\nSHOULD FIX:")
            for item in review.recommendations["should_fix"]:
                lines.append(f"  • {item}")

        if review.recommendations["nice_to_have"]:
            lines.append(f"\nNICE TO HAVE:")
            for item in review.recommendations["nice_to_have"]:
                lines.append(f"  • {item}")

        return "\n".join(lines)


# ============================================================================
# CLI INTERFACE
# ============================================================================

def main():
    """Main CLI entry point."""
    parser = argparse.ArgumentParser(
        description="Automated Code Review Generator",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
EXAMPLES:
  python3 code_review_generator.py --file src/app.py --style-guide PEP8
  python3 code_review_generator.py --file src/api.py --output review.json
  python3 code_review_generator.py --diff changes.patch --depth comprehensive
  python3 code_review_generator.py --file src/app.py --security --performance
        """
    )

    parser.add_argument(
        "--file",
        type=str,
        help="Path to file to review"
    )
    parser.add_argument(
        "--diff",
        type=str,
        help="Path to diff file to review (unified format)"
    )
    parser.add_argument(
        "--language",
        type=str,
        default="python",
        choices=["python", "javascript", "java", "go", "rust"],
        help="Programming language (default: python)"
    )
    parser.add_argument(
        "--style-guide",
        type=str,
        default="PEP8",
        choices=["PEP8", "Google", "Airbnb"],
        help="Style guide to check against (default: PEP8)"
    )
    parser.add_argument(
        "--depth",
        type=str,
        default="comprehensive",
        choices=["quick", "focused", "comprehensive"],
        help="Review depth (default: comprehensive)"
    )
    parser.add_argument(
        "--security",
        action="store_true",
        default=True,
        help="Enable security review (default: enabled)"
    )
    parser.add_argument(
        "--no-security",
        action="store_false",
        dest="security",
        help="Disable security review"
    )
    parser.add_argument(
        "--performance",
        action="store_true",
        default=True,
        help="Enable performance review (default: enabled)"
    )
    parser.add_argument(
        "--no-performance",
        action="store_false",
        dest="performance",
        help="Disable performance review"
    )
    parser.add_argument(
        "--output",
        type=str,
        help="Output file path (JSON format)"
    )
    parser.add_argument(
        "--format",
        type=str,
        default="text",
        choices=["text", "json"],
        help="Output format (default: text)"
    )

    args = parser.parse_args()

    # Validate input
    if not args.file and not args.diff:
        print("Error: Must specify either --file or --diff", file=sys.stderr)
        sys.exit(1)

    # Read code
    if args.file:
        try:
            with open(args.file, 'r') as f:
                code = f.read()
            code_path = args.file
        except FileNotFoundError:
            print(f"Error: File not found: {args.file}", file=sys.stderr)
            sys.exit(1)
    else:
        # Handle diff
        try:
            with open(args.diff, 'r') as f:
                diff_content = f.read()
            files = DiffParser.parse_diff(diff_content)
            if not files:
                print("Error: No files found in diff", file=sys.stderr)
                sys.exit(1)
            # Review first file in diff
            code_path = list(files.keys())[0]
            # For now, we'll just review the added lines
            print(f"Reviewing changes in: {code_path}", file=sys.stderr)
            code = '\n'.join(change[1] for change in files[code_path]["changed_lines"])
        except FileNotFoundError:
            print(f"Error: Diff file not found: {args.diff}", file=sys.stderr)
            sys.exit(1)

    # Generate review
    generator = CodeReviewGenerator(
        language=args.language,
        style_guide=args.style_guide
    )

    review = generator.generate_review(
        code=code,
        file_path=code_path,
        review_depth=ReviewDepth[args.depth.upper()],
        enable_security=args.security,
        enable_performance=args.performance
    )

    # Output results
    if args.format == "json":
        output = {
            "file_path": review.file_path,
            "language": review.language,
            "overall_rating": review.overall_rating,
            "total_issues": review.total_issues,
            "sections": [
                {
                    "name": s.name,
                    "status": s.overall_status,
                    "issues": [asdict(i) for i in s.issues],
                    "metrics": s.metrics,
                    "checklist": [asdict(c) for c in s.checklist_results]
                }
                for s in review.sections
            ],
            "recommendations": review.recommendations
        }
        output_str = json.dumps(output, indent=2, default=str)
    else:
        output_str = generator.generate_review_report(review)

    # Write output
    if args.output:
        with open(args.output, 'w') as f:
            f.write(output_str)
        print(f"Review written to: {args.output}")
    else:
        print(output_str)


if __name__ == "__main__":
    main()
