#!/usr/bin/env python3
"""
AI Studio Prompt Generator (Insight-Based)

Generates AI Studio prompts offline (no LLM) using template assembly
with validation rules derived from accumulated insights.

Usage:
    python3 tools/ai_studio_prompt_generator.py --config interview_config.json
    python3 tools/ai_studio_prompt_generator.py --config interview_config.json --output my-prompt.md
    python3 tools/ai_studio_prompt_generator.py --config interview_config.json --validate-only

Architecture:
    1. Load interview config (from ai_studio_prompt_interview.py)
    2. Load insights and validation rules
    3. Select templates based on project type
    4. Render templates with interview data
    5. Validate using insight-based rules (progressive validation)
    6. Assemble sections in correct order
    7. Export complete prompt (markdown)

Key Innovation: Validation rules derived from accumulated insights (insights/prompt_generation_insights.json)
This makes the generator evidence-based, not arbitrary.
"""

import json
import re
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple
from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class ValidationResult:
    """Result of insight-based validation."""
    passed: bool
    insight_id: str
    insight_title: str
    severity: str  # error, warning, info
    message: str
    suggestion: Optional[str] = None


@dataclass
class GeneratedSection:
    """A generated prompt section."""
    name: str
    content: str
    validated: bool = False
    validation_results: List[ValidationResult] = field(default_factory=list)


