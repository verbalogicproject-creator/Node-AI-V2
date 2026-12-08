"""Persistent storage for REPL story-driven interview sessions."""
from datetime import datetime
import json
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from rich.console import Console


def _safe_home() -> Path:
    try:
        return Path.home()
    except RuntimeError:
        return Path.cwd()


class InterviewPersistenceManager:
    """
    Manage persistent storage of interview sessions.

    Features:
    - Auto-save after each answer (crash recovery)
    - Resume interrupted interviews
    - Archive completed interviews
    - Link interviews to generated plans
    """

    INTERVIEWS_DIR = _safe_home() / ".node_ai" / "interviews"
    DRAFTS_DIR = INTERVIEWS_DIR / "drafts"
    INDEX_FILE = INTERVIEWS_DIR / "index.json"

    def __init__(self, console: Console = None, state_dir=None):
        self.console = console or Console()
        if state_dir is not None:
            self.INTERVIEWS_DIR = Path(state_dir) / "interviews"
            self.DRAFTS_DIR = self.INTERVIEWS_DIR / "drafts"
            self.INDEX_FILE = self.INTERVIEWS_DIR / "index.json"
        self._ensure_directories()
        self.index = self._load_index()

    def _ensure_directories(self):
        """Create interview directories if they don't exist."""
        self.INTERVIEWS_DIR.mkdir(parents=True, exist_ok=True)
        self.DRAFTS_DIR.mkdir(parents=True, exist_ok=True)

    def _load_index(self) -> Dict:
        """Load interview index from file."""
        if not self.INDEX_FILE.exists():
            return {"interviews": [], "last_updated": None}

        try:
            with open(self.INDEX_FILE, encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            self.console.print(f"[yellow]⚠ Could not load interview index: {e}[/yellow]")
            return {"interviews": [], "last_updated": None}

    def _save_index(self):
        """Save interview index to file."""
        try:
            self.index["last_updated"] = datetime.now().isoformat()
            with open(self.INDEX_FILE, "w", encoding="utf-8") as f:
                json.dump(self.index, f, indent=2)
        except Exception as e:
            self.console.print(f"[yellow]⚠ Could not save interview index: {e}[/yellow]")

    def _add_to_index(self, interview_id: str, metadata: Dict):
        """Add interview to index."""
        self.index["interviews"].append({
            "id": interview_id,
            "metadata": {
                "started_at": metadata.get("started_at"),
                "completed_at": metadata.get("completed_at"),
                "intent": metadata.get("intent", {}),
                "question_count": metadata.get("question_count", 0),
                "plan_linked": False,
            },
        })
        self._save_index()

    def save_draft(self, answers: Dict, metadata: Dict) -> Path:
        """Save in-progress interview for crash recovery."""
        draft_path = self.DRAFTS_DIR / "current.json"
        draft_path.parent.mkdir(parents=True, exist_ok=True)

        data = {
            "answers": answers,
            "metadata": metadata,
            "saved_at": datetime.now().isoformat(),
        }

        try:
            with open(draft_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
        except Exception as e:
            self.console.print(f"[yellow]⚠ Could not save draft: {e}[/yellow]")

        return draft_path

    def save_completed(self, answers: Dict, metadata: Dict) -> Optional[str]:
        """Archive completed interview with unique ID."""
        timestamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
        intent_category = metadata.get("intent", {}).get("category", "custom")
        interview_id = f"{timestamp}_{intent_category}"

        interview_path = self.INTERVIEWS_DIR / f"{interview_id}.json"
        interview_path.parent.mkdir(parents=True, exist_ok=True)

        data = {
            "id": interview_id,
            "answers": answers,
            "metadata": {
                **metadata,
                "completed_at": datetime.now().isoformat(),
                "question_count": len(answers),
            },
        }

        try:
            with open(interview_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)

            self._add_to_index(interview_id, data["metadata"])

            draft_path = self.DRAFTS_DIR / "current.json"
            if draft_path.exists():
                draft_path.unlink()

            return interview_id
        except Exception as e:
            self.console.print(f"[red]Error saving interview: {e}[/red]")
            return None

    def load_draft(self) -> Optional[Tuple[Dict, Dict]]:
        """Load interrupted interview if exists."""
        draft_path = self.DRAFTS_DIR / "current.json"
        if not draft_path.exists():
            return None

        try:
            with open(draft_path, encoding="utf-8") as f:
                data = json.load(f)
            return data["answers"], data["metadata"]
        except Exception as e:
            self.console.print(f"[yellow]⚠ Could not load draft: {e}[/yellow]")
            return None

    def list_interviews(self, limit: int = 10) -> List[Dict]:
        """List recent interviews with metadata."""
        interviews = self.index.get("interviews", [])
        interviews = sorted(interviews, key=lambda x: x.get("completed_at", ""), reverse=True)
        return interviews[:limit]

    def get_interview(self, interview_id: str) -> Optional[Dict]:
        """Retrieve specific interview by ID."""
        interview_path = self.INTERVIEWS_DIR / f"{interview_id}.json"
        if not interview_path.exists():
            return None

        try:
            with open(interview_path, encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            self.console.print(f"[yellow]⚠ Could not load interview {interview_id}: {e}[/yellow]")
            return None

    def link_to_plan(self, interview_id: str, plan_id: str):
        """Link interview to generated plan."""
        for interview in self.index["interviews"]:
            if interview["id"] == interview_id:
                interview["metadata"]["linked_plan_id"] = plan_id
                interview["metadata"]["plan_linked"] = True
                break

        self._save_index()

        interview_path = self.INTERVIEWS_DIR / f"{interview_id}.json"
        if interview_path.exists():
            try:
                with open(interview_path, encoding="utf-8") as f:
                    interview_data = json.load(f)

                interview_data["metadata"]["linked_plan_id"] = plan_id
                interview_data["metadata"]["plan_linked"] = True

                with open(interview_path, "w", encoding="utf-8") as f:
                    json.dump(interview_data, f, indent=2)
            except Exception as e:
                self.console.print(f"[yellow]⚠ Could not update interview file: {e}[/yellow]")
