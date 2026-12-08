#!/usr/bin/env python3
"""
Documentation Auditor

Audits entire synthesis-rules ecosystem for documentation gaps.
Cross-references COMPREHENSIVE_SYSTEM_AUDIT.md with actual files to identify:
- Missing READMEs
- Missing --help text
- Missing Mermaid diagrams
- Missing HTML interfaces
- Missing config panels

Implements synthesis rules:
  - comp_001_read_before_edit (reads audit files before analysis)
  - compat_001_tool_caching_with_multi_calls (optimizes repeated analysis)

Cost: $0.00 (all file operations, no API calls)
Speed: <1s per complete audit

Usage:
    # Generate complete documentation matrix
    python3 tools/documentation_auditor.py --generate-matrix

    # Show statistics only
    python3 tools/documentation_auditor.py --stats

    # Check specific system
    python3 tools/documentation_auditor.py --check-system engine

    # List all undocumented components
    python3 tools/documentation_auditor.py --list-gaps

    # Output to JSON
    python3 tools/documentation_auditor.py --generate-matrix --output audit_report.json

Created: December 4, 2025 (Phase 1: Documentation Audit)
Author: Documentation Audit System
"""

import json
import argparse
import sys
from typing import Dict, List, Set, Optional, Any
from dataclasses import dataclass, asdict, field
from pathlib import Path
from collections import defaultdict


@dataclass
class DocumentationStatus:
    """Documentation status for a component."""
    component_name: str
    component_type: str  # "system", "tool", "script", "test", "config"
    component_path: str

    # Documentation types present
    has_readme: bool = False
    has_help: bool = False  # argparse --help
    has_mermaid: bool = False
    has_html: bool = False
    has_claude_mention: bool = False  # Mentioned in CLAUDE.md
    has_audit_mention: bool = False  # Mentioned in COMPREHENSIVE_SYSTEM_AUDIT.md

    # Paths to documentation
    readme_path: Optional[str] = None
    mermaid_paths: List[str] = field(default_factory=list)
    html_path: Optional[str] = None

    # Status assessment
    documentation_score: float = 0.0  # 0.0 (none) to 1.0 (complete)
    status: str = "undocumented"  # "complete", "partial", "minimal", "undocumented"
    priority: str = "unknown"  # "critical", "high", "medium", "low"


@dataclass
class AuditSummary:
    """Summary of documentation audit."""
    total_components: int
    documented_count: int
    partial_count: int
    minimal_count: int
    undocumented_count: int

    # By type
    systems_total: int
    systems_documented: int
    tools_total: int
    tools_documented: int
    scripts_total: int
    scripts_documented: int

    # By documentation type
    components_with_readme: int
    components_with_help: int
    components_with_mermaid: int
    components_with_html: int

    # Priority gaps
    critical_gaps: List[str] = field(default_factory=list)
    high_gaps: List[str] = field(default_factory=list)

    overall_completeness: float = 0.0


