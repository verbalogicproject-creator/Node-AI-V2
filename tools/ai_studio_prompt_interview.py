#!/usr/bin/env python3
"""
AI Studio Prompt Interview System

Interactive CLI tool that conducts a 20-question interview to gather
all information needed to generate AI Studio prompts offline (no LLM).

Usage:
    python3 tools/ai_studio_prompt_interview.py
    python3 tools/ai_studio_prompt_interview.py --output my-config.json
    python3 tools/ai_studio_prompt_interview.py --resume my-config.json

Architecture:
    - 5-part interview structure (Vision, Functionality, Design, Technical, Validation)
    - JSON output for generator consumption
    - Resume capability for interrupted sessions
    - Validation for required fields
    - Summary confirmation before finalization

Interview Flow:
    Part 1: Vision (5 questions)
    Part 2: Functionality (5 questions)
    Part 3: Design (4 questions)
    Part 4: Technical (4 questions)
    Part 5: Validation (2 questions)
"""

import json
import sys
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Any, Optional


class InterviewQuestion:
    """Represents a single interview question with validation."""

    def __init__(
        self,
        id: str,
        text: str,
        required: bool = True,
        validation_type: str = "text",
        options: Optional[List[str]] = None,
        help_text: Optional[str] = None
    ):
        self.id = id
        self.text = text
        self.required = required
        self.validation_type = validation_type
        self.options = options or []
        self.help_text = help_text

    def ask(self) -> str:
        """Present question and collect answer."""
        print(f"\n{self.text}")

        if self.options:
            print("\nOptions:")
            for i, option in enumerate(self.options, 1):
                print(f"  {i}. {option}")

        if self.help_text:
            print(f"\n💡 {self.help_text}")

        while True:
            if self.required:
                answer = input("\n→ ").strip()
            else:
                answer = input("\n→ (optional) ").strip()

            # Allow skipping optional questions
            if not self.required and not answer:
                return ""

            # Require non-empty for required questions
            if self.required and not answer:
                print("⚠️  This question is required. Please provide an answer.")
                continue

            # Validate based on type
            if self.validation_type == "choice" and self.options:
                # Allow both number selection and direct text
                if answer.isdigit():
                    idx = int(answer) - 1
                    if 0 <= idx < len(self.options):
                        return self.options[idx]
                    else:
                        print(f"⚠️  Please enter a number between 1 and {len(self.options)}")
                        continue
                elif answer in self.options:
                    return answer
                else:
                    print(f"⚠️  Please choose from the options or enter the number")
                    continue

            return answer


