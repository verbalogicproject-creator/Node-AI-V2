"""KG-context-injected AI chat, ask, codegen, model selection, streaming, and usage stats."""
from pathlib import Path

from rich.live import Live
from rich.markdown import Markdown
from rich.table import Table

from repl.assistants.local_assistant import LOCAL_MODEL_ALIASES
from repl.assistants.openai_assistant import OPENAI_MODEL_ALIASES, VALID_REASONING_EFFORTS
from repl.utils.kg_retriever import format_kg_context_for_llm, retrieve_ranked_kg_hits


class AICommandsMixin:
    """KG-context-injected AI chat, ask, codegen, model selection, and usage stats."""

    def _active_llm(self):
        """Return the currently active primary LLM assistant (defaults to OpenAI GPT-6-Luna)."""
        return getattr(self, "llm", None) or getattr(self, "openai", None) or self.haiku

    def _llm_label(self, assistant=None) -> str:
        llm = assistant or self._active_llm()
        return getattr(llm, "display_name", getattr(llm, "MODEL", "LLM"))

    def _retrieve_ranked_kg_hits(self, query: str, limit: int = 10):
        """Tiered read-only KG retrieval (MinerRetriever RRF -> isolated TF-IDF -> ranked BM25+degree -> LIKE)."""
        return retrieve_ranked_kg_hits(
            self.db_conn, self.config.db_path, self.config.state_dir, query, limit=limit
        )

    def _get_kg_context_for_llm(self, query: str, max_nodes: int = 10) -> str:
        """Bounded cited source data; context never grants tool authority."""
        return format_kg_context_for_llm(
            self.db_conn, self.config.db_path, self.config.state_dir, query, max_nodes=max_nodes
        )

    def _chat_and_render(self, llm, prompt: str, kg_context: str, *, mode: str = "chat", header: str = "") -> str:
        """Render LLM response with optional live SSE streaming in TTY sessions."""
        use_stream = self.console.is_terminal and bool(getattr(self, "stream_responses", False)) and callable(getattr(llm, "chat_stream", None))
        if header:
            self.console.print(header)
        if use_stream:
            collected = []
            with Live(Markdown("_Thinking..._"), console=self.console, refresh_per_second=12) as live:
                for chunk in llm.chat_stream(prompt, kg_context, mode=mode):
                    collected.append(chunk)
                    live.update(Markdown("".join(collected)))
            self.console.print()
            return "".join(collected)
        response = llm.chat(prompt, kg_context, mode=mode)
        self.console.print(Markdown(response))
        self.console.print()
        return response

    def _get_kg_context_for_haiku(self, query: str, max_nodes: int = 10) -> str:
        """Backward-compatible alias for _get_kg_context_for_llm."""
        return self._get_kg_context_for_llm(query, max_nodes=max_nodes)

    def do_chat(self, args):
        """
        Enter interactive chat mode with the active LLM (default: GPT-6-Luna at medium effort).

        Usage:
            chat                 Enter chat mode
            chat clear           Clear conversation history
            chat stats           Show token usage stats

        In chat mode:
            - Type your questions naturally
            - The assistant references KG data in responses
            - Type 'exit' or 'quit' to leave chat mode
        """
        llm = self._active_llm()
        label = self._llm_label(llm)

        if not llm._ensure_initialized():
            self.console.print(f"[red]{label} is unavailable; run --doctor or 'auth' to check credentials.[/red]")
            return

        if args.strip() == "clear":
            llm.clear_history()
            self.console.print("[green]✓[/green] Conversation history cleared")
            return

        if args.strip() == "stats":
            self._print_llm_stats(llm)
            return

        self.console.print(f"\n[bold cyan]🤖 {label} Chat Mode[/bold cyan]")
        self.console.print("[dim]Type your questions. Use 'exit' to return to REPL.[/dim]")
        self.console.print(f"[dim]{label} will reference KG data in responses.[/dim]\n")

        self.chat_mode = True

        while self.chat_mode:
            try:
                user_input = self.session.prompt("You: ").strip()

                if not user_input:
                    continue

                if user_input.lower() in ["exit", "quit", "q"]:
                    self.chat_mode = False
                    self.console.print("[dim]Exiting chat mode[/dim]")
                    break

                self.console.print("[dim]Searching KG...[/dim]", end="\r")
                kg_context = self._get_kg_context_for_llm(user_input)

                self._chat_and_render(
                    llm, user_input, kg_context, mode="chat",
                    header=f"\n[bold green]{label}:[/bold green]",
                )

            except KeyboardInterrupt:
                self.chat_mode = False
                self.console.print("\n[dim]Chat interrupted[/dim]")
                break
            except EOFError:
                self.chat_mode = False
                break

    def do_ask(self, args):
        """
        Ask the active LLM (default: GPT-6-Luna at medium effort) a one-off question with KG context.

        Usage:
            ask <question>
            ask --agentic <question>    Use OpenAI Responses API + read-only KG tools for multi-hop reasoning
            ask what is context caching?
        """
        raw = args.strip()
        if not raw:
            self.console.print("[yellow]Usage: ask [--agentic] <question>[/yellow]")
            return

        agentic = False
        if raw.startswith("--agentic "):
            agentic = True
            question = raw[len("--agentic "):].strip()
        else:
            question = raw

        if not question:
            self.console.print("[yellow]Usage: ask [--agentic] <question>[/yellow]")
            return

        llm = self._active_llm()
        label = self._llm_label(llm)

        if not llm._ensure_initialized():
            self.console.print(f"[red]{label} is unavailable; run --doctor or 'auth' to check credentials.[/red]")
            return

        self.console.print(f"\n[bold cyan]Q: {question}[/bold cyan]\n")

        if agentic and callable(getattr(llm, "chat_agentic", None)):
            self.console.print(f"[dim]🤖 Running Responses API agentic KG exploration with {label}...[/dim]")
            response = llm.chat_agentic(question, self.db_conn, self.config.db_path)
            self.console.print(Markdown(response))
            self.console.print()
            return

        self.console.print("[dim]🔍 Searching KG...[/dim]")
        kg_context = self._get_kg_context_for_llm(question)
        if kg_context:
            self.console.print(f"[dim]Found relevant context ({len(kg_context)} chars)[/dim]")
        self.console.print(f"[dim]🤖 Asking {label}...[/dim]")

        old_history = llm.conversation_history
        llm.conversation_history = []
        try:
            self._chat_and_render(llm, question, kg_context, mode="chat")
        finally:
            llm.conversation_history = old_history

    def do_codegen(self, args):
        """
        Generate code using the active LLM (default: GPT-6-Luna at medium effort) with KG patterns.

        Usage:
            codegen <description>
            codegen python script for batch API calls
            codegen javascript three.js visualization
            codegen implementation of context caching
        """
        if not args.strip():
            self.console.print("[yellow]Usage: codegen <description>[/yellow]")
            return

        llm = self._active_llm()
        label = self._llm_label(llm)

        if not llm._ensure_initialized():
            self.console.print(f"[red]{label} is unavailable; run --doctor or 'auth' to check credentials.[/red]")
            return

        description = args.strip()

        self.console.print("[dim]🔍 Searching KG for relevant patterns...[/dim]")
        kg_context = self._get_kg_context_for_llm(description)

        code_prompt = f"""Generate code for: {description}

Requirements:
- Clean, production-ready code
- Include docstrings and comments
- Reference any relevant patterns from the KG context
- Provide usage examples

Output the code in a markdown code block with the appropriate language tag."""

        self.console.print(f"[dim]🤖 Generating code with {label}...[/dim]")
        response = llm.chat(code_prompt, kg_context, mode="code")

        self.console.print(f"\n[bold cyan]Code Generation: {description}[/bold cyan]\n")
        self.console.print(Markdown(response))
        self.console.print()

    def _print_llm_stats(self, llm):
        stats = llm.get_usage_stats()
        label = self._llm_label(llm)

        self.console.print(f"\n[bold cyan]{label} Session Statistics[/bold cyan]")

        table = Table(show_header=False, box=None)
        table.add_column("Metric", style="cyan")
        table.add_column("Value", style="white")

        table.add_row("Provider", str(stats.get("provider", getattr(llm, "PROVIDER", "unknown"))))
        table.add_row("Model", str(stats.get("model", getattr(llm, "MODEL", "unknown"))))
        if "reasoning_effort" in stats:
            table.add_row("Reasoning Effort", str(stats["reasoning_effort"]))
        table.add_row("API Available", "[green]Yes[/green]" if llm.api_available else "[red]No[/red]")
        table.add_row("Conversation Turns", str(stats["turns"]))
        table.add_row("Input Tokens", f"{stats['input_tokens']:,}")
        table.add_row("Output Tokens", f"{stats['output_tokens']:,}")
        if "reasoning_tokens" in stats:
            table.add_row("Reasoning Tokens", f"{stats['reasoning_tokens']:,}")
        table.add_row("Total Tokens", f"{stats['total_tokens']:,}")
        cost = stats["estimated_cost_usd"]
        table.add_row(
            "Estimated Cost",
            f"${cost:.4f} (explicit token rates)" if cost is not None else "Unavailable (rates not configured)",
        )
        table.add_row("Live Verified This Session", str(stats["live_verified"]))

        self.console.print(table)

        if stats["turns"] > 0:
            avg_per_turn = stats["total_tokens"] / stats["turns"]
            self.console.print(f"\n[dim]Average: {avg_per_turn:.0f} tokens/turn[/dim]")

    def do_ai_stats(self, args):
        """
        Show active LLM (default: GPT-6-Luna) usage statistics for this session.

        Usage:
            ai_stats
        """
        self._print_llm_stats(self._active_llm())

    def do_haiku_stats(self, args):
        """
        Show active LLM session statistics (compatibility alias for ai_stats).

        Usage:
            haiku_stats
        """
        self._print_llm_stats(self._active_llm())

    def do_model(self, args):
        """
        Select AI model and reasoning effort.

        Usage:
            model                       - Show current models & active provider
            model openai <name>         - Switch OpenAI model and set as primary
            model effort <level>        - Set GPT-6-Luna reasoning effort
            model claude <name>         - Switch Claude model and set as primary
            model gemini <name>         - Switch Gemini model (collab reviewer)

        OpenAI Models (PRIMARY DEFAULT):
            luna / gpt-6-luna   - GPT-6 Luna (default, medium reasoning effort)
            astra / gpt-6-astra - GPT-6 Astra (flagship reasoning)
            terra               - GPT-5.6 Terra
            sol                 - GPT-5.6 Sol

        Reasoning Effort Levels:
            none, minimal, low, medium (default), high, xhigh, max

        Claude Models (optional fallback):
            haiku, sonnet, opus

        Gemini Models:
            2.5-flash, 2.5-pro, 3-flash, 3-pro
        """
        CLAUDE_MODELS = {
            "haiku": "claude-haiku-4-5-20251001",
            "sonnet": "claude-sonnet-4-20250514",
            "opus": "claude-opus-4-5-20251101",
        }

        GEMINI_MODELS = {
            "gemini3-pro": "gemini-3-pro-preview",
            "gemini3-flash": "gemini-3-flash-preview",
            "gemini25-pro": "gemini-2.5-pro",
            "gemini25-flash": "gemini-2.5-flash",
            "gemini2-flash": "gemini-2.0-flash",
            "2.5-flash": "gemini-2.5-flash",
            "2.5-pro": "gemini-2.5-pro",
            "3-flash": "gemini-3-flash-preview",
            "3-pro": "gemini-3-pro-preview",
        }

        raw_args = args.strip()
        lower_args = raw_args.lower()
        active = self._active_llm()

        if not raw_args:
            table = Table(title="Current AI Models", show_header=True)
            table.add_column("Provider", style="cyan")
            table.add_column("Role", style="yellow")
            table.add_column("Model", style="green")
            table.add_column("Details", style="dim")

            if hasattr(self, "openai"):
                role = "primary (active)" if active is self.openai else "available"
                api_mode = getattr(self.openai, "api_mode", "chat")
                table.add_row(
                    "OpenAI",
                    role,
                    self.openai.MODEL,
                    f"reasoning_effort={self.openai.reasoning_effort}, api={api_mode}",
                )

            if hasattr(self, "local_llm"):
                local_role = "primary (active)" if active is self.local_llm else "local-gguf"
                table.add_row("Local (GGUF)", local_role, self.local_llm.MODEL, self.local_llm.endpoint)

            if hasattr(self, "nvidia"):
                nv_role = "primary (active)" if active is self.nvidia else "remote-stdlib"
                table.add_row("NVIDIA NIM", nv_role, self.nvidia.MODEL, "NVIDIA_API_KEY")

            if hasattr(self, "openrouter"):
                or_role = "primary (active)" if active is self.openrouter else "remote-stdlib"
                table.add_row("OpenRouter", or_role, self.openrouter.MODEL, "OPENROUTER_API_KEY")

            current_claude = self.haiku.MODEL
            claude_name = next((n for n, mid in CLAUDE_MODELS.items() if mid == current_claude), current_claude)
            claude_role = "primary (active)" if active is self.haiku else "fallback"
            table.add_row("Claude", claude_role, claude_name, current_claude)

            if hasattr(self, "gemini"):
                current_gemini = self.gemini.current_model
                gemini_name = next((n for n, mid in GEMINI_MODELS.items() if mid == current_gemini), current_gemini)
                table.add_row("Gemini", "collab (stdlib)", gemini_name, current_gemini)

            self.console.print(table)
            stream_state = "on" if getattr(self, "stream_responses", False) else "off"
            self.console.print(
                f"\n[dim]Streaming: {stream_state} | Usage: model <openai|effort|local|nvidia|openrouter|claude|gemini|api|stream> <value>[/dim]"
            )
            return

        parts = raw_args.split()
        if len(parts) == 1:
            from node_ai.model_resolver import apply_model_selection
            switched = apply_model_selection(self, parts[0], persist=True)
            if switched is not None:
                prov, new_model = switched
                self.console.print(f"[green]✓ Active model switched to {prov}:{new_model}[/green] [dim](persisted)[/dim]")
                return
            self.console.print("[red]Usage: model <alias>  OR  model <openai|effort|local|nvidia|openrouter|claude|gemini> <value>[/red]")
            self.console.print("[dim]Aliases: luna, terra, sol, astra, kimi, nemotron-ultra, nemotron-super, minimax, llama31-8b-q4, minicpm5-15b[/dim]")
            return

        provider = parts[0].lower()
        value = parts[1]
        value_lower = value.lower()

        if provider == "effort":
            if not hasattr(self, "openai"):
                self.console.print("[red]OpenAI assistant not initialized[/red]")
                return
            try:
                old_effort = self.openai.reasoning_effort
                new_effort = self.openai.set_reasoning_effort(value_lower)
                self.console.print(f"[green]OpenAI reasoning effort set to: {new_effort}[/green]")
                self.console.print(f"[dim]{self.openai.MODEL}: {old_effort} → {new_effort}[/dim]")
            except ValueError as exc:
                self.console.print(f"[red]{exc}[/red]")
                self.console.print(f"Available: {', '.join(VALID_REASONING_EFFORTS)}")
            return

        if provider == "openai":
            if not hasattr(self, "openai"):
                self.console.print("[red]OpenAI assistant not initialized[/red]")
                return
            old_model = self.openai.MODEL
            new_model = self.openai.set_model(value)
            self.llm = self.openai
            if hasattr(self, "multi_ai_planner") and self.multi_ai_planner is not None:
                self.multi_ai_planner.claude = self.llm
            from node_ai.model_resolver import persist_active_model
            persist_active_model(self, "openai", new_model)
            self.console.print(f"[green]Primary LLM set to OpenAI: {new_model} (effort={self.openai.reasoning_effort})[/green] [dim](persisted)[/dim]")
            if old_model != new_model:
                self.console.print(f"[dim]{old_model} → {new_model}[/dim]")
            return

        if provider == "claude":
            if value_lower not in CLAUDE_MODELS:
                self.console.print(f"[red]Unknown Claude model: {value}[/red]")
                self.console.print(f"Available: {', '.join(CLAUDE_MODELS.keys())}")
                return

            old_model = self.haiku.MODEL
            self.haiku.MODEL = CLAUDE_MODELS[value_lower]
            self.llm = self.haiku
            if hasattr(self, "multi_ai_planner") and self.multi_ai_planner is not None:
                self.multi_ai_planner.claude = self.llm
            from node_ai.model_resolver import persist_active_model
            persist_active_model(self, "claude", self.haiku.MODEL)
            self.console.print(f"[green]Primary LLM switched to Claude: {value_lower}[/green] [dim](persisted)[/dim]")
            self.console.print(f"[dim]{old_model} → {self.haiku.MODEL}[/dim]")

            if value_lower == "opus":
                self.console.print("[yellow]Note: Opus is significantly more expensive than Haiku/Luna[/yellow]")
            elif value_lower == "sonnet":
                self.console.print("[yellow]Note: Sonnet is more expensive than Haiku/Luna[/yellow]")
            return

        if provider == "gemini":
            if value_lower not in GEMINI_MODELS:
                self.console.print(f"[red]Unknown Gemini model: {value}[/red]")
                self.console.print(f"Available: {', '.join(GEMINI_MODELS.keys())}")
                return

            if not hasattr(self, "gemini"):
                self.console.print("[red]Gemini assistant not initialized[/red]")
                return

            old_model = self.gemini.current_model
            self.gemini.set_model(GEMINI_MODELS[value_lower])
            self.console.print(f"[green]Gemini model switched to: {value_lower}[/green]")
            self.console.print(f"[dim]{old_model} → {self.gemini.current_model}[/dim]")
            return

        if provider == "local":
            if not hasattr(self, "local_llm"):
                self.console.print("[red]Local assistant not initialized[/red]")
                return
            old_model = self.local_llm.MODEL
            new_model = self.local_llm.set_model(value)
            self.llm = self.local_llm
            if hasattr(self, "multi_ai_planner") and self.multi_ai_planner is not None:
                self.multi_ai_planner.claude = self.llm
            from node_ai.model_resolver import persist_active_model
            persist_active_model(self, "local", new_model)
            self.console.print(f"[green]Primary LLM switched to Local GGUF: {new_model} ({self.local_llm.endpoint})[/green] [dim](persisted)[/dim]")
            if value_lower in LOCAL_MODEL_ALIASES:
                self.console.print(f"[dim]{LOCAL_MODEL_ALIASES[value_lower]['role']}[/dim]")
            elif old_model != new_model:
                self.console.print(f"[dim]{old_model} → {new_model}[/dim]")
            return

        if provider in ("nvidia", "openrouter"):
            target_llm = getattr(self, provider, None)
            if target_llm is None:
                self.console.print(f"[red]{provider} assistant not initialized[/red]")
                return
            old_model = target_llm.MODEL
            new_model = target_llm.set_model(value)
            self.llm = target_llm
            if hasattr(self, "multi_ai_planner") and self.multi_ai_planner is not None:
                self.multi_ai_planner.claude = self.llm
            from node_ai.model_resolver import persist_active_model
            persist_active_model(self, provider, new_model)
            self.console.print(f"[green]Primary LLM switched to {target_llm.display_name}[/green] [dim](persisted)[/dim]")
            if old_model != new_model:
                self.console.print(f"[dim]{old_model} → {new_model}[/dim]")
            return

        if provider == "api":
            if value_lower not in ("chat", "responses"):
                self.console.print("[red]Usage: model api <chat|responses>[/red]")
                return
            if hasattr(self, "openai"):
                self.openai.api_mode = value_lower
                self.console.print(f"[green]OpenAI API mode set to: {value_lower}[/green]")
            return

        if provider == "stream":
            if value_lower not in ("on", "off"):
                self.console.print("[red]Usage: model stream <on|off>[/red]")
                return
            self.stream_responses = value_lower == "on"
            self.console.print(f"[green]Response streaming: {value_lower}[/green]")
            return

        self.console.print(f"[red]Unknown provider: {provider}[/red]")
        self.console.print("Available: openai, effort, local, nvidia, openrouter, claude, gemini, api, stream")
