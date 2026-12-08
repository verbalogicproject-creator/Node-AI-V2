"""Multi-KG discovery, schema detection, database switching, stats, and exploration."""
import sqlite3
from pathlib import Path

from rich.table import Table


class KGManagementCommandsMixin:
    """Multi-KG discovery, schema detection, database switching, stats, and exploration."""

    def do_stats(self, args):
        """
        Show database statistics.

        Usage:
            stats [--dimensional]

        Flags:
            --dimensional    Show dimensional structure (stacked KG planes)
        """
        try:
            # Node count
            self.db_cursor.execute("SELECT COUNT(*) FROM nodes")
            node_count = self.db_cursor.fetchone()[0]

            # Edge count
            self.db_cursor.execute("SELECT COUNT(*) FROM edges")
            edge_count = self.db_cursor.fetchone()[0]

            # Display statistics
            self.console.print("\n[bold cyan]Database Statistics[/bold cyan]")
            self.console.print(f"Total Nodes: [green]{node_count:,}[/green]")
            self.console.print(f"Total Edges: [green]{edge_count:,}[/green]")
            edges_per_node = edge_count / node_count if node_count > 0 else 0
            self.console.print(f"Edges per Node: [yellow]{edges_per_node:.1f}[/yellow] (connectivity)")

            # Dimensional structure (if requested or by default)
            if '--dimensional' in args or True:  # Always show for now
                self.console.print("\n[bold magenta]Dimensional Structure:[/bold magenta]")
                self.db_cursor.execute("""
                    SELECT
                        source_kg as dimension,
                        COUNT(*) as nodes,
                        ROUND(COUNT(*) * 100.0 / (SELECT COUNT(*) FROM nodes), 1) as percentage
                    FROM nodes
                    GROUP BY source_kg
                    ORDER BY nodes DESC
                """)
                dimensions = self.db_cursor.fetchall()

                if dimensions:
                    dim_table = Table()
                    dim_table.add_column("Dimension", style="magenta")
                    dim_table.add_column("Nodes", style="green", justify="right")
                    dim_table.add_column("%", style="yellow", justify="right")
                    dim_table.add_column("Visualization", style="cyan")

                    for dim_name, nodes, pct in dimensions:
                        # Create visual bar
                        bar_length = int(pct / 2)  # Scale to 50 chars max
                        bar = "█" * bar_length
                        dim_table.add_row(
                            dim_name or '(null)',
                            f"{nodes:,}",
                            f"{pct}%",
                            bar
                        )

                    self.console.print(dim_table)

                    # Cross-dimensional projections
                    self.db_cursor.execute("""
                        SELECT COUNT(*) FROM edges e
                        JOIN nodes n1 ON e.from_node = n1.id
                        JOIN nodes n2 ON e.to_node = n2.id
                        WHERE n1.source_kg != n2.source_kg
                    """)
                    cross_edges = self.db_cursor.fetchone()[0]

                    if cross_edges > 0:
                        self.console.print(f"\n[bold]Cross-Dimensional Projections:[/bold] [magenta]{cross_edges:,}[/magenta] edges")
                        self.console.print("[dim]These edges connect nodes across different KG dimensions[/dim]")

            # Node types
            self.db_cursor.execute("""
                SELECT type, COUNT(*) as count
                FROM nodes
                GROUP BY type
                ORDER BY count DESC
                LIMIT 10
            """)
            type_counts = self.db_cursor.fetchall()

            if type_counts:
                self.console.print("\n[bold]Top Node Types:[/bold]")
                table = Table()
                table.add_column("Type", style="cyan")
                table.add_column("Count", style="green", justify="right")

                for node_type, count in type_counts:
                    table.add_row(node_type or '(null)', str(count))

                self.console.print(table)

        except Exception as e:
            self.console.print(f"[red]Error fetching stats: {e}[/red]")

    def _get_kg_directory(self):
        """Configured source catalog root, independent of cwd."""
        from shared_config import get_kg_paths
        return get_kg_paths().kg_root

    def _detect_schema(self, db_path):
        """Inspect graphs using the same normalized boundary used by commands."""
        from repl.graph_access import open_graph_connection, inspect_graph
        caps = {"schema": "unknown", "nodes_table": "nodes", "edges_table": "edges",
                "node_columns": {"id": "id", "name": "name", "type": "type", "description": "description"},
                "edge_columns": {"source": "from_node", "target": "to_node", "type": "type"},
                "has_tfidf": False, "has_embeddings": False, "has_umap": False,
                "has_patterns": False, "node_count": 0, "edge_count": 0}
        connection = None
        try:
            info = inspect_graph(db_path)
            if not info.get("supported"):
                caps["error"] = info.get("reason", "Unsupported graph schema")
                return caps
            connection = open_graph_connection(db_path)
            tables = {row[0] for row in connection.execute("SELECT name FROM main.sqlite_master WHERE type='table'")}
            caps.update(schema="standard", source_schema=info["schema_name"],
                        node_count=connection.execute("SELECT COUNT(*) FROM nodes").fetchone()[0],
                        edge_count=connection.execute("SELECT COUNT(*) FROM edges").fetchone()[0],
                        has_tfidf="tfidf_index" in tables, has_embeddings="embeddings" in tables,
                        has_umap="umap_coordinates" in tables, has_patterns="association_rules" in tables)
        except (OSError, ValueError, sqlite3.Error) as error:
            caps["error"] = str(error)
        finally:
            if connection is not None:
                connection.close()
        return caps

    def do_list_kgs(self, args):
        """
        List all available Knowledge Graphs in NLKE_KG_ROOT.

        Usage:
            list_kgs              List all KGs in NLKE_KG_ROOT with stats
            list_kgs --ml         Show only KGs with ML features
            list_kgs --large      Show only KGs > 1MB
        """
        kg_dir = self._get_kg_directory()

        if not kg_dir.exists():
            self.console.print(f"[red]KG directory not found: {kg_dir}[/red]")
            return

        # Get all .db files
        db_files = sorted(kg_dir.glob("*.db"))

        if not db_files:
            self.console.print("[yellow]No KG databases found[/yellow]")
            return

        # Filter options
        ml_only = "--ml" in args
        large_only = "--large" in args

        self.console.print(f"\n[bold cyan]Available Knowledge Graphs ({len(db_files)} total)[/bold cyan]")
        self.console.print(f"[dim]Directory: {kg_dir}[/dim]\n")

        table = Table()
        table.add_column("#", style="dim", width=3)
        table.add_column("Database", style="cyan")
        table.add_column("Size", style="green", justify="right")
        table.add_column("Nodes", style="yellow", justify="right")
        table.add_column("Edges", style="yellow", justify="right")
        table.add_column("ML", style="magenta", justify="center")
        table.add_column("Schema", style="dim")

        current_db = Path(self.config.db_path).name

        for i, db_file in enumerate(db_files, 1):
            size = db_file.stat().st_size
            size_mb = size / (1024 * 1024)

            # Skip based on filters
            if large_only and size_mb < 1.0:
                continue

            # Get capabilities
            caps = self._detect_schema(db_file)
            if caps["schema"] == "unknown":
                continue

            if ml_only and not (caps["has_tfidf"] or caps["has_embeddings"]):
                continue

            # Format size
            if size_mb >= 1.0:
                size_str = f"{size_mb:.1f}MB"
            else:
                size_str = f"{size/1024:.0f}KB"

            # ML indicators
            ml_indicators = []
            if caps["has_tfidf"]:
                ml_indicators.append("T")
            if caps["has_embeddings"]:
                ml_indicators.append("E")
            if caps["has_umap"]:
                ml_indicators.append("U")
            if caps["has_patterns"]:
                ml_indicators.append("P")
            ml_str = "".join(ml_indicators) if ml_indicators else "-"

            # Highlight current DB
            name = db_file.name
            if name == current_db:
                name = f"[bold green]► {name}[/bold green]"

            table.add_row(
                str(i),
                name,
                size_str,
                f"{caps['node_count']:,}" if caps['node_count'] else "-",
                f"{caps['edge_count']:,}" if caps['edge_count'] else "-",
                ml_str,
                caps["schema"]
            )

        self.console.print(table)
        self.console.print("\n[dim]ML Legend: T=TF-IDF, E=Embeddings, U=UMAP, P=Patterns[/dim]")
        self.console.print("[dim]Use: use <database.db> to switch, use default to return[/dim]")

    def do_use(self, args):
        """Switch graphs atomically. Usage: use <name.db|path|default>."""
        name = args.strip().strip('"').strip("'")
        if not name:
            self.console.print("Usage: use <name.db|path|default>")
            return
        if name == "default":
            path = Path(self._default_db_path)
        else:
            path = Path(name).expanduser()
            if not path.is_absolute():
                path = self._get_kg_directory() / path
            if not path.exists() and path.suffix != ".db":
                path = path.with_suffix(".db")
        try:
            self._switch_database(path)
        except (OSError, ValueError, sqlite3.Error) as error:
            self.console.print(f"[red]Graph switch failed: {error}[/red]")
            return
        self.console.print(f"[green]Switched to {path.name}[/green]")
        self.console.print(f"Nodes: {self._current_caps['node_count']:,}; edges: {self._current_caps['edge_count']:,}")

    def do_current_kg(self, args):
        """
        Show the currently active Knowledge Graph and its capabilities.

        Usage:
            current_kg
        """
        db_path = Path(self.config.db_path)

        self.console.print(f"\n[bold cyan]Current Knowledge Graph[/bold cyan]")
        self.console.print(f"[bold]{db_path.name}[/bold]")
        self.console.print(f"[dim]{db_path}[/dim]\n")

        caps = self._detect_schema(db_path)

        # Create info panel
        info_table = Table(show_header=False, box=None)
        info_table.add_column("Property", style="cyan")
        info_table.add_column("Value", style="white")

        info_table.add_row("Schema", caps["schema"])
        info_table.add_row("Nodes", f"{caps['node_count']:,}")
        info_table.add_row("Edges", f"{caps['edge_count']:,}")
        info_table.add_row("", "")
        info_table.add_row("TF-IDF Search", "[green]✓[/green]" if caps["has_tfidf"] else "[red]✗[/red]")
        info_table.add_row("Embeddings", "[green]✓[/green]" if caps["has_embeddings"] else "[red]✗[/red]")
        info_table.add_row("UMAP Viz", "[green]✓[/green]" if caps["has_umap"] else "[red]✗[/red]")
        info_table.add_row("Pattern Mining", "[green]✓[/green]" if caps["has_patterns"] else "[red]✗[/red]")

        self.console.print(info_table)

        # Show if this is the default
        default_path = Path(self._default_db_path)
        if db_path == default_path:
            self.console.print("\n[green]This is the default ML-enabled database[/green]")
        else:
            self.console.print(f"\n[dim]Use 'use default' to return to ML-enabled database[/dim]")

    def do_explore(self, args):
        """
        Schema-aware search that works with ANY KG regardless of schema.

        Usage:
            explore <term>          Search nodes by name/description
            explore cost            Find cost-related nodes
            explore --edges <term>  Search edges

        Works with both 'standard' (nodes/edges) and 'unified' (unified_nodes/unified_edges) schemas.
        """
        if not args.strip():
            self.console.print("[yellow]Usage: explore <search_term>[/yellow]")
            return

        # Parse args
        search_edges = "--edges" in args
        search_term = args.replace("--edges", "").strip()

        if not search_term:
            self.console.print("[yellow]Please provide a search term[/yellow]")
            return

        # Detect schema
        caps = getattr(self, '_current_caps', None)
        if not caps:
            caps = self._detect_schema(Path(self.config.db_path))
            self._current_caps = caps

        nodes_table = caps.get("nodes_table", "nodes")
        edges_table = caps.get("edges_table", "edges")

        if not nodes_table:
            self.console.print("[red]Cannot determine schema for this database[/red]")
            return

        search_pattern = f"%{search_term}%"

        # Get dynamic column mappings
        node_cols = caps.get("node_columns", {})
        edge_cols = caps.get("edge_columns", {})

        try:
            if search_edges:
                # Search edges
                self.console.print(f"\n[cyan]Exploring edges matching: '{search_term}'[/cyan]")

                # Build query dynamically based on available columns
                src_col = edge_cols.get("source", "source")
                tgt_col = edge_cols.get("target", "target")
                type_col = edge_cols.get("type", "type")

                self.db_cursor.execute(f"""
                    SELECT {type_col}, {src_col}, {tgt_col}
                    FROM {edges_table}
                    WHERE {src_col} LIKE ? OR {tgt_col} LIKE ? OR {type_col} LIKE ?
                    LIMIT 20
                """, (search_pattern, search_pattern, search_pattern))
                columns = ["type", "source", "target"]

                results = self.db_cursor.fetchall()

                if not results:
                    self.console.print("[yellow]No edges found[/yellow]")
                    return

                table = Table(title=f"Edges matching '{search_term}' ({len(results)} results)")
                for col in columns:
                    table.add_column(col, style="cyan" if col in ["source", "target"] else "yellow")

                for row in results:
                    table.add_row(*[str(v)[:50] if v else "-" for v in row])

                self.console.print(table)

            else:
                # Search nodes
                self.console.print(f"\n[cyan]Exploring nodes matching: '{search_term}'[/cyan]")

                # Build query dynamically based on available columns
                id_col = node_cols.get("id", "id")
                name_col = node_cols.get("name", "name")
                type_col = node_cols.get("type", "type")
                desc_col = node_cols.get("description", "description")
                domain_col = node_cols.get("domain")

                # Build SELECT clause
                select_cols = [id_col]
                if domain_col:
                    select_cols.append(domain_col)
                if type_col:
                    select_cols.append(type_col)
                select_cols.append(name_col)
                if desc_col:
                    select_cols.append(f"SUBSTR({desc_col}, 1, 100) as desc_preview")

                select_clause = ", ".join(select_cols)

                # Build WHERE clause for searchable columns
                where_parts = [f"{name_col} LIKE ?"]
                params = [search_pattern]
                if desc_col:
                    where_parts.append(f"{desc_col} LIKE ?")
                    params.append(search_pattern)
                where_parts.append(f"{id_col} LIKE ?")
                params.append(search_pattern)

                where_clause = " OR ".join(where_parts)

                # Build ORDER BY
                order_clause = f"""
                    ORDER BY
                        CASE
                            WHEN LOWER({name_col}) = LOWER(?) THEN 10
                            WHEN LOWER({name_col}) LIKE ? THEN 5
                            ELSE 1
                        END DESC
                """
                params.extend([search_term, search_pattern])

                query = f"""
                    SELECT {select_clause}
                    FROM {nodes_table}
                    WHERE {where_clause}
                    {order_clause}
                    LIMIT 20
                """

                self.db_cursor.execute(query, params)
                results = self.db_cursor.fetchall()

                if not results:
                    self.console.print("[yellow]No nodes found[/yellow]")
                    return

                # Build column headers
                col_names = ["id"]
                if domain_col:
                    col_names.append("domain")
                if type_col:
                    col_names.append("type")
                col_names.append("name")
                if desc_col:
                    col_names.append("description")

                table = Table(title=f"Nodes matching '{search_term}' ({len(results)} results)")
                for col in col_names:
                    style = "cyan" if col == "name" else ("magenta" if col == "domain" else "dim")
                    table.add_column(col, style=style)

                for row in results:
                    table.add_row(*[str(v)[:60] if v else "-" for v in row])

                self.console.print(table)

        except Exception as e:
            self.console.print(f"[red]Error exploring: {e}[/red]")