class InsightBasedValidator:
    """Validates prompts using insight-derived rules."""

    def __init__(self, insights_file: str = "insights/prompt_generation_insights.json"):
        self.insights = self._load_insights(insights_file)
        self.validation_rules = self._build_validation_rules()

    def _load_insights(self, insights_file: str) -> Dict[str, Any]:
        """Load structured insights."""
        insights_path = Path(insights_file)
        if not insights_path.exists():
            print(f"⚠️  Insights file not found: {insights_file}")
            return {"insights": []}

        with open(insights_path) as f:
            return json.load(f)

    def _build_validation_rules(self) -> Dict[str, Any]:
        """Build validation rules from insights."""
        rules = {}
        for insight in self.insights.get("insights", []):
            rule_name = insight["application"]["validation_rule"]
            rules[rule_name] = {
                "insight_id": insight["id"],
                "insight_title": insight["title"],
                "insight_text": insight["insight"],
                "confidence": insight["confidence"],
                **insight["application"]
            }
        return rules

    def validate_all_sections_present(self, sections: List[str]) -> Optional[ValidationResult]:
        """Insight #pg_001: Completeness drives 100% success rate."""
        rule = self.validation_rules.get("require_all_sections")
        if not rule:
            return None

        required = rule["required_sections"]
        missing = [s for s in required if s not in sections]

        if missing:
            return ValidationResult(
                passed=False,
                insight_id=rule["insight_id"],
                insight_title=rule["insight_title"],
                severity=rule["severity"],
                message=f"Missing required sections: {', '.join(missing)}",
                suggestion=f"Add sections: {', '.join(missing)}. {rule['insight_text']}"
            )

        return ValidationResult(
            passed=True,
            insight_id=rule["insight_id"],
            insight_title=rule["insight_title"],
            severity="info",
            message="✅ All required sections present"
        )

    def validate_version_specificity(self, dependencies: Dict[str, str]) -> List[ValidationResult]:
        """Insight #pg_002: Version specificity reduces ambiguity."""
        rule = self.validation_rules.get("check_version_specificity")
        if not rule:
            return []

        results = []
        pattern = re.compile(rule["pattern"])
        exceptions = rule.get("exceptions", [])

        for dep, version in dependencies.items():
            if version in exceptions:
                continue

            if not pattern.match(version):
                results.append(ValidationResult(
                    passed=False,
                    insight_id=rule["insight_id"],
                    insight_title=rule["insight_title"],
                    severity=rule["severity"],
                    message=f"Version '{version}' for '{dep}' should use exact semver",
                    suggestion=f"Use format like '^18.2.0' instead of '{version}'"
                ))

        return results

    def validate_killer_feature(self, features: List[Dict[str, Any]]) -> Optional[ValidationResult]:
        """Insight #pg_003: Killer feature highlighting increases clarity."""
        rule = self.validation_rules.get("require_killer_feature")
        if not rule:
            return None

        killer_features = [f for f in features if f.get("killer", False)]
        count = len(killer_features)

        if count == 0:
            return ValidationResult(
                passed=False,
                insight_id=rule["insight_id"],
                insight_title=rule["insight_title"],
                severity=rule["severity"],
                message="No killer feature marked",
                suggestion=f"Mark ONE feature with 'killer: true'. {rule.get('message_template', '')}"
            )
        elif count > 1:
            return ValidationResult(
                passed=False,
                insight_id=rule["insight_id"],
                insight_title=rule["insight_title"],
                severity=rule["severity"],
                message=f"Multiple killer features marked ({count}), should be exactly 1",
                suggestion="Mark only ONE most important feature as killer"
            )

        return ValidationResult(
            passed=True,
            insight_id=rule["insight_id"],
            insight_title=rule["insight_title"],
            severity="info",
            message="✅ Killer feature appropriately highlighted"
        )

    def validate_overview_length(self, overview_text: str) -> Optional[ValidationResult]:
        """Insight #pg_004: Context enables intent understanding."""
        rule = self.validation_rules.get("check_overview_length")
        if not rule:
            return None

        word_count = len(overview_text.split())
        min_words = rule["min_words"]

        if word_count < min_words:
            return ValidationResult(
                passed=False,
                insight_id=rule["insight_id"],
                insight_title=rule["insight_title"],
                severity=rule["severity"],
                message=f"Overview is {word_count} words, recommended >{min_words} words",
                suggestion=f"Add more context about the problem, solution, and target users"
            )

        return ValidationResult(
            passed=True,
            insight_id=rule["insight_id"],
            insight_title=rule["insight_title"],
            severity="info",
            message=f"✅ Overview length sufficient ({word_count} words)"
        )

    def validate_feature_count(self, features: List[Dict[str, Any]]) -> Optional[ValidationResult]:
        """Insight #pg_005: Optimal feature count 3-7."""
        rule = self.validation_rules.get("check_feature_count")
        if not rule:
            return None

        count = len(features)
        min_count = rule["min"]
        max_count = rule["max"]

        if count < min_count:
            return ValidationResult(
                passed=False,
                insight_id=rule["insight_id"],
                insight_title=rule["insight_title"],
                severity=rule["severity"],
                message=f"Feature count ({count}) below optimal range ({min_count}-{max_count})",
                suggestion=f"Consider adding more features to reach {min_count}-{max_count} range"
            )
        elif count > max_count:
            return ValidationResult(
                passed=False,
                insight_id=rule["insight_id"],
                insight_title=rule["insight_title"],
                severity=rule["severity"],
                message=f"Feature count ({count}) above optimal range ({min_count}-{max_count})",
                suggestion=f"Consider consolidating features or marking some as sub-features"
            )

        return ValidationResult(
            passed=True,
            insight_id=rule["insight_id"],
            insight_title=rule["insight_title"],
            severity="info",
            message=f"✅ Feature count in optimal range ({count} features)"
        )

    def validate_all_configs_present(self, configs: List[str]) -> Optional[ValidationResult]:
        """Insight #pg_006: Config files completeness critical."""
        rule = self.validation_rules.get("require_all_configs")
        if not rule:
            return None

        required_configs = rule["required_configs"]
        missing = [c for c in required_configs if c not in configs]

        if missing:
            return ValidationResult(
                passed=False,
                insight_id=rule["insight_id"],
                insight_title=rule["insight_title"],
                severity=rule["severity"],
                message=f"Missing config files: {', '.join(missing)}",
                suggestion=f"Add all required configs. {rule.get('message_template', '')}"
            )

        return ValidationResult(
            passed=True,
            insight_id=rule["insight_id"],
            insight_title=rule["insight_title"],
            severity="info",
            message="✅ All required config files present"
        )

    def validate_design_system_specificity(self, design_system: str) -> Optional[ValidationResult]:
        """Insight #pg_007: Design system specificity matters."""
        rule = self.validation_rules.get("check_design_system_specificity")
        if not rule:
            return None

        allowed = rule["allowed_systems"]
        generic = rule.get("generic_terms", [])

        if design_system.lower() in generic:
            return ValidationResult(
                passed=False,
                insight_id=rule["insight_id"],
                insight_title=rule["insight_title"],
                severity=rule["severity"],
                message=f"Design system '{design_system}' is too generic",
                suggestion=f"Use specific system: {', '.join(allowed)}"
            )

        if design_system not in allowed and design_system != "custom":
            return ValidationResult(
                passed=False,
                insight_id=rule["insight_id"],
                insight_title=rule["insight_title"],
                severity="info",
                message=f"Design system '{design_system}' not in standard list",
                suggestion=f"Standard systems: {', '.join(allowed)}. Or use 'custom' with detailed description."
            )

        return ValidationResult(
            passed=True,
            insight_id=rule["insight_id"],
            insight_title=rule["insight_title"],
            severity="info",
            message=f"✅ Design system '{design_system}' is specific"
        )


