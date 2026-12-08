"""Error analytics, session replay, and workflow export commands."""
from datetime import datetime
from pathlib import Path

from rich.table import Table


class SessionCommandsMixin:
    """Error analytics, session replay, and workflow export commands."""

    def do_errors(self, args):
        """
        Error tracking and recovery system.

        Usage:
            errors show [--limit N]       Show recent errors
            errors stats [--days N]       Show error statistics
            errors similar <error_id>     Find similar errors with recovery suggestions

        Examples:
            errors show
            errors show --limit 20
            errors stats
            errors stats --days 7
            errors similar 42
        """
        if not self.error_logger:
            self.console.print("[red]Error logger not initialized[/red]")
            return

        try:
            parsed = self._parse_args(args)
            subcommand = parsed.get('term', '').split()[0] if parsed.get('term') else 'show'

            if subcommand == 'show':
                # Show recent errors
                limit = int(parsed.get('limit', 10))
                errors = self.error_logger.get_recent_errors(limit=limit)

                if not errors:
                    self.console.print("[green]No errors logged in this session[/green]")
                    return

                # Display errors table
                table = Table(title=f"Recent Errors (Last {len(errors)})")
                table.add_column("ID", style="cyan")
                table.add_column("Time", style="dim")
                table.add_column("Type", style="yellow")
                table.add_column("Command", style="blue")
                table.add_column("Error", style="red")
                table.add_column("Solution", style="green")

                import datetime
                for error in errors:
                    timestamp = datetime.datetime.fromtimestamp(error['timestamp']).strftime('%H:%M:%S')
                    solution_str = "✓" if error.get('solution_success') else ("✗" if error.get('solution_success') is False else "-")

                    table.add_row(
                        str(error['id']),
                        timestamp,
                        error['error_type'],
                        error['command'],
                        error['error_message'][:40] + "..." if len(error['error_message']) > 40 else error['error_message'],
                        solution_str
                    )

                self.console.print(table)

            elif subcommand == 'stats':
                # Show error statistics
                days = int(parsed.get('days', 7))
                stats = self.error_logger.get_error_stats(days=days)

                self.console.print(f"\n[bold]Error Statistics (Last {days} days)[/bold]\n")
                self.console.print(f"Total errors: [cyan]{stats['total_errors']}[/cyan]")

                if stats['by_type']:
                    self.console.print(f"\n[bold]By Error Type:[/bold]")
                    for error_type, count in stats['by_type'].items():
                        self.console.print(f"  {error_type}: [yellow]{count}[/yellow]")

                if stats['by_command']:
                    self.console.print(f"\n[bold]By Command:[/bold]")
                    for command, count in list(stats['by_command'].items())[:10]:
                        self.console.print(f"  {command}: [blue]{count}[/blue]")

                recovery = stats['recovery']
                if recovery['success_count'] + recovery['failure_count'] > 0:
                    self.console.print(f"\n[bold]Recovery Success:[/bold]")
                    self.console.print(f"  Success: [green]{recovery['success_count']}[/green]")
                    self.console.print(f"  Failure: [red]{recovery['failure_count']}[/red]")
                    self.console.print(f"  Success Rate: [cyan]{recovery['success_rate']:.1%}[/cyan]")

            elif subcommand == 'similar':
                # Find similar errors with recovery suggestions
                error_id_str = parsed.get('term', '').split()[1] if len(parsed.get('term', '').split()) > 1 else None

                if not error_id_str:
                    self.console.print("[yellow]Usage: errors similar <error_id>[/yellow]")
                    return

                error_id = int(error_id_str)

                # Get the error details (mock for now - would need to add method to ErrorLogger)
                # For now, just show a message
                self.console.print(f"[cyan]Searching for errors similar to #{error_id}...[/cyan]")
                self.console.print("[yellow]Similar error search: Coming soon[/yellow]")
                self.console.print("This will show:")
                self.console.print("  - Past errors with same hash")
                self.console.print("  - Recovery strategies that worked")
                self.console.print("  - Success rates for each strategy")

            else:
                self.console.print(f"[yellow]Unknown subcommand: {subcommand}[/yellow]")
                self.console.print("Available: show, stats, similar")

        except Exception as e:
            self.console.print(f"[red]Error executing errors command: {e}[/red]")
            import traceback
            traceback.print_exc()

    def do_replay(self, args):
        """
        Replay session from interaction_log (Week 8 Advanced Features).

        Usage:
            replay list [--limit N] [--pattern TEXT]
            replay load <session_id> [--from N] [--to M]
            replay <session_id> [--from N] [--to M] [--validate]

        Examples:
            replay list
            replay list --limit 10 --pattern test_session
            replay load test_session_049
            replay test_session_049
            replay test_session_049 --from 0 --to 2
            replay session_20251205_135652_965bf303 --validate

        Shows reconstructed commands from logged sessions.
        """
        try:
            from tools.session_replayer import SessionReplayer

            replayer = SessionReplayer(Path(self.config.db_path) if "--legacy" in args else Path(self._interaction_db_path))

            parsed = self._parse_args(args)
            subcommand = parsed.get('term', '').split()[0] if parsed.get('term') else None

            if subcommand == 'list':
                # List sessions
                limit = int(parsed.get('limit', 20))
                pattern = parsed.get('pattern')

                sessions = replayer.list_sessions(limit=limit, pattern=pattern)

                if not sessions:
                    self.console.print("[yellow]No sessions found[/yellow]")
                    replayer.close()
                    return

                # Display sessions table
                table = Table(title=f"Available Sessions ({len(sessions)})")
                table.add_column("Session ID", style="cyan")
                table.add_column("Commands", style="green", justify="right")
                table.add_column("Duration", style="yellow", justify="right")
                table.add_column("Types", style="magenta")

                for session in sessions:
                    table.add_row(
                        session['session_id'],
                        str(session['command_count']),
                        f"{session['duration_seconds']}s",
                        ', '.join(session['command_types'][:3])
                    )

                self.console.print(table)

            elif subcommand == 'load':
                # Load session details
                remaining = parsed.get('term', '').split()[1:] if parsed.get('term') else []
                if not remaining:
                    self.console.print("[red]Usage: replay load <session_id>[/red]")
                    replayer.close()
                    return

                session_id = remaining[0]
                from_index = parsed.get('from')
                to_index = parsed.get('to')

                if from_index is not None:
                    from_index = int(from_index)
                if to_index is not None:
                    to_index = int(to_index)

                session_data = replayer.load_session(session_id, from_index, to_index)

                if session_data['status'] == 'error':
                    self.console.print(f"[red]{session_data['error']}[/red]")
                    replayer.close()
                    return

                # Display session info
                self.console.print(f"\n[bold cyan]Session: {session_id}[/bold cyan]")
                self.console.print(f"Commands: {session_data['total_commands']} (showing {session_data['selected_commands']})")
                self.console.print(f"Duration: {session_data['duration_seconds']}s")
                self.console.print(f"Range: {session_data['range']['from']} to {session_data['range']['to']}")

                # Display commands
                table = Table(title="Commands")
                table.add_column("#", style="cyan", justify="right")
                table.add_column("Timestamp", style="dim")
                table.add_column("Command", style="green")
                table.add_column("Results", style="yellow", justify="right")
                table.add_column("Latency", style="magenta", justify="right")

                for i, cmd in enumerate(session_data['commands']):
                    timestamp = datetime.fromtimestamp(cmd['timestamp']).strftime('%H:%M:%S')
                    command_str = replayer.reconstruct_command(cmd)

                    table.add_row(
                        str(i),
                        timestamp,
                        command_str[:60] + '...' if len(command_str) > 60 else command_str,
                        str(cmd['result_count']) if cmd['result_count'] else '-',
                        f"{cmd['latency_ms']}ms" if cmd['latency_ms'] else '-'
                    )

                self.console.print(table)

            else:
                # Replay session
                session_id = subcommand if subcommand else parsed.get('term', '')
                if not session_id:
                    self.console.print("[red]Usage: replay <session_id>[/red]")
                    replayer.close()
                    return

                from_index = parsed.get('from')
                to_index = parsed.get('to')
                validate = '--validate' in args

                if from_index is not None:
                    from_index = int(from_index)
                if to_index is not None:
                    to_index = int(to_index)

                result = replayer.replay(session_id, from_index, to_index, validate)

                if result['status'] == 'error':
                    self.console.print(f"[red]{result['error']}[/red]")
                    replayer.close()
                    return

                # Display replay results
                self.console.print(f"\n[bold cyan]Replay: {session_id}[/bold cyan]")
                self.console.print(f"Commands: {result['commands_replayed']}")
                self.console.print(f"Duration: {result['duration_seconds']}s")

                # Display reconstructed commands
                table = Table(title="Reconstructed Commands")
                table.add_column("#", style="cyan", justify="right")
                table.add_column("Command", style="green")
                table.add_column("Original Results", style="yellow", justify="right")
                table.add_column("Original Latency", style="magenta", justify="right")

                for cmd_result in result['results']:
                    table.add_row(
                        str(cmd_result['index']),
                        cmd_result['command'][:70] + '...' if len(cmd_result['command']) > 70 else cmd_result['command'],
                        str(cmd_result['original_result_count']) if cmd_result['original_result_count'] else '-',
                        f"{cmd_result['original_latency_ms']}ms" if cmd_result['original_latency_ms'] else '-'
                    )

                self.console.print(table)

                if validate:
                    self.console.print("\n[green]✓ All commands reconstructed successfully[/green]")

            replayer.close()

        except Exception as e:
            self.console.print(f"[red]Error executing replay: {e}[/red]")
            import traceback
            traceback.print_exc()

    def do_export(self, args):
        """
        Export session as reusable workflow (Week 8 Advanced Features).

        Usage:
            export <session_id> [--format json|markdown] [--output FILE] [--from N] [--to M]

        Examples:
            export test_session_049
            export test_session_049 --format markdown
            export test_session_049 --format json --output workflow.json
            export test_session_049 --from 0 --to 2 --output partial.md

        Exports session as workflow in JSON or markdown format.
        """
        try:
            from tools.session_replayer import SessionReplayer

            replayer = SessionReplayer(Path(self.config.db_path) if "--legacy" in args else Path(self._interaction_db_path))

            parsed = self._parse_args(args)
            session_id = parsed.get('term', '').split()[0] if parsed.get('term') else None

            if not session_id:
                self.console.print("[red]Usage: export <session_id>[/red]")
                replayer.close()
                return

            format_type = parsed.get('format', 'json')
            output_file = parsed.get('output')
            from_index = parsed.get('from')
            to_index = parsed.get('to')

            if from_index is not None:
                from_index = int(from_index)
            if to_index is not None:
                to_index = int(to_index)

            result = replayer.export_workflow(session_id, format_type, from_index, to_index)

            if result['status'] == 'error':
                self.console.print(f"[red]{result['error']}[/red]")
                replayer.close()
                return

            workflow = result['workflow']

            if output_file:
                # Write to file
                output_path = Path(output_file)
                from repl.state_safety import assert_safe_state_target
                assert_safe_state_target(output_path, [self.config.db_path, self._default_db_path])
                with open(output_path, 'w', encoding='utf-8') as f:
                    if format_type == 'json':
                        import json
                        json.dump(workflow, f, indent=2)
                    else:
                        f.write(workflow)

                self.console.print(f"[green]✓ Workflow exported to: {output_path}[/green]")

                # Show preview
                if format_type == 'json':
                    self.console.print(f"\n[dim]Workflow: {workflow['workflow_name']}[/dim]")
                    self.console.print(f"[dim]Steps: {workflow['total_steps']}[/dim]")
                    self.console.print(f"[dim]Duration: {workflow['estimated_duration_seconds']}s[/dim]")
                else:
                    lines = workflow.split('\n')[:10]
                    self.console.print(f"\n[dim]Preview (first 10 lines):[/dim]")
                    for line in lines:
                        self.console.print(f"[dim]{line}[/dim]")

            else:
                # Print to console
                if format_type == 'json':
                    import json
                    self.console.print(json.dumps(workflow, indent=2))
                else:
                    self.console.print(workflow)

            replayer.close()

        except Exception as e:
            self.console.print(f"[red]Error executing export: {e}[/red]")
            import traceback
            traceback.print_exc()
