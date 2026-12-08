"""Intent parsing, domain analysis, and dynamic interview menu generation."""
from rich.console import Console
from rich.table import Table


class IntentParser:
    """
    Parse user input to detect intent category.

    Uses keyword matching and pattern recognition to classify user intent
    into predefined categories for menu generation.
    """

    INTENT_CATEGORIES = {
        "web_app": {
            "keywords": [
                "web", "webapp", "website", "frontend", "backend", "fullstack",
                "react", "vue", "angular", "nextjs", "django", "flask", "express",
            ],
            "patterns": ["build a web", "create a web", "web app", "web application"],
            "description": "Full-stack web application development",
        },
        "cli_tool": {
            "keywords": ["cli", "command", "terminal", "shell", "script", "bash"],
            "patterns": ["command line", "cli tool", "terminal app"],
            "description": "Command-line tool development",
        },
        "api_service": {
            "keywords": ["api", "rest", "graphql", "endpoint", "microservice", "service"],
            "patterns": ["build an api", "create api", "rest api", "graphql api"],
            "description": "API/microservice development",
        },
        "data_pipeline": {
            "keywords": ["data", "etl", "pipeline", "processing", "analytics", "ml", "ai"],
            "patterns": ["data pipeline", "process data", "data analysis"],
            "description": "Data processing and analytics",
        },
        "mobile_app": {
            "keywords": ["mobile", "ios", "android", "react native", "flutter", "app"],
            "patterns": ["mobile app", "phone app", "ios app", "android app"],
            "description": "Mobile application development",
        },
        "automation": {
            "keywords": ["automate", "automation", "bot", "scraper", "cron", "scheduled"],
            "patterns": ["automate", "automation script", "bot that"],
            "description": "Automation and scripting",
        },
        "analysis": {
            "keywords": ["analyze", "research", "investigate", "explore", "understand"],
            "patterns": ["analyze", "research", "investigate", "explore"],
            "description": "Analysis and research tasks",
        },
    }

    def parse(self, user_input: str) -> dict:
        """Parse user input and return intent classification."""
        user_lower = user_input.lower()
        best_match = None
        best_score = 0
        matched_keywords = []

        for category, config in self.INTENT_CATEGORIES.items():
            score = 0
            keywords_found = []

            for keyword in config["keywords"]:
                if keyword in user_lower:
                    score += 1
                    keywords_found.append(keyword)

            for pattern in config["patterns"]:
                if pattern in user_lower:
                    score += 2
                    keywords_found.append(f"[pattern: {pattern}]")

            if score > best_score:
                best_score = score
                best_match = category
                matched_keywords = keywords_found

        if best_score == 0:
            return {
                "category": "custom",
                "confidence": 0.0,
                "matched_keywords": [],
                "description": "Custom/freeform project",
            }

        confidence = min(1.0, best_score / 5.0)
        return {
            "category": best_match,
            "confidence": confidence,
            "matched_keywords": matched_keywords,
            "description": self.INTENT_CATEGORIES[best_match]["description"],
        }


class DomainAnalyzer:
    """Map intent categories to relevant development domains."""

    DOMAIN_MAPPINGS = {
        "web_app": ["frontend", "backend", "database", "auth", "deployment", "ui_ux"],
        "cli_tool": ["argument_parsing", "output_format", "config", "testing"],
        "api_service": ["endpoints", "auth", "database", "validation", "documentation"],
        "data_pipeline": ["data_sources", "transformations", "storage", "scheduling"],
        "mobile_app": ["ui_framework", "state_management", "backend", "deployment"],
        "automation": ["triggers", "actions", "error_handling", "logging"],
        "analysis": ["data_collection", "methodology", "visualization", "reporting"],
        "custom": ["requirements", "architecture", "implementation", "testing"],
    }

    def get_domains(self, category: str) -> list:
        """Get relevant domains for an intent category."""
        return self.DOMAIN_MAPPINGS.get(category, self.DOMAIN_MAPPINGS["custom"])