class AIStudioPromptGenerator:
    """Generates AI Studio prompts using insight-based validation."""

    def __init__(
        self,
        config_file: str,
        template_dir: str = "templates/ai-studio-meta",
        insights_file: str = "insights/prompt_generation_insights.json"
    ):
        self.config_file = config_file
        self.template_dir = Path(template_dir)
        self.validator = InsightBasedValidator(insights_file)
        self.config = self._load_config()
        self.sections: List[GeneratedSection] = []

    def _load_config(self) -> Dict[str, Any]:
        """Load interview config."""
        with open(self.config_file) as f:
            return json.load(f)

    def generate(self, progressive_validation: bool = True) -> str:
        """Generate complete prompt with insight-based validation."""

        print("\n" + "="*70)
        print("🎨 AI STUDIO PROMPT GENERATOR (Insight-Based)")
        print("="*70)
        print(f"\nProject: {self.config['meta']['project_name']}")
        print(f"Type: {self.config['project_type']}")
        print(f"Progressive validation: {'✅ Enabled' if progressive_validation else '❌ Disabled'}")
        print("="*70)

        # Generate sections in order with progressive validation
        self._generate_header(progressive_validation)
        self._generate_overview(progressive_validation)
        self._generate_tech_stack(progressive_validation)
        self._generate_design_system(progressive_validation)
        self._generate_config_files(progressive_validation)
        self._generate_features(progressive_validation)
        self._generate_components(progressive_validation)

        # Final validation
        print("\n" + "="*70)
        print("🔍 FINAL VALIDATION (Insight-Based)")
        print("="*70)
        self._final_validation()

        # Assemble prompt
        prompt = self._assemble_prompt()

        return prompt

    def _generate_header(self, validate: bool):
        """Generate header section."""
        print("\n📋 Generating header...")

        project_name = self.config['meta']['project_name']
        tech_summary = self._get_tech_stack_summary()
        date = datetime.now().strftime("%Y-%m-%d")

        # Manual string building - no templates needed
        content = f"# {project_name} - Google AI Studio Frontend Prompt\n\n"
        content += f"**Project**: {project_name}\n"
        content += f"**Tech Stack**: {tech_summary}\n"
        content += f"**Date**: {date}\n"
        content += f"**Version**: 1.0\n\n"
        content += "---\n\n"

        section = GeneratedSection(name="header", content=content)

        if validate:
            print("  ✓ Header generated")

        self.sections.append(section)

    def _generate_overview(self, validate: bool):
        """Generate overview section."""
        print("\n🎯 Generating overview...")

        vision = self.config['vision']

        # Manual string building
        content = "## Project Overview\n\n"
        content += f"**Primary Purpose**: {vision['goal']}\n\n"
        content += f"**Problem Solved**: {vision['problem_solved']}\n\n"
        content += f"**Key User Persona**:\n{vision['target_persona']}\n\n"
        content += f"**Value Proposition**: {vision['how_it_solves']}\n\n"
        content += "---\n\n"

        section = GeneratedSection(name="overview", content=content)

        if validate:
            # Validate overview length (Insight #pg_004)
            result = self.validator.validate_overview_length(content)
            if result:
                self._report_validation(result)
                section.validation_results.append(result)

        self.sections.append(section)

    def _generate_tech_stack(self, validate: bool):
        """Generate tech stack section."""
        print("\n⚛️  Generating tech stack...")

        tech_template = self.config['technical']['tech_stack_template']
        template_file = self.template_dir / "tech_stack_templates" / f"{tech_template}.json"

        # Load tech stack data
        with open(template_file) as f:
            template_data = json.load(f)

        # Handle template extension (e.g., with_visualization extends standard)
        if 'extends' in template_data:
            base_template = template_data['extends']
            base_file = self.template_dir / "tech_stack_templates" / f"{base_template}.json"
            with open(base_file) as f:
                base_data = json.load(f)

            # Merge: base dependencies + extended dependencies
            merged_deps = {**base_data.get('dependencies', {}), **template_data.get('dependencies', {})}
            merged_dev_deps = {**base_data.get('devDependencies', {}), **template_data.get('devDependencies', {})}
            template_data = {
                **base_data,
                **template_data,
                'dependencies': merged_deps,
                'devDependencies': merged_dev_deps
            }

        use_typescript = self.config['technical'].get('use_typescript', True)

        # Manual string building
        content = "## Tech Stack\n\n"
        content += "**IMPORTANT**: Use these EXACT versions for compatibility.\n\n"

        # Core Framework
        content += "### Core Framework\n```json\n"
        core_deps = {
            "react": template_data['dependencies'].get('react', '^18.2.0'),
            "react-dom": template_data['dependencies'].get('react-dom', '^18.2.0')
        }
        if use_typescript:
            core_deps["typescript"] = template_data.get('typescript', {}).get('dependencies', {}).get('typescript', '^5.3.3')
            core_deps["vite"] = template_data['devDependencies'].get('vite', '^5.0.8')
        for dep, ver in core_deps.items():
            content += f'"{dep}": "{ver}",\n'
        content = content.rstrip(',\n') + '\n```\n\n'

        # State Management
        if 'zustand' in template_data['dependencies']:
            content += "### State Management\n```json\n"
            content += f'"zustand": "{template_data["dependencies"]["zustand"]}"\n'
            content += "```\n\n"

        # UI & Styling
        content += "### UI & Styling\n```json\n"
        ui_deps = {
            "tailwindcss": template_data['devDependencies'].get('tailwindcss', '^3.4.0'),
            "lucide-react": template_data['dependencies'].get('lucide-react', '^0.292.0'),
            "clsx": template_data['dependencies'].get('clsx', '^2.0.0')
        }
        for dep, ver in ui_deps.items():
            content += f'"{dep}": "{ver}",\n'
        content = content.rstrip(',\n') + '\n```\n\n'

        # Additional libraries based on template
        if 'recharts' in template_data.get('dependencies', {}):
            content += "### Charts & Visualization\n```json\n"
            content += f'"recharts": "{template_data["dependencies"]["recharts"]}"\n'
            content += "```\n\n"

        if 'react-router-dom' in template_data.get('dependencies', {}):
            content += "### Routing\n```json\n"
            content += f'"react-router-dom": "{template_data["dependencies"]["react-router-dom"]}"\n'
            content += "```\n\n"

        if '@dnd-kit/core' in template_data.get('dependencies', {}):
            content += "### Drag & Drop\n```json\n"
            for dep in ['@dnd-kit/core', '@dnd-kit/sortable', '@dnd-kit/utilities']:
                if dep in template_data['dependencies']:
                    content += f'"{dep}": "{template_data["dependencies"][dep]}",\n'
            content = content.rstrip(',\n') + '\n```\n\n'

        if 'reactflow' in template_data.get('dependencies', {}):
            content += "### Flow Diagram\n```json\n"
            content += f'"reactflow": "{template_data["dependencies"]["reactflow"]}"\n'
            content += "```\n\n"

        content += "---\n\n"

        section = GeneratedSection(name="tech_stack", content=content)

        if validate:
            # Validate version specificity (Insight #pg_002)
            all_deps = {**template_data.get('dependencies', {}), **template_data.get('devDependencies', {})}
            version_results = self.validator.validate_version_specificity(all_deps)
            for result in version_results:
                self._report_validation(result)
                section.validation_results.append(result)

        self.sections.append(section)

    def _generate_design_system(self, validate: bool):
        """Generate design system section."""
        print("\n🎨 Generating design system...")

        design_system = self.config['design']['design_system']
        template_file = self.template_dir / "design_system_templates" / f"{design_system}.md"

        with open(template_file) as f:
            template = f.read()

        # Simple variable substitution for design system templates
        primary_color = self._extract_primary_color()
        secondary_color = self._extract_secondary_color()

        content = template.replace('{{primary_color}}', primary_color)
        content = content.replace('{{secondary_color}}', secondary_color)
        content = content.replace('{{color_scheme}}', self.config['design']['color_scheme'])

        section = GeneratedSection(name="design_system", content=content)

        if validate:
            # Validate design system specificity (Insight #pg_007)
            result = self.validator.validate_design_system_specificity(design_system)
            if result:
                self._report_validation(result)
                section.validation_results.append(result)

        self.sections.append(section)

    def _generate_config_files(self, validate: bool):
        """Generate config files section."""
        print("\n🔧 Generating config files...")

        content = "## Configuration Files\n\n"

        # Get dependencies from tech stack
        tech_template = self.config['technical']['tech_stack_template']
        template_file = self.template_dir / "tech_stack_templates" / f"{tech_template}.json"
        with open(template_file) as f:
            tech_data = json.load(f)

        use_typescript = self.config['technical'].get('use_typescript', True)
        project_name = self.config['meta']['project_name']
        project_slug = project_name.lower().replace(' ', '-')

        # package.json
        content += "### package.json\n\n```json\n"
        content += '{\n'
        content += f'  "name": "{project_slug}",\n'
        content += '  "private": true,\n'
        content += '  "version": "1.0.0",\n'
        content += '  "type": "module",\n'
        content += '  "scripts": {\n'
        content += '    "dev": "vite",\n'
        build_script = "tsc && vite build" if use_typescript else "vite build"
        content += f'    "build": "{build_script}",\n'
        content += '    "preview": "vite preview"\n'
        content += '  },\n'
        content += '  "dependencies": {\n'
        deps = tech_data.get('dependencies', {})
        if use_typescript and 'typescript' in tech_data.get('typescript', {}).get('dependencies', {}):
            deps = {**deps, **tech_data['typescript']['dependencies']}
        for i, (dep, ver) in enumerate(deps.items(), 1):
            comma = ',' if i < len(deps) else ''
            content += f'    "{dep}": "{ver}"{comma}\n'
        content += '  },\n'
        content += '  "devDependencies": {\n'
        dev_deps = tech_data.get('devDependencies', {})
        if use_typescript and 'typescript' in tech_data.get('typescript', {}).get('devDependencies', {}):
            dev_deps = {**dev_deps, **tech_data['typescript']['devDependencies']}
        for i, (dep, ver) in enumerate(dev_deps.items(), 1):
            comma = ',' if i < len(dev_deps) else ''
            content += f'    "{dep}": "{ver}"{comma}\n'
        content += '  }\n'
        content += '}\n```\n\n'

        # vite.config.js
        content += "### vite.config.js\n\n```javascript\n"
        content += "import { defineConfig } from 'vite';\n"
        content += "import react from '@vitejs/plugin-react';\n"
        content += "import path from 'path';\n\n"
        content += "export default defineConfig({\n"
        content += "  plugins: [react()],\n"
        content += "  resolve: {\n"
        content += "    alias: {\n"
        content += "      '@': path.resolve(__dirname, './src'),\n"
        content += "    },\n"
        content += "  },\n"
        content += "  server: {\n"
        content += "    port: 5173,\n"
        content += "    open: true,\n"
        content += "  },\n"
        content += "});\n```\n\n"

        # tailwind.config.js
        content += "### tailwind.config.js\n\n```javascript\n"
        content += "/** @type {import('tailwindcss').Config} */\n"
        content += "export default {\n"
        content += "  content: [\n"
        content += '    "./index.html",\n'
        content += '    "./src/**/*.{js,ts,jsx,tsx}",\n'
        content += "  ],\n"
        content += "  theme: {\n"
        content += "    extend: {},\n"
        content += "  },\n"
        content += "  plugins: [],\n"
        content += "};\n```\n\n"

        # tsconfig.json (only if TypeScript)
        if use_typescript:
            content += "### tsconfig.json\n\n```json\n"
            content += '{\n'
            content += '  "compilerOptions": {\n'
            content += '    "target": "ES2020",\n'
            content += '    "useDefineForClassFields": true,\n'
            content += '    "lib": ["ES2020", "DOM", "DOM.Iterable"],\n'
            content += '    "module": "ESNext",\n'
            content += '    "skipLibCheck": true,\n'
            content += '    "moduleResolution": "bundler",\n'
            content += '    "allowImportingTsExtensions": true,\n'
            content += '    "resolveJsonModule": true,\n'
            content += '    "isolatedModules": true,\n'
            content += '    "noEmit": true,\n'
            content += '    "jsx": "react-jsx",\n'
            content += '    "strict": true,\n'
            content += '    "noUnusedLocals": true,\n'
            content += '    "noUnusedParameters": true,\n'
            content += '    "noFallthroughCasesInSwitch": true\n'
            content += '  },\n'
            content += '  "include": ["src"],\n'
            content += '  "references": [{ "path": "./tsconfig.node.json" }]\n'
            content += '}\n```\n\n'

        # postcss.config.js
        content += "### postcss.config.js\n\n```javascript\n"
        content += "export default {\n"
        content += "  plugins: {\n"
        content += "    tailwindcss: {},\n"
        content += "    autoprefixer: {},\n"
        content += "  },\n"
        content += "};\n```\n\n"

        # index.html
        content += "### index.html\n\n```html\n"
        content += "<!doctype html>\n"
        content += '<html lang="en">\n'
        content += "  <head>\n"
        content += '    <meta charset="UTF-8" />\n'
        content += '    <meta name="viewport" content="width=device-width, initial-scale=1.0" />\n'
        content += f'    <title>{project_name}</title>\n'
        content += "  </head>\n"
        content += "  <body>\n"
        content += '    <div id="root"></div>\n'
        ext = "tsx" if use_typescript else "jsx"
        content += f'    <script type="module" src="/src/main.{ext}"></script>\n'
        content += "  </body>\n"
        content += "</html>\n```\n\n"

        content += "---\n\n"

        section = GeneratedSection(name="config_files", content=content)

        configs = ["package.json", "vite.config.js", "tailwind.config.js", "postcss.config.js", "index.html"]
        if use_typescript:
            configs.append("tsconfig.json")

        if validate:
            # Validate all configs present (Insight #pg_006)
            result = self.validator.validate_all_configs_present(configs)
            if result:
                self._report_validation(result)
                section.validation_results.append(result)

        self.sections.append(section)

    def _generate_features(self, validate: bool):
        """Generate features section."""
        print("\n✨ Generating features...")

        features = self.config['functionality']['features']
        killer_feature = self.config['functionality']['killer_feature']

        # Use prioritized list template
        template_file = self.template_dir / "feature_templates" / "prioritized_list.md"

        with open(template_file) as f:
            template = f.read()

        # Render features with killer feature marked
        features_text = ""
        for i, feature in enumerate(features, 1):
            is_killer = feature.get('killer', False)
            marker = "⭐ " if is_killer else ""
            features_text += f"{i}. {marker}**{feature['name']}**: {feature['description']}\n"

        content = f"## Features\n\n{features_text}\n"

        section = GeneratedSection(name="features", content=content)

        if validate:
            # Validate killer feature (Insight #pg_003)
            killer_result = self.validator.validate_killer_feature(features)
            if killer_result:
                self._report_validation(killer_result)
                section.validation_results.append(killer_result)

            # Validate feature count (Insight #pg_005)
            count_result = self.validator.validate_feature_count(features)
            if count_result:
                self._report_validation(count_result)
                section.validation_results.append(count_result)

        self.sections.append(section)

    def _generate_components(self, validate: bool):
        """Generate components section."""
        print("\n🧩 Generating components...")

        # Simple component list based on features
        content = "## Components\n\n"
        content += "### Main Components\n\n"
        content += f"1. **App.tsx** - Main application container\n"

        # Generate component list from features
        for i, feature in enumerate(self.config['functionality']['features'], 2):
            component_name = feature['name'].replace(' ', '')
            content += f"{i}. **{component_name}.tsx** - {feature['description']}\n"

        section = GeneratedSection(name="components", content=content)

        self.sections.append(section)

    def _final_validation(self):
        """Final validation using all insights."""

        # Check all sections present (Insight #pg_001)
        section_names = [s.name for s in self.sections]
        result = self.validator.validate_all_sections_present(section_names)
        if result:
            self._report_validation(result)

        # Summary
        print("\n" + "="*70)
        print("📊 VALIDATION SUMMARY")
        print("="*70)

        errors = sum(1 for s in self.sections for r in s.validation_results if r.severity == "error" and not r.passed)
        warnings = sum(1 for s in self.sections for r in s.validation_results if r.severity == "warning" and not r.passed)
        infos = sum(1 for s in self.sections for r in s.validation_results if r.severity == "info" and r.passed)

        print(f"  Errors: {errors}")
        print(f"  Warnings: {warnings}")
        print(f"  Passed: {infos}")

        if errors == 0 and warnings == 0:
            print("\n✅ All insight-based validations passed!")
        elif errors > 0:
            print(f"\n⚠️  {errors} errors must be fixed before prompt is production-ready")
        else:
            print(f"\n⚠️  {warnings} warnings - prompt may work but quality could be improved")

    def _assemble_prompt(self) -> str:
        """Assemble all sections into final prompt."""
        print("\n📦 Assembling final prompt...")

        prompt_parts = []

        for section in self.sections:
            prompt_parts.append(section.content)
            prompt_parts.append("\n---\n")

        prompt = "\n".join(prompt_parts)

        print(f"  ✓ Prompt assembled: {len(prompt)} characters")

        return prompt

    def _render_template(self, template: str, data: Dict[str, Any]) -> str:
        """Simple Handlebars-style template rendering."""
        result = template

        # Replace simple variables {{var}}
        for key, value in data.items():
            result = result.replace(f"{{{{{key}}}}}", str(value))

        # Handle {{#if}} blocks (simple version)
        if_pattern = re.compile(r'\{\{#if\s+(\w+)\}\}(.*?)\{\{/if\}\}', re.DOTALL)
        for match in if_pattern.finditer(template):
            var_name = match.group(1)
            block_content = match.group(2)
            if data.get(var_name):
                result = result.replace(match.group(0), block_content)
            else:
                result = result.replace(match.group(0), "")

        return result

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

    def _get_tech_stack_summary(self) -> str:
        """Get tech stack summary."""
        tech = self.config['technical']['tech_stack_template']
        return f"React + Zustand + Tailwind ({tech})"

    def _extract_primary_color(self) -> str:
        """Extract primary color from color scheme."""
        scheme = self.config['design']['color_scheme']
        # Simple heuristic: first color mentioned
        colors = ["blue", "purple", "green", "red", "orange", "pink"]
        for color in colors:
            if color in scheme.lower():
                return color
        return "blue"

    def _extract_secondary_color(self) -> str:
        """Extract secondary color from color scheme."""
        scheme = self.config['design']['color_scheme']
        # Simple heuristic: second color mentioned or white/gray
        if "white" in scheme.lower():
            return "white"
        return "gray"

    def save_prompt(self, prompt: str, output_file: str):
        """Save generated prompt to file."""
        with open(output_file, 'w') as f:
            f.write(prompt)

        print(f"\n✅ Prompt saved: {output_file}")
        print(f"   Size: {len(prompt)} characters")
        print(f"   Lines: {len(prompt.splitlines())}")


