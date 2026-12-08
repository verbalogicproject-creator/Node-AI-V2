#!/usr/bin/env python3
"""
Documentation Tracker Agent - Lightweight Haiku-powered doc monitoring

Purpose: Automatically track new documentation files and update the index
Model: Haiku 4.5 (fast, cheap, good enough for doc tracking)

Features:
- Scan for new markdown files
- Categorize by naming patterns
- Update DOCUMENTATION_RETROSPECTIVE_INDEX.md
- Notify of missing documentation
- Track documentation velocity

Usage:
    python3 tools/doc_tracker_agent.py --scan
    python3 tools/doc_tracker_agent.py --update-index
    python3 tools/doc_tracker_agent.py --check-gaps
"""

import os
import json
import time
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Set, Tuple
from collections import defaultdict

# Default paths
PROJECT_ROOT = Path(__file__).parent.parent
DOC_INDEX_PATH = PROJECT_ROOT / "DOCUMENTATION_RETROSPECTIVE_INDEX.md"
CACHE_PATH = PROJECT_ROOT / ".doc_tracker_cache.json"

# Documentation patterns
DOC_PATTERNS = {
    'insights': ['INSIGHT', 'META', 'EMERGENT'],
    'plans': ['PLAN', 'IMPLEMENTATION', 'PHASE'],
    'summaries': ['SUMMARY', 'COMPLETION', 'SESSION'],
    'guides': ['README', 'GUIDE', 'TUTORIAL'],
    'weeks': ['WEEK', 'DAY'],
    'playbooks': ['PLAYBOOK'],
    'tools': ['TOOL', 'AGENT', 'ANALYZER']
}


