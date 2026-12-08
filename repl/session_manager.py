#!/usr/bin/env python3
"""
Session Manager for Node AI REPL

Handles session state persistence for --interactive mode.
Enables continuation across REPL sessions.

Features:
- Save/load session state
- Track focus position, commands executed, preferences
- Session history for retrospective analysis
- Graceful degradation if state file unavailable
"""

import json
import os
from pathlib import Path
from typing import Dict, Optional, Any
from datetime import datetime
import uuid


class SessionManager:
    """
    Manages REPL session state for continuity across runs.

    Session State Structure:
    {
        "user_name": "Eyal Nof",
        "session_id": "sess_abc123",
        "session_count": 5,
        "created_at": "2025-12-06T10:00:00",
        "updated_at": "2025-12-06T11:30:00",
        "current_focus": "prompt_caching",
        "perceptual_history": ["caching", "batch", "prompt_caching"],
        "preferences": {
            "default_search_mode": "semantic",
            "default_top_n": 10,
            "view_depth": 2
        },
        "last_session": {
            "date": "2025-12-06",
            "commands_executed": 42,
            "duration_seconds": 1250,
            "last_focus": "prompt_caching"
        },
        "stats": {
            "total_commands": 203,
            "total_queries": 185,
            "total_sessions": 5
        }
    }
    """

    def __init__(self, state_file: str = None):
        """
        Initialize session manager.

        Args:
            state_file: Path to session state JSON file
        """
        if state_file is None:
            state_file = os.path.expanduser("~/.node_ai_session_state.json")

        self.state_file = Path(state_file)
        self.state = self._load_state()

        # Track current session metrics
        self.session_start_time = datetime.now()
        self.commands_this_session = 0

    def _load_state(self) -> Dict[str, Any]:
        """Load session state from file"""
        if not self.state_file.exists():
            return self._create_default_state()

        try:
            with open(self.state_file, 'r', encoding='utf-8') as f:
                state = json.load(f)

            # Validate state structure
            if not isinstance(state, dict):
                print(f"Warning: Invalid session state, creating new")
                return self._create_default_state()

            # Increment session count
            state['session_count'] = state.get('session_count', 0) + 1
            state['updated_at'] = datetime.now().isoformat()

            return state

        except Exception as e:
            print(f"Warning: Failed to load session state: {e}")
            return self._create_default_state()

    def _create_default_state(self) -> Dict[str, Any]:
        """Create default session state"""
        return {
            "user_name": "Eyal Nof",
            "session_id": f"sess_{uuid.uuid4().hex[:8]}",
            "session_count": 1,
            "created_at": datetime.now().isoformat(),
            "updated_at": datetime.now().isoformat(),
            "current_focus": None,
            "perceptual_history": [],
            "preferences": {
                "default_search_mode": "semantic",
                "default_top_n": 10,
                "view_depth": 2
            },
            "last_session": None,
            "stats": {
                "total_commands": 0,
                "total_queries": 0,
                "total_sessions": 0
            }
        }

    def save_state(self):
        """Save current state to file"""
        try:
            # Update stats for current session
            duration_seconds = int((datetime.now() - self.session_start_time).total_seconds())

            self.state['last_session'] = {
                "date": datetime.now().strftime("%Y-%m-%d"),
                "commands_executed": self.commands_this_session,
                "duration_seconds": duration_seconds,
                "last_focus": self.state.get('current_focus')
            }

            self.state['stats']['total_commands'] = self.state['stats'].get('total_commands', 0) + self.commands_this_session
            self.state['stats']['total_sessions'] = self.state.get('session_count', 0)
            self.state['updated_at'] = datetime.now().isoformat()

            # Write to file
            with open(self.state_file, 'w', encoding='utf-8') as f:
                json.dump(self.state, f, indent=2)

        except Exception as e:
            print(f"Warning: Failed to save session state: {e}")

    def get_state(self) -> Dict[str, Any]:
        """Get current session state"""
        return self.state

    def update_focus(self, node_id: str):
        """Update current focus node"""
        self.state['current_focus'] = node_id

        # Track in history (limit to last 50)
        history = self.state.get('perceptual_history', [])
        history.append(node_id)
        self.state['perceptual_history'] = history[-50:]

    def track_command(self, command_type: str):
        """Track command execution"""
        self.commands_this_session += 1

        if command_type == 'query':
            self.state['stats']['total_queries'] = self.state['stats'].get('total_queries', 0) + 1

    def get_preference(self, key: str, default=None):
        """Get user preference"""
        return self.state.get('preferences', {}).get(key, default)

    def set_preference(self, key: str, value: Any):
        """Set user preference"""
        if 'preferences' not in self.state:
            self.state['preferences'] = {}

        self.state['preferences'][key] = value

    def get_resume_context(self) -> Optional[Dict[str, Any]]:
        """Get context for resuming previous session"""
        if not self.state.get('last_session'):
            return None

        return {
            "last_focus": self.state.get('current_focus'),
            "perceptual_history": self.state.get('perceptual_history', [])[-5:],  # Last 5 nodes
            "stats": self.state.get('stats', {})
        }


def main():
    """Test session manager"""
    manager = SessionManager()

    print("Session State:")
    print("=" * 60)
    print(json.dumps(manager.get_state(), indent=2))

    print("\n" + "=" * 60)
    print("Testing state updates...")

    # Simulate commands
    manager.update_focus("prompt_caching")
    manager.track_command("query")
    manager.track_command("query")
    manager.update_focus("batch_processing")
    manager.track_command("traverse")

    # Save state
    manager.save_state()
    print("✓ State saved")

    # Load state in new session
    print("\n" + "=" * 60)
    print("Loading in new session...")

    manager2 = SessionManager()
    print(f"Session count: {manager2.get_state()['session_count']}")
    print(f"Last focus: {manager2.get_state()['current_focus']}")
    print(f"Total commands: {manager2.get_state()['stats']['total_commands']}")

    print("\nResume context:")
    resume = manager2.get_resume_context()
    print(json.dumps(resume, indent=2))


if __name__ == "__main__":
    main()
