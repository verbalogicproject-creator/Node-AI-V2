#!/usr/bin/env python3
"""
Context-Aware Menu Navigation System
Phase 3 Feature - Guided intent discovery through interactive menus

User Vision:
    nai> React
    [Context menu appears asking what you want to do]
    → Choose option
    → Next menu or execution
    → Loop closes when goal achieved

Architecture:
1. Context Detector: Identifies ambiguous keywords
2. Menu Generator: Builds dynamic menus from graph structure
3. Navigation Stack: Tracks menu depth (Back/Root)
4. Goal Detector: Recognizes when loop can close
5. Execution Bridge: Maps final choice → command

This is intelligence amplification through guided discovery.
"""

import sqlite3
from pathlib import Path
from typing import List, Dict, Optional, Tuple, Any
from dataclasses import dataclass
from enum import Enum


class MenuType(Enum):
    """Types of menus."""
    ROOT = "root"                    # Top-level context menu
    ACTION = "action"                # What action to take
    FILTER = "filter"                # How to filter/refine
    PARAMETER = "parameter"          # Specify parameters
    EXECUTE = "execute"              # Ready to execute (goal achieved)


@dataclass
class MenuItem:
    """Single menu option."""
    label: str                       # Display text
    description: str                 # Explanation
    action: str                      # Action to take ("menu", "command", "navigate")
    target: Optional[str] = None     # Target for action (next menu ID or command)
    parameters: Dict[str, Any] = None  # Additional parameters

    def __post_init__(self):
        if self.parameters is None:
            self.parameters = {}


@dataclass
class Menu:
    """Interactive menu."""
    menu_id: str                     # Unique menu ID
    title: str                       # Menu title
    menu_type: MenuType              # Menu type
    options: List[MenuItem]          # Menu options
    context: Dict[str, Any]          # Context information
    parent_menu_id: Optional[str] = None  # Parent menu (for Back)

    def add_option(self, option: MenuItem):
        """Add option to menu."""
        self.options.append(option)


