"""Agent composition, prompt generation, prediction, learning, and local codegen commands."""
import sys
import time
from pathlib import Path

from rich.table import Table

from node_ai_runtime import PROJECT_ROOT


class MLCommandsMixin:
    """Agent composition, prompt generation, prediction, learning, and local codegen commands."""

    def do_compose(self, args):
        """
        Agent composition from patterns (Week 5 tool integration).

        Usage:
            compose "<use_case_description>"

        Examples:
            compose "customer support chatbot"
            compose "data analysis pipeline"
            compose "code review assistant"

        Uses agent_composer.py to find relevant patterns and generate
        agent configuration from KG.
        """
        if not args:
            self.console.print("[yellow]Usage: compose \"<use_case_description>\"[/yellow]")
            return

        # Parse use case (handle quotes)
        import shlex
        try:
            parts = shlex.split(args)
            use_case = parts[0] if parts else args
        except ValueError:
            use_case = args.strip()

        # Display composing message
        self.console.print(f"[cyan]Composing agent for:[/cyan] '{use_case}'")

        # Execute composition with timing
        start_time = time.time()

        try:
            from repl.commands.ml_tools import execute_compose

            result = execute_compose(Path(self.config.db_path), use_case)

            # Calculate latency
            latency_ms = int((time.time() - start_time) * 1000)

            if result.get('status') != 'success':
                self.console.print(f"[red]Composition failed: {result.get('error', 'Unknown error')}[/red]")
                return

            # Display result
            config = result['config']

            self.console.print(f"\n[bold green]✓ Agent Configuration Generated[/bold green]")
            self.console.print(f"[cyan]Agent Name:[/cyan] {config['agent_name']}")
            self.console.print(f"[cyan]Workflow:[/cyan] {config['workflow']}")

            # Display patterns
            if config.get('patterns'):
                self.console.print(f"\n[bold]Patterns ({len(config['patterns'])}):[/bold]")
                for i, pattern in enumerate(config['patterns'][:5], 1):
                    self.console.print(f"  {i}. {pattern}")
                if len(config['patterns']) > 5:
                    self.console.print(f"  [dim]... and {len(config['patterns']) - 5} more patterns[/dim]")

            # Display tools
            if config.get('tools'):
                self.console.print(f"\n[bold]Tools ({len(config['tools'])}):[/bold]")
                for i, tool in enumerate(config['tools'][:5], 1):
                    self.console.print(f"  {i}. {tool}")
                if len(config['tools']) > 5:
                    self.console.print(f"  [dim]... and {len(config['tools']) - 5} more tools[/dim]")

            # Display optimization strategy
            if config.get('optimization_strategy'):
                self.console.print(f"\n[cyan]Optimization:[/cyan] {config['optimization_strategy']}")

            self.console.print(f"\n[dim]Latency: {latency_ms}ms[/dim]")

            # Log composition
            if self.logger:
                self.logger.log_interaction(
                    command_type='compose',
                    query_text=use_case,
                    result_count=len(config.get('patterns', [])),
                    latency_ms=latency_ms,
                    session_context={
                        'agent_name': config['agent_name'],
                        'workflow': config['workflow'],
                        'patterns_count': len(config.get('patterns', [])),
                        'tools_count': len(config.get('tools', [])),
                        'optimization': config.get('optimization_strategy')
                    }
                )

        except Exception as e:
            self.console.print(f"[red]Error executing composition: {e}[/red]")
            import traceback
            self.console.print(f"[dim]{traceback.format_exc()}[/dim]")

    def do_generate(self, args):
        """
        Prompt generation from goal description (Week 5 tool integration).

        Usage:
            generate "<goal_description>"

        Examples:
            generate "chatbot for customer support"
            generate "data analysis assistant"
            generate "code review helper"

        Uses prompt_generator.py to find relevant capabilities and
        generate prompt from KG patterns.
        """
        if not args:
            self.console.print("[yellow]Usage: generate \"<goal_description>\"[/yellow]")
            return

        # Parse goal (handle quotes)
        import shlex
        try:
            parts = shlex.split(args)
            goal = parts[0] if parts else args
        except ValueError:
            goal = args.strip()

        # Display generating message
        self.console.print(f"[cyan]Generating prompt for:[/cyan] '{goal}'")

        # Execute generation with timing
        start_time = time.time()

        try:
            from repl.commands.ml_tools import execute_generate

            result = execute_generate(Path(self.config.db_path), goal, prompt_only=False)

            # Calculate latency
            latency_ms = int((time.time() - start_time) * 1000)

            if result.get('status') != 'success':
                self.console.print(f"[red]Generation failed: {result.get('error', 'Unknown error')}[/red]")
                return

            # Display prompt
            prompt = result['prompt']
            use_case_type = result.get('use_case_type', 'unknown')

            self.console.print(f"\n[bold green]✓ Prompt Generated[/bold green]")
            self.console.print(f"[cyan]Use Case Type:[/cyan] {use_case_type}")

            # Display prompt in panel
            from rich.panel import Panel
            self.console.print("\n" + "=" * 60)
            self.console.print(Panel(prompt, title="Generated Prompt", border_style="green"))
            self.console.print("=" * 60)

            # Display metadata
            if result.get('capabilities'):
                self.console.print(f"\n[bold]Capabilities Used ({len(result['capabilities'])}):[/bold]")
                for i, cap in enumerate(result['capabilities'][:3], 1):
                    self.console.print(f"  {i}. {cap['name']}")
                if len(result['capabilities']) > 3:
                    self.console.print(f"  [dim]... and {len(result['capabilities']) - 3} more[/dim]")

            if result.get('techniques'):
                self.console.print(f"\n[bold]Techniques Used ({len(result['techniques'])}):[/bold]")
                for i, tech in enumerate(result['techniques'][:3], 1):
                    self.console.print(f"  {i}. {tech['name']}")
                if len(result['techniques']) > 3:
                    self.console.print(f"  [dim]... and {len(result['techniques']) - 3} more[/dim]")

            self.console.print(f"\n[dim]Latency: {latency_ms}ms[/dim]")

            # Log generation
            if self.logger:
                self.logger.log_interaction(
                    command_type='generate',
                    query_text=goal,
                    result_count=len(prompt),  # Character count
                    latency_ms=latency_ms,
                    session_context={
                        'use_case_type': use_case_type,
                        'capabilities_count': len(result.get('capabilities', [])),
                        'techniques_count': len(result.get('techniques', [])),
                        'prompt_length': len(prompt)
                    }
                )

        except Exception as e:
            self.console.print(f"[red]Error executing generation: {e}[/red]")
            import traceback
            self.console.print(f"[dim]{traceback.format_exc()}[/dim]")

    def do_learn(self, args):
        """
        Toggle interaction learning.

        Usage:
            learn <on|off|status>

        Examples:
            learn on
            learn off
            learn status
        """
        if not args or args not in ['on', 'off', 'status']:
            self.console.print("[yellow]Usage: learn <on|off|status>[/yellow]")
            return

        if args == 'on':
            self.learning_enabled = True
            self.console.print("[green]✓[/green] Learning enabled")
        elif args == 'off':
            self.learning_enabled = False
            self.console.print("[yellow]✓[/yellow] Learning disabled")
        elif args == 'status':
            status = "enabled" if self.learning_enabled else "disabled"
            color = "green" if self.learning_enabled else "yellow"
            self.console.print(f"Command-history tracking: [{color}]{status}[/{color}]")
            if self.learning_enabled:
                self.console.print(f"Commands tracked: {len(self.command_history)}")

    def do_code(self, args):
        """
        Generate code using StarCoder2-3B with code_kg context (Day 2 feature).

        Usage:
            code <description>

        Examples:
            code how to parse JSON file
            code upload file with progress bar
            code create REST API endpoint

        Uses code_kg/ system with:
        - Hybrid NN query expansion
        - 7,183+ extracted entities as context
        - StarCoder2-3B for generation (CPU-only via llama.cpp)
        """
        if not args:
            self.console.print("[yellow]Usage: code <description>[/yellow]")
            self.console.print("[dim]Example: code how to parse JSON file[/dim]")
            return

        # Lazy-load StarCoder2 REPL
        if self.starcoder_repl is None:
            self.console.print("[cyan]Initializing StarCoder2 code generation...[/cyan]")

            try:
                # Import StarCoder2 REPL from code_kg
                code_kg_path = PROJECT_ROOT / "code_kg"
                sys.path.insert(0, str(code_kg_path))
                from starcoder2_repl import StarCoder2REPL

                # Check for StarCoder2 model
                model_path = Path.home() / "models" / "starcoder2-3b.gguf"
                if not model_path.exists():
                    # Try alternative path
                    model_path = Path.home() / "models" / "starcoder2-3b-q5_k_m.gguf"

                # Initialize with detected or None model path
                self.starcoder_repl = StarCoder2REPL(
                    kg_db=str(code_kg_path / "data" / "code_kg.db"),
                    model_path=str(model_path) if model_path.exists() else None,
                    llama_bin=None,  # Will auto-detect
                    hybrid_nn_path=None  # Will auto-detect
                )

                self.console.print("[green]✓[/green] StarCoder2 system loaded")

            except Exception as e:
                self.console.print(f"[red]Error loading StarCoder2 system: {e}[/red]")
                self.console.print("[yellow]Code generation unavailable[/yellow]")
                return

        # Execute query
        self.console.print(f"[cyan]Generating code for:[/cyan] '{args}'")
        start_time = time.time()

        try:
            # Use StarCoder2 REPL's query method
            response = self.starcoder_repl.query(args, verbose=False)

            latency_ms = int((time.time() - start_time) * 1000)

            # Display response
            self.console.print()
            self.console.print(response)
            self.console.print()
            self.console.print(f"[dim]Latency: {latency_ms}ms[/dim]")

            # Log code generation
            if self.logger:
                self.logger.log_interaction(
                    command_type='code',
                    query_text=args,
                    result_count=len(response),
                    latency_ms=latency_ms
                )

        except Exception as e:
            self.console.print(f"[red]Error generating code: {e}[/red]")
            import traceback
            self.console.print(f"[dim]{traceback.format_exc()}[/dim]")

    def do_predict(self, args):
        """
        Predict next likely nodes using hybrid multi-level fallback (Week 7 tool).

        Usage:
            predict [<node_name_or_id>] [--top N]

        Examples:
            predict
            predict "Prompt Caching"
            predict prompt_caching --top 10

        Flags:
            --top N    Number of predictions to return (default: 5)

        Uses hybrid_predictor.py with 4-level fallback strategy:
        - Level 1: Markov (personalized history)
        - Level 2: Global patterns (aggregate behavior)
        - Level 3: Semantic similarity (content-based)
        - Level 4: Graph structure (topology-based)
        """
        # Parse arguments
        parsed = self._parse_args(args)
        node_id = parsed.get('term', '')
        top_k = int(parsed.get('top', 5))

        # If no node specified, use current perceptual node if available
        if not node_id and self.perceptual_reasoner and self.perceptual_reasoner.current_node:
            node_id = self.perceptual_reasoner.current_node
            self.console.print(f"[dim]Using current node from perceptual reasoner[/dim]")

        if not node_id:
            self.console.print("[yellow]Usage: predict <node_name_or_id>[/yellow]")
            self.console.print("[dim]Or use 'focus' first to set current node[/dim]")
            return

        # Display predicting message
        self.console.print(f"[cyan]Predicting from:[/cyan] '{node_id}'")

        # Execute prediction with timing
        start_time = time.time()

        try:
            from repl.commands.ml_tools import execute_predict

            result = execute_predict(Path(self.config.db_path), node_id, top_k=top_k, history_db_path=Path(self._interaction_db_path))

            # Calculate latency
            latency_ms = int((time.time() - start_time) * 1000)

            if not result.get('success'):
                self.console.print(f"[red]Prediction failed[/red]")
                return

            predictions = result['predictions']
            stats = result['stats']
            level = result.get('level', 1)
            source = result.get('source', 'markov')
            source_description = result.get('source_description', 'Unknown source')

            # Display prediction level used
            level_colors = {1: 'green', 2: 'cyan', 3: 'yellow', 4: 'magenta'}
            level_color = level_colors.get(level, 'white')

            self.console.print(f"\n[bold {level_color}]Prediction Level {level}:[/bold {level_color}] {source_description}")

            # Display predictions
            if predictions:
                self.console.print(f"\n[bold green]✓ Predictions ({len(predictions)}):[/bold green]")

                table = Table()
                table.add_column("Rank", style="magenta", width=6)
                table.add_column("Node", style="green", width=30)
                table.add_column("Probability", style="cyan", justify="right", width=12)
                table.add_column("Count", style="yellow", justify="right", width=8)
                table.add_column("Confidence", style="blue", width=10)

                for i, pred in enumerate(predictions, 1):
                    prob_str = f"{pred['probability'] * 100:.1f}%"
                    table.add_row(
                        str(i),
                        pred['node'][:27] + "..." if len(pred['node']) > 30 else pred['node'],
                        prob_str,
                        str(pred['count']) + "×",
                        pred['confidence']
                    )

                self.console.print(table)
            else:
                self.console.print(f"\n[yellow]No predictions available for this node[/yellow]")
                self.console.print(f"[dim]All fallback levels tried (Level 1-4), node may be isolated[/dim]")

            # Show coverage info
            self.console.print(f"\n[dim]Coverage: L1={stats['level1_percentage']:.1f}% | L2={stats['level2_percentage']:.1f}% | L3={stats['level3_percentage']:.1f}% | L4={stats['level4_percentage']:.1f}%[/dim]")
            self.console.print(f"[dim]Latency: {latency_ms}ms[/dim]")

            # Log prediction
            if self.logger:
                self.logger.log_interaction(
                    command_type='predict',
                    query_text=node_id,
                    result_count=len(predictions),
                    latency_ms=latency_ms,
                    session_context={
                        'top_k': top_k,
                        'coverage': stats,
                        'predictions_count': len(predictions)
                    }
                )

        except Exception as e:
            self.console.print(f"[red]Error executing prediction: {e}[/red]")
            import traceback
            self.console.print(f"[dim]{traceback.format_exc()}[/dim]")
