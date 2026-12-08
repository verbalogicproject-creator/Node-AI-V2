#!/usr/bin/env python3
"""
Coder Blueprints Parser - Wiki-Links to Knowledge Graph

Parses Obsidian-style markdown files with [[wiki-links]] and ingests them
into the unified knowledge graph for visualization and AI context.

Architecture:
- Reads all .md files in coder-blueprints/
- Extracts [[wiki-style-links]] as edges
- Creates nodes for each page/component
- Ingests into unified-kg.db
- Preserves project structure

Usage:
    python3 tools/coder_blueprints_parser.py
    python3 tools/coder_blueprints_parser.py --project "Background studio"
    python3 tools/coder_blueprints_parser.py --dry-run  # Preview without ingestion
"""

import re
import sqlite3
from pathlib import Path
from typing import Dict, List, Set, Tuple, Optional
from dataclasses import dataclass
import json
import argparse


@dataclass
class WikiPage:
    """Represents a markdown page with wiki-links"""
    file_path: Path
    project_name: str
    page_name: str
    content: str
    links: List[str]
    code_blocks: List[Dict[str, str]]


@dataclass
class ParsedProject:
    """Represents a parsed coder-blueprints project"""
    project_name: str
    pages: Dict[str, WikiPage]
    edges: List[Tuple[str, str, str]]  # (source, target, edge_type)
    total_links: int


class CoderBlueprintsParser:
    """Parse Obsidian-style markdown with [[wiki-links]] for knowledge graph ingestion."""

    def __init__(self, blueprints_dir: str, db_path: str):
        """
        Initialize parser.

        Args:
            blueprints_dir: Path to coder-blueprints/ directory
            db_path: Path to unified-kg.db
        """
        self.blueprints_dir = Path(blueprints_dir)
        self.db_path = db_path
        self.conn = None
        self.cursor = None

        # Regex for [[wiki-links]]
        self.wiki_link_pattern = re.compile(r'\[\[([^\]]+)\]\]')

        # Regex for code blocks
        self.code_block_pattern = re.compile(r'```(\w+)?\n(.*?)```', re.DOTALL)

    def parse_all_projects(self) -> List[ParsedProject]:
        """
        Parse all projects in coder-blueprints/.

        Returns:
            List of parsed projects
        """
        projects = []

        if not self.blueprints_dir.exists():
            raise FileNotFoundError(f"Blueprints directory not found: {self.blueprints_dir}")

        # Each subdirectory is a project
        for project_dir in self.blueprints_dir.iterdir():
            if project_dir.is_dir() and not project_dir.name.startswith('.'):
                project = self.parse_project(project_dir)
                projects.append(project)

        return projects

    def parse_project(self, project_dir: Path) -> ParsedProject:
        """
        Parse a single project directory.

        Args:
            project_dir: Path to project directory

        Returns:
            ParsedProject with all pages and links
        """
        project_name = project_dir.name
        pages = {}
        edges = []

        # Find all .md files
        md_files = list(project_dir.glob("**/*.md"))

        for md_file in md_files:
            page = self.parse_wiki_page(md_file, project_name)
            pages[page.page_name] = page

            # Create edges for each link
            for link_target in page.links:
                edges.append((
                    page.page_name,
                    link_target,
                    'wiki_link'
                ))

        total_links = len(edges)

        return ParsedProject(
            project_name=project_name,
            pages=pages,
            edges=edges,
            total_links=total_links
        )

    def parse_wiki_page(self, file_path: Path, project_name: str) -> WikiPage:
        """
        Parse a single markdown file.

        Args:
            file_path: Path to .md file
            project_name: Name of the project

        Returns:
            WikiPage with extracted links and code blocks
        """
        content = file_path.read_text(encoding='utf-8')

        # Extract page name from filename (without .md extension)
        page_name = file_path.stem

        # Extract [[wiki-links]]
        links = self.wiki_link_pattern.findall(content)

        # Extract code blocks
        code_blocks = []
        for match in self.code_block_pattern.finditer(content):
            language = match.group(1) or 'text'
            code = match.group(2).strip()
            code_blocks.append({
                'language': language,
                'code': code,
                'length': len(code)
            })

        return WikiPage(
            file_path=file_path,
            project_name=project_name,
            page_name=page_name,
            content=content,
            links=links,
            code_blocks=code_blocks
        )

    def ingest_into_database(self, projects: List[ParsedProject], dry_run: bool = False):
        """
        Ingest parsed projects into unified knowledge graph.

        Args:
            projects: List of parsed projects
            dry_run: If True, preview without writing to database
        """
        if not dry_run:
            self.conn = sqlite3.connect(self.db_path)
            self.cursor = self.conn.cursor()

        for project in projects:
            print(f"\n📦 Project: {project.project_name}")
            print(f"   Pages: {len(project.pages)}")
            print(f"   Links: {project.total_links}")

            # Create nodes for each page
            for page_name, page in project.pages.items():
                node_id = f"blueprint_{project.project_name}_{page_name}".replace(' ', '_').lower()

                # Extract description from first paragraph
                description = self._extract_description(page.content)

                # Count code blocks by language
                code_summary = self._summarize_code_blocks(page.code_blocks)

                if dry_run:
                    print(f"\n  📄 Page: {page_name}")
                    print(f"     Node ID: {node_id}")
                    print(f"     Links: {len(page.links)}")
                    print(f"     Code blocks: {len(page.code_blocks)}")
                    if code_summary:
                        print(f"     Code: {code_summary}")
                else:
                    # Insert node
                    self._insert_node(
                        node_id=node_id,
                        name=page_name,
                        node_type='coder_blueprint',
                        description=description,
                        metadata={
                            'project': project.project_name,
                            'file_path': str(page.file_path),
                            'links': page.links,
                            'code_blocks': len(page.code_blocks),
                            'code_summary': code_summary
                        }
                    )

            # Create edges for wiki-links
            for source, target, edge_type in project.edges:
                source_id = f"blueprint_{project.project_name}_{source}".replace(' ', '_').lower()
                target_id = f"blueprint_{project.project_name}_{target}".replace(' ', '_').lower()

                if dry_run:
                    print(f"     → {target}")
                else:
                    self._insert_edge(
                        from_node=source_id,
                        to_node=target_id,
                        edge_type='wiki_link',
                        metadata={'project': project.project_name}
                    )

        if not dry_run:
            self.conn.commit()
            print("\n✅ Successfully ingested into unified-kg.db")
        else:
            print("\n🔍 Dry run complete (no data written)")

    def _extract_description(self, content: str, max_length: int = 200) -> str:
        """Extract description from first paragraph of markdown."""
        # Remove wiki-links and markdown syntax
        clean = re.sub(r'\[\[([^\]]+)\]\]', r'\1', content)
        clean = re.sub(r'[#*`]', '', clean)

        # Get first paragraph
        lines = clean.strip().split('\n')
        for line in lines:
            line = line.strip()
            if line and not line.startswith('---'):
                return line[:max_length]

        return "Coder blueprint component"

    def _summarize_code_blocks(self, code_blocks: List[Dict[str, str]]) -> str:
        """Summarize code blocks by language."""
        if not code_blocks:
            return ""

        language_counts = {}
        for block in code_blocks:
            lang = block['language']
            language_counts[lang] = language_counts.get(lang, 0) + 1

        parts = [f"{count} {lang}" for lang, count in language_counts.items()]
        return ", ".join(parts)

    def _insert_node(self, node_id: str, name: str, node_type: str,
                     description: str, metadata: Dict):
        """Insert node into database."""
        self.cursor.execute("""
            INSERT OR REPLACE INTO nodes (id, name, type, description, metadata)
            VALUES (?, ?, ?, ?, ?)
        """, (
            node_id,
            name,
            node_type,
            description,
            json.dumps(metadata)
        ))

    def _insert_edge(self, from_node: str, to_node: str, edge_type: str,
                     metadata: Dict):
        """Insert edge into database."""
        # Check if edges table has metadata column
        try:
            self.cursor.execute("""
                INSERT OR IGNORE INTO edges (from_node, to_node, type, metadata)
                VALUES (?, ?, ?, ?)
            """, (
                from_node,
                to_node,
                edge_type,
                json.dumps(metadata)
            ))
        except sqlite3.OperationalError:
            # No metadata column, use basic insertion
            self.cursor.execute("""
                INSERT OR IGNORE INTO edges (from_node, to_node, type)
                VALUES (?, ?, ?)
            """, (
                from_node,
                to_node,
                edge_type
            ))

    def close(self):
        """Close database connection."""
        if self.conn:
            self.conn.close()


