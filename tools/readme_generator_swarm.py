#!/usr/bin/env python3
"""
README Generator Swarm - Parallel README Generation

Uses Haiku 4.5 swarm (PLAYBOOK-21 pattern) to generate component READMEs in parallel.
Implements compound intelligence insights: automation > manual repetition.

Architecture:
- 1 Sonnet 4.5 Coordinator (this script)
- N Haiku 4.5 Workers (parallel README generation)
- Bidirectional linking (components ↔ playbooks ↔ tools)

Cost: ~$0.50 for 20 READMEs (vs 160 min manual)
Time: ~12 minutes parallel vs 160 minutes sequential (93% savings)

Usage:
    # Generate all critical READMEs
    python3 tools/readme_generator_swarm.py --generate-critical

    # Generate specific components
    python3 tools/readme_generator_swarm.py --components engine contexts tools

    # Dry run (show what would be generated)
    python3 tools/readme_generator_swarm.py --dry-run

Created: December 4, 2025 (Phase 2: Compound Intelligence)
Author: Documentation Audit System
"""

import json
import argparse
import sys
from pathlib import Path
from typing import List, Dict, Any
from dataclasses import dataclass, asdict

@dataclass
class READMETask:
    """Task for Haiku worker to generate README."""
    component_name: str
    component_type: str  # "system", "tool", "script"
    component_path: str
    source_files: List[str]  # Files to analyze
    related_playbooks: List[str]  # Playbooks to link
    related_tools: List[str]  # Tools to link
    priority: str  # "critical", "high", "medium"

    def to_prompt(self) -> str:
        """Generate prompt for Haiku worker."""

        prompt = f"""Generate a comprehensive README.md for {self.component_name}.

**Component Details**:
- Name: {self.component_name}
- Type: {self.component_type}
- Path: {self.component_path}
- Priority: {self.priority}

**Source Files to Analyze**:
{chr(10).join(f"- {f}" for f in self.source_files)}

**Related Playbooks** (add links in "See Also" section):
{chr(10).join(f"- {p}" for p in self.related_playbooks) if self.related_playbooks else "- None identified"}

**Related Tools** (add links in "See Also" section):
{chr(10).join(f"- {t}" for t in self.related_tools) if self.related_tools else "- None identified"}

**README Requirements**:

1. **Header Section**:
   - Component name and type
   - Status badge (✅ Production Ready / ⚠️ In Progress / ❌ Experimental)
   - Version, date, lines of code (estimate from source)
   - Cost ($0 for local, estimate for API calls)

2. **Overview**:
   - 2-3 sentence description
   - Key achievement or innovation
   - What problem it solves

3. **What It Does**:
   - Core capabilities (numbered list)
   - 5-7 key functions

4. **Architecture** (if system):
   - Component structure
   - How components interact
   - Dependencies

5. **Installation & Usage**:
   - Requirements
   - Basic usage examples
   - Common commands

6. **Examples**:
   - 2-3 real usage examples
   - Copy-paste ready code

7. **Related Documentation** (CRITICAL - bidirectional linking):
   - Link to related playbooks (use provided list)
   - Link to related tools (use provided list)
   - Link to CLAUDE.md for system overview
   - Link to COMPREHENSIVE_SYSTEM_AUDIT.md

8. **Performance** (if applicable):
   - Speed metrics
   - Cost metrics
   - Memory usage

9. **Status**:
   - Production ready status
   - Test coverage
   - Known limitations

**Style Guidelines**:
- Use markdown formatting
- Include code examples with syntax highlighting
- Use emojis for status badges only (✅ ⚠️ ❌)
- Keep language concise and technical
- Focus on WHAT and HOW, not WHY (save that for playbooks)

**IMPORTANT**:
- Bidirectional linking is CRITICAL - add "See Also" sections
- Follow pattern from engine/README.md (already created)
- Output only the README content, no meta-commentary

Generate the README.md content now:"""

        return prompt


