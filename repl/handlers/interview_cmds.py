"""Story-driven interview workflow and saved-interview management commands."""

class InterviewCommandsMixin:
    """Story-driven interview workflow and saved-interview management commands."""

    def do_start(self, args):
        """
        Start a new project with guided interview.

        Multi-AI Workstation (2026-01-10):
        Opens the meta-menu system that generates context-specific
        interview menus based on what you want to build.

        Usage:
            start                        - Interactive prompt
            start <description>          - Start with project description

        Examples:
            nai> start
            nai> start I want to build a web app for task management
            nai> start create a CLI tool for file organization

        The system will:
        1. Parse your intent (web app, CLI, API, etc.)
        2. Generate relevant interview questions
        3. Guide you through project setup
        4. Create an implementation plan
        """
        if self.current_mode != "nai":
            self.console.print("[yellow]'start' is only available in NAI mode.[/yellow]")
            self.console.print("[dim]Type 'run nai' to enter NAI mode first.[/dim]")
            return

        # Get project description
        if args.strip():
            description = args.strip()
        else:
            # Prompt for description
            self.console.print("\n[bold cyan]What would you like to build?[/bold cyan]")
            self.console.print("[dim]Describe your project, app, or task...[/dim]\n")
            try:
                description = self.session.prompt("Project: ")
            except (KeyboardInterrupt, EOFError):
                self.console.print("\n[dim]Cancelled.[/dim]")
                return

            if not description.strip():
                self.console.print("[yellow]No description provided. Cancelled.[/yellow]")
                return

        # Generate menu from description
        menu = self.meta_menu.generate_menu(description)
        self.meta_menu_state = menu

        # Display the menu
        self.meta_menu.display_menu(menu)

        # Get user choice
        while True:
            try:
                choice_str = self.session.prompt("Choice: ")
                choice = int(choice_str.strip())

                action_type, action_data = self.meta_menu.handle_choice(menu, choice)

                if action_type == "cancel":
                    self.console.print("[dim]Returning to NAI prompt.[/dim]")
                    self.meta_menu_state = None
                    return

                elif action_type == "interview":
                    # Start the interview process
                    self._run_interview(action_data)
                    return

                elif action_type == "quick_setup":
                    # Quick setup with defaults
                    self._quick_setup(action_data)
                    return

                elif action_type == "show_domains":
                    # Show domains
                    self.console.print(f"\n[bold cyan]Relevant Domains:[/bold cyan]")
                    for domain in action_data:
                        self.console.print(f"  • {domain.replace('_', ' ').title()}")
                    self.console.print()
                    self.meta_menu.display_menu(menu)

                elif action_type == "reclassify":
                    # Ask for new description
                    self.console.print("\n[cyan]Describe your project differently:[/cyan]")
                    try:
                        new_desc = self.session.prompt("Project: ")
                        if new_desc.strip():
                            menu = self.meta_menu.generate_menu(new_desc)
                            self.meta_menu_state = menu
                            self.meta_menu.display_menu(menu)
                    except (KeyboardInterrupt, EOFError):
                        self.meta_menu.display_menu(menu)

                elif action_type == "error":
                    self.console.print(f"[red]{action_data}[/red]")

            except ValueError:
                self.console.print("[red]Please enter a number.[/red]")
            except (KeyboardInterrupt, EOFError):
                self.console.print("\n[dim]Cancelled.[/dim]")
                self.meta_menu_state = None
                return

    def _run_interview(self, questions: list):
        """
        Run the story-driven interview process with auto-save (Sprint 6.4).

        Features:
        - Check for draft interviews and prompt to resume
        - Auto-save after each answer for crash recovery
        - Save completed interview with unique timestamp ID
        - Link interview ID for plan generation
        """
        from datetime import datetime

        # Sprint 6.4: Check for draft interviews
        draft_data = self.interview_persistence.load_draft()

        if draft_data:
            answers, metadata = draft_data
            saved_at = metadata.get('saved_at', 'Unknown')

            self.console.print("\n[bold yellow]⚠ Found Interrupted Interview[/bold yellow]")
            self.console.print(f"[dim]Saved at: {saved_at}[/dim]")
            self.console.print(f"[dim]Progress: {len(answers)} questions answered[/dim]\n")

            resume = self.session.prompt("Resume interrupted interview? [y/N]: ").strip().lower()

            if resume == 'y':
                self.interview_answers = answers
                self.console.print("[green]✓ Resuming from saved progress...[/green]\n")
                # Note: For now, we'll restart the interview with loaded answers
                # Future enhancement: Resume from exact question position
            else:
                self.interview_answers = {}
                self.console.print("[dim]Starting fresh interview...[/dim]\n")
        else:
            self.interview_answers = {}

        # Initialize metadata
        metadata = {
            "started_at": datetime.now().isoformat(),
            "intent": self.meta_menu_state.get("intent", {}) if self.meta_menu_state else {},
            "total_questions": len(questions)
        }

        self.console.print("\n[bold cyan]═══ Starting Project Interview ═══[/bold cyan]")
        self.console.print("[dim]Answer each question to help define your project.[/dim]")
        self.console.print("[dim]Press Ctrl+C to skip a question, Ctrl+D to end early.[/dim]")
        self.console.print("[dim]Answers auto-saved after each question for crash recovery.[/dim]\n")

        current_act = 0

        for i, q in enumerate(questions, 1):
            # Show act transition
            if q.get('act', 0) != current_act:
                current_act = q['act']
                act_names = {1: "Problem/Context", 2: "Solution", 3: "Experience"}
                self.console.print(f"\n[bold yellow]─── Act {current_act}: {act_names.get(current_act, '')} ───[/bold yellow]\n")

            # Format question
            q_type = q.get('type', 'open')
            type_emoji = {"open": "💭", "constrained": "📋", "reference": "🔗", "negative": "⛔", "success": "🎯"}.get(q_type, "❓")

            self.console.print(f"[cyan]{type_emoji} Q{i}:[/cyan] {q['question']}")

            # Show options for constrained questions
            if q_type == "constrained" and "options" in q:
                for j, opt in enumerate(q['options'], 1):
                    self.console.print(f"    [dim]{j}.[/dim] {opt}")

            try:
                answer = self.session.prompt("  → ")

                # Handle constrained choice
                if q_type == "constrained" and "options" in q:
                    try:
                        idx = int(answer.strip()) - 1
                        if 0 <= idx < len(q['options']):
                            answer = q['options'][idx]
                    except ValueError:
                        pass  # Use answer as-is

                self.interview_answers[q.get('domain', f'q{i}')] = {
                    "question": q['question'],
                    "answer": answer,
                    "type": q_type
                }

                # Sprint 6.4: AUTO-SAVE after each answer
                metadata['last_updated'] = datetime.now().isoformat()
                metadata['questions_answered'] = len(self.interview_answers)
                self.interview_persistence.save_draft(self.interview_answers, metadata)

            except KeyboardInterrupt:
                self.console.print(" [dim](skipped)[/dim]")
            except EOFError:
                self.console.print("\n[yellow]Interview ended early.[/yellow]")
                # Save as draft even if ended early
                metadata['status'] = 'incomplete'
                metadata['last_updated'] = datetime.now().isoformat()
                self.interview_persistence.save_draft(self.interview_answers, metadata)
                break

        # Sprint 6.4: Mark as completed and save with unique ID
        metadata['completed_at'] = datetime.now().isoformat()
        metadata['status'] = 'completed'
        interview_id = self.interview_persistence.save_completed(self.interview_answers, metadata)

        # Store ID for linking to plans in do_collab()
        self.current_interview_id = interview_id

        self.console.print(f"\n[green]✓ Interview saved: {interview_id}[/green]")

        # Show summary
        self._show_interview_summary()

    def _show_interview_summary(self):
        """Display interview summary and next steps."""
        self.console.print("\n[bold green]═══ Interview Complete ═══[/bold green]\n")

        from rich.table import Table
        table = Table(title="Project Summary", show_header=True, header_style="bold cyan")
        table.add_column("Aspect", style="cyan")
        table.add_column("Your Answer", style="white")

        for domain, data in self.interview_answers.items():
            if data['answer'].strip():
                table.add_row(
                    domain.replace('_', ' ').title(),
                    data['answer'][:50] + "..." if len(data['answer']) > 50 else data['answer']
                )

        self.console.print(table)
        self.console.print()

        # TODO: In Sprint 3, this will trigger Multi-AI collaboration
        self.console.print("[bold cyan]Next Steps:[/bold cyan]")
        self.console.print("  1. [dim]Review and refine project spec[/dim]")
        self.console.print("  2. [dim]Generate implementation plan (coming in Sprint 3)[/dim]")
        self.console.print("  3. [dim]Multi-AI collaboration for planning (coming soon)[/dim]")
        self.console.print("\n[dim]Interview data saved to self.interview_answers[/dim]")

    def _quick_setup(self, menu: dict):
        """Quick setup with sensible defaults."""
        self.console.print("\n[bold cyan]Quick Setup[/bold cyan]")
        self.console.print(f"[dim]Project type: {menu['intent']['description']}[/dim]")
        self.console.print(f"[dim]Domains: {', '.join(menu['domains'][:3])}...[/dim]")
        self.console.print("\n[yellow]Quick setup will use defaults for most options.[/yellow]")
        self.console.print("[dim]Use 'start' with 'Start Interview' for full customization.[/dim]\n")

        # TODO: Implement quick setup logic
        self.interview_answers = {
            "project_type": menu['intent']['category'],
            "description": menu['user_input'],
            "domains": menu['domains'],
            "mode": "quick"
        }

        self.console.print("[green]✓ Quick setup complete![/green]")
        self.console.print("[dim]Run 'collab' to start multi-AI planning.[/dim]")

    def do_interviews(self, args):
        """
        List and manage saved interviews (Sprint 6.6).

        Usage:
            interviews               - List recent interviews (last 10)
            interviews list          - List all interviews
            interviews show <id>     - Show interview details
            interviews resume        - Resume interrupted interview

        Examples:
            interviews                           # List recent
            interviews show 2026-01-10_143022    # Show specific interview
            interviews resume                    # Resume interrupted interview
        """
        if self.current_mode != "nai":
            self.console.print("[yellow]Interview management only available in NAI mode.[/yellow]")
            self.console.print("[dim]Run 'run nai' first.[/dim]")
            return

        args = args.strip()

        # Default: list recent interviews
        if not args or args == "list":
            limit = None if args == "list" else 10
            interviews = self.interview_persistence.list_interviews(limit=limit or 100)

            if not interviews:
                self.console.print("[yellow]No interviews found.[/yellow]")
                self.console.print("[dim]Run 'start' to begin your first interview.[/dim]")
                return

            from rich.table import Table
            table = Table(title=f"Saved Interviews ({len(interviews)})", show_header=True, header_style="bold cyan")
            table.add_column("ID", style="cyan")
            table.add_column("Intent", style="white")
            table.add_column("Date", style="dim")
            table.add_column("Questions", style="green")

            for interview in interviews[:limit] if limit else interviews:
                intent_category = interview.get('metadata', {}).get('intent', {}).get('category', 'custom')
                completed_at = interview.get('metadata', {}).get('completed_at', 'Unknown')
                question_count = interview.get('metadata', {}).get('question_count', 0)

                # Format date
                if completed_at != 'Unknown':
                    try:
                        from datetime import datetime
                        dt = datetime.fromisoformat(completed_at)
                        completed_at = dt.strftime("%Y-%m-%d %H:%M")
                    except:
                        pass

                table.add_row(
                    interview['id'],
                    intent_category.replace('_', ' ').title(),
                    completed_at,
                    str(question_count)
                )

            self.console.print()
            self.console.print(table)
            self.console.print()
            self.console.print("[dim]Use 'interviews show <id>' to view details[/dim]")

        # Show specific interview
        elif args.startswith("show "):
            interview_id = args[5:].strip()
            interview = self.interview_persistence.get_interview(interview_id)

            if not interview:
                self.console.print(f"[red]Interview not found: {interview_id}[/red]")
                return

            from rich.table import Table
            table = Table(title=f"Interview: {interview_id}", show_header=True, header_style="bold cyan")
            table.add_column("Question", style="cyan")
            table.add_column("Answer", style="white")

            for domain, data in interview.get('answers', {}).items():
                question = data.get('question', domain)
                answer = data.get('answer', '')
                table.add_row(question, answer[:100] + "..." if len(answer) > 100 else answer)

            self.console.print()
            self.console.print(table)

            # Show metadata
            metadata = interview.get('metadata', {})
            self.console.print()
            self.console.print("[bold cyan]Metadata:[/bold cyan]")
            self.console.print(f"[dim]Intent: {metadata.get('intent', {}).get('category', 'custom')}[/dim]")
            self.console.print(f"[dim]Started: {metadata.get('started_at', 'Unknown')}[/dim]")
            self.console.print(f"[dim]Completed: {metadata.get('completed_at', 'Unknown')}[/dim]")

            # Show linked plan if available
            linked_plan = metadata.get('linked_plan_id')
            if linked_plan:
                self.console.print(f"[dim]Linked Plan: {linked_plan}[/dim]")

        # Resume interrupted interview
        elif args == "resume":
            draft_data = self.interview_persistence.load_draft()

            if not draft_data:
                self.console.print("[yellow]No interrupted interview found.[/yellow]")
                return

            answers, metadata = draft_data
            saved_at = metadata.get('saved_at', 'Unknown')

            self.console.print("\n[bold yellow]⚠ Found Interrupted Interview[/bold yellow]")
            self.console.print(f"[dim]Saved at: {saved_at}[/dim]")
            self.console.print(f"[dim]Progress: {len(answers)} questions answered[/dim]")
            self.console.print()
            self.console.print("[green]Run 'start' to resume the interview.[/green]")

        else:
            self.console.print(f"[red]Unknown interviews command: {args}[/red]")
            self.console.print("Usage: interviews [list|show <id>|resume]")