class AIStudioPromptInterview:
    """Conducts interactive interview for AI Studio prompt generation."""

    def __init__(self, output_file: Optional[str] = None, resume_file: Optional[str] = None):
        self.output_file = output_file or "ai_studio_interview_config.json"
        self.resume_file = resume_file
        self.responses: Dict[str, Any] = {}
        self.questions = self._build_questions()

    def _build_questions(self) -> List[InterviewQuestion]:
        """Build the 20-question interview structure."""

        questions = []

        # ===== PART 1: VISION (5 questions) =====
        questions.extend([
            InterviewQuestion(
                id="project_name",
                text="📋 Q1. What is the name of your project?",
                help_text="This will appear in the header and throughout the prompt"
            ),
            InterviewQuestion(
                id="goal",
                text="🎯 Q2. What is the primary goal of this app?",
                help_text="What do you want to achieve? (e.g., 'Help users manage tasks', 'Visualize data')"
            ),
            InterviewQuestion(
                id="problem_solved",
                text="💡 Q3. What problem does this app solve?",
                help_text="What pain point are you addressing? Be specific."
            ),
            InterviewQuestion(
                id="target_persona",
                text="👤 Q4. Who is this app for? (Target user persona)",
                help_text="Describe your ideal user (e.g., 'Developers', 'Students', 'Project managers')"
            ),
            InterviewQuestion(
                id="how_it_solves",
                text="⚙️  Q5. How does this app solve the problem?",
                help_text="Describe your approach/solution method"
            ),
        ])

        # ===== PART 2: FUNCTIONALITY (5 questions) =====
        questions.extend([
            InterviewQuestion(
                id="features",
                text="✨ Q6. What are the core features? (comma-separated)",
                help_text="List 3-7 key features (e.g., 'Task creation, Priority sorting, Due dates')"
            ),
            InterviewQuestion(
                id="killer_feature",
                text="⭐ Q7. What is the killer feature? (The ONE feature that makes this special)",
                help_text="What's the standout feature that differentiates this app?"
            ),
            InterviewQuestion(
                id="feature_priorities",
                text="📊 Q8. How should features be prioritized? (high, medium, low for each)",
                required=False,
                help_text="Optional: Specify priority levels. Leave empty to treat all as equal."
            ),
            InterviewQuestion(
                id="data_model",
                text="🗄️  Q9. What data does the app manage?",
                help_text="Describe the main data entities (e.g., 'Tasks with title, description, status')"
            ),
            InterviewQuestion(
                id="user_journey",
                text="🚶 Q10. Describe the typical user journey/flow",
                help_text="How does a user interact with the app from start to finish?"
            ),
        ])

        # ===== PART 3: DESIGN (4 questions) =====
        questions.extend([
            InterviewQuestion(
                id="design_system",
                text="🎨 Q11. What design system/aesthetic do you prefer?",
                validation_type="choice",
                options=[
                    "glassmorphism",
                    "minimalist",
                    "brutalism",
                    "themed",
                    "cyberpunk",
                    "custom"
                ],
                help_text="Choose a design system or select 'custom' to describe your own"
            ),
            InterviewQuestion(
                id="color_scheme",
                text="🌈 Q12. What color scheme? (e.g., 'blue and white', 'dark mode with purple accents')",
                help_text="Describe your preferred colors"
            ),
            InterviewQuestion(
                id="ui_ux_requirements",
                text="🖼️  Q13. Any specific UI/UX requirements or constraints?",
                required=False,
                help_text="Optional: Accessibility, mobile-first, animations, etc."
            ),
            InterviewQuestion(
                id="design_inspiration",
                text="💫 Q14. Any design inspiration or reference apps?",
                required=False,
                help_text="Optional: Apps or sites that inspire your desired look/feel"
            ),
        ])

        # ===== PART 4: TECHNICAL (4 questions) =====
        questions.extend([
            InterviewQuestion(
                id="tech_stack_template",
                text="⚛️  Q15. Which tech stack template?",
                validation_type="choice",
                options=[
                    "standard (React + Zustand + Tailwind)",
                    "with_routing (+ React Router)",
                    "with_visualization (+ Recharts)",
                    "with_dnd (+ dnd-kit)",
                    "with_flow (+ React Flow)"
                ],
                help_text="Choose a base template (use technical_constraints for custom requirements)"
            ),
            InterviewQuestion(
                id="use_typescript",
                text="📘 Q16. Use TypeScript? (yes/no)",
                validation_type="choice",
                options=["yes", "no"],
                help_text="TypeScript provides type safety and better IDE support"
            ),
            InterviewQuestion(
                id="technical_constraints",
                text="🔧 Q17. Any technical constraints or requirements?",
                required=False,
                help_text="Optional: Performance needs, offline support, specific APIs, etc."
            ),
            InterviewQuestion(
                id="project_stage",
                text="🚀 Q18. Project stage?",
                validation_type="choice",
                options=[
                    "new_project",
                    "prototype",
                    "mvp",
                    "production"
                ],
                help_text="This helps tailor the prompt appropriately"
            ),
        ])

        # ===== PART 5: VALIDATION (2 questions) =====
        questions.extend([
            InterviewQuestion(
                id="success_criteria",
                text="✅ Q19. What does success look like for this project?",
                help_text="How will you know the app is working as intended?"
            ),
            InterviewQuestion(
                id="additional_notes",
                text="📝 Q20. Any additional notes or special requests?",
                required=False,
                help_text="Optional: Anything else the AI should know when generating code?"
            ),
        ])

        return questions

    def load_resume(self) -> bool:
        """Load responses from a resume file."""
        if not self.resume_file:
            return False

        resume_path = Path(self.resume_file)
        if not resume_path.exists():
            print(f"⚠️  Resume file not found: {self.resume_file}")
            return False

        try:
            with open(resume_path) as f:
                data = json.load(f)
                self.responses = data.get("responses", {})
                print(f"✅ Loaded {len(self.responses)} responses from {self.resume_file}")
                return True
        except Exception as e:
            print(f"⚠️  Error loading resume file: {e}")
            return False

    def run_interview(self):
        """Execute the full interview."""

        print("\n" + "="*70)
        print("🎤 AI STUDIO PROMPT INTERVIEW")
        print("="*70)
        print("\nThis interview will help generate a complete AI Studio prompt")
        print("for your React project without requiring an LLM.\n")
        print("The interview has 5 parts:")
        print("  Part 1: Vision (5 questions)")
        print("  Part 2: Functionality (5 questions)")
        print("  Part 3: Design (4 questions)")
        print("  Part 4: Technical (4 questions)")
        print("  Part 5: Validation (2 questions)")
        print("\nYou can interrupt at any time (Ctrl+C) and resume later.")
        print("="*70)

        # Load resume if provided
        if self.resume_file:
            self.load_resume()

        # Track sections
        sections = {
            "Part 1: Vision 🎯": (0, 5),
            "Part 2: Functionality ✨": (5, 10),
            "Part 3: Design 🎨": (10, 14),
            "Part 4: Technical ⚛️": (14, 18),
            "Part 5: Validation ✅": (18, 20),
        }

        # Ask all questions
        try:
            for section_name, (start_idx, end_idx) in sections.items():
                print(f"\n{'='*70}")
                print(f"{section_name}")
                print("="*70)

                for question in self.questions[start_idx:end_idx]:
                    # Skip if already answered in resume
                    if question.id in self.responses and self.responses[question.id]:
                        print(f"\n{question.text}")
                        print(f"→ (from resume) {self.responses[question.id]}")

                        modify = input("\nModify this answer? (y/n) ").strip().lower()
                        if modify == 'y':
                            answer = question.ask()
                            self.responses[question.id] = answer
                    else:
                        answer = question.ask()
                        self.responses[question.id] = answer

                    # Auto-save after each question
                    self._autosave()

        except KeyboardInterrupt:
            print("\n\n⏸️  Interview interrupted. Progress saved.")
            print(f"Resume with: python3 {__file__} --resume {self.output_file}")
            self._save_responses()
            sys.exit(0)

    def _autosave(self):
        """Auto-save responses after each question."""
        self._save_responses()

    def show_summary(self):
        """Display summary of all responses."""
        print("\n" + "="*70)
        print("📋 INTERVIEW SUMMARY")
        print("="*70)

        sections = {
            "Vision 🎯": ["project_name", "goal", "problem_solved", "target_persona", "how_it_solves"],
            "Functionality ✨": ["features", "killer_feature", "feature_priorities", "data_model", "user_journey"],
            "Design 🎨": ["design_system", "color_scheme", "ui_ux_requirements", "design_inspiration"],
            "Technical ⚛️": ["tech_stack_template", "use_typescript", "technical_constraints", "project_stage"],
            "Validation ✅": ["success_criteria", "additional_notes"],
        }

        for section_name, field_ids in sections.items():
            print(f"\n{section_name}")
            print("-" * 70)
            for field_id in field_ids:
                value = self.responses.get(field_id, "")
                if value:
                    # Truncate long values
                    display_value = value if len(value) <= 60 else value[:57] + "..."
                    print(f"  {field_id}: {display_value}")
                else:
                    print(f"  {field_id}: (empty)")

        print("\n" + "="*70)

    def confirm_responses(self) -> bool:
        """Ask user to confirm responses."""
        self.show_summary()

        print("\n🤔 Does this look correct?")
        confirm = input("Continue with prompt generation? (y/n) ").strip().lower()

        if confirm != 'y':
            print("\n❌ Interview cancelled. No prompt will be generated.")
            print(f"Resume with: python3 {__file__} --resume {self.output_file}")
            return False

        return True

    def _save_responses(self):
        """Save responses to JSON file."""
        output_data = {
            "interview_version": "1.0",
            "timestamp": datetime.now().isoformat(),
            "responses": self.responses,
            "metadata": {
                "total_questions": len(self.questions),
                "answered": len([v for v in self.responses.values() if v]),
                "completion": f"{len([v for v in self.responses.values() if v]) / len(self.questions) * 100:.1f}%"
            }
        }

        output_path = Path(self.output_file)
        with open(output_path, 'w') as f:
            json.dump(output_data, f, indent=2)

    def export_config(self) -> Dict[str, Any]:
        """Export configuration for prompt generator."""

        # Determine project type from responses
        project_type = self._infer_project_type()

        # Parse features into structured format
        features = self._parse_features()

        # Build generator config
        config = {
            "meta": {
                "interview_version": "1.0",
                "generated_at": datetime.now().isoformat(),
                "project_name": self.responses.get("project_name", "Unnamed Project"),
            },
            "project_type": project_type,
            "vision": {
                "goal": self.responses.get("goal", ""),
                "problem_solved": self.responses.get("problem_solved", ""),
                "target_persona": self.responses.get("target_persona", ""),
                "how_it_solves": self.responses.get("how_it_solves", ""),
            },
            "functionality": {
                "features": features,
                "killer_feature": self.responses.get("killer_feature", ""),
                "data_model": self.responses.get("data_model", ""),
                "user_journey": self.responses.get("user_journey", ""),
            },
            "design": {
                "design_system": self.responses.get("design_system", "minimalist"),
                "color_scheme": self.responses.get("color_scheme", ""),
                "ui_ux_requirements": self.responses.get("ui_ux_requirements", ""),
                "design_inspiration": self.responses.get("design_inspiration", ""),
            },
            "technical": {
                "tech_stack_template": self._normalize_tech_stack(),
                "use_typescript": self.responses.get("use_typescript", "yes") == "yes",
                "technical_constraints": self.responses.get("technical_constraints", ""),
                "project_stage": self.responses.get("project_stage", "new_project"),
            },
            "validation": {
                "success_criteria": self.responses.get("success_criteria", ""),
                "additional_notes": self.responses.get("additional_notes", ""),
            }
        }

        return config

    def _infer_project_type(self) -> str:
        """Infer project type from responses."""
        # Simple heuristics based on responses
        tech_stack = self.responses.get("tech_stack_template", "").lower()
        features = self.responses.get("features", "").lower()

        # UI-focused indicators
        if "visualization" in tech_stack or "chart" in features or "dashboard" in features:
            return "ui_focused"

        # Portfolio indicators
        if "portfolio" in self.responses.get("goal", "").lower():
            return "portfolio_focused"

        # Default to code-focused
        return "code_focused"

    def _parse_features(self) -> List[Dict[str, Any]]:
        """Parse comma-separated features into structured format."""
        features_text = self.responses.get("features", "")
        killer_feature_text = self.responses.get("killer_feature", "")

        if not features_text:
            return []

        features = []
        for feature in features_text.split(","):
            feature = feature.strip()
            if feature:
                is_killer = (feature.lower() == killer_feature_text.lower())
                features.append({
                    "name": feature,
                    "description": f"{feature} functionality",
                    "killer": is_killer
                })

        return features

    def _normalize_tech_stack(self) -> str:
        """Normalize tech stack template to template name."""
        tech_stack = self.responses.get("tech_stack_template", "")

        # Extract template name from full description
        if "(" in tech_stack:
            return tech_stack.split("(")[0].strip()

        return tech_stack

    def save_final_config(self):
        """Save final configuration for generator."""
        config = self.export_config()

        # Save to config file
        config_file = self.output_file.replace(".json", "_generator_config.json")
        with open(config_file, 'w') as f:
            json.dump(config, f, indent=2)

        print(f"\n✅ Generator config saved: {config_file}")
        print(f"✅ Interview responses saved: {self.output_file}")

        return config_file


