#!/usr/bin/env python3
"""
File Naming Convention Validator

Validates that files in the synthesis-rules project follow the mandatory
extension system established 2025-12-16.

Usage:
    python3 tools/validate_file_naming.py          # Check all files
    python3 tools/validate_file_naming.py --fix    # Interactive rename
    python3 tools/validate_file_naming.py --stats  # Show statistics only
"""

import sys
import argparse
from pathlib import Path
from typing import List, Dict, Tuple

# Valid extensions by directory
VALID_EXTENSIONS = {
    'playbooks': ['.pb', '.md'],  # .md only for README.md, PLAYBOOK-INDEX.md
    'contexts': ['.ctx', '.wt', '.md']  # .md only for README.md
}

# Files that are allowed to be .md
ALLOWED_MD_FILES = {
    'README.md',
    'CHANGELOG.md',
    'CONTRIBUTING.md',
    'CLAUDE.md',
    'PLAYBOOK-INDEX.md',
    'TABLE-OF-CONTENTS.md',
    'playbooks/README.md',
    'playbooks/PLAYBOOK-INDEX.md',
    'contexts/README.md'
}

# Required categories for .pb files
PLAYBOOK_CATEGORIES = [
    'FOUNDATION-',
    'AGENT-',
    'KNOWLEDGE-',
    'REASONING-',
    'DEV-',
    'ORCHESTRATION-',
    'SPECIALIZED-'
]


def validate_playbook_name(file_path: Path) -> Tuple[bool, str]:
    """Validate playbook follows CATEGORY-name.pb pattern."""
    name = file_path.name

    # Skip README files
    if name in ['README.md', 'PLAYBOOK-INDEX.md']:
        return True, "Standard documentation file"

    # Check .pb extension
    if not name.endswith('.pb'):
        return False, f"Playbook should use .pb extension, not {file_path.suffix}"

    # Check category prefix
    has_valid_category = any(name.startswith(cat) for cat in PLAYBOOK_CATEGORIES)
    if not has_valid_category:
        categories = ', '.join(PLAYBOOK_CATEGORIES)
        return False, f"Playbook should start with one of: {categories}"

    # Check kebab-case (no underscores after category)
    stem = file_path.stem  # filename without extension
    category_part = next((cat for cat in PLAYBOOK_CATEGORIES if stem.startswith(cat)), '')
    name_part = stem[len(category_part):]

    if '_' in name_part:
        return False, "Playbook name should use kebab-case, not underscores"

    return True, "Valid playbook name"


def validate_context_name(file_path: Path) -> Tuple[bool, str]:
    """Validate context file follows NAME.ctx or WORK_TRACKER-name.wt pattern."""
    name = file_path.name

    # Skip README files
    if name == 'README.md':
        return True, "Standard documentation file"

    # Check extension
    if file_path.suffix not in ['.ctx', '.wt']:
        return False, f"Context file should use .ctx or .wt extension, not {file_path.suffix}"

    # Check case
    stem = file_path.stem

    # Work trackers
    if file_path.suffix == '.wt':
        if not stem.startswith('WORK_TRACKER-'):
            return False, "Work tracker should start with WORK_TRACKER-"
        return True, "Valid work tracker name"

    # Context files (.ctx)
    # Should be SCREAMING_SNAKE_CASE
    if not stem.isupper():
        return False, "Context file should use SCREAMING_SNAKE_CASE"

    if stem != stem.replace('-', '_'):
        return False, "Context file should use underscores, not hyphens"

    return True, "Valid context file name"


