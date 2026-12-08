"""Perceptual KG navigation commands (focus, show, follow, back)."""
import time

from rich.table import Table


class PerceptualCommandsMixin:
    """Perceptual KG navigation commands (focus, show, follow, back)."""

    def do_focus(self, args):
        """
        Move perception to a new node (like changing camera position).

        Usage:
            focus <node_name_or_id>

        Examples:
            focus "Prompt Caching"
            focus prompt_caching
            focus "Cached Knowledge Base Pattern"

        This implements Insight #29: Perceptual reasoning (local over global).
        Only loads local neighborhood instead of entire KG.
        """
        if not args:
            self.console.print("[yellow]Usage: focus <node_name_or_id>[/yellow]")
            return

        if not self.perceptual_reasoner:
            self.console.print("[red]Perceptual reasoner not initialized[/red]")
            return

        # Parse node name (handle quotes)
        import shlex
        try:
            parts = shlex.split(args)
            node_id = parts[0] if parts else args
        except ValueError:
            node_id = args.strip()

        # Display focusing message
        self.console.print(f"[cyan]Focusing on:[/cyan] '{node_id}'")

        # Execute focus with timing
        start_time = time.time()

        try:
            from repl.commands.perceptual import execute_focus

            result = execute_focus(self.perceptual_reasoner, node_id)

            # Calculate latency
            latency_ms = int((time.time() - start_time) * 1000)

            if not result.get('success'):
                self.console.print(f"[red]{result.get('error', 'Unknown error')}[/red]")
                return

            # Display result
            node_info = result['current_node']
            self.console.print(f"\n[bold green]✓ Focused on:[/bold green] {node_info['name']}")
            self.console.print(f"[cyan]Type:[/cyan] {node_info['type']}")
            if node_info.get('description'):
                desc_short = (node_info['description'][:100] + '...') if len(node_info['description']) > 100 else node_info['description']
                self.console.print(f"[dim]{desc_short}[/dim]")

            self.console.print(f"\n[bold cyan]Local View:[/bold cyan]")
            self.console.print(f"  Neighborhood: {result['neighborhood_size']} nodes")
            self.console.print(f"  Connections: {result['edges_count']} edges")
            self.console.print(f"  View depth: {result['view_depth']}")
            self.console.print(f"  Latency: {latency_ms}ms")

            self.console.print(f"\n[dim]Use 'show' to view neighbors, 'follow <edge_type>' to navigate[/dim]")

            # Log focus action
            if self.logger:
                self.logger.log_interaction(
                    command_type='focus',
                    query_text=node_id,
                    result_count=result['neighborhood_size'],
                    top_result_id=node_info['id'],
                    latency_ms=latency_ms,
                    session_context={
                        'view_depth': result['view_depth'],
                        'neighborhood_size': result['neighborhood_size'],
                        'edges_count': result['edges_count']
                    }
                )

        except Exception as e:
            self.console.print(f"[red]Error executing focus: {e}[/red]")
            import traceback
            self.console.print(f"[dim]{traceback.format_exc()}[/dim]")

    def do_show(self, args):
        """
        Show what's visible from current position (view neighbors).

        Usage:
            show [--depth N]

        Examples:
            show
            show --depth 3

        Shows nodes grouped by distance from current position.
        Like looking around from where you're standing.
        """
        if not self.perceptual_reasoner:
            self.console.print("[red]Perceptual reasoner not initialized[/red]")
            return

        if not self.perceptual_reasoner.current_node:
            self.console.print("[yellow]No node focused. Use 'focus <node>' first.[/yellow]")
            return

        # Parse depth
        parsed = self._parse_args(args)
        depth = int(parsed.get('depth', self.perceptual_reasoner.view_depth))

        # Execute show with timing
        start_time = time.time()

        try:
            from repl.commands.perceptual import execute_show

            result = execute_show(self.perceptual_reasoner, depth=depth)

            # Calculate latency
            latency_ms = int((time.time() - start_time) * 1000)

            if 'error' in result:
                self.console.print(f"[red]{result['error']}[/red]")
                return

            # Display current node
            self.console.print(f"\n[bold green]Current:[/bold green] {result['current']}")

            # Display statistics
            self.console.print(f"\n[bold cyan]Visible Nodes:[/bold cyan] {result['total_nodes']} nodes, {result['total_edges']} edges")

            # Display edge types
            if result['edge_types']:
                self.console.print(f"\n[bold]Edge Types Available:[/bold]")
                for edge_type, count in sorted(result['edge_types'].items(), key=lambda x: x[1], reverse=True):
                    self.console.print(f"  • {edge_type}: [cyan]{count}[/cyan] edges")

            # Display nodes by depth
            nodes_by_depth = result['nodes_by_depth']
            if nodes_by_depth:
                self.console.print(f"\n[bold]Nodes by Distance:[/bold]")
                table = Table()
                table.add_column("Distance", style="magenta", width=8)
                table.add_column("Name", style="green", width=30)
                table.add_column("Type", style="yellow", width=20)

                for d in sorted(nodes_by_depth.keys()):
                    nodes = nodes_by_depth[d]
                    if d == 0:
                        continue  # Skip current node

                    # Show up to 5 nodes per depth level
                    for i, node in enumerate(nodes[:5]):
                        name_short = (node['name'][:27] + '...') if len(node['name']) > 30 else node['name']
                        table.add_row(
                            str(d),
                            name_short,
                            node['type']
                        )

                    if len(nodes) > 5:
                        table.add_row(str(d), f"[dim]... and {len(nodes) - 5} more nodes[/dim]", "")

                self.console.print(table)

            self.console.print(f"\n[dim]Latency: {latency_ms}ms[/dim]")

            # Log show action
            if self.logger:
                self.logger.log_interaction(
                    command_type='show',
                    query_text=result['current'],
                    result_count=result['total_nodes'],
                    latency_ms=latency_ms,
                    session_context={
                        'depth': depth,
                        'total_edges': result['total_edges'],
                        'edge_types': result['edge_types']
                    }
                )

        except Exception as e:
            self.console.print(f"[red]Error executing show: {e}[/red]")
            import traceback
            self.console.print(f"[dim]{traceback.format_exc()}[/dim]")

    def do_follow(self, args):
        """
        Move perception along an edge type (navigate in a direction).

        Usage:
            follow <edge_type>

        Examples:
            follow requires
            follow enables
            follow implements

        Like walking in a specific direction in 3D space.
        """
        if not args:
            self.console.print("[yellow]Usage: follow <edge_type>[/yellow]")
            return

        if not self.perceptual_reasoner:
            self.console.print("[red]Perceptual reasoner not initialized[/red]")
            return

        if not self.perceptual_reasoner.current_node:
            self.console.print("[yellow]No node focused. Use 'focus <node>' first.[/yellow]")
            return

        edge_type = args.strip()

        # Display following message
        self.console.print(f"[cyan]Following:[/cyan] '{edge_type}' edges")

        # Execute follow with timing
        start_time = time.time()

        try:
            from repl.commands.perceptual import execute_follow

            result = execute_follow(self.perceptual_reasoner, edge_type)

            # Calculate latency
            latency_ms = int((time.time() - start_time) * 1000)

            if not result.get('success'):
                error_msg = result.get('error', 'Unknown error')
                self.console.print(f"[red]{error_msg}[/red]")

                # Show available edge types if present
                if 'available_types' in result and result['available_types']:
                    self.console.print(f"\n[yellow]Available edge types from current node:[/yellow]")
                    for available_type in result['available_types']:
                        self.console.print(f"  • {available_type}")
                return

            # Display result (same as focus)
            node_info = result['current_node']
            self.console.print(f"\n[bold green]✓ Moved to:[/bold green] {node_info['name']}")
            self.console.print(f"[cyan]Type:[/cyan] {node_info['type']}")
            if node_info.get('description'):
                desc_short = (node_info['description'][:100] + '...') if len(node_info['description']) > 100 else node_info['description']
                self.console.print(f"[dim]{desc_short}[/dim]")

            self.console.print(f"\n[bold cyan]Local View:[/bold cyan]")
            self.console.print(f"  Neighborhood: {result['neighborhood_size']} nodes")
            self.console.print(f"  Connections: {result['edges_count']} edges")
            self.console.print(f"  Latency: {latency_ms}ms")

            self.console.print(f"\n[dim]Use 'show' to view neighbors, 'back' to return[/dim]")

            # Log follow action
            if self.logger:
                self.logger.log_interaction(
                    command_type='follow',
                    query_text=edge_type,
                    result_count=result['neighborhood_size'],
                    top_result_id=node_info['id'],
                    latency_ms=latency_ms,
                    session_context={
                        'edge_type': edge_type,
                        'neighborhood_size': result['neighborhood_size'],
                        'edges_count': result['edges_count']
                    }
                )

        except Exception as e:
            self.console.print(f"[red]Error executing follow: {e}[/red]")
            import traceback
            self.console.print(f"[dim]{traceback.format_exc()}[/dim]")

    def do_back(self, args):
        """
        Return to previous node (undo movement).

        Usage:
            back

        Examples:
            back

        Like pressing 'back' in a browser - returns to where you were before.
        """
        if not self.perceptual_reasoner:
            self.console.print("[red]Perceptual reasoner not initialized[/red]")
            return

        # Execute back with timing
        start_time = time.time()

        try:
            from repl.commands.perceptual import execute_back

            result = execute_back(self.perceptual_reasoner)

            # Calculate latency
            latency_ms = int((time.time() - start_time) * 1000)

            if 'error' in result:
                self.console.print(f"[yellow]{result['error']}[/yellow]")
                return

            # Display result (same as focus)
            if result.get('success'):
                node_info = result['current_node']
                self.console.print(f"\n[bold green]✓ Returned to:[/bold green] {node_info['name']}")
                self.console.print(f"[cyan]Type:[/cyan] {node_info['type']}")

                self.console.print(f"\n[bold cyan]Local View:[/bold cyan]")
                self.console.print(f"  Neighborhood: {result['neighborhood_size']} nodes")
                self.console.print(f"  Connections: {result['edges_count']} edges")
                self.console.print(f"  Latency: {latency_ms}ms")

                # Log back action
                if self.logger:
                    self.logger.log_interaction(
                        command_type='back',
                        query_text='',
                        result_count=result['neighborhood_size'],
                        top_result_id=node_info['id'],
                        latency_ms=latency_ms,
                        session_context={
                            'neighborhood_size': result['neighborhood_size'],
                            'edges_count': result['edges_count']
                        }
                    )

        except Exception as e:
            self.console.print(f"[red]Error executing back: {e}[/red]")
            import traceback
            self.console.print(f"[dim]{traceback.format_exc()}[/dim]")
