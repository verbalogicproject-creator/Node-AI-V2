"""Persistent storage for Multi-AI generated plans."""
from datetime import datetime
import json
from pathlib import Path
from typing import Dict, List, Optional

from rich.console import Console


def _safe_home() -> Path:
    try:
        return Path.home()
    except RuntimeError:
        return Path.cwd()


class PlanPersistenceManager:
    """
    Manage persistent storage of Multi-AI generated plans.

    Features:
    - Save plans with metadata
    - Index plans by project, date, agents
    - Link plans to source interviews
    - Search plans by keywords
    """

    PLANS_DIR = _safe_home() / ".node_ai" / "plans"
    INDEX_FILE = PLANS_DIR / "index.json"

    def __init__(self, console: Console = None, state_dir=None):
        self.console = console or Console()
        if state_dir is not None:
            self.PLANS_DIR = Path(state_dir) / "plans"
            self.INDEX_FILE = self.PLANS_DIR / "index.json"
        self._ensure_directories()
        self.index = self._load_index()

    def _ensure_directories(self):
        """Create plan directories if they don't exist."""
        self.PLANS_DIR.mkdir(parents=True, exist_ok=True)

    def _load_index(self) -> Dict:
        """Load plan index from file."""
        if not self.INDEX_FILE.exists():
            return {"plans": [], "last_updated": None}

        try:
            with open(self.INDEX_FILE, encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            self.console.print(f"[yellow]⚠ Could not load plan index: {e}[/yellow]")
            return {"plans": [], "last_updated": None}

    def _save_index(self):
        """Save plan index to file."""
        try:
            self.index["last_updated"] = datetime.now().isoformat()
            with open(self.INDEX_FILE, "w", encoding="utf-8") as f:
                json.dump(self.index, f, indent=2)
        except Exception as e:
            self.console.print(f"[yellow]⚠ Could not save plan index: {e}[/yellow]")

    def save_plan(self, plan_data: Dict, interview_id: str = None) -> Optional[str]:
        """Save plan with metadata and optional interview link."""
        timestamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")

        spec = plan_data.get("spec", "")
        project_name = "project"
        if "Project Name" in spec:
            for line in spec.split("\n"):
                if "Project Name" in line:
                    project_name = line.split(":")[-1].strip().lower().replace(" ", "-")[:20]
                    break

        plan_id = f"{timestamp}_{project_name}"
        plan_path = self.PLANS_DIR / f"{plan_id}.md"

        try:
            with open(plan_path, "w", encoding="utf-8") as f:
                f.write(plan_data.get("consensus", plan_data.get("final_plan", "")))

            metadata = {
                "id": plan_id,
                "created_at": timestamp,
                "interview_id": interview_id,
                "rounds": plan_data.get("rounds", 0),
                "claude_contributions": len([h for h in plan_data.get("history", []) if h.get("agent") == "claude"]),
                "gemini_contributions": len([h for h in plan_data.get("history", []) if h.get("agent") == "gemini"]),
                "file_path": str(plan_path),
            }

            self.index["plans"].append(metadata)
            self._save_index()
            return plan_id
        except Exception as e:
            self.console.print(f"[red]Error saving plan: {e}[/red]")
            return None

    def list_plans(self, limit: int = 10) -> List[Dict]:
        """List recent plans with metadata."""
        plans = self.index.get("plans", [])
        plans = sorted(plans, key=lambda x: x.get("created_at", ""), reverse=True)
        return plans[:limit]

    def get_plan(self, plan_id: str) -> Optional[str]:
        """Retrieve specific plan content by ID."""
        plan_path = self.PLANS_DIR / f"{plan_id}.md"
        if not plan_path.exists():
            return None

        try:
            with open(plan_path, encoding="utf-8") as f:
                return f.read()
        except Exception as e:
            self.console.print(f"[yellow]⚠ Could not load plan {plan_id}: {e}[/yellow]")
            return None

    def search_plans(self, query: str) -> List[Dict]:
        """Search plans by keywords in metadata."""
        query_lower = query.lower()
        return [
            plan for plan in self.index.get("plans", [])
            if query_lower in plan.get("id", "").lower()
        ]
