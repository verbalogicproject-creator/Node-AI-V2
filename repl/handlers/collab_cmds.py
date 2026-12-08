"""Multi-AI collaboration planning, plan management, and MCP commands."""
from rich.panel import Panel


class CollabCommandsMixin:
    """Multi-AI collaboration planning, plan management, and MCP commands."""

    def do_collab(self, args):
        """
        Start multi-AI collaborative planning (cloud or offline local two-model adversarial review).

        Usage:
            collab                                    Collaborate using prior 'start' interview answers
            collab "<topic>" [--rounds N] [--save]    Collaborate directly on an inline topic
            collab "<topic>" --local                  Offline $0 review: lfm25-8b planner + gemma4-e4b critic
            collab "<topic>" --local --escalate-cloud Local 2-model polish, then gpt-6-luna final sign-off
            collab "<topic>" --critic gemma4-e4b|gemini|luna

        Examples:
            collab --rounds 2
            collab "design a local KG evaluation benchmark" --local
            collab "architect cross-KG federation" --local --escalate-cloud
        """
        if self.current_mode != "nai":
            self.console.print("[yellow]Multi-AI collaboration only available in NAI mode.[/yellow]")
            self.console.print("[dim]Run 'run nai' first.[/dim]")
            return

        import shlex
        try:
            parts = shlex.split(args) if args.strip() else []
        except ValueError:
            parts = args.strip().split()

        rounds = 2
        save_plan = False
        local_mode = False
        escalate_cloud = False
        critic_choice = None
        topic_tokens = []

        i = 0
        while i < len(parts):
            tok = parts[i]
            if tok == "--rounds" and i + 1 < len(parts):
                try:
                    rounds = max(1, min(int(parts[i + 1]), 4))
                except ValueError:
                    self.console.print("[red]Invalid rounds value. Using default (2).[/red]")
                i += 2
            elif tok == "--critic" and i + 1 < len(parts):
                critic_choice = parts[i + 1].lower()
                i += 2
            elif tok == "--save":
                save_plan = True
                i += 1
            elif tok == "--local":
                local_mode = True
                i += 1
            elif tok == "--escalate-cloud":
                escalate_cloud = True
                i += 1
            else:
                topic_tokens.append(tok)
                i += 1

        inline_topic = " ".join(topic_tokens).strip()
        if inline_topic:
            interview_payload = {"goal": inline_topic, "context": f"Active KG: {self.config.db_path}"}
        elif self.interview_answers:
            interview_payload = self.interview_answers
        else:
            self.console.print("[yellow]Provide an inline topic (`collab \"<goal>\"`) or run 'start' first.[/yellow]")
            return

        # Select planner & critic dynamically
        orig_primary = self.multi_ai_planner.claude
        orig_critic = self.multi_ai_planner.gemini
        try:
            if local_mode:
                router = getattr(self, "local_router", None)
                if router is not None:
                    self.multi_ai_planner.claude = router.for_role("fast_rag")
                    self.multi_ai_planner.gemini = router.for_role("critic")
            if critic_choice == "gemma4-e4b" and getattr(self, "local_router", None) is not None:
                self.multi_ai_planner.gemini = self.local_router.for_role("critic")
            elif critic_choice == "luna" and hasattr(self, "openai"):
                self.multi_ai_planner.gemini = self.openai
            elif critic_choice == "gemini" and hasattr(self, "gemini"):
                self.multi_ai_planner.gemini = self.gemini

            primary_label = getattr(self.multi_ai_planner.claude, "display_name", getattr(self.multi_ai_planner.claude, "MODEL", "Primary"))
            critic_label = getattr(self.multi_ai_planner.gemini, "display_name", getattr(self.multi_ai_planner.gemini, "MODEL", "Critic"))

            self.console.print()
            self.console.print("[bold cyan]╔═══════════════════════════════════════════════╗[/bold cyan]")
            self.console.print("[bold cyan]║    Multi-AI Collaborative Planning           ║[/bold cyan]")
            self.console.print(f"[bold cyan]║    {primary_label[:20]} + {critic_label[:20]}[/bold cyan]")
            self.console.print("[bold cyan]╚═══════════════════════════════════════════════╝[/bold cyan]")
            self.console.print()

            result = self.multi_ai_planner.plan(interview_payload, rounds=rounds)

            if escalate_cloud and hasattr(self, "openai") and self.openai._ensure_initialized():
                self.console.print(f"\n[bold magenta]Cloud Frontier Sign-Off ({self.openai.display_name}):[/bold magenta]")
                signoff = self.openai.chat(
                    "Perform a final frontier architectural sign-off on this locally refined consensus plan. "
                    "Flag any remaining blind spots or approve clearly.\n\n" + str(result.get("consensus", "")),
                    "",
                    mode="chat",
                )
                result["cloud_signoff"] = signoff
                result["consensus"] = f"{result['consensus']}\n\n---\n### Frontier Sign-Off ({self.openai.display_name})\n{signoff}"

            self.console.print()
            self.console.print(Panel(
                result["consensus"],
                title="[bold green]Final Consensus Plan[/bold green]",
                border_style="green",
            ))

            plan_id = self.plan_persistence.save_plan(
                result,
                interview_id=getattr(self, "current_interview_id", None),
            )
            self.console.print(f"\n[bold green]✓ Multi-AI Planning Complete[/bold green] | [green]Saved: {plan_id}[/green]")

            if save_plan:
                from datetime import datetime
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                filename = f"multi_ai_plan_{timestamp}.md"
                self.multi_ai_planner.save_plan(result, filename)
                self.console.print(f"[dim]Also saved to: {filename}[/dim]")
        except Exception as e:
            self.console.print(f"[red]Error during multi-AI collaboration: {e}[/red]")
        finally:
            self.multi_ai_planner.claude = orig_primary
            self.multi_ai_planner.gemini = orig_critic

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