def main():
    """Parse coder-blueprints and ingest into knowledge graph."""
    parser = argparse.ArgumentParser(
        description="Parse Obsidian-style markdown with [[wiki-links]] for knowledge graph",
        epilog="Examples:\n"
               "  %(prog)s                           # Parse all projects\n"
               "  %(prog)s --project 'Background studio' # Parse specific project\n"
               "  %(prog)s --dry-run                # Preview without ingestion",
        formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument('--blueprints-dir',
        default='/storage/emulated/0/Download/synthesis-rules/code_kg/coder-blueprints',
        help='Path to coder-blueprints directory')
    parser.add_argument('--db',
        default='/storage/emulated/0/Download/synthesis-rules/flags/unified-kg.db',
        help='Path to unified-kg.db')
    parser.add_argument('--project',
        help='Parse only specific project (e.g., "Background studio")')
    parser.add_argument('--dry-run', action='store_true',
        help='Preview parsing without writing to database')
    parser.add_argument('--stats', action='store_true',
        help='Show statistics only')

    args = parser.parse_args()

    # Initialize parser
    bp_parser = CoderBlueprintsParser(args.blueprints_dir, args.db)

    print("🔍 Parsing coder-blueprints...")
    print(f"   Directory: {args.blueprints_dir}")

    # Parse projects
    if args.project:
        project_dir = Path(args.blueprints_dir) / args.project
        if not project_dir.exists():
            print(f"❌ Project not found: {args.project}")
            return
        projects = [bp_parser.parse_project(project_dir)]
    else:
        projects = bp_parser.parse_all_projects()

    # Show statistics
    total_pages = sum(len(p.pages) for p in projects)
    total_links = sum(p.total_links for p in projects)

    print(f"\n📊 Statistics:")
    print(f"   Projects: {len(projects)}")
    print(f"   Pages: {total_pages}")
    print(f"   Wiki-links: {total_links}")

    if args.stats:
        # Detailed stats
        for project in projects:
            print(f"\n   📦 {project.project_name}:")
            print(f"      Pages: {len(project.pages)}")
            print(f"      Links: {project.total_links}")

            # Show pages
            for page_name in sorted(project.pages.keys()):
                page = project.pages[page_name]
                print(f"         • {page_name} ({len(page.links)} links, {len(page.code_blocks)} code blocks)")
    else:
        # Ingest into database
        bp_parser.ingest_into_database(projects, dry_run=args.dry_run)

    bp_parser.close()


if __name__ == '__main__':
    main()