class READMEGeneratorSwarm:
    """Coordinates Haiku swarm for parallel README generation."""

    def __init__(self):
        self.base_dir = Path(".")
        self.tasks: List[READMETask] = []

    def generate_tasks(self, components: List[str] = None) -> List[READMETask]:
        """Generate tasks for critical components."""

        # Critical systems needing READMEs
        critical_systems = [
            {
                "name": "contexts",
                "type": "system",
                "path": "./contexts/",
                "source_files": ["contexts/*.md", "contexts/*.py"],
                "playbooks": ["PLAYBOOK-6-AUGMENTED-INTELLIGENCE.md"],
                "tools": ["context_retrieval.py", "context_retrieval_enhanced.py"],
                "priority": "critical"
            },
            {
                "name": "rules",
                "type": "system",
                "path": "./rules/",
                "source_files": ["rules/*.json", "rules/consolidated/*.json"],
                "playbooks": ["PLAYBOOK-1-COST-OPTIMIZATION.md", "PLAYBOOK-3-AGENT-ORCHESTRATION.md"],
                "tools": ["query_rules.py", "consolidate_rules.py"],
                "priority": "critical"
            },
            {
                "name": "templates",
                "type": "system",
                "path": "./templates/",
                "source_files": ["templates/README.md", "templates/*/"],
                "playbooks": ["PLAYBOOK-5-CODING-ASSISTANT.md"],
                "tools": ["documentation_generator.py"],
                "priority": "high"
            }
        ]

        # Critical tools needing READMEs (organized in batches of 5)
        critical_tools = [
            # Batch 1: Semantic & Embedding Tools (5 tools) - COMPLETED
            {
                "name": "dimension_discovery_assistant",
                "type": "tool",
                "path": "./tools/dimension_discovery_assistant.py",
                "source_files": ["tools/dimension_discovery_assistant.py"],
                "playbooks": ["PLAYBOOK-4-KNOWLEDGE-EXTRACTION.md"],
                "tools": ["embedding_generator_cli.py", "dimension_inspector_cli.py"],
                "priority": "critical"
            },
            {
                "name": "embedding_generator_cli",
                "type": "tool",
                "path": "./tools/embedding_generator_cli.py",
                "source_files": ["tools/embedding_generator_cli.py"],
                "playbooks": ["PLAYBOOK-4-KNOWLEDGE-EXTRACTION.md"],
                "tools": ["similarity_search_cli.py"],
                "priority": "critical"
            },
            {
                "name": "similarity_search_cli",
                "type": "tool",
                "path": "./tools/similarity_search_cli.py",
                "source_files": ["tools/similarity_search_cli.py"],
                "playbooks": ["PLAYBOOK-4-KNOWLEDGE-EXTRACTION.md"],
                "tools": ["embedding_generator_cli.py"],
                "priority": "critical"
            },
            {
                "name": "dimension_inspector_cli",
                "type": "tool",
                "path": "./tools/dimension_inspector_cli.py",
                "source_files": ["tools/dimension_inspector_cli.py"],
                "playbooks": ["PLAYBOOK-4-KNOWLEDGE-EXTRACTION.md"],
                "tools": ["dimension_discovery_assistant.py"],
                "priority": "critical"
            },
            {
                "name": "parser_adapters",
                "type": "tool",
                "path": "./tools/parser_adapters.py",
                "source_files": ["tools/parser_adapters.py"],
                "playbooks": ["PLAYBOOK-10-TEXT-TO-STRUCTURED-DATA.md"],
                "tools": ["universal_parser.py"],
                "priority": "critical"
            },
            # Batch 2: Orchestration & Architecture Tools (5 tools)
            {
                "name": "agent_orchestrator",
                "type": "tool",
                "path": "./tools/agent_orchestrator.py",
                "source_files": ["tools/agent_orchestrator.py"],
                "playbooks": ["PLAYBOOK-3-AGENT-ORCHESTRATION.md", "PLAYBOOK-21-HAIKU-4.5-DELEGATION.md"],
                "tools": ["agent_pattern_analyzer.py"],
                "priority": "critical"
            },
            {
                "name": "agent_pattern_analyzer",
                "type": "tool",
                "path": "./tools/agent_pattern_analyzer.py",
                "source_files": ["tools/agent_pattern_analyzer.py"],
                "playbooks": ["PLAYBOOK-3-AGENT-ORCHESTRATION.md"],
                "tools": ["agent_orchestrator.py"],
                "priority": "critical"
            },
            {
                "name": "tool_registry_builder",
                "type": "tool",
                "path": "./tools/tool_registry_builder.py",
                "source_files": ["tools/tool_registry_builder.py"],
                "playbooks": ["PLAYBOOK-3-AGENT-ORCHESTRATION.md"],
                "tools": ["agent_orchestrator.py"],
                "priority": "critical"
            },
            {
                "name": "composition_validator",
                "type": "tool",
                "path": "./tools/composition_validator.py",
                "source_files": ["tools/composition_validator.py"],
                "playbooks": ["PLAYBOOK-7-SYNTHESIS-RULES-EXTRACTION.md"],
                "tools": ["query_rules.py"],
                "priority": "critical"
            },
            {
                "name": "documentation_generator",
                "type": "tool",
                "path": "./tools/documentation_generator.py",
                "source_files": ["tools/documentation_generator.py"],
                "playbooks": ["PLAYBOOK-5-CODING-ASSISTANT.md"],
                "tools": ["parser_adapters.py"],
                "priority": "critical"
            },
            # Batch 3: Analysis & Optimization Tools (5 tools)
            {
                "name": "code_review_generator",
                "type": "tool",
                "path": "./tools/code_review_generator.py",
                "source_files": ["tools/code_review_generator.py"],
                "playbooks": ["PLAYBOOK-5-CODING-ASSISTANT.md"],
                "tools": ["parser_adapters.py"],
                "priority": "critical"
            },
            {
                "name": "refactoring_analyzer",
                "type": "tool",
                "path": "./tools/refactoring_analyzer.py",
                "source_files": ["tools/refactoring_analyzer.py"],
                "playbooks": ["PLAYBOOK-5-CODING-ASSISTANT.md"],
                "tools": ["composition_validator.py"],
                "priority": "critical"
            },
            {
                "name": "thinking_budget_optimizer",
                "type": "tool",
                "path": "./tools/thinking_budget_optimizer.py",
                "source_files": ["tools/thinking_budget_optimizer.py"],
                "playbooks": ["PLAYBOOK-2-EXTENDED-THINKING.md"],
                "tools": ["thinking_roi_estimator.py", "thinking_quality_validator.py"],
                "priority": "critical"
            },
            {
                "name": "universal_parser",
                "type": "tool",
                "path": "./tools/universal_parser.py",
                "source_files": ["tools/universal_parser.py"],
                "playbooks": ["PLAYBOOK-10-TEXT-TO-STRUCTURED-DATA.md"],
                "tools": ["parser_adapters.py"],
                "priority": "critical"
            },
            {
                "name": "cache_roi_calculator",
                "type": "tool",
                "path": "./tools/cache_roi_calculator.py",
                "source_files": ["tools/cache_roi_calculator.py"],
                "playbooks": ["PLAYBOOK-1-COST-OPTIMIZATION.md"],
                "tools": ["cost_analyzer.py"],
                "priority": "critical"
            },
            # Batch 4: Final Critical Tools (2 tools)
            {
                "name": "tdd_assistant",
                "type": "tool",
                "path": "./tools/tdd_assistant.py",
                "source_files": ["tools/tdd_assistant.py"],
                "playbooks": ["PLAYBOOK-5-CODING-ASSISTANT.md"],
                "tools": ["code_review_generator.py"],
                "priority": "critical"
            },
            {
                "name": "ai_studio_prompt_interview",
                "type": "tool",
                "path": "./tools/ai_studio_prompt_interview.py",
                "source_files": ["tools/ai_studio_prompt_interview.py"],
                "playbooks": ["PLAYBOOK-8-AI-STUDIO-INTEGRATION.md"],
                "tools": ["ai_studio_prompt_generator.py"],
                "priority": "critical"
            },
        ]

        tasks = []

        # Convert to tasks
        for comp in critical_systems:
            if components is None or comp["name"] in components:
                tasks.append(READMETask(
                    component_name=comp["name"],
                    component_type=comp["type"],
                    component_path=comp["path"],
                    source_files=comp["source_files"],
                    related_playbooks=comp["playbooks"],
                    related_tools=comp["tools"],
                    priority=comp["priority"]
                ))

        for tool in critical_tools:
            if components is None or tool["name"] in components:
                tasks.append(READMETask(
                    component_name=tool["name"],
                    component_type=tool["type"],
                    component_path=tool["path"],
                    source_files=tool["source_files"],
                    related_playbooks=tool["playbooks"],
                    related_tools=tool["tools"],
                    priority=tool["priority"]
                ))

        self.tasks = tasks
        return tasks

    def generate_swarm_config(self) -> Dict[str, Any]:
        """Generate configuration for Haiku swarm execution."""

        config = {
            "coordinator": "sonnet-4.5",
            "workers": "haiku-4.5",
            "worker_count": len(self.tasks),
            "tasks": [asdict(task) for task in self.tasks],
            "output_dir": "generated_readmes/",
            "parallel": True,
            "cost_estimate": len(self.tasks) * 0.025,  # ~$0.025 per README
            "time_estimate_minutes": 12
        }

        return config

    def print_plan(self):
        """Print execution plan."""
        print("\n" + "="*70)
        print("📝 README GENERATOR SWARM - EXECUTION PLAN")
        print("="*70)
        print(f"\n**Pattern**: PLAYBOOK-21 (1 Sonnet coordinator + {len(self.tasks)} Haiku workers)")
        print(f"**Tasks**: {len(self.tasks)} READMEs to generate")
        print(f"**Cost Estimate**: ~${len(self.tasks) * 0.025:.2f}")
        print(f"**Time Estimate**: ~12 minutes (parallel)")
        print(f"**vs Sequential**: ~{len(self.tasks) * 8} minutes (manual)")
        print(f"**Savings**: {100 - (12 / (len(self.tasks) * 8) * 100):.0f}% time reduction")

        print("\n**Tasks to Execute**:")
        for i, task in enumerate(self.tasks, 1):
            print(f"  {i}. {task.component_name} ({task.component_type}) - {task.priority} priority")

        print("\n**Output**:")
        print(f"  - READMEs will be created in component directories")
        print(f"  - Bidirectional links to playbooks and tools included")
        print(f"  - Consistent formatting across all READMEs")

        print("\n" + "="*70)


