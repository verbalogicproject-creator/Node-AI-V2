"""Multi-AI collaboration planning, plan management, and MCP commands."""
from rich.panel import Panel


class CollabCommandsMixin:
    """Multi-AI collaboration planning, plan management, and MCP commands."""

    def do_collab(self, args):
        """
        Start multi-AI collaborative planning (Sprint 3.4).

        Orchestrates back-and-forth planning between Claude and Gemini:
        1. Synthesize interview answers into project spec
        2. Claude analyzes spec → creates initial plan
        3. Gemini reviews plan → provides feedback
        4. Claude refines based on feedback
        5. Gemini validates final plan
        6. Produce consensus plan with attribution

        Usage:
            collab              - Start collaboration with interview answers
            collab --rounds <n> - Specify number of rounds (default: 2)
            collab --save       - Save final plan to file

        Examples:
            collab                    # 2-round collaboration
            collab --rounds 3         # 3-round collaboration
            collab --save             # Save plan after completion
        """
        if self.current_mode != "nai":
            self.console.print("[yellow]Multi-AI collaboration only available in NAI mode.[/yellow]")
            self.console.print("[dim]Run 'run nai' first.[/dim]")
            return

        # Check if we have interview answers
        if not self.interview_answers:
            self.console.print("[yellow]No interview answers found.[/yellow]")
            self.console.print("[dim]Run 'start' to begin the interview process first.[/dim]")
            return

        # Parse arguments
        rounds = 2
        save_plan = False

        parts = args.strip().split()
        i = 0
        while i < len(parts):
            if parts[i] == "--rounds" and i + 1 < len(parts):
                try:
                    rounds = int(parts[i + 1])
                    i += 2
                except ValueError:
                    self.console.print("[red]Invalid rounds value. Using default (2).[/red]")
                    i += 2
            elif parts[i] == "--save":
                save_plan = True
                i += 1
            else:
                i += 1

        # Start multi-AI collaboration
        try:
            self.console.print()
            self.console.print("[bold cyan]╔═══════════════════════════════════════════════╗[/bold cyan]")
            self.console.print("[bold cyan]║    Multi-AI Collaborative Planning           ║[/bold cyan]")
            self.console.print("[bold cyan]║    Claude Sonnet 4.5 + Gemini 2.5 Flash      ║[/bold cyan]")
            self.console.print("[bold cyan]╚═══════════════════════════════════════════════╝[/bold cyan]")
            self.console.print()

            # Run planning
            result = self.multi_ai_planner.plan(self.interview_answers, rounds=rounds)

            # Display final consensus
            self.console.print()
            self.console.print(Panel(
                result['consensus'],
                title="[bold green]Final Consensus Plan[/bold green]",
                border_style="green"
            ))

            # Sprint 6.5: ALWAYS save plan (not just with --save flag)
            plan_id = self.plan_persistence.save_plan(
                result,
                interview_id=getattr(self, 'current_interview_id', None)
            )

            self.console.print()
            self.console.print(f"[bold green]✓ Multi-AI Planning Complete[/bold green]")
            self.console.print(f"[green]✓ Plan saved: {plan_id}[/green]")

            # Show interview link if available
            if hasattr(self, 'current_interview_id') and self.current_interview_id:
                self.console.print(f"[dim]Linked to interview: {self.current_interview_id}[/dim]")

            self.console.print(f"\n[dim]Rounds: {result['rounds']} | "
                             f"Claude contributions: {len([h for h in result['history'] if h['agent'] == 'claude'])} | "
                             f"Gemini contributions: {len([h for h in result['history'] if h['agent'] == 'gemini'])}[/dim]")

            # Legacy save to CWD if --save flag provided (for backwards compatibility)
            if save_plan:
                from datetime import datetime
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                filename = f"multi_ai_plan_{timestamp}.md"
                self.multi_ai_planner.save_plan(result, filename)
                self.console.print(f"[dim]Also saved to: {filename}[/dim]")

        except Exception as e:
            self.console.print(f"[red]Error during multi-AI collaboration: {e}[/red]")
            import traceback
            self.console.print(f"[dim]{traceback.format_exc()}[/dim]")

    def do_plans(self, args):
        """
        List and manage generated plans (Sprint 6.6).

        Usage:
            plans                    - List recent plans (last 10)
            plans list               - List all plans
            plans show <id>          - Show plan details
            plans search <query>     - Search plans by keywords

        Examples:
            plans                                # List recent
            plans show 2026-01-10_143540         # Show specific plan
            plans search "web app authentication" # Search plans
        """
        if self.current_mode != "nai":
            self.console.print("[yellow]Plan management only available in NAI mode.[/yellow]")
            self.console.print("[dim]Run 'run nai' first.[/dim]")
            return

        args = args.strip()

        # Default: list recent plans
        if not args or args == "list":
            limit = None if args == "list" else 10
            plans = self.plan_persistence.list_plans(limit=limit or 100)

            if not plans:
                self.console.print("[yellow]No plans found.[/yellow]")
                self.console.print("[dim]Run 'collab' after an interview to generate a plan.[/dim]")
                return

            from rich.table import Table
            table = Table(title=f"Generated Plans ({len(plans)})", show_header=True, header_style="bold cyan")
            table.add_column("ID", style="cyan")
            table.add_column("Project", style="white")
            table.add_column("Date", style="dim")
            table.add_column("Rounds", style="green")
            table.add_column("Interview", style="yellow")

            for plan in plans[:limit] if limit else plans:
                project_name = plan['id'].split('_', 3)[-1] if '_' in plan['id'] else 'Unknown'
                created_at = plan.get('created_at', 'Unknown')
                rounds = plan.get('rounds', 0)
                interview_id = plan.get('interview_id', '-')

                # Format date
                if created_at != 'Unknown':
                    try:
                        from datetime import datetime
                        dt = datetime.fromisoformat(created_at)
                        created_at = dt.strftime("%Y-%m-%d %H:%M")
                    except:
                        pass

                # Truncate interview ID
                if interview_id and interview_id != '-':
                    interview_id = interview_id.split('_')[0] + '_' + interview_id.split('_')[1][:6] + '...'

                table.add_row(
                    plan['id'].split('_', 2)[0] + '_' + plan['id'].split('_', 2)[1][:6] + '...',
                    project_name.replace('_', ' ').title()[:30],
                    created_at,
                    str(rounds),
                    interview_id
                )

            self.console.print()
            self.console.print(table)
            self.console.print()
            self.console.print("[dim]Use 'plans show <id>' to view full plan[/dim]")

        # Show specific plan
        elif args.startswith("show "):
            plan_id = args[5:].strip()
            plan_content = self.plan_persistence.get_plan(plan_id)

            if not plan_content:
                self.console.print(f"[red]Plan not found: {plan_id}[/red]")
                return

            from rich.markdown import Markdown
            self.console.print()
            self.console.print(Panel(
                Markdown(plan_content),
                title=f"[bold cyan]Plan: {plan_id}[/bold cyan]",
                border_style="cyan"
            ))

        # Search plans
        elif args.startswith("search "):
            query = args[7:].strip()

            if not query:
                self.console.print("[yellow]Usage: plans search <query>[/yellow]")
                return

            results = self.plan_persistence.search_plans(query)

            if not results:
                self.console.print(f"[yellow]No plans found matching: {query}[/yellow]")
                return

            from rich.table import Table
            table = Table(title=f"Search Results: \"{query}\"", show_header=True, header_style="bold cyan")
            table.add_column("ID", style="cyan")
            table.add_column("Project", style="white")
            table.add_column("Date", style="dim")

            for plan in results:
                project_name = plan['id'].split('_', 3)[-1] if '_' in plan['id'] else 'Unknown'
                created_at = plan.get('created_at', 'Unknown')

                # Format date
                if created_at != 'Unknown':
                    try:
                        from datetime import datetime
                        dt = datetime.fromisoformat(created_at)
                        created_at = dt.strftime("%Y-%m-%d %H:%M")
                    except:
                        pass

                table.add_row(
                    plan['id'],
                    project_name.replace('_', ' ').title()[:40],
                    created_at
                )

            self.console.print()
            self.console.print(table)
            self.console.print()
            self.console.print("[dim]Use 'plans show <id>' to view full plan[/dim]")

        else:
            self.console.print(f"[red]Unknown plans command: {args}[/red]")
            self.console.print("Usage: plans [list|show <id>|search <query>]")

    def do_mcp(self, args):
        """
        Interact with MCP (Model Context Protocol) servers (Sprint 6.7).

        Usage:
            mcp                      - Show MCP system status
            mcp list                 - List available MCP servers
            mcp tools <server>       - List tools on server
            mcp call <server> <tool> - Call MCP tool (placeholder)
            mcp status               - Show connection status

        Examples:
            mcp                              # Show status
            mcp list                         # List: nlke-unified, nlke-ml, nlke-intent
            mcp tools nlke-unified           # List KG query tools
            mcp call nlke-ml hybrid_search   # Call tool (placeholder)
        """
        if self.current_mode != "nai":
            self.console.print("[yellow]MCP commands only available in NAI mode.[/yellow]")
            self.console.print("[dim]Run 'run nai' first.[/dim]")
            return

        args = args.strip()

        # Default: show status
        if not args or args == "status":
            status = self.mcp.get_status()

            self.console.print()
            self.console.print("[bold cyan]MCP System Status[/bold cyan]")

            from rich.table import Table
            table = Table(show_header=False, box=None)
            table.add_column("Property", style="cyan")
            table.add_column("Value", style="white")

            table.add_row("Configuration File", str(self.mcp.config_path))
            table.add_row("Configured", "[green]Yes[/green]" if status["configured"] else "[red]No[/red]")
            table.add_row("Servers Available", str(status["servers_available"]))
            table.add_row("Total Tools", str(status["total_tools"]))

            self.console.print(table)

            if status["servers_available"] > 0:
                self.console.print()
                self.console.print("[dim]Servers: " + ", ".join(status["servers"]) + "[/dim]")
            else:
                self.console.print()
                self.console.print("[yellow]No MCP servers enabled.[/yellow]")
                self.console.print(f"[dim]Edit {self.mcp.config_path} to enable servers.[/dim]")

        # List servers
        elif args == "list":
            servers = self.mcp.list_servers()

            if not servers:
                self.console.print("[yellow]No MCP servers enabled.[/yellow]")
                self.console.print(f"[dim]Edit {self.mcp.config_path} to enable servers.[/dim]")
                return

            from rich.table import Table
            table = Table(title="Available MCP Servers", show_header=True, header_style="bold cyan")
            table.add_column("Server", style="cyan")
            table.add_column("Tools", style="green")
            table.add_column("Status", style="dim")

            for server in servers:
                tools = self.mcp.list_tools(server)
                table.add_row(
                    server,
                    str(len(tools)),
                    "[yellow]Configured[/yellow]"  # Placeholder status
                )

            self.console.print()
            self.console.print(table)
            self.console.print()
            self.console.print("[dim]Use 'mcp tools <server>' to list available tools[/dim]")

        # List tools on server
        elif args.startswith("tools "):
            server = args[6:].strip()

            if not server:
                self.console.print("[yellow]Usage: mcp tools <server>[/yellow]")
                return

            tools = self.mcp.list_tools(server)

            if not tools:
                self.console.print(f"[yellow]No tools found for server: {server}[/yellow]")
                return

            from rich.table import Table
            table = Table(title=f"Tools on {server}", show_header=True, header_style="bold cyan")
            table.add_column("Tool", style="cyan")
            table.add_column("Description", style="white")

            for tool in tools:
                table.add_row(tool["name"], tool["description"])

            self.console.print()
            self.console.print(table)
            self.console.print()
            self.console.print(f"[dim]Use 'mcp call {server} <tool>' to call a tool[/dim]")

        # Call tool (placeholder)
        elif args.startswith("call "):
            parts = args[5:].split()

            if len(parts) < 2:
                self.console.print("[yellow]Usage: mcp call <server> <tool> [args...][/yellow]")
                return

            server = parts[0]
            tool = parts[1]
            tool_args = {}  # Would parse from remaining args

            try:
                result = self.mcp.call_tool(server, tool, tool_args)

                self.console.print()
                self.console.print(f"[bold cyan]MCP Tool Call: {server}.{tool}[/bold cyan]")
                self.console.print()
                self.console.print(Panel(
                    str(result),
                    title="[cyan]Result[/cyan]",
                    border_style="cyan"
                ))
                self.console.print()
                self.console.print("[yellow]Note: Full MCP protocol implementation pending (Sprint 6.7)[/yellow]")

            except ValueError as e:
                self.console.print(f"[red]{e}[/red]")

        else:
            self.console.print(f"[red]Unknown mcp command: {args}[/red]")
            self.console.print("Usage: mcp [list|tools <server>|call <server> <tool>|status]")
