#!/usr/bin/env python3
"""
AI Studio Prompt Generator (LLM-Powered)

Generates AI Studio prompts using Claude API for intelligent, flexible generation.
Uses same interview config as offline version but leverages LLM for creativity.

Usage:
    python3 tools/ai_studio_prompt_generator_llm.py --config interview_config.json
    python3 tools/ai_studio_prompt_generator_llm.py --config interview_config.json --output my-prompt.md
    python3 tools/ai_studio_prompt_generator_llm.py --config interview_config.json --model sonnet

Architecture:
    1. Load interview config (from ai_studio_prompt_interview.py)
    2. Load insights as guidance for LLM
    3. Construct comprehensive prompt for Claude
    4. Call Claude API with interview data + insights
    5. Validate using insight-based rules (same as offline)
    6. Export complete prompt (markdown)

Key Innovation: Uses accumulated insights to guide LLM generation,
ensuring quality while maintaining flexibility and creativity.
"""

import json
import os
import sys
from pathlib import Path
from typing import Dict, List, Any, Optional
from dataclasses import dataclass
import argparse

# Import validator from offline version
sys.path.insert(0, str(Path(__file__).parent))
from ai_studio_prompt_generator import InsightBasedValidator, ValidationResult


@dataclass
class LLMConfig:
    """Configuration for LLM API calls."""
    model: str = "claude-sonnet-4-5-20250929"
    max_tokens: int = 8000
    temperature: float = 1.0
    thinking_budget: int = 0  # Extended thinking tokens (0 = disabled)


class ClaudeAPIClient:
    """Simple Claude API client."""

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        if not self.api_key:
            raise ValueError(
                "ANTHROPIC_API_KEY not found. Set environment variable or pass as argument."
            )

    def generate(
        self,
        prompt: str,
        llm_config: LLMConfig,
        system: Optional[str] = None
    ) -> str:
        """Call Claude API to generate content."""
        try:
            import anthropic
        except ImportError:
            raise ImportError(
                "anthropic package not found. Install with: pip install anthropic"
            )

        client = anthropic.Anthropic(api_key=self.api_key)

        # Build request
        request_params = {
            "model": llm_config.model,
            "max_tokens": llm_config.max_tokens,
            "temperature": llm_config.temperature,
            "messages": [{"role": "user", "content": prompt}]
        }

        if system:
            request_params["system"] = system

        # Add thinking budget if enabled
        if llm_config.thinking_budget > 0:
            request_params["thinking"] = {
                "type": "enabled",
                "budget_tokens": llm_config.thinking_budget
            }

        # Make API call
        print(f"\n🤖 Calling Claude API ({llm_config.model})...")
        response = client.messages.create(**request_params)

        # Extract text from response
        content = ""
        for block in response.content:
            if block.type == "text":
                content += block.text

        # Show usage stats
        usage = response.usage
        print(f"   Input tokens: {usage.input_tokens:,}")
        print(f"   Output tokens: {usage.output_tokens:,}")

        return content