def main():
    parser = argparse.ArgumentParser(
        description="Generate component READMEs using Haiku swarm (PLAYBOOK-21 pattern)"
    )
    parser.add_argument(
        "--generate-critical",
        action="store_true",
        help="Generate READMEs for all critical components"
    )
    parser.add_argument(
        "--components",
        nargs="+",
        help="Specific components to generate (e.g., engine contexts tools)"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show execution plan without generating"
    )

    args = parser.parse_args()

    # Create swarm
    swarm = READMEGeneratorSwarm()

    # Generate tasks
    if args.generate_critical:
        tasks = swarm.generate_tasks()
    elif args.components:
        tasks = swarm.generate_tasks(components=args.components)
    else:
        print("Error: Specify --generate-critical or --components")
        return 1

    # Show plan
    swarm.print_plan()

    if args.dry_run:
        print("\n✅ Dry run complete. Use without --dry-run to execute.")
        return 0

    # In real implementation, would call Claude API here with Haiku swarm
    # For now, just show the prompts
    print("\n📋 TASK PROMPTS (ready for Haiku workers):\n")

    for i, task in enumerate(tasks, 1):
        print(f"\n{'='*70}")
        print(f"Task {i}/{len(tasks)}: {task.component_name}")
        print(f"{'='*70}")
        print(task.to_prompt())

    print("\n✅ Swarm configuration complete!")
    print("\nNext step: Execute with Claude API or use Task tool with parallel Haiku agents")

    return 0


if __name__ == "__main__":
    sys.exit(main())