def main():
    """Main CLI entry point."""
    import argparse

    parser = argparse.ArgumentParser(
        description="AI Studio Prompt Interview System",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Start new interview
  python3 tools/ai_studio_prompt_interview.py

  # Save to specific file
  python3 tools/ai_studio_prompt_interview.py --output my-project.json

  # Resume interrupted interview
  python3 tools/ai_studio_prompt_interview.py --resume ai_studio_interview_config.json

  # Preview questions only
  python3 tools/ai_studio_prompt_interview.py --preview
        """
    )

    parser.add_argument(
        "--output",
        default="ai_studio_interview_config.json",
        help="Output file for interview responses (default: ai_studio_interview_config.json)"
    )
    parser.add_argument(
        "--resume",
        help="Resume from a previous interview file"
    )
    parser.add_argument(
        "--preview",
        action="store_true",
        help="Preview interview questions without conducting interview"
    )

    args = parser.parse_args()

    # Preview mode
    if args.preview:
        interview = AIStudioPromptInterview()
        print("\n📋 INTERVIEW QUESTIONS PREVIEW\n")
        print("="*70)
        for i, q in enumerate(interview.questions, 1):
            req = "REQUIRED" if q.required else "optional"
            print(f"\n{i}. [{req}] {q.text}")
            if q.help_text:
                print(f"   💡 {q.help_text}")
            if q.options:
                print(f"   Options: {', '.join(q.options)}")
        print("\n" + "="*70)
        return

    # Run interview
    interview = AIStudioPromptInterview(
        output_file=args.output,
        resume_file=args.resume
    )

    interview.run_interview()

    if interview.confirm_responses():
        config_file = interview.save_final_config()

        print("\n" + "="*70)
        print("🎉 INTERVIEW COMPLETE!")
        print("="*70)
        print(f"\nNext step: Generate prompt with:")
        print(f"  python3 tools/ai_studio_prompt_generator.py --config {config_file}")
        print("\n" + "="*70)
    else:
        print("\n💾 Responses saved. You can resume later.")


if __name__ == "__main__":
    main()
