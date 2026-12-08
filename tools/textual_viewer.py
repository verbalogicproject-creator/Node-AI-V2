#!/usr/bin/env python3
"""
Textual Query Result Viewer - Week 9 Visualization

Evidence-based design: Visualizes query results (99% of usage)
NOT generic graph visualization (0% of usage)

Week 9 Priority 1 Implementation.
"""

from textual.app import App, ComposeResult
from textual.containers import Container, Vertical, Horizontal
from textual.widgets import Header, Footer, DataTable, Static, Label
from textual.binding import Binding
from typing import List, Dict, Any
import sqlite3
from pathlib import Path


class NodeDetailPanel(Static):
    """Panel showing details of selected node"""

    def __init__(self, db_path: Path):
        super().__init__()
        self.db_path = db_path
        self.db_conn = None
        self.current_node = None

    def on_mount(self):
        """Initialize database connection"""
        self.db_conn = sqlite3.connect(self.db_path)
        self.db_conn.row_factory = sqlite3.Row

    def update_node(self, node_id: str, node_name: str):
        """Update panel with node details"""
        self.current_node = node_id

        cursor = self.db_conn.cursor()

        # Get node details
        cursor.execute("""
            SELECT id, name, type, source_kg, description
            FROM nodes
            WHERE id = ?
        """, (node_id,))

        node = cursor.fetchone()

        if not node:
            self.update(f"[yellow]Node not found: {node_id}[/yellow]")
            return

        # Get outgoing edges
        cursor.execute("""
            SELECT edge_type, to_node
            FROM edges
            WHERE from_node = ?
            LIMIT 10
        """, (node_id,))

        outgoing = cursor.fetchall()

        # Get incoming edges
        cursor.execute("""
            SELECT edge_type, from_node
            FROM edges
            WHERE to_node = ?
            LIMIT 10
        """, (node_id,))

        incoming = cursor.fetchall()

        # Build detail text
        lines = [
            f"[bold cyan]{node['name']}[/bold cyan]",
            "",
            f"[dim]ID:[/dim] {node['id']}",
            f"[dim]Type:[/dim] {node['type'] or 'N/A'}",
            f"[dim]Source:[/dim] {node['source_kg'] or 'N/A'}",
            ""
        ]

        if node['description']:
            lines.append(f"[dim]Description:[/dim]")
            lines.append(f"{node['description'][:200]}...")
            lines.append("")

        if outgoing:
            lines.append("[bold]Outgoing Relationships:[/bold]")
            for edge in outgoing:
                lines.append(f"  • {edge['edge_type']} → {edge['to_node']}")
            lines.append("")

        if incoming:
            lines.append("[bold]Incoming Relationships:[/bold]")
            for edge in incoming[:5]:
                lines.append(f"  • {edge['from_node']} → {edge['edge_type']}")

        self.update("\n".join(lines))


class QueryResultViewer(App):
    """
    Textual app for visualizing query results.

    Evidence-based design: Focuses on query result display (99% usage)
    """

    CSS = """
    Screen {
        background: $surface;
    }

    #results-table {
        height: 60%;
        border: solid $primary;
    }

    #detail-panel {
        height: 40%;
        border: solid $accent;
        padding: 1;
        overflow-y: auto;
    }

    DataTable {
        background: $surface;
    }

    DataTable > .datatable--header {
        background: $primary;
        color: $text;
    }

    DataTable > .datatable--cursor {
        background: $secondary;
    }
    """

    BINDINGS = [
        Binding("q", "quit", "Quit"),
        Binding("escape", "quit", "Quit"),
        Binding("up", "cursor_up", "Up", show=False),
        Binding("down", "cursor_down", "Down", show=False),
        Binding("enter", "select", "Select"),
        ("?", "help", "Help"),
    ]

    def __init__(self, query_results: List[Dict[str, Any]], query_text: str, db_path: Path):
        super().__init__()
        self.query_results = query_results
        self.query_text = query_text
        self.db_path = db_path
        self.table = None
        self.detail_panel = None

    def compose(self) -> ComposeResult:
        """Compose the UI"""
        yield Header()
        yield DataTable(id="results-table")
        yield NodeDetailPanel(self.db_path)
        yield Footer()

    def on_mount(self) -> None:
        """Initialize the table when app mounts"""
        self.table = self.query_one(DataTable)
        self.detail_panel = self.query_one(NodeDetailPanel)

        # Set up table columns
        self.table.add_column("Name", key="name")
        self.table.add_column("Type", key="type")
        self.table.add_column("Source", key="source")
        self.table.add_column("Score", key="score")

        # Add rows
        for result in self.query_results:
            node_id = result.get('node_id', '')
            name = result.get('name', result.get('node_id', 'Unknown'))
            node_type = result.get('type', 'N/A')
            source = result.get('source_kg', 'N/A')
            score = result.get('score', result.get('similarity', 0.0))

            self.table.add_row(
                name[:50],
                node_type[:20],
                source[:20],
                f"{score:.2f}",
                key=node_id
            )

        # Set title
        self.title = f"Query Results: {self.query_text}"
        self.sub_title = f"{len(self.query_results)} results"

        # Focus table
        self.table.focus()

        # Show first result details
        if self.query_results:
            first_result = self.query_results[0]
            self.detail_panel.update_node(
                first_result.get('node_id', ''),
                first_result.get('name', '')
            )

    def action_cursor_up(self) -> None:
        """Move cursor up"""
        self.table.action_cursor_up()
        self._update_detail_for_cursor()

    def action_cursor_down(self) -> None:
        """Move cursor down"""
        self.table.action_cursor_down()
        self._update_detail_for_cursor()

    def action_select(self) -> None:
        """Select current row and update detail"""
        self._update_detail_for_cursor()

    def action_help(self) -> None:
        """Show help"""
        self.detail_panel.update("""
[bold cyan]Keyboard Shortcuts[/bold cyan]

[bold]Navigation:[/bold]
  ↑/↓     : Move cursor up/down
  Enter   : Select and view details

[bold]Actions:[/bold]
  q/Esc   : Quit to REPL
  ?       : Show this help

[bold]About:[/bold]
Query results viewer for Node AI REPL.
Evidence-based design: Visualizes queries (99% usage).
        """)

    def _update_detail_for_cursor(self) -> None:
        """Update detail panel based on cursor position"""
        if self.table.cursor_row < len(self.query_results):
            result = self.query_results[self.table.cursor_row]
            self.detail_panel.update_node(
                result.get('node_id', ''),
                result.get('name', '')
            )


def run_viewer(query_results: List[Dict[str, Any]], query_text: str, db_path: Path) -> None:
    """
    Run the Textual query result viewer.

    Args:
        query_results: List of query result dicts
        query_text: Original query text
        db_path: Path to database
    """
    if not query_results:
        print("No results to visualize")
        return

    app = QueryResultViewer(query_results, query_text, db_path)
    app.run()


def main():
    """Demo: Run viewer with sample query results"""
    import sys

    db_path = Path("flags/unified-kg.db")

    if not db_path.exists():
        print(f"Database not found: {db_path}")
        sys.exit(1)

    # Run sample query
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    cursor.execute("""
        SELECT id as node_id, name, type, source_kg
        FROM nodes
        WHERE name LIKE '%caching%'
        LIMIT 10
    """)

    results = [dict(row) for row in cursor.fetchall()]
    conn.close()

    if results:
        run_viewer(results, "caching", db_path)
    else:
        print("No results found for demo query")


if __name__ == "__main__":
    main()
