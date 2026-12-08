"""Core graph search, traversal, shortest-path, and cluster commands."""
import time

from rich.table import Table


class GraphCommandsMixin:
    """Core graph search, traversal, shortest-path, and cluster commands."""

    def do_query(self, args):
        """
        Search the knowledge graph.

        Usage:
            query <search_term> [--semantic] [--keyword] [--hybrid] [--top N] [--type TYPE]

        Examples:
            query caching
            query caching --semantic --top 10
            query "prompt optimization" --hybrid
            query auth --type claude_api_feature

        Flags:
            --semantic    Use semantic search (LSH-based, Week 3 feature)
            --keyword     Use keyword search with relevance ranking (default)
            --hybrid      Use hybrid search (combine semantic + keyword, Week 3)
            --top N       Return top N results (default: 10)
            --type TYPE   Filter by node type
        """
        if not args:
            self.console.print("[yellow]Usage: query <search_term> [flags][/yellow]")
            return

        # Parse arguments
        parsed = self._parse_args(args)
        search_term = parsed.get('term', '')
        search_mode = 'keyword'  # default
        try:
            top_n = int(parsed.get('top', 10))
            if not 1 <= top_n <= 1000:
                raise ValueError()
        except (TypeError, ValueError):
            self.console.print("[red]--top must be an integer between 1 and 1000[/red]")
            return
        self.last_query_results, self.last_query_text = [], ""
        node_type = parsed.get('type', None)

        if '--semantic' in args:
            search_mode = 'semantic'
        elif '--hybrid' in args:
            search_mode = 'hybrid'

        if not search_term:
            self.console.print("[yellow]Please provide a search term[/yellow]")
            return

        # Display search parameters
        self.console.print(f"[cyan]Searching for:[/cyan] '{search_term}'")
        params = [f"[cyan]Mode:[/cyan] {search_mode}", f"[cyan]Top:[/cyan] {top_n}"]
        if node_type:
            params.append(f"[cyan]Type:[/cyan] {node_type}")
        self.console.print(" | ".join(params))

        # Use advanced query module
        try:
            # Import query command
            from repl.commands.query import execute_query

            # Track start time for logging
            start_time = time.time()

            # Execute search
            results = execute_query(
                self.config.db_path,
                search_term,
                mode=search_mode,
                top_n=top_n,
                node_type=node_type
            )

            # Calculate latency
            latency_ms = int((time.time() - start_time) * 1000)

            if not results:
                self.console.print("[yellow]No results found[/yellow]")
                # Log zero-result query
                if self.logger:
                    self.logger.log_interaction(
                        command_type='query',
                        query_text=search_term,
                        result_count=0,
                        search_mode=search_mode,
                        latency_ms=latency_ms,
                        dimension_filter=node_type
                    )
                return

            # Log successful query
            if self.logger:
                top_result_id = results[0].get('id') if results else None
                self.logger.log_interaction(
                    command_type='query',
                    query_text=search_term,
                    result_count=len(results),
                    top_result_id=top_result_id,
                    search_mode=search_mode,
                    latency_ms=latency_ms,
                    dimension_filter=node_type
                )

            # Display results in table with scores
            table = Table(title=f"Search Results ({len(results)} found)")
            table.add_column("Score", style="magenta", justify="right", width=6)
            table.add_column("Name", style="green", width=25)
            table.add_column("Type", style="yellow", width=20)
            table.add_column("Description", style="white")

            for result in results:
                # Format score
                score = result.get('score', 0)
                score_str = f"{score:.1f}" if isinstance(score, float) else str(score)

                # Truncate description
                desc = result.get('description', '')
                desc_short = (desc[:70] + '...') if desc and len(desc) > 70 else (desc or '')

                # Truncate name if needed
                name = result.get('name', '')
                name_short = (name[:22] + '...') if name and len(name) > 25 else (name or '')

                table.add_row(
                    score_str,
                    name_short,
                    result.get('type', ''),
                    desc_short
                )

            self.console.print(table)

            # Store results for visualization (Week 9)
            self.last_query_results = results
            self.last_query_text = search_term

        except Exception as e:
            self.console.print(f"[red]Error executing query: {e}[/red]")
            import traceback
            self.console.print(f"[dim]{traceback.format_exc()}[/dim]")

    def do_traverse(self, args):
        """
        Multi-hop graph traversal.

        Usage:
            traverse <start_node> [--via <relationship>] [--depth N] [--incoming] [--both]

        Examples:
            traverse "Prompt Caching"
            traverse prompt_caching --via requires --depth 2
            traverse auth_oauth --via enables --depth 1
            traverse caching --incoming

        Flags:
            --via <rel>    Relationship type to follow (e.g., 'requires', 'enables')
            --depth N      Maximum traversal depth (default: 1, max: 3)
            --incoming     Follow incoming edges instead of outgoing
            --both         Follow both incoming and outgoing edges
        """
        if not args:
            self.console.print("[yellow]Usage: traverse <start_node> [flags][/yellow]")
            return

        # Parse arguments
        parsed = self._parse_args(args)
        start_node = parsed.get('term', '')
        edge_type = parsed.get('via', None)
        depth = int(parsed.get('depth', 1))
        direction = 'outgoing'

        if '--incoming' in args:
            direction = 'incoming'
        elif '--both' in args:
            direction = 'both'

        # Limit depth for performance
        if depth > 3:
            self.console.print("[yellow]Maximum depth is 3 for performance reasons[/yellow]")
            depth = 3

        if not start_node:
            self.console.print("[yellow]Please provide a starting node[/yellow]")
            return

        # Display traversal parameters
        self.console.print(f"[cyan]Starting from:[/cyan] '{start_node}'")
        params = [f"[cyan]Direction:[/cyan] {direction}", f"[cyan]Depth:[/cyan] {depth}"]
        if edge_type:
            params.append(f"[cyan]Via:[/cyan] {edge_type}")
        self.console.print(" | ".join(params))

        # Execute traversal with timing
        start_time = time.time()

        try:
            from repl.commands.traverse import execute_traverse

            results = execute_traverse(
                self.config.db_path,
                start_node,
                edge_type=edge_type,
                depth=depth,
                direction=direction
            )

            # Calculate latency
            latency_ms = int((time.time() - start_time) * 1000)

            if 'error' in results:
                self.console.print(f"[red]{results['error']}[/red]")
                return

            # Display start node
            start_info = results['start_node']
            self.console.print(f"\n[bold green]Start:[/bold green] {start_info['name']} ({start_info['type']})")
            if start_info.get('description'):
                desc_short = (start_info['description'][:80] + '...') if len(start_info['description']) > 80 else start_info['description']
                self.console.print(f"[dim]{desc_short}[/dim]")

            # Display statistics
            stats = results['stats']
            self.console.print(f"\n[bold cyan]Traversal Results:[/bold cyan]")
            self.console.print(f"  Nodes visited: {stats['nodes_visited']}")
            self.console.print(f"  Edges traversed: {stats['edges_traversed']}")
            self.console.print(f"  Paths found: {stats['paths_found']}")
            self.console.print(f"  Max depth reached: {stats['max_depth_reached']}")

            # Display nodes found (excluding start)
            nodes = [n for n in results['nodes'] if n['id'] != start_info['id']]
            if nodes:
                self.console.print(f"\n[bold]Nodes Discovered:[/bold]")
                table = Table()
                table.add_column("Depth", style="magenta", width=6)
                table.add_column("Name", style="green", width=30)
                table.add_column("Type", style="yellow", width=20)
                table.add_column("Description", style="white")

                # Sort by depth
                nodes_sorted = sorted(nodes, key=lambda n: n['depth'])

                for node in nodes_sorted[:20]:  # Limit display to 20 nodes
                    name_short = (node['name'][:27] + '...') if len(node['name']) > 30 else node['name']
                    desc = node.get('description', '')
                    desc_short = (desc[:50] + '...') if desc and len(desc) > 50 else (desc or '')

                    table.add_row(
                        str(node['depth']),
                        name_short,
                        node['type'],
                        desc_short
                    )

                self.console.print(table)

                if len(nodes) > 20:
                    self.console.print(f"[dim]... and {len(nodes) - 20} more nodes[/dim]")
            else:
                self.console.print("\n[yellow]No nodes found (start node has no connections)[/yellow]")

            # Log successful traversal
            if self.logger:
                self.logger.log_interaction(
                    command_type='traverse',
                    query_text=start_node,
                    result_count=stats['nodes_visited'],
                    top_result_id=start_info['id'],
                    latency_ms=latency_ms,
                    session_context={
                        'edge_type': edge_type,
                        'depth': depth,
                        'direction': direction,
                        'edges_traversed': stats['edges_traversed'],
                        'paths_found': stats['paths_found'],
                        'max_depth_reached': stats['max_depth_reached']
                    }
                )

        except Exception as e:
            self.console.print(f"[red]Error executing traversal: {e}[/red]")
            import traceback
            self.console.print(f"[dim]{traceback.format_exc()}[/dim]")

    def do_path(self, args):
        """
        Find shortest path between two nodes.

        Usage:
            path <from_node> <to_node> [--weighted]

        Examples:
            path prompt_caching cost_optimization
            path auth_oauth session_management
            path "Prompt Caching" "Cost Optimization"

        Flags:
            --weighted    Use weighted path (not yet implemented)
        """
        if not args:
            self.console.print("[yellow]Usage: path <from_node> <to_node>[/yellow]")
            return

        # Parse arguments
        import shlex
        try:
            parts = shlex.split(args)
        except ValueError:
            # Fall back to simple split if shlex fails
            parts = args.split()

        if len(parts) < 2:
            self.console.print("[yellow]Please provide both from_node and to_node[/yellow]")
            return

        from_node = parts[0]
        to_node = parts[1]
        weighted = '--weighted' in parts

        # Display path parameters
        self.console.print(f"[cyan]Finding path from:[/cyan] '{from_node}' [cyan]to:[/cyan] '{to_node}'")

        # Execute path finding with timing
        start_time = time.time()

        try:
            from repl.commands.path import execute_path

            results = execute_path(
                self.config.db_path,
                from_node,
                to_node,
                weighted=weighted
            )

            # Calculate latency
            latency_ms = int((time.time() - start_time) * 1000)

            if 'error' in results:
                self.console.print(f"[red]{results['error']}[/red]")
                if 'reason' in results:
                    self.console.print(f"[dim]{results['reason']}[/dim]")
                return

            # Display results
            from_info = results['from_node']
            to_info = results['to_node']
            path_nodes = results['path_nodes']
            path_edges = results['path_edges']
            stats = results['stats']

            self.console.print(f"\n[bold green]Path found![/bold green] Length: {stats['path_length']} edges")
            self.console.print(f"[dim]Execution time: {latency_ms}ms[/dim]\n")

            # Display path nodes in table
            table = Table(title=f"Path: {from_info['name']} → {to_info['name']}")
            table.add_column("Step", style="magenta", width=6)
            table.add_column("Node", style="green", width=30)
            table.add_column("Type", style="yellow", width=20)
            table.add_column("Relationship", style="cyan", width=15)

            for i, node in enumerate(path_nodes):
                name_short = (node['name'][:27] + '...') if len(node['name']) > 30 else node['name']

                # Get relationship for this step
                if i < len(path_edges):
                    edge = path_edges[i]
                    relationship = edge['relationship']
                else:
                    relationship = "-"

                table.add_row(
                    str(i + 1),
                    name_short,
                    node['type'],
                    relationship
                )

            self.console.print(table)

            # Display path as narrative
            from repl.commands.path import format_path_description
            path_desc = format_path_description(path_nodes, path_edges)
            self.console.print(f"\n[bold]Path narrative:[/bold]")
            self.console.print(f"[dim]{path_desc}[/dim]")

            # Log successful path finding
            if self.logger:
                self.logger.log_interaction(
                    command_type='path',
                    query_text=f"{from_node} -> {to_node}",
                    result_count=stats['path_length'],
                    top_result_id=to_info['id'],
                    latency_ms=latency_ms,
                    session_context={
                        'from_node': from_info['id'],
                        'to_node': to_info['id'],
                        'path_length': stats['path_length'],
                        'nodes_in_path': stats['nodes_in_path'],
                        'weighted': weighted
                    }
                )

        except Exception as e:
            self.console.print(f"[red]Error finding path: {e}[/red]")
            import traceback
            self.console.print(f"[dim]{traceback.format_exc()}[/dim]")

    def do_cluster(self, args):
        """
        Display UMAP clusters (2D visualization).

        Usage:
            cluster show [--labels]

        Examples:
            cluster show
            cluster show --labels

        Flags:
            --labels    Show node labels in visualization
        """
        self.console.print("[yellow]Command 'cluster' not yet implemented[/yellow]")
        self.console.print(f"[dim]Args: {args}[/dim]")