def find_violations(root_dir: Path) -> Dict[str, List[Dict]]:
    """Find all file naming violations."""
    violations = {
        'playbooks': [],
        'contexts': [],
        'root': []
    }

    # Check playbooks directory
    playbooks_dir = root_dir / 'playbooks'
    if playbooks_dir.exists():
        for file_path in playbooks_dir.iterdir():
            if file_path.is_file():
                valid, message = validate_playbook_name(file_path)
                if not valid:
                    violations['playbooks'].append({
                        'path': file_path,
                        'reason': message
                    })

    # Check contexts directory
    contexts_dir = root_dir / 'contexts'
    if contexts_dir.exists():
        for file_path in contexts_dir.iterdir():
            if file_path.is_file():
                valid, message = validate_context_name(file_path)
                if not valid:
                    violations['contexts'].append({
                        'path': file_path,
                        'reason': message
                    })

    # Check for misplaced .pb, .ctx, .wt files in root
    for file_path in root_dir.iterdir():
        if file_path.is_file():
            if file_path.suffix in ['.pb', '.ctx', '.wt']:
                violations['root'].append({
                    'path': file_path,
                    'reason': f"{file_path.suffix} files should be in playbooks/ or contexts/"
                })

    return violations


def print_violations(violations: Dict[str, List[Dict]]):
    """Print violations in a readable format."""
    total = sum(len(v) for v in violations.values())

    if total == 0:
        print("✅ No file naming violations found!")
        return

    print(f"❌ Found {total} file naming violations:\n")

    for directory, items in violations.items():
        if not items:
            continue

        print(f"{'='*60}")
        print(f"{directory.upper()} ({len(items)} violations)")
        print(f"{'='*60}")

        for item in items:
            print(f"\n  File: {item['path'].relative_to(item['path'].parent.parent)}")
            print(f"  Issue: {item['reason']}")

    print(f"\n{'='*60}")
    print(f"Total violations: {total}")
    print(f"{'='*60}\n")
    print("See FILE_NAMING_CONVENTIONS.ctx for detailed rules.")


def show_statistics(root_dir: Path):
    """Show file extension statistics."""
    stats = {
        'playbooks': {},
        'contexts': {},
        'root': {}
    }

    # Count playbooks
    playbooks_dir = root_dir / 'playbooks'
    if playbooks_dir.exists():
        for file_path in playbooks_dir.iterdir():
            if file_path.is_file():
                ext = file_path.suffix
                stats['playbooks'][ext] = stats['playbooks'].get(ext, 0) + 1

    # Count contexts
    contexts_dir = root_dir / 'contexts'
    if contexts_dir.exists():
        for file_path in contexts_dir.iterdir():
            if file_path.is_file():
                ext = file_path.suffix
                stats['contexts'][ext] = stats['contexts'].get(ext, 0) + 1

    # Count root
    for file_path in root_dir.iterdir():
        if file_path.is_file() and file_path.suffix in ['.md', '.pb', '.ctx', '.wt']:
            ext = file_path.suffix
            stats['root'][ext] = stats['root'].get(ext, 0) + 1

    print("📊 File Extension Statistics\n")
    print(f"{'='*60}")

    for directory, counts in stats.items():
        if not counts:
            continue

        print(f"\n{directory.upper()}:")
        for ext, count in sorted(counts.items()):
            status = "✅" if ext in ['.pb', '.ctx', '.wt'] else "📄"
            print(f"  {status} {ext}: {count} files")

    print(f"\n{'='*60}")


def main():
    parser = argparse.ArgumentParser(description='Validate file naming conventions')
    parser.add_argument('--stats', action='store_true', help='Show statistics only')
    parser.add_argument('--fix', action='store_true', help='Interactive rename (not implemented)')
    args = parser.parse_args()

    # Find project root
    current_dir = Path(__file__).resolve().parent.parent

    if args.stats:
        show_statistics(current_dir)
        return 0

    # Find violations
    violations = find_violations(current_dir)
    print_violations(violations)

    total_violations = sum(len(v) for v in violations.values())

    if total_violations > 0:
        print("\n💡 Note: Existing files don't need to be renamed unless actively updated.")
        print("   This validator is primarily for NEW files created after 2025-12-16.\n")
        return 1

    return 0


if __name__ == '__main__':
    sys.exit(main())