class AIStudioPromptGeneratorLLM:
    """Generates AI Studio prompts using Claude API."""

    def __init__(
        self,
        config_file: str,
        insights_file: str = "insights/prompt_generation_insights.json",
        api_key: Optional[str] = None
    ):
        self.config_file = config_file
        self.config = self._load_config()
        self.insights = self._load_insights(insights_file)
        self.validator = InsightBasedValidator(insights_file)
        self.client = ClaudeAPIClient(api_key)

    def _load_config(self) -> Dict[str, Any]:
        """Load interview config."""
        with open(self.config_file) as f:
            return json.load(f)

    def _load_insights(self, insights_file: str) -> Dict[str, Any]:
        """Load insights for LLM guidance."""
        insights_path = Path(insights_file)
        if not insights_path.exists():
            print(f"⚠️  Insights file not found: {insights_file}")
            return {"insights": []}

        with open(insights_path) as f:
            return json.load(f)

    def _build_llm_prompt(self) -> str:
        """Build comprehensive prompt for Claude."""

        # Format interview data
        config_json = json.dumps(self.config, indent=2)

        # Format insights as guidance
        insights_text = ""
        for insight in self.insights.get("insights", []):
            insights_text += f"\n### {insight['id']}: {insight['title']}\n"
            insights_text += f"**Insight**: {insight['insight']}\n"
            insights_text += f"**Evidence**: {insight['evidence']}\n"
            insights_text += f"**Application**: {insight['application']}\n"

        # Build comprehensive prompt
        prompt = f"""You are an expert at generating Google AI Studio prompts for React frontend projects.

I have conducted a 20-question interview to gather project requirements. Your task is to generate a complete, production-ready prompt for Google AI Studio that will scaffold a React frontend.

## Interview Configuration

```json
{config_json}
```

## Accumulated Insights (Use as Guidance)

These are patterns extracted from 14 successfully generated AI Studio prompts. Follow these insights to ensure quality:
{insights_text}

## Expected Output Structure

Generate a complete markdown prompt with these sections:

1. **Header**
   - Project name + "Google AI Studio Frontend Prompt"
   - Metadata: Project, Tech Stack, Date, Version

2. **Project Overview**
   - Primary purpose (from vision.goal)
   - Problem solved (from vision.problem_solved)
   - Key user persona (from vision.target_persona)
   - Value proposition (from vision.how_it_solves)

3. **Tech Stack**
   - Section: "## Tech Stack"
   - IMPORTANT note about exact versions
   - Subsections organized by category:
     - Core Framework (React, TypeScript, Vite)
     - State Management (Zustand)
     - UI & Styling (Tailwind, Lucide, clsx)
     - Additional libraries based on tech_stack_template
   - All dependencies with exact semver versions (e.g., "^18.2.0")

4. **Design System**
   - Based on design.design_system
   - Color palette with code examples
   - Component styles
   - Typography guidelines

5. **Configuration Files**
   - package.json (with all dependencies)
   - vite.config.js
   - tailwind.config.js
   - tsconfig.json (if TypeScript)
   - postcss.config.js
   - index.html

6. **Features**
   - List from functionality.features
   - Mark killer feature with ⭐
   - Prioritized order

7. **Components**
   - Main components list
   - One component per feature
   - Indicate component relationships

## Quality Requirements

- **Version Specificity** (Insight #pg_002): Use exact semver (e.g., "^18.2.0" not "latest")
- **Killer Feature** (Insight #pg_003): Mark exactly ONE feature with ⭐
- **Feature Count** (Insight #pg_005): Optimize for 3-7 features
- **Config Completeness** (Insight #pg_006): Include all 5-6 config files
- **Design Specificity** (Insight #pg_007): Detailed color palette and component styles

## Important Notes

- Generate **complete, copy-paste ready** config files
- Use **valid JSON** for package.json
- Use **valid JavaScript** for config files
- Match the tech_stack_template specification
- Honor use_typescript setting
- Extract colors from color_scheme description
- Be creative and intelligent where interview answers are sparse
- Ensure prompt is comprehensive enough for AI Studio to scaffold complete app

Generate the complete markdown prompt now. Output only the prompt, no commentary.
"""

        return prompt

    def generate(self, llm_config: LLMConfig) -> str:
        """Generate prompt using Claude API."""

        print("\n" + "="*70)
        print("🎨 AI STUDIO PROMPT GENERATOR (LLM-Powered)")
        print("="*70)
        print(f"\nProject: {self.config['meta']['project_name']}")
        print(f"Type: {self.config['project_type']}")
        print(f"Model: {llm_config.model}")
        print("="*70)

        # Build prompt for Claude
        llm_prompt = self._build_llm_prompt()

        # Call Claude API
        generated_prompt = self.client.generate(llm_prompt, llm_config)

        # Validate output
        print("\n" + "="*70)
        print("🔍 VALIDATION (Insight-Based)")
        print("="*70)

        validation_passed = self._validate_prompt(generated_prompt)

        return generated_prompt

    def _validate_prompt(self, prompt: str) -> bool:
        """Validate generated prompt using insight rules."""

        # Extract features from prompt for validation
        # This is approximate - we're validating the generated text
        features_in_config = self.config['functionality']['features']

        # Validate feature count
        result = self.validator.validate_feature_count(features_in_config)
        if result:
            self._report_validation(result)

        # Validate overview length
        overview_start = prompt.find("## Project Overview")
        overview_end = prompt.find("##", overview_start + 10)
        if overview_start > 0:
            overview_text = prompt[overview_start:overview_end] if overview_end > 0 else prompt[overview_start:]
            result = self.validator.validate_overview_length(overview_text)
            if result:
                self._report_validation(result)

        # Validate killer feature
        result = self.validator.validate_killer_feature(features_in_config)
        if result:
            self._report_validation(result)

        # Check for required sections
        required = ["Project Overview", "Tech Stack", "Configuration", "Features"]
        missing = [sec for sec in required if sec not in prompt]

        if missing:
            print(f"  ⚠️  Missing sections: {', '.join(missing)}")
            return False

        print("  ✅ All key sections present")
        return True

    def _report_validation(self, result: ValidationResult):
        """Report validation result."""
        if result.severity == "error" and not result.passed:
            symbol = "❌"
        elif result.severity == "warning" and not result.passed:
            symbol = "⚠️"
        elif result.passed:
            symbol = "✅"
        else:
            symbol = "ℹ️"

        print(f"  {symbol} [{result.insight_id}] {result.message}")
        if result.suggestion and not result.passed:
            print(f"      💡 {result.suggestion}")

    def save_prompt(self, prompt: str, output_file: str):
        """Save generated prompt to file."""
        with open(output_file, 'w') as f:
            f.write(prompt)

        lines = prompt.count('\n') + 1
        chars = len(prompt)

        print(f"\n✅ Prompt saved: {output_file}")
        print(f"   Size: {chars:,} characters")
        print(f"   Lines: {lines}")


