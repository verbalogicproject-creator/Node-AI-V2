"""Apriori pattern discovery and interaction-pattern inspection commands."""
import sqlite3
import time
from pathlib import Path

from rich.table import Table


class PatternCommandsMixin:
    """Apriori pattern discovery and interaction-pattern inspection commands."""

    def do_pattern(self, args):
        """
        Pattern discovery and display.

        Usage:
            pattern show [--nodes|--pairs|--sequences|--modes] [--top N]
            pattern update [--min-support S] [--days D]

        Examples:
            pattern show                    # Show all patterns
            pattern show --nodes            # Show only frequent nodes
            pattern show --top 20           # Show top 20 patterns
            pattern update                  # Run pattern mining
            pattern update --min-support 3  # Min 3 occurrences

        Flags:
            --nodes         Show frequent node patterns
            --pairs         Show keyword pair patterns
            --sequences     Show command sequence patterns
            --modes         Show search mode distribution
            --top N         Number of patterns to show (default: 10)
            --min-support S Minimum occurrences for mining (default: 2)
            --days D        Days to look back for mining (default: 30)
        """
        if not args:
            self.console.print("[yellow]Usage: pattern show|update [flags][/yellow]")
            return

        # Parse subcommand
        parts = args.split()
        subcommand = parts[0] if parts else ''

        if subcommand == 'show':
            self._pattern_show(args)
        elif subcommand == 'update':
            self._pattern_update(args)
        else:
            self.console.print(f"[yellow]Unknown subcommand: '{subcommand}'[/yellow]")
            self.console.print("[dim]Use: pattern show or pattern update[/dim]")

    def _pattern_show(self, args):
        """Display discovered patterns from database"""
        # Parse flags
        show_nodes = '--nodes' in args
        show_pairs = '--pairs' in args
        show_sequences = '--sequences' in args
        show_modes = '--modes' in args

        # If no specific flag, show all
        if not (show_nodes or show_pairs or show_sequences or show_modes):
            show_nodes = show_pairs = show_sequences = show_modes = True

        # Get top N
        parsed = self._parse_args(args)
        top_n = int(parsed.get('top', 10))

        try:
            conn = sqlite3.connect(Path(self._interaction_db_path).as_uri() + "?mode=ro", uri=True)
            cursor = conn.cursor()

            # Pattern mining is explicit; a fresh state database has no patterns.
            if not cursor.execute("SELECT 1 FROM sqlite_master WHERE name='query_patterns'").fetchone():
                self.console.print("No patterns yet. Run pattern update after collecting interactions.")
                conn.close()
                return
            cursor.execute("SELECT COUNT(*) FROM query_patterns")
            total_patterns = cursor.fetchone()[0]

            if total_patterns == 0:
                self.console.print("[yellow]No patterns discovered yet[/yellow]")
                self.console.print("[dim]Run 'pattern update' to mine patterns from interaction logs[/dim]")
                conn.close()
                return

            self.console.print(f"[bold cyan]Discovered Patterns[/bold cyan] (total: {total_patterns})\n")

            # Show frequent nodes
            if show_nodes:
                cursor.execute("""
                    SELECT pattern, count
                    FROM query_patterns
                    WHERE pattern_type = 'frequent_node'
                    ORDER BY count DESC
                    LIMIT ?
                """, (top_n,))

                nodes = cursor.fetchall()
                if nodes:
                    self.console.print("[bold]Frequent Nodes:[/bold]")
                    table = Table()
                    table.add_column("Count", style="magenta", justify="right", width=8)
                    table.add_column("Node", style="green")

                    for pattern, count in nodes:
                        table.add_row(f"{count}×", pattern)

                    self.console.print(table)
                    self.console.print()

            # Show keyword pairs
            if show_pairs:
                cursor.execute("""
                    SELECT pattern, count
                    FROM query_patterns
                    WHERE pattern_type = 'keyword_pair'
                    ORDER BY count DESC
                    LIMIT ?
                """, (top_n,))

                pairs = cursor.fetchall()
                if pairs:
                    self.console.print("[bold]Keyword Pairs:[/bold]")
                    table = Table()
                    table.add_column("Count", style="magenta", justify="right", width=8)
                    table.add_column("Keywords", style="cyan")

                    for pattern, count in pairs:
                        table.add_row(f"{count}×", pattern)

                    self.console.print(table)
                    self.console.print()

            # Show command sequences
            if show_sequences:
                cursor.execute("""
                    SELECT pattern, count
                    FROM query_patterns
                    WHERE pattern_type = 'command_sequence'
                    ORDER BY count DESC
                    LIMIT ?
                """, (top_n,))

                sequences = cursor.fetchall()
                if sequences:
                    self.console.print("[bold]Command Sequences:[/bold]")
                    table = Table()
                    table.add_column("Count", style="magenta", justify="right", width=8)
                    table.add_column("Sequence", style="yellow")

                    for pattern, count in sequences:
                        table.add_row(f"{count}×", pattern)

                    self.console.print(table)
                    self.console.print()
                else:
                    if show_sequences and not (show_nodes or show_pairs):
                        self.console.print("[dim]No command sequences found (need more interactions)[/dim]\n")

            # Show search modes
            if show_modes:
                cursor.execute("""
                    SELECT pattern, count
                    FROM query_patterns
                    WHERE pattern_type = 'search_mode'
                    ORDER BY count DESC
                """)

                modes = cursor.fetchall()
                if modes:
                    self.console.print("[bold]Search Mode Distribution:[/bold]")
                    table = Table()
                    table.add_column("Count", style="magenta", justify="right", width=8)
                    table.add_column("Mode", style="blue")

                    for pattern, count in modes:
                        table.add_row(f"{count}×", pattern)

                    self.console.print(table)

            conn.close()

        except Exception as e:
            self.console.print(f"[red]Error displaying patterns: {e}[/red]")
            import traceback
            self.console.print(f"[dim]{traceback.format_exc()}[/dim]")

    def _pattern_update(self, args):
        """Run pattern mining on interaction logs"""
        # Parse flags
        parsed = self._parse_args(args)
        min_support = int(parsed.get('min-support', 2))
        days = int(parsed.get('days', 30))

        self.console.print(f"[cyan]Mining patterns...[/cyan]")
        self.console.print(f"  Min support: {min_support}")
        self.console.print(f"  Time range: {days} days\n")

        start_time = time.time()

        try:
            # Import pattern miner
            from tools.simple_pattern_miner import SimplePatternMiner

            # Run mining
            miner = SimplePatternMiner(self._interaction_db_path)
            try:
                results = miner.mine_patterns(
                    min_support=min_support,
                    days=days,
                    top_n=50  # Store more patterns
                )

                if 'error' in results:
                    self.console.print(f"[red]{results['error']}[/red]")
                    return

                # Calculate latency
                latency_ms = int((time.time() - start_time) * 1000)

                # Display results
                self.console.print(f"[bold green]✓ Pattern mining complete![/bold green]")
                self.console.print(f"  Total interactions analyzed: {results['total_interactions']}")
                self.console.print(f"  Execution time: {latency_ms}ms\n")

                patterns = results['patterns_discovered']
                self.console.print("[bold]Patterns discovered:[/bold]")
                self.console.print(f"  • Frequent nodes: {patterns['frequent_nodes']}")
                self.console.print(f"  • Keyword pairs: {patterns['keyword_pairs']}")
                self.console.print(f"  • Command sequences: {patterns['command_sequences']}")
                self.console.print(f"  • Search modes: {patterns['search_modes']}")
                self.console.print()
                self.console.print("[dim]Use 'pattern show' to view discovered patterns[/dim]")

                # Log pattern mining
                if self.logger:
                    self.logger.log_interaction(
                        command_type='pattern',
                        query_text='update',
                        result_count=patterns['frequent_nodes'] + patterns['keyword_pairs'],
                        latency_ms=latency_ms,
                        session_context={
                            'min_support': min_support,
                            'days': days,
                            'total_interactions': results['total_interactions'],
                            'patterns_discovered': patterns
                        }
                    )

            finally:
                miner.close()

        except Exception as e:
            self.console.print(f"[red]Error mining patterns: {e}[/red]")
            import traceback
            self.console.print(f"[dim]{traceback.format_exc()}[/dim]")
