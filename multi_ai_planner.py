"""
Multi-AI Planner - Orchestrates collaboration between Claude and Gemini

Sprint 3 component for Multi-AI Workstation.
Coordinates back-and-forth planning between multiple AI models.
"""

from typing import Dict, List, Any, Optional
from rich.console import Console
from rich.panel import Panel
from rich.markdown import Markdown


class MultiAIPlanner:
    """
    Orchestrate multi-AI collaboration for project planning.

    Flow:
    1. Synthesize interview answers into project spec
    2. Claude analyzes spec → creates initial plan
    3. Gemini reviews plan → provides feedback
    4. Claude refines based on feedback
    5. Gemini validates final plan
    6. Produce consensus plan with attribution
    """

    def __init__(self, claude_assistant, gemini_assistant, console: Console = None, mcp_assistant=None):
        """
        Initialize Multi-AI Planner.

        Args:
            claude_assistant: HaikuAssistant instance (or any Claude model)
            gemini_assistant: GeminiAssistant instance
            console: Rich console for output
            mcp_assistant: MCPAssistant instance (optional, Sprint 6.7)
        """
        self.claude = claude_assistant
        self.gemini = gemini_assistant
        self.mcp = mcp_assistant  # Optional MCP integration
        self.console = console or Console()
        self.collaboration_history = []

    def plan(self, interview_answers: Dict[str, Any], rounds: int = 2) -> Dict[str, Any]:
        """
        Run multi-AI collaborative planning.

        Args:
            interview_answers: Dict from story-driven interview
            rounds: Number of back-and-forth rounds (default 2)

        Returns:
            Dict with final plan, history, and metadata
        """
        primary_label = getattr(self.claude, "display_name", getattr(self.claude, "MODEL", "Primary LLM"))
        critic_label = getattr(self.gemini, "display_name", getattr(self.gemini, "MODEL", "Critic LLM"))
        self.console.print("\n[bold cyan]╔═══ Multi-AI Collaborative Planning ═══╗[/bold cyan]")
        self.console.print(f"[dim]{primary_label} + {critic_label} working together...[/dim]\n")

        # Step 1: Synthesize spec from interview answers
        spec = self._synthesize_spec(interview_answers)

        self.console.print(Panel(spec, title="[cyan]Project Specification[/cyan]", border_style="cyan"))
        self.console.print()

        # Step 2: Primary LLM creates initial plan
        self.console.print(f"[bold cyan]Round 1: {primary_label} analyzes specification[/bold cyan]")
        claude_plan_v1 = self._claude_analyze(spec)

        self.console.print(Panel(
            Markdown(claude_plan_v1[:500] + "..." if len(claude_plan_v1) > 500 else claude_plan_v1),
            title=f"[cyan]{primary_label}'s Initial Plan[/cyan]",
            border_style="cyan"
        ))
        self.console.print()

        self.collaboration_history.append({
            "agent": "claude",
            "role": "analyze",
            "output": claude_plan_v1
        })

        # Step 3: Critic reviews primary plan
        self.console.print(f"[bold green]Round 1: {critic_label} reviews {primary_label}'s plan[/bold green]")
        gemini_feedback_v1 = self._gemini_review(claude_plan_v1, spec)

        self.console.print(Panel(
            Markdown(gemini_feedback_v1[:500] + "..." if len(gemini_feedback_v1) > 500 else gemini_feedback_v1),
            title=f"[green]{critic_label}'s Feedback[/green]",
            border_style="green"
        ))
        self.console.print()

        self.collaboration_history.append({
            "agent": "gemini",
            "role": "review",
            "output": gemini_feedback_v1
        })

        # Step 4: Primary LLM refines based on feedback
        if rounds >= 2:
            self.console.print(f"[bold cyan]Round 2: {primary_label} refines plan[/bold cyan]")
            claude_plan_v2 = self._claude_refine(claude_plan_v1, gemini_feedback_v1, spec)

            self.console.print(Panel(
                Markdown(claude_plan_v2[:500] + "..." if len(claude_plan_v2) > 500 else claude_plan_v2),
                title=f"[cyan]{primary_label}'s Refined Plan[/cyan]",
                border_style="cyan"
            ))
            self.console.print()

            self.collaboration_history.append({
                "agent": "claude",
                "role": "refine",
                "output": claude_plan_v2
            })

            # Step 5: Critic validates final plan
            self.console.print(f"[bold green]Round 2: {critic_label} validates[/bold green]")
            gemini_validation = self._gemini_validate(claude_plan_v2, spec)

            self.console.print(Panel(
                Markdown(gemini_validation[:300] + "..." if len(gemini_validation) > 300 else gemini_validation),
                title="[green]Gemini's Validation[/green]",
                border_style="green"
            ))
            self.console.print()

            self.collaboration_history.append({
                "agent": "gemini",
                "role": "validate",
                "output": gemini_validation
            })

            final_plan = claude_plan_v2
        else:
            final_plan = claude_plan_v1

        # Step 6: Create consensus document
        consensus = self._create_consensus(final_plan, spec)

        self.console.print("\n[bold green]✓ Multi-AI Planning Complete[/bold green]")

        return {
            "spec": spec,
            "final_plan": final_plan,
            "consensus": consensus,
            "history": self.collaboration_history,
            "rounds": len(self.collaboration_history)
        }

    def _synthesize_spec(self, answers: Dict[str, Any]) -> str:
        """Synthesize interview answers into a project specification."""
        spec_parts = ["# Project Specification\n"]

        for domain, data in answers.items():
            if isinstance(data, dict) and 'answer' in data:
                if data['answer'].strip():
                    spec_parts.append(f"**{domain.replace('_', ' ').title()}:** {data['answer']}\n")

        return "\n".join(spec_parts)

    def _claude_analyze(self, spec: str) -> str:
        """Claude analyzes specification and creates initial plan."""
        prompt = f"""Analyze this project specification and create a detailed implementation plan.

{spec}

Create a comprehensive plan with:
1. Architecture overview
2. Key components and their responsibilities
3. Technology stack recommendations
4. Implementation phases
5. Potential challenges and solutions

Be specific and actionable."""

        response = self.claude.chat(prompt, mode="code")
        return response

    def _gemini_review(self, claude_plan: str, spec: str) -> str:
        """Gemini reviews Claude's plan and provides feedback."""
        prompt = f"""Review this implementation plan for the following project:

PROJECT SPEC:
{spec}

CLAUDE'S PLAN:
{claude_plan}

Provide constructive feedback:
1. What aspects of the plan are strong?
2. What potential issues or gaps do you see?
3. What alternative approaches should be considered?
4. What edge cases or scalability concerns exist?

Be specific and actionable in your feedback."""

        response = self.gemini.chat(prompt, mode="review")
        return response

    def _claude_refine(self, original_plan: str, feedback: str, spec: str) -> str:
        """Claude refines plan based on Gemini's feedback."""
        prompt = f"""Refine this implementation plan based on Gemini's feedback.

ORIGINAL PLAN:
{original_plan}

GEMINI'S FEEDBACK:
{feedback}

PROJECT SPEC:
{spec}

Create an improved plan that addresses the feedback while maintaining the strong aspects of the original plan.
Be specific about what changed and why."""

        response = self.claude.chat(prompt, mode="code")
        return response

    def _gemini_validate(self, refined_plan: str, spec: str) -> str:
        """Gemini validates the final refined plan."""
        prompt = f"""Validate this refined implementation plan.

PROJECT SPEC:
{spec}

REFINED PLAN:
{refined_plan}

Provide:
1. Overall assessment (ready to implement / needs more work)
2. Key strengths of the final plan
3. Any remaining concerns
4. Recommendations for execution

Be concise but thorough."""

        response = self.gemini.chat(prompt, mode="review")
        return response

    def _create_consensus(self, final_plan: str, spec: str) -> str:
        """Create consensus document from collaboration."""
        primary_label = getattr(self.claude, "display_name", getattr(self.claude, "MODEL", "Primary LLM"))
        consensus = f"""# Multi-AI Collaborative Plan

## Project Specification
{spec}

## Implementation Plan
*(Collaboratively developed by {primary_label} + Gemini)*

{final_plan}

---

**Collaboration Summary:**
- Total rounds: {len(self.collaboration_history)}
- {primary_label} contributions: {len([h for h in self.collaboration_history if h['agent'] == 'claude'])}
- Gemini contributions: {len([h for h in self.collaboration_history if h['agent'] == 'gemini'])}

*This plan represents the consensus between {primary_label} and Gemini after {len(self.collaboration_history)} rounds of collaborative refinement.*
"""
        return consensus

    def save_plan(self, plan_data: Dict[str, Any], filename: str):
        """Save plan to file."""
        from pathlib import Path

        output_path = Path(filename)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        with open(output_path, 'w', encoding='utf-8') as f:
            f.write(plan_data['consensus'])

        self.console.print(f"[green]✓ Plan saved to: {output_path}[/green]")