def main():
    """Main CLI entry point."""
    import argparse

    parser = argparse.ArgumentParser(
        description="AI Studio Prompt Generator (Insight-Based)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Generate from interview config
  python3 tools/ai_studio_prompt_generator.py --config interview_config.json

  # Specify output file
  python3 tools/ai_studio_prompt_generator.py --config config.json --output my-prompt.md

  # Validate only (no output)
  python3 tools/ai_studio_prompt_generator.py --config config.json --validate-only

  # Disable progressive validation
  python3 tools/ai_studio_prompt_generator.py --config config.json --no-progressive-validation
        """
    )

    parser.add_argument(
        "--config",
        required=True,
        help="Interview config file (from ai_studio_prompt_interview.py)"
    )
    parser.add_argument(
        "--output",
        default="generated_ai_studio_prompt.md",
        help="Output file for generated prompt (default: generated_ai_studio_prompt.md)"
    )
    parser.add_argument(
        "--validate-only",
        action="store_true",
        help="Only validate, don't generate output file"
    )
    parser.add_argument(
        "--no-progressive-validation",
        action="store_true",
        help="Disable progressive validation (validate only at end)"
    )
    parser.add_argument(
        "--template-dir",
        default="templates/ai-studio-meta",
        help="Template directory (default: templates/ai-studio-meta)"
    )
    parser.add_argument(
        "--insights-file",
        default="insights/prompt_generation_insights.json",
        help="Insights file for validation rules"
    )

    args = parser.parse_args()

    # Generate prompt
    generator = AIStudioPromptGenerator(
        config_file=args.config,
        template_dir=args.template_dir,
        insights_file=args.insights_file
    )

    progressive = not args.no_progressive_validation
    prompt = generator.generate(progressive_validation=progressive)

    # Save if not validate-only
    if not args.validate_only:
        generator.save_prompt(prompt, args.output)

        print("\n" + "="*70)
        print("🎉 GENERATION COMPLETE!")
        print("="*70)
        print(f"\nNext step: Test in AI Studio")
        print(f"  1. Copy contents of {args.output}")
        print(f"  2. Paste into Google AI Studio")
        print(f"  3. Generate frontend code")
        print("\n" + "="*70)
    else:
        print("\n✅ Validation complete (no output generated)")


if __name__ == "__main__":
    main()