class MetaMenuGenerator:
    """
    Generate context-specific interview menus based on user intent.

    Flow:
    1. IntentParser classifies user input
    2. DomainAnalyzer maps intent to relevant domains
    3. Generates story-driven interview questions and navigation options
    """

    def __init__(self, console=None):
        self.console = console or Console()
        self.intent_parser = IntentParser()
        self.domain_analyzer = DomainAnalyzer()

    def generate_menu(self, user_input: str) -> dict:
        """Generate a context-specific menu based on user input."""
        intent = self.intent_parser.parse(user_input)
        domains = self.domain_analyzer.get_domains(intent["category"])

        return {
            "title": f"Project Setup: {intent['description']}",
            "intent": intent,
            "domains": domains,
            "user_input": user_input,
            "questions": self._generate_questions(intent, domains),
            "options": self._generate_options(intent, domains),
        }

    def _generate_questions(self, intent: dict, domains: list) -> list:
        """Generate story-driven interview questions based on intent and domains."""
        questions = []
        category = intent["category"]

        # ACT 1: Problem/Context
        questions.append({
            "type": "open",
            "act": 1,
            "question": "What problem are you trying to solve with this project?",
            "domain": "requirements",
        })
        questions.append({
            "type": "open",
            "act": 1,
            "question": "Who is the target audience for this?",
            "domain": "requirements",
        })

        # ACT 2: Solution
        if category == "web_app":
            questions.extend([
                {
                    "type": "constrained", "act": 2,
                    "question": "Frontend framework preference?",
                    "options": ["React", "Vue", "Svelte", "Next.js", "No preference"],
                    "domain": "frontend",
                },
                {
                    "type": "constrained", "act": 2,
                    "question": "Backend approach?",
                    "options": ["Node.js/Express", "Python/FastAPI", "Python/Django", "Go", "Serverless"],
                    "domain": "backend",
                },
                {
                    "type": "constrained", "act": 2,
                    "question": "Database type?",
                    "options": ["PostgreSQL", "MongoDB", "SQLite", "Firebase", "Supabase"],
                    "domain": "database",
                },
            ])
        elif category == "cli_tool":
            questions.extend([
                {
                    "type": "constrained", "act": 2,
                    "question": "Implementation language?",
                    "options": ["Python", "Node.js", "Go", "Rust", "Bash"],
                    "domain": "implementation",
                },
                {
                    "type": "constrained", "act": 2,
                    "question": "Output format?",
                    "options": ["Plain text", "JSON", "Table", "Colored/Rich", "Multiple"],
                    "domain": "output_format",
                },
            ])
        elif category == "api_service":
            questions.extend([
                {
                    "type": "constrained", "act": 2,
                    "question": "API style?",
                    "options": ["REST", "GraphQL", "gRPC", "WebSocket"],
                    "domain": "api_style",
                },
                {
                    "type": "constrained", "act": 2,
                    "question": "Authentication method?",
                    "options": ["JWT", "OAuth 2.0", "API Key", "None (public)"],
                    "domain": "auth",
                },
            ])

        questions.append({
            "type": "reference",
            "act": 2,
            "question": "What existing app/service is closest to your vision?",
            "domain": "reference",
        })

        # ACT 3: Experience
        questions.append({
            "type": "negative",
            "act": 3,
            "question": "What features or patterns should this NOT have?",
            "domain": "constraints",
        })
        questions.append({
            "type": "success",
            "act": 3,
            "question": "How will you measure success for this project?",
            "domain": "success_metrics",
        })

        return questions

    def _generate_options(self, intent: dict, domains: list) -> list:
        """Generate menu options for navigation."""
        return [
            {"label": "Start Interview", "action": "interview", "description": "Begin detailed project interview"},
            {"label": "Quick Setup", "action": "quick", "description": "Use defaults with minimal questions"},
            {"label": "View Domains", "action": "domains", "description": f"Explore {len(domains)} relevant areas"},
            {"label": "Change Project Type", "action": "reclassify", "description": "Adjust project classification"},
            {"label": "Cancel", "action": "cancel", "description": "Return to NAI prompt"},
        ]

    def display_menu(self, menu: dict):
        """Display the generated menu with Rich formatting."""
        self.console.print(f"\n[bold cyan]📋 {menu['title']}[/bold cyan]")
        self.console.print(
            f"[dim]Detected intent: {menu['intent']['category']} "
            f"(confidence: {menu['intent']['confidence']:.0%})[/dim]"
        )
        if menu["intent"]["matched_keywords"]:
            self.console.print(f"[dim]Matched: {', '.join(menu['intent']['matched_keywords'][:5])}[/dim]")

        self.console.print()

        table = Table(show_header=True, header_style="bold cyan", border_style="dim")
        table.add_column("#", style="bold yellow", width=4)
        table.add_column("Option", style="white")
        table.add_column("Description", style="dim")

        for i, opt in enumerate(menu["options"], 1):
            table.add_row(str(i), opt["label"], opt["description"])

        self.console.print(table)
        self.console.print()

    def handle_choice(self, menu: dict, choice: int) -> tuple:
        """Handle user's menu choice."""
        if choice < 1 or choice > len(menu["options"]):
            return ("error", "Invalid choice")

        option = menu["options"][choice - 1]
        action = option["action"]

        if action == "cancel":
            return ("cancel", None)
        elif action == "interview":
            return ("interview", menu["questions"])
        elif action == "quick":
            return ("quick_setup", menu)
        elif action == "domains":
            return ("show_domains", menu["domains"])
        elif action == "reclassify":
            return ("reclassify", None)

        return ("unknown", action)
