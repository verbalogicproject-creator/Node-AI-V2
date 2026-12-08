#!/usr/bin/env python3
"""
Documentation Searcher - Self-Awareness Module
Enables REPL to answer questions about itself using its own documentation.

Implements recursive self-documentation:
- Day 1 + Day 2 documentation indexed
- User manuals (Interactive Mode, OS Harness) indexed
- Implementation summaries indexed
- Question detection and relevant doc extraction
"""

import re
from pathlib import Path
from typing import List, Dict, Optional, Tuple
from collections import defaultdict


class DocumentationSearcher:
    """Search REPL's own documentation to answer self-referential questions."""

    def __init__(self, docs_dir: Path):
        """Initialize with documentation directory."""
        self.docs_dir = docs_dir
        self.doc_index = {}  # filename -> content
        self.section_index = {}  # section_id -> (filename, section_title, content)
        self.keyword_index = defaultdict(list)  # keyword -> [(filename, section_id, relevance)]

        self._index_documentation()

    def _index_documentation(self):
        """Index all markdown documentation files."""
        # Documentation files to index
        doc_files = [
            "DAY_2_MASTER_INTEGRATION_PLAN.md",
            "DAY_2_IMPLEMENTATION_COMPLETE.md",
            "DAY_2_PHASE_1_FINAL_SUMMARY.md",
            "DAY_2_HELP_SYSTEM_COMPLETE.md",
            "DAY_2_QUICK_REFERENCE.md",
            "USER_MANUAL_INTERACTIVE_MODE.md",
        ]

        for doc_file in doc_files:
            doc_path = self.docs_dir / doc_file
            if doc_path.exists():
                self._index_file(doc_path)

    def _index_file(self, file_path: Path):
        """Index a single markdown file."""
        content = file_path.read_text(encoding="utf-8", errors="replace")
        filename = file_path.name

        # Store full content
        self.doc_index[filename] = content

        # Extract and index sections
        sections = self._extract_sections(content, filename)
        for section_id, section_title, section_content in sections:
            self.section_index[section_id] = (filename, section_title, section_content)

            # Index keywords from section
            keywords = self._extract_keywords(section_title + " " + section_content)
            for keyword in keywords:
                self.keyword_index[keyword].append((filename, section_id, 1.0))

    def _extract_sections(self, content: str, filename: str) -> List[Tuple[str, str, str]]:
        """Extract sections from markdown (## headers)."""
        sections = []
        lines = content.split('\n')

        current_section_title = None
        current_section_lines = []
        section_count = 0

        for line in lines:
            # Check for section header (## or ###)
            header_match = re.match(r'^(#{2,3})\s+(.+)$', line)

            if header_match:
                # Save previous section
                if current_section_title:
                    section_id = f"{filename}:section_{section_count}"
                    section_content = '\n'.join(current_section_lines).strip()
                    sections.append((section_id, current_section_title, section_content))
                    section_count += 1

                # Start new section
                current_section_title = header_match.group(2)
                current_section_lines = [line]
            else:
                if current_section_title:
                    current_section_lines.append(line)

        # Save final section
        if current_section_title:
            section_id = f"{filename}:section_{section_count}"
            section_content = '\n'.join(current_section_lines).strip()
            sections.append((section_id, current_section_title, section_content))

        return sections

    def _extract_keywords(self, text: str) -> List[str]:
        """Extract keywords from text (simple word-based)."""
        # Normalize text
        text = text.lower()

        # Remove markdown formatting
        text = re.sub(r'[*_`#\[\](){}]', ' ', text)

        # Extract words (alphanumeric + hyphens)
        words = re.findall(r'\b[a-z0-9_-]+\b', text)

        # Filter common words and short words
        stopwords = {'the', 'a', 'an', 'and', 'or', 'but', 'in', 'on', 'at', 'to', 'for',
                    'of', 'with', 'by', 'from', 'as', 'is', 'was', 'are', 'be', 'been',
                    'this', 'that', 'these', 'those', 'it', 'its', 'can', 'will', 'would',
                    'you', 'your', 'we', 'our', 'if', 'when', 'how', 'what', 'where'}

        keywords = [w for w in words if len(w) > 2 and w not in stopwords]

        return keywords

    def is_self_referential_question(self, query: str) -> bool:
        """Detect if query is asking about the REPL itself."""
        query_lower = query.lower()

        # Question patterns about REPL capabilities
        patterns = [
            r'\bwhat can (you|this|the repl|node ai)\b',
            r'\bwhat (do you|does this|does the repl)\b',
            r'\bcan (you|this|the repl|it)\b',
            r'\bhow (do you|does this|does the repl)\b',
            r'\bexplain (how|what|why)\b',
            r'\btell me about\b',
            r'\bwhat is (your|this|the)\b',
            r'\bwhat are (your|the)\b',
            r'\bdo you (have|support|provide)\b',
            r'\b(show|list) (your |the )?(capabilities|features|commands)\b',
            r'\bhelp me understand\b',
        ]

        for pattern in patterns:
            if re.search(pattern, query_lower):
                return True

        return False

    def search(self, query: str, top_k: int = 5) -> List[Dict]:
        """Search documentation for query."""
        # Extract query keywords
        query_keywords = self._extract_keywords(query)

        if not query_keywords:
            return []

        # Score sections by keyword overlap
        section_scores = defaultdict(float)

        for keyword in query_keywords:
            if keyword in self.keyword_index:
                for filename, section_id, relevance in self.keyword_index[keyword]:
                    section_scores[section_id] += relevance

        # Sort sections by score
        ranked_sections = sorted(section_scores.items(), key=lambda x: x[1], reverse=True)

        # Get top-k sections
        results = []
        for section_id, score in ranked_sections[:top_k]:
            if section_id in self.section_index:
                filename, section_title, section_content = self.section_index[section_id]
                results.append({
                    'filename': filename,
                    'section_id': section_id,
                    'section_title': section_title,
                    'content': section_content,
                    'score': score
                })

        return results

    def answer_question(self, question: str) -> Optional[str]:
        """Answer a self-referential question using documentation."""
        # Check if question is self-referential
        if not self.is_self_referential_question(question):
            return None

        # Search documentation
        results = self.search(question, top_k=3)

        if not results:
            return None

        # Build answer from top results
        answer_parts = []

        # Detect question type and customize response
        question_lower = question.lower()

        if 'what can' in question_lower or 'capabilities' in question_lower or 'features' in question_lower:
            answer_parts.append("Node AI REPL provides the following capabilities:\n")
        elif 'how does' in question_lower or 'how do' in question_lower:
            answer_parts.append(f"Here's how it works:\n")
        elif 'what is' in question_lower:
            answer_parts.append("Here's what I found:\n")
        else:
            answer_parts.append("Based on the documentation:\n")

        # Add relevant sections
        for i, result in enumerate(results, 1):
            section_title = result['section_title']
            content = result['content']

            # Extract first few lines (summary)
            content_lines = [line for line in content.split('\n') if line.strip() and not line.startswith('#')]
            summary_lines = content_lines[:5]  # First 5 non-empty, non-header lines
            summary = '\n'.join(summary_lines)

            answer_parts.append(f"\n**{section_title}**")
            answer_parts.append(summary)

            if len(summary_lines) < len(content_lines):
                answer_parts.append(f"\n[See {result['filename']} for complete details]")

        return '\n'.join(answer_parts)

    def get_capability_summary(self) -> str:
        """Get a summary of REPL capabilities."""
        capabilities = [
            "**Core Capabilities:**",
            "• Graph Navigation: 2,500+ nodes with perceptual reasoning",
            "• Semantic Search: LSH-based similarity search (<50ms)",
            "• Code Generation: GPT-6-Luna & local GGUFs (llama31-8b-q4 / minicpm5-15b) with code_kg.db",
            "• Session Persistence: --interactive mode saves state across sessions",
            "• Terminal Access: Run shell commands with !<command>",
            "• Natural Language: Use plain English queries",
            "• Pattern Discovery: Apriori algorithm for sequence mining",
            "• Session Replay: Retrospective learning from command history",
            "",
            "**Day 1 Commands:**",
            "query, visualize, traverse, focus, show, follow, back,",
            "path, pattern, predict, replay, export, stats, errors, learn",
            "",
            "**Day 2 Features:**",
            "code [--local] <description> - Generate code using active LLM or local GGUF",
            "!<command> - Run terminal commands without leaving REPL",
            "--interactive - Session persistence and continuity",
            "Natural language queries - Ask in plain English",
            "help <command> - Comprehensive help system",
            "",
            "Type 'help' for complete command reference.",
            "Type 'help nl' for natural language examples."
        ]

        return '\n'.join(capabilities)


def main():
    """Test documentation searcher."""
    import sys

    # Find docs directory
    docs_dir = Path(__file__).parent.parent

    searcher = DocumentationSearcher(docs_dir)

    print(f"Indexed {len(searcher.doc_index)} documentation files")
    print(f"Indexed {len(searcher.section_index)} sections")
    print(f"Indexed {len(searcher.keyword_index)} keywords")
    print()

    # Test questions
    test_questions = [
        "what can you do?",
        "how does session persistence work?",
        "can you generate code?",
        "what is perceptual reasoning?",
        "tell me about natural language queries",
    ]

    for question in test_questions:
        print(f"Q: {question}")
        print(f"Self-referential: {searcher.is_self_referential_question(question)}")

        answer = searcher.answer_question(question)
        if answer:
            print("A:")
            print(answer)
        else:
            print("A: No answer found")

        print("-" * 80)
        print()


if __name__ == '__main__':
    main()