def main():
    parser = argparse.ArgumentParser(
        description="Generate AI Studio prompts using Claude API (LLM-powered)"
    )
    parser.add_argument(
        "--config",
        required=True,
        help="Interview config JSON file (from ai_studio_prompt_interview.py)"
    )
    parser.add_argument(
        "--output",
        default="generated_ai_studio_prompt_llm.md",
        help="Output file for generated prompt (default: generated_ai_studio_prompt_llm.md)"
    )
    parser.add_argument(
        "--model",
        choices=["opus", "sonnet", "haiku"],
        default="sonnet",
        help="Claude model to use (default: sonnet)"
    )
    parser.add_argument(
        "--thinking-budget",
        type=int,
        default=0,
        help="Extended thinking budget in tokens (0 = disabled, default: 0)"
    )
    parser.add_argument(
        "--api-key",
        help="Anthropic API key (or set ANTHROPIC_API_KEY env var)"
    )
    parser.add_argument(
        "--insights-file",
        default="insights/prompt_generation_insights.json",
        help="Insights file for validation rules"
    )

    args = parser.parse_args()

    # Map model names to full IDs
    model_map = {
        "opus": "claude-opus-4-5-20251101",
        "sonnet": "claude-sonnet-4-5-20250929",
        "haiku": "claude-haiku-4-5-20250207"
    }

    # Build LLM config
    llm_config = LLMConfig(
        model=model_map[args.model],
        thinking_budget=args.thinking_budget
    )

    # Generate prompt
    generator = AIStudioPromptGeneratorLLM(
        config_file=args.config,
        insights_file=args.insights_file,
        api_key=args.api_key
    )

    prompt = generator.generate(llm_config)

    # Save
    generator.save_prompt(prompt, args.output)

    print("\n" + "="*70)
    print("🎉 GENERATION COMPLETE!")
    print("="*70)
    print(f"\nNext step: Test in AI Studio")
    print(f"  1. Copy contents of {args.output}")
    print(f"  2. Paste into Google AI Studio")
    print(f"  3. Generate frontend code")
    print("\n" + "="*70)


if __name__ == "__main__":
    main()