class ContextMenuNavigator:
    """
    Context-aware menu navigation system.

    Enables guided discovery through interactive menus instead of
    requiring users to know exact command syntax.

    Example workflow:
        User: "React"
        System: Detects context (ambiguous keyword)
        System: Generates menu (what do you want to do with React?)
        User: Chooses "Analyze patterns"
        System: Generates next menu (which patterns?)
        User: Chooses specific pattern
        System: Executes command
        Loop closes: Goal achieved
    """

    def __init__(self, db_path: str):
        """Initialize navigator with knowledge graph database."""
        self.db_path = db_path
        from repl.graph_access import open_graph_connection
        self.conn = open_graph_connection(db_path)
        self.cursor = self.conn.cursor()

        # Navigation state
        self.menu_stack = []  # Stack of menus (for Back navigation)
        self.current_menu = None
        self.context_history = []  # Track user's path through menus

    def is_ambiguous_keyword(self, keyword: str) -> bool:
        """
        Detect if keyword is ambiguous and requires context menu.

        A keyword is ambiguous if it could apply to multiple actions:
        - Query the graph
        - Generate code
        - Configure settings
        - View patterns
        - Navigate to node

        Args:
            keyword: User input

        Returns:
            True if ambiguous (show context menu)
        """
        keyword_lower = keyword.lower().strip()

        # Check if keyword exists in graph
        # Note: unified-complete.db uses unified_nodes table
        self.cursor.execute(
            "SELECT COUNT(*) FROM nodes WHERE name LIKE ?",
            (f"%{keyword}%",)
        )
        graph_matches = self.cursor.fetchone()[0]

        # Check if it's a known config keyword
        config_keywords = {'config', 'settings', 'preferences', 'options', 'session'}
        is_config = keyword_lower in config_keywords

        # Check if it's a pattern keyword
        pattern_keywords = {'pattern', 'patterns', 'sequence', 'sequences'}
        is_pattern = keyword_lower in pattern_keywords

        # Check if it's a session keyword
        session_keywords = {'session', 'sessions', 'replay', 'history'}
        is_session = keyword_lower in session_keywords

        # Ambiguous if:
        # 1. Has graph matches AND could be code/config/pattern
        # 2. Is a known context keyword (config, pattern, session)
        # 3. Could mean multiple things

        if graph_matches > 0 and not is_config and not is_pattern and not is_session:
            # Has graph matches - could be query, code, or navigate
            return graph_matches > 1  # Multiple matches = ambiguous

        if is_config or is_pattern or is_session:
            # Context-specific keywords = always show menu
            return True

        return False

    def detect_context(self, keyword: str) -> str:
        """
        Detect primary context for keyword.

        Returns:
            Context type: 'graph', 'code', 'config', 'pattern', 'session', 'general'
        """
        keyword_lower = keyword.lower().strip()

        # Check graph (unified_nodes table)
        self.cursor.execute(
            "SELECT COUNT(*) FROM nodes WHERE name LIKE ?",
            (f"%{keyword}%",)
        )
        graph_count = self.cursor.fetchone()[0]

        # Determine primary context
        config_keywords = {'config', 'settings', 'preferences', 'options'}
        pattern_keywords = {'pattern', 'patterns', 'sequence'}
        session_keywords = {'session', 'sessions', 'replay', 'history'}

        if keyword_lower in config_keywords:
            return 'config'
        elif keyword_lower in pattern_keywords:
            return 'pattern'
        elif keyword_lower in session_keywords:
            return 'session'
        elif graph_count > 0:
            return 'graph'
        else:
            return 'general'

    def generate_root_menu(self, keyword: str) -> Menu:
        """
        Generate root context menu for keyword.

        Args:
            keyword: Ambiguous keyword

        Returns:
            Root menu with context-appropriate options
        """
        context = self.detect_context(keyword)
        menu_id = f"root_{keyword}_{context}"

        menu = Menu(
            menu_id=menu_id,
            title=f"What do you want to do with '{keyword}'?",
            menu_type=MenuType.ROOT,
            options=[],
            context={'keyword': keyword, 'context': context}
        )

        # Generate options based on context
        if context == 'graph':
            # Graph-related options
            menu.add_option(MenuItem(
                label="Query knowledge graph",
                description=f"Search for '{keyword}' in the knowledge graph",
                action="command",
                target=f"query {keyword} --semantic"
            ))

            menu.add_option(MenuItem(
                label="Navigate to node",
                description=f"Focus on '{keyword}' node for exploration",
                action="command",
                target=f"focus \"{keyword}\""
            ))

            menu.add_option(MenuItem(
                label="Visualize structure",
                description=f"See ASCII tree visualization of '{keyword}'",
                action="menu",
                target=f"viz_menu_{keyword}"
            ))

            menu.add_option(MenuItem(
                label="Generate code",
                description=f"Generate code related to '{keyword}'",
                action="menu",
                target=f"code_menu_{keyword}"
            ))

            menu.add_option(MenuItem(
                label="Analyze patterns",
                description=f"Find patterns related to '{keyword}'",
                action="menu",
                target=f"pattern_menu_{keyword}"
            ))

        elif context == 'code':
            # Code generation options
            menu.add_option(MenuItem(
                label="Generate implementation",
                description=f"Generate code to implement '{keyword}'",
                action="command",
                target=f"code {keyword}"
            ))

            menu.add_option(MenuItem(
                label="Find examples",
                description=f"Search code_kg for '{keyword}' examples",
                action="command",
                target=f"query {keyword} --type code_entity"
            ))

            menu.add_option(MenuItem(
                label="Explain concept",
                description=f"Get explanation of '{keyword}' from documentation",
                action="command",
                target=keyword  # Self-awareness doc search
            ))

        elif context == 'config':
            # Configuration options
            menu.add_option(MenuItem(
                label="View current settings",
                description="Show current REPL configuration",
                action="menu",
                target="config_view"
            ))

            menu.add_option(MenuItem(
                label="Change preferences",
                description="Modify search mode, view depth, etc.",
                action="menu",
                target="config_edit"
            ))

            menu.add_option(MenuItem(
                label="Session management",
                description="Manage session state and persistence",
                action="menu",
                target="session_config"
            ))

        elif context == 'pattern':
            # Pattern discovery options
            menu.add_option(MenuItem(
                label="Show discovered patterns",
                description="Display patterns mined from interaction logs",
                action="command",
                target="pattern show"
            ))

            menu.add_option(MenuItem(
                label="Update pattern database",
                description="Re-mine patterns with new parameters",
                action="menu",
                target="pattern_update_menu"
            ))

            menu.add_option(MenuItem(
                label="Pattern-based prediction",
                description="Predict next likely action based on patterns",
                action="command",
                target="predict"
            ))

        elif context == 'session':
            # Session management options
            menu.add_option(MenuItem(
                label="List sessions",
                description="Show all recorded sessions",
                action="command",
                target="replay list"
            ))

            menu.add_option(MenuItem(
                label="Replay session",
                description="Replay a specific session",
                action="menu",
                target="replay_menu"
            ))

            menu.add_option(MenuItem(
                label="Export session",
                description="Export session as workflow",
                action="menu",
                target="export_menu"
            ))

        else:  # general
            # General options
            menu.add_option(MenuItem(
                label="Ask REPL about capabilities",
                description=f"What can the REPL do with '{keyword}'?",
                action="command",
                target=f"what can you do with {keyword}"
            ))

            menu.add_option(MenuItem(
                label="Search everywhere",
                description=f"Search all systems for '{keyword}'",
                action="menu",
                target=f"search_menu_{keyword}"
            ))

        # Always add navigation options
        menu.add_option(MenuItem(
            label="[Help]",
            description="Show help for REPL commands",
            action="command",
            target="help"
        ))

        menu.add_option(MenuItem(
            label="[Cancel]",
            description="Return to command prompt",
            action="cancel",
            target=None
        ))

        return menu

    def generate_visualization_menu(self, keyword: str) -> Menu:
        """Generate menu for visualization options."""
        menu = Menu(
            menu_id=f"viz_menu_{keyword}",
            title=f"How do you want to visualize '{keyword}'?",
            menu_type=MenuType.ACTION,
            options=[],
            context={'keyword': keyword},
            parent_menu_id=f"root_{keyword}_graph"
        )

        menu.add_option(MenuItem(
            label="3D Graph (three.js)",
            description=f"Launch interactive 3D visualization in browser",
            action="command",
            target=f"visualize_3d {keyword}"
        ))

        menu.add_option(MenuItem(
            label="Tree structure (ASCII)",
            description=f"Hierarchical tree view of '{keyword}' and children",
            action="shell",
            target=f"python3 tools/ascii_graph_viz.py tree \"{keyword}\" --depth 2"
        ))

        menu.add_option(MenuItem(
            label="Neighborhood view (ASCII)",
            description=f"Local neighborhood around '{keyword}'",
            action="shell",
            target=f"python3 tools/ascii_graph_viz.py neighborhood \"{keyword}\" --radius 1"
        ))

        menu.add_option(MenuItem(
            label="Interactive TUI",
            description="Launch Textual TUI for interactive visualization",
            action="command",
            target=f"query {keyword} --semantic"
        ))

        menu.add_option(MenuItem(
            label="[Back]",
            description="Return to previous menu",
            action="back",
            target=None
        ))

        return menu

    def generate_code_menu(self, keyword: str) -> Menu:
        """Generate menu for code generation options."""
        menu = Menu(
            menu_id=f"code_menu_{keyword}",
            title=f"What code do you want to generate for '{keyword}'?",
            menu_type=MenuType.ACTION,
            options=[],
            context={'keyword': keyword},
            parent_menu_id=f"root_{keyword}_graph"
        )

        menu.add_option(MenuItem(
            label="Implementation",
            description=f"Generate implementation of '{keyword}'",
            action="command",
            target=f"code implement {keyword}"
        ))

        menu.add_option(MenuItem(
            label="Usage example",
            description=f"Generate example showing how to use '{keyword}'",
            action="command",
            target=f"code example usage of {keyword}"
        ))

        menu.add_option(MenuItem(
            label="Tests",
            description=f"Generate test cases for '{keyword}'",
            action="command",
            target=f"code tests for {keyword}"
        ))

        menu.add_option(MenuItem(
            label="Documentation",
            description=f"Generate documentation for '{keyword}'",
            action="command",
            target=f"code documentation for {keyword}"
        ))

        menu.add_option(MenuItem(
            label="[Back]",
            description="Return to previous menu",
            action="back",
            target=None
        ))

        return menu

    def push_menu(self, menu: Menu):
        """Push menu onto navigation stack."""
        if self.current_menu:
            self.menu_stack.append(self.current_menu)
        self.current_menu = menu

    def pop_menu(self) -> Optional[Menu]:
        """Pop menu from navigation stack (Back action)."""
        if self.menu_stack:
            self.current_menu = self.menu_stack.pop()
            return self.current_menu
        return None

    def navigate_to_root(self):
        """Clear stack and return to root (Root action)."""
        self.menu_stack = []
        self.current_menu = None

    def handle_choice(self, menu: Menu, choice_index: int) -> Tuple[str, Optional[str]]:
        """
        Handle user's menu choice.

        Args:
            menu: Current menu
            choice_index: Selected option index (1-based)

        Returns:
            (action_type, action_target)
            action_type: "command", "menu", "back", "cancel", "shell"
            action_target: Command to execute or next menu ID
        """
        if choice_index < 1 or choice_index > len(menu.options):
            return ("error", "Invalid choice")

        option = menu.options[choice_index - 1]

        # Record choice in context history
        self.context_history.append({
            'menu_id': menu.menu_id,
            'choice': option.label,
            'action': option.action
        })

        return (option.action, option.target)

    def close(self):
        """Close database connection."""
        self.conn.close()


def main():
    """Test context menu navigator."""
    import sys

    # Use unified-complete.db (unified_nodes table)
    db_path = "/storage/emulated/0/Download/77/KGs/unified-complete.db"
    navigator = ContextMenuNavigator(db_path)

    # Test ambiguity detection
    test_keywords = ["React", "config", "pattern", "session", "prompt_caching"]

    for keyword in test_keywords:
        print(f"\nKeyword: '{keyword}'")
        print(f"  Ambiguous: {navigator.is_ambiguous_keyword(keyword)}")
        print(f"  Context: {navigator.detect_context(keyword)}")

        if navigator.is_ambiguous_keyword(keyword):
            menu = navigator.generate_root_menu(keyword)
            print(f"\n  Generated menu: {menu.title}")
            print(f"  Options ({len(menu.options)}):")
            for i, option in enumerate(menu.options, 1):
                print(f"    {i}. {option.label}")
                print(f"       {option.description}")

    navigator.close()


if __name__ == '__main__':
    main()