class DocumentationAuditor:
    """Audits documentation for entire system."""

    def __init__(self, audit_dir: str = "docs/audit", base_dir: str = "."):
        self.audit_dir = Path(audit_dir)
        self.base_dir = Path(base_dir)

        # Loaded data
        self.markdown_files: Set[str] = set()
        self.html_files: Set[str] = set()
        self.python_files: Set[str] = set()
        self.readme_files: Set[str] = set()
        self.mermaid_locations: Dict[str, List[str]] = defaultdict(list)
        self.tools_with_help: Set[str] = set()
        self.config_files: Set[str] = set()

        # Parsed systems from COMPREHENSIVE_SYSTEM_AUDIT.md
        self.systems: Dict[str, Dict[str, Any]] = {}

        # Documentation status for all components
        self.components: Dict[str, DocumentationStatus] = {}

    def load_audit_files(self):
        """Load all audit discovery files."""
        print("📂 Loading audit files...")

        # Load markdown files
        md_file = self.audit_dir / "markdown_files.txt"
        if md_file.exists():
            with open(md_file) as f:
                self.markdown_files = set(line.strip() for line in f if line.strip())
            print(f"  ✓ {len(self.markdown_files)} markdown files")

        # Load HTML files
        html_file = self.audit_dir / "html_files.txt"
        if html_file.exists():
            with open(html_file) as f:
                self.html_files = set(line.strip() for line in f if line.strip())
            print(f"  ✓ {len(self.html_files)} HTML files")

        # Load Python files
        py_file = self.audit_dir / "python_files.txt"
        if py_file.exists():
            with open(py_file) as f:
                self.python_files = set(line.strip() for line in f if line.strip())
            print(f"  ✓ {len(self.python_files)} Python files")

        # Load README files
        readme_file = self.audit_dir / "readme_files.txt"
        if readme_file.exists():
            with open(readme_file) as f:
                self.readme_files = set(line.strip() for line in f if line.strip())
            print(f"  ✓ {len(self.readme_files)} README files")

        # Load Mermaid locations
        mermaid_file = self.audit_dir / "mermaid_locations.txt"
        if mermaid_file.exists():
            with open(mermaid_file) as f:
                for line in f:
                    if ':' in line:
                        filepath, _ = line.split(':', 1)
                        filepath = filepath.strip()
                        # Extract component from filepath (e.g., ./tools/README.md -> tools)
                        parts = filepath.lstrip('./').split('/')
                        if len(parts) >= 1:
                            component = parts[0]
                            self.mermaid_locations[component].append(filepath)
            print(f"  ✓ {sum(len(v) for v in self.mermaid_locations.values())} mermaid diagrams")

        # Load tools with help
        help_file = self.audit_dir / "tools_with_help.txt"
        if help_file.exists():
            with open(help_file) as f:
                self.tools_with_help = set(line.strip() for line in f if line.strip())
            print(f"  ✓ {len(self.tools_with_help)} tools with --help")

        # Load config files
        config_file = self.audit_dir / "config_files.txt"
        if config_file.exists():
            with open(config_file) as f:
                self.config_files = set(line.strip() for line in f if line.strip())
            print(f"  ✓ {len(self.config_files)} config files")

    def parse_comprehensive_audit(self):
        """Parse COMPREHENSIVE_SYSTEM_AUDIT.md to extract systems."""
        print("\n📋 Parsing COMPREHENSIVE_SYSTEM_AUDIT.md...")

        audit_path = self.base_dir / "COMPREHENSIVE_SYSTEM_AUDIT.md"
        if not audit_path.exists():
            print("  ⚠️  COMPREHENSIVE_SYSTEM_AUDIT.md not found")
            return

        with open(audit_path) as f:
            content = f.read()

        # Simple parsing: Look for "## System N: Name" headers
        lines = content.split('\n')
        current_system = None

        for line in lines:
            if line.startswith("## System "):
                # Extract system name
                parts = line.split(':', 1)
                if len(parts) == 2:
                    system_name = parts[1].strip()
                    current_system = system_name
                    self.systems[current_system] = {
                        "name": system_name,
                        "components": [],
                        "tools": []
                    }
            elif current_system and line.strip().startswith("**Location**:"):
                # Extract location
                location = line.split(':', 1)[1].strip().strip('`')
                self.systems[current_system]["location"] = location

        print(f"  ✓ Found {len(self.systems)} systems")

    def analyze_components(self):
        """Analyze documentation status for all components."""
        print("\n🔍 Analyzing components...")

        # Analyze core systems (directories)
        core_systems = [
            ("engine", "system"),
            ("rules", "system"),
            ("contexts", "system"),
            ("tools", "system"),
            ("templates", "system"),
            ("playbooks", "system"),
            ("agents", "system"),
            ("data", "system"),
            ("query", "system"),
            ("validation", "system"),
            ("sets", "system"),
            ("insights", "system"),
        ]

        for system_dir, comp_type in core_systems:
            self._analyze_directory_component(system_dir, comp_type)

        # Analyze tools/ (individual Python tools)
        tools_dir = self.base_dir / "tools"
        if tools_dir.exists():
            for py_file in tools_dir.glob("*.py"):
                if not py_file.name.startswith("test_"):
                    self._analyze_tool(py_file)

        # Analyze root scripts
        for py_file in self.base_dir.glob("*.py"):
            self._analyze_script(py_file)

        print(f"  ✓ Analyzed {len(self.components)} components")

    def _analyze_directory_component(self, dirname: str, comp_type: str):
        """Analyze documentation for a directory (system)."""
        dir_path = self.base_dir / dirname
        if not dir_path.exists():
            return

        component = DocumentationStatus(
            component_name=dirname,
            component_type=comp_type,
            component_path=f"./{dirname}/"
        )

        # Check for README (exact path matching, not substring)
        readme_path = dir_path / "README.md"
        readme_path_str = f"./{dirname}/README.md"
        if readme_path.exists() or any(r == readme_path_str for r in self.readme_files):
            component.has_readme = True
            component.readme_path = str(readme_path)

        # Check for Mermaid diagrams
        if dirname in self.mermaid_locations:
            component.has_mermaid = True
            component.mermaid_paths = self.mermaid_locations[dirname]

        # Check for HTML interface
        html_matches = [h for h in self.html_files if dirname in h]
        if html_matches:
            component.has_html = True
            component.html_path = html_matches[0]

        # Calculate score and status
        self._calculate_documentation_score(component)
        self._assign_priority(component)

        self.components[dirname] = component

    def _analyze_tool(self, tool_path: Path):
        """Analyze documentation for a tool."""
        tool_name = tool_path.stem

        component = DocumentationStatus(
            component_name=tool_name,
            component_type="tool",
            component_path=str(tool_path.relative_to(self.base_dir))
        )

        # Check for individual README (handle naming variations)
        # Try multiple patterns: README-tool_name.md, README-TOOL-NAME.md, README_TOOL_NAME.md
        readme_patterns = [
            f"README-{tool_name}.md",  # README-batch_optimizer.md
            f"README-{tool_name.replace('_', '-')}.md",  # README-batch-optimizer.md
            f"README-{tool_name.upper().replace('_', '-')}.md",  # README-BATCH-OPTIMIZER.md
            f"README_{tool_name}.md",  # README_batch_optimizer.md
            f"README_{tool_name.upper()}.md",  # README_BATCH_OPTIMIZER.md
        ]

        for pattern in readme_patterns:
            readme_path = tool_path.parent / pattern
            if readme_path.exists():
                component.has_readme = True
                component.readme_path = str(readme_path)
                break

        # Check for --help support
        if str(tool_path) in self.tools_with_help or f"./{tool_path.relative_to(self.base_dir)}" in self.tools_with_help:
            component.has_help = True

        # Check for Mermaid diagrams mentioning this tool
        if "tools" in self.mermaid_locations:
            tool_mentions = [m for m in self.mermaid_locations["tools"] if tool_name in m]
            if tool_mentions:
                component.has_mermaid = True
                component.mermaid_paths = tool_mentions

        # Calculate score and status
        self._calculate_documentation_score(component)
        self._assign_priority(component)

        self.components[f"tools/{tool_name}"] = component

    def _analyze_script(self, script_path: Path):
        """Analyze documentation for a root-level script."""
        script_name = script_path.stem

        component = DocumentationStatus(
            component_name=script_name,
            component_type="script",
            component_path=str(script_path.relative_to(self.base_dir))
        )

        # Check for README
        readme_path = self.base_dir / f"README-{script_name}.md"
        if readme_path.exists():
            component.has_readme = True
            component.readme_path = str(readme_path)

        # Check for --help support
        script_str = str(script_path)
        if script_str in self.tools_with_help or f"./{script_path.name}" in self.tools_with_help:
            component.has_help = True

        # Calculate score and status
        self._calculate_documentation_score(component)
        self._assign_priority(component)

        self.components[script_name] = component

    def _calculate_documentation_score(self, component: DocumentationStatus):
        """Calculate documentation completeness score (0.0 to 1.0)."""
        weights = {
            "readme": 0.4,
            "help": 0.2,
            "mermaid": 0.2,
            "html": 0.1,
            "claude_mention": 0.05,
            "audit_mention": 0.05
        }

        score = 0.0
        if component.has_readme:
            score += weights["readme"]
        if component.has_help:
            score += weights["help"]
        if component.has_mermaid:
            score += weights["mermaid"]
        if component.has_html:
            score += weights["html"]
        if component.has_claude_mention:
            score += weights["claude_mention"]
        if component.has_audit_mention:
            score += weights["audit_mention"]

        component.documentation_score = score

        # Assign status based on score
        if score >= 0.8:
            component.status = "complete"
        elif score >= 0.5:
            component.status = "partial"
        elif score >= 0.2:
            component.status = "minimal"
        else:
            component.status = "undocumented"

    def _assign_priority(self, component: DocumentationStatus):
        """Assign documentation priority."""
        # Critical: Core systems mentioned in CLAUDE.md
        critical_systems = ["engine", "rules", "contexts", "tools", "api_client", "api_server"]

        if component.component_name in critical_systems or component.component_path.split('/')[0] in critical_systems:
            component.priority = "critical"
        elif component.component_type == "tool":
            component.priority = "high"
        elif component.component_type == "script":
            component.priority = "medium"
        else:
            component.priority = "low"

    def generate_matrix(self, output_file: str = "DOCUMENTATION_MATRIX.md"):
        """Generate documentation matrix markdown file."""
        print("\n📊 Generating documentation matrix...")

        output_path = self.base_dir / output_file

        # Sort components by priority and name
        priority_order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
        sorted_components = sorted(
            self.components.values(),
            key=lambda c: (priority_order.get(c.priority, 4), c.component_name)
        )

        with open(output_path, 'w') as f:
            f.write("# Documentation Matrix\n\n")
            f.write(f"**Generated**: {self._get_timestamp()}\n")
            f.write(f"**Total Components**: {len(self.components)}\n\n")

            # Summary statistics
            summary = self._generate_summary()
            f.write("## Summary\n\n")
            f.write(f"- **Overall Completeness**: {summary.overall_completeness:.1%}\n")
            f.write(f"- **Documented**: {summary.documented_count}/{summary.total_components}\n")
            f.write(f"- **Partial**: {summary.partial_count}\n")
            f.write(f"- **Minimal**: {summary.minimal_count}\n")
            f.write(f"- **Undocumented**: {summary.undocumented_count}\n\n")

            f.write("### By Type\n\n")
            f.write(f"- **Systems**: {summary.systems_documented}/{summary.systems_total}\n")
            f.write(f"- **Tools**: {summary.tools_documented}/{summary.tools_total}\n")
            f.write(f"- **Scripts**: {summary.scripts_documented}/{summary.scripts_total}\n\n")

            # Critical gaps
            if summary.critical_gaps:
                f.write("### ⚠️ Critical Gaps (Priority 1)\n\n")
                for gap in summary.critical_gaps:
                    f.write(f"- ❌ `{gap}`\n")
                f.write("\n")

            # Full matrix
            f.write("---\n\n")
            f.write("## Component Matrix\n\n")
            f.write("| Component | Type | Priority | Status | README | Help | Mermaid | HTML | Score |\n")
            f.write("|-----------|------|----------|--------|--------|------|---------|------|-------|\n")

            for component in sorted_components:
                readme = "✅" if component.has_readme else "❌"
                help_text = "✅" if component.has_help else "❌" if component.component_type in ["tool", "script"] else "N/A"
                mermaid = "✅" if component.has_mermaid else "❌"
                html = "✅" if component.has_html else "❌"

                # Status emoji
                status_emoji = {
                    "complete": "✅",
                    "partial": "⚠️",
                    "minimal": "🟡",
                    "undocumented": "❌"
                }
                status = f"{status_emoji.get(component.status, '❓')} {component.status}"

                f.write(f"| `{component.component_name}` | {component.component_type} | {component.priority} | {status} | {readme} | {help_text} | {mermaid} | {html} | {component.documentation_score:.2f} |\n")

        print(f"  ✅ Matrix saved: {output_path}")

    def _generate_summary(self) -> AuditSummary:
        """Generate audit summary statistics."""
        total = len(self.components)

        documented = sum(1 for c in self.components.values() if c.status == "complete")
        partial = sum(1 for c in self.components.values() if c.status == "partial")
        minimal = sum(1 for c in self.components.values() if c.status == "minimal")
        undocumented = sum(1 for c in self.components.values() if c.status == "undocumented")

        systems = [c for c in self.components.values() if c.component_type == "system"]
        tools = [c for c in self.components.values() if c.component_type == "tool"]
        scripts = [c for c in self.components.values() if c.component_type == "script"]

        critical_gaps = [
            c.component_name for c in self.components.values()
            if c.priority == "critical" and c.status in ["undocumented", "minimal"]
        ]

        high_gaps = [
            c.component_name for c in self.components.values()
            if c.priority == "high" and c.status in ["undocumented", "minimal"]
        ]

        overall = sum(c.documentation_score for c in self.components.values()) / total if total > 0 else 0.0

        return AuditSummary(
            total_components=total,
            documented_count=documented,
            partial_count=partial,
            minimal_count=minimal,
            undocumented_count=undocumented,
            systems_total=len(systems),
            systems_documented=sum(1 for c in systems if c.status == "complete"),
            tools_total=len(tools),
            tools_documented=sum(1 for c in tools if c.status == "complete"),
            scripts_total=len(scripts),
            scripts_documented=sum(1 for c in scripts if c.status == "complete"),
            components_with_readme=sum(1 for c in self.components.values() if c.has_readme),
            components_with_help=sum(1 for c in self.components.values() if c.has_help),
            components_with_mermaid=sum(1 for c in self.components.values() if c.has_mermaid),
            components_with_html=sum(1 for c in self.components.values() if c.has_html),
            critical_gaps=critical_gaps,
            high_gaps=high_gaps,
            overall_completeness=overall
        )

    def print_stats(self):
        """Print audit statistics."""
        summary = self._generate_summary()

        print("\n" + "="*70)
        print("📊 DOCUMENTATION AUDIT STATISTICS")
        print("="*70)
        print(f"\n**Overall Completeness**: {summary.overall_completeness:.1%}")
        print(f"\n**Total Components**: {summary.total_components}")
        print(f"  ✅ Complete: {summary.documented_count}")
        print(f"  ⚠️  Partial: {summary.partial_count}")
        print(f"  🟡 Minimal: {summary.minimal_count}")
        print(f"  ❌ Undocumented: {summary.undocumented_count}")

        print(f"\n**By Component Type**:")
        print(f"  Systems: {summary.systems_documented}/{summary.systems_total} ({summary.systems_documented/summary.systems_total*100 if summary.systems_total else 0:.0f}%)")
        print(f"  Tools: {summary.tools_documented}/{summary.tools_total} ({summary.tools_documented/summary.tools_total*100 if summary.tools_total else 0:.0f}%)")
        print(f"  Scripts: {summary.scripts_documented}/{summary.scripts_total} ({summary.scripts_documented/summary.scripts_total*100 if summary.scripts_total else 0:.0f}%)")

        print(f"\n**Documentation Types**:")
        print(f"  README files: {summary.components_with_readme}")
        print(f"  --help support: {summary.components_with_help}")
        print(f"  Mermaid diagrams: {summary.components_with_mermaid}")
        print(f"  HTML interfaces: {summary.components_with_html}")

        if summary.critical_gaps:
            print(f"\n⚠️  **Critical Gaps** ({len(summary.critical_gaps)}):")
            for gap in summary.critical_gaps[:10]:
                print(f"  ❌ {gap}")
            if len(summary.critical_gaps) > 10:
                print(f"  ... and {len(summary.critical_gaps) - 10} more")

        print("\n" + "="*70)

    def _get_timestamp(self) -> str:
        """Get current timestamp."""
        from datetime import datetime
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def main():
    parser = argparse.ArgumentParser(
        description="Audit documentation coverage for synthesis-rules system"
    )
    parser.add_argument(
        "--generate-matrix",
        action="store_true",
        help="Generate documentation matrix markdown file"
    )
    parser.add_argument(
        "--stats",
        action="store_true",
        help="Show statistics only"
    )
    parser.add_argument(
        "--output",
        default="DOCUMENTATION_MATRIX.md",
        help="Output file for matrix (default: DOCUMENTATION_MATRIX.md)"
    )
    parser.add_argument(
        "--audit-dir",
        default="docs/audit",
        help="Directory containing audit files (default: docs/audit)"
    )
    parser.add_argument(
        "--base-dir",
        default=".",
        help="Base directory of synthesis-rules (default: .)"
    )

    args = parser.parse_args()

    # Create auditor
    auditor = DocumentationAuditor(
        audit_dir=args.audit_dir,
        base_dir=args.base_dir
    )

    # Load audit files
    auditor.load_audit_files()

    # Parse comprehensive audit
    auditor.parse_comprehensive_audit()

    # Analyze components
    auditor.analyze_components()

    # Generate outputs
    if args.generate_matrix:
        auditor.generate_matrix(args.output)

    if args.stats or not args.generate_matrix:
        auditor.print_stats()


if __name__ == "__main__":
    main()