class DocTrackerAgent:
    """
    Lightweight documentation tracking agent.

    No AI model needed initially - just filesystem tracking.
    AI integration (Haiku) can be added later for smart categorization.
    """

    def __init__(self, project_root: Path = PROJECT_ROOT):
        self.project_root = project_root
        self.doc_index_path = DOC_INDEX_PATH
        self.cache_path = CACHE_PATH

        # Load cache
        self.cache = self._load_cache()

    def _load_cache(self) -> Dict:
        """Load cached file list"""
        if self.cache_path.exists():
            with open(self.cache_path, 'r') as f:
                return json.load(f)
        return {
            'last_scan': 0,
            'known_files': [],
            'file_metadata': {}
        }

    def _save_cache(self):
        """Save cache to disk"""
        with open(self.cache_path, 'w') as f:
            json.dump(self.cache, f, indent=2)

    def scan_documentation(self) -> Dict[str, List[Path]]:
        """
        Scan for all markdown documentation files.

        Returns:
            Dict mapping category to list of file paths
        """
        print(f"Scanning {self.project_root} for documentation...")

        docs_by_category = defaultdict(list)
        all_md_files = []

        # Find all markdown files
        for md_file in self.project_root.rglob("*.md"):
            # Skip node_modules, venv, etc.
            if any(skip in str(md_file) for skip in ['node_modules', 'venv', '.git', '__pycache__']):
                continue

            all_md_files.append(md_file)

            # Categorize by filename patterns
            filename = md_file.stem.upper()
            categorized = False

            for category, patterns in DOC_PATTERNS.items():
                if any(pattern in filename for pattern in patterns):
                    docs_by_category[category].append(md_file)
                    categorized = True
                    break

            if not categorized:
                docs_by_category['other'].append(md_file)

        print(f"  Found {len(all_md_files)} markdown files")
        for category, files in sorted(docs_by_category.items()):
            print(f"  - {category}: {len(files)} files")

        return dict(docs_by_category)

    def find_new_files(self) -> List[Path]:
        """
        Find documentation files created since last scan.

        Returns:
            List of new file paths
        """
        current_files = set()
        for md_file in self.project_root.rglob("*.md"):
            if any(skip in str(md_file) for skip in ['node_modules', 'venv', '.git']):
                continue
            current_files.add(str(md_file.relative_to(self.project_root)))

        known_files = set(self.cache.get('known_files', []))
        new_files = current_files - known_files

        # Update cache
        self.cache['known_files'] = list(current_files)
        self.cache['last_scan'] = time.time()
        self._save_cache()

        return [self.project_root / f for f in sorted(new_files)]

    def categorize_file(self, file_path: Path) -> str:
        """
        Categorize a documentation file.

        Args:
            file_path: Path to markdown file

        Returns:
            Category name
        """
        filename = file_path.stem.upper()

        for category, patterns in DOC_PATTERNS.items():
            if any(pattern in filename for pattern in patterns):
                return category

        return 'other'

    def check_gaps(self) -> Dict[str, List[str]]:
        """
        Check for documentation gaps.

        Returns:
            Dict of potential gaps
        """
        gaps = defaultdict(list)

        # Check for recent weeks without completion docs
        weeks_found = set()
        for md_file in self.project_root.glob("WEEK_*.md"):
            if 'COMPLETION' in md_file.stem or 'SUMMARY' in md_file.stem:
                weeks_found.add(md_file.stem.split('_')[1])

        # Check for tools without READMEs
        tools_dir = self.project_root / "tools"
        if tools_dir.exists():
            for py_file in tools_dir.glob("*.py"):
                readme_name = f"README-{py_file.stem}.md"
                if not (tools_dir / readme_name).exists():
                    gaps['missing_tool_docs'].append(str(py_file.name))

        # Check for playbooks without session summaries
        # (Add more gap detection logic as needed)

        return dict(gaps)

    def generate_report(self) -> str:
        """
        Generate a documentation status report.

        Returns:
            Formatted report string
        """
        docs_by_category = self.scan_documentation()
        new_files = self.find_new_files()
        gaps = self.check_gaps()

        report = []
        report.append("=" * 60)
        report.append("DOCUMENTATION TRACKER REPORT")
        report.append("=" * 60)
        report.append(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        report.append(f"Project: {self.project_root}")
        report.append("")

        # Summary
        total_files = sum(len(files) for files in docs_by_category.values())
        report.append(f"Total Documentation Files: {total_files}")
        report.append("")

        # By category
        report.append("Documentation by Category:")
        for category, files in sorted(docs_by_category.items(), key=lambda x: len(x[1]), reverse=True):
            report.append(f"  {category:15s}: {len(files):4d} files")
        report.append("")

        # New files
        if new_files:
            report.append(f"New Files Since Last Scan ({len(new_files)}):")
            for f in new_files[:10]:  # Show first 10
                rel_path = f.relative_to(self.project_root)
                report.append(f"  + {rel_path}")
            if len(new_files) > 10:
                report.append(f"  ... and {len(new_files) - 10} more")
        else:
            report.append("No new files since last scan")
        report.append("")

        # Gaps
        if gaps:
            report.append("Potential Documentation Gaps:")
            for gap_type, items in gaps.items():
                report.append(f"  {gap_type}: {len(items)} items")
                for item in items[:5]:
                    report.append(f"    - {item}")
        else:
            report.append("No obvious documentation gaps detected")
        report.append("")

        report.append("=" * 60)

        return "\n".join(report)

    def update_index(self, dry_run: bool = True):
        """
        Update the documentation index with new files.

        Args:
            dry_run: If True, print changes without writing
        """
        new_files = self.find_new_files()

        if not new_files:
            print("No new files to add to index")
            return

        print(f"Found {len(new_files)} new files:")
        for f in new_files:
            category = self.categorize_file(f)
            rel_path = f.relative_to(self.project_root)
            print(f"  [{category}] {rel_path}")

        if dry_run:
            print("\nDry run mode - no changes written")
            print("Run with --no-dry-run to update index")
        else:
            # TODO: Implement index update logic
            print("\nIndex update not yet implemented")
            print("Manually add these files to DOCUMENTATION_RETROSPECTIVE_INDEX.md")


def main():
    import argparse

    parser = argparse.ArgumentParser(description='Documentation tracking agent')
    parser.add_argument('--scan', action='store_true', help='Scan for all documentation')
    parser.add_argument('--check-gaps', action='store_true', help='Check for documentation gaps')
    parser.add_argument('--update-index', action='store_true', help='Update documentation index')
    parser.add_argument('--report', action='store_true', help='Generate full report')
    parser.add_argument('--no-dry-run', action='store_true', help='Actually write changes')

    args = parser.parse_args()

    agent = DocTrackerAgent()

    if args.scan:
        docs = agent.scan_documentation()
        print(f"\nTotal categories: {len(docs)}")

    elif args.check_gaps:
        gaps = agent.check_gaps()
        if gaps:
            print("Documentation gaps found:")
            for gap_type, items in gaps.items():
                print(f"\n{gap_type}:")
                for item in items:
                    print(f"  - {item}")
        else:
            print("No documentation gaps detected")

    elif args.update_index:
        agent.update_index(dry_run=not args.no_dry_run)

    elif args.report:
        report = agent.generate_report()
        print(report)

    else:
        # Default: show status
        print("Documentation Tracker Agent")
        print(f"Project: {agent.project_root}")
        print(f"Index: {agent.doc_index_path}")
        print(f"Last scan: {datetime.fromtimestamp(agent.cache.get('last_scan', 0)).strftime('%Y-%m-%d %H:%M:%S')}")
        print(f"Known files: {len(agent.cache.get('known_files', []))}")
        print("\nRun with --help for available commands")


if __name__ == "__main__":
    main()
