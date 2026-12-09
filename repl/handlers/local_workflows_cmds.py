"""REPL command mixin exposing the 7 productive local GGUF workflows.

Commands (all strictly read-only on source KGs, writing outputs only under `state_dir/`):
- `viz_gen`        : NL -> validated VizSpec -> 2D AntV G6 / 3D Three.js / Mermaid / DOT / SVG / HTML Dashboard
- `kg_build`       : Docs / Repo -> Pass-1 extraction + Pass-2 bridges -> clean SQLite KG in `state_dir/built_kgs/`
- `bridge_kgs`     : Cross-KG bridge discovery & conflict report (`qwen25-1m` / deterministic) -> `state_dir/proposals/`
- `search_all`     : 65-KG smart meta-router (`qwen35-router`) + federated retrieval + `lfm25-8b` RAG synthesis
- `enrich_kg`      : Draft neighbor-grounded missing node descriptions (`lfm25-8b`) -> `state_dir/proposals/`
- `distill_memory` : Distill session logs into reusable insights (`gemma4-e4b`) -> optional `state_dir/memory.db`
"""
from __future__ import annotations

import json
from pathlib import Path
import shlex

from rich.markdown import Markdown
from rich.panel import Panel
from rich.table import Table


class LocalWorkflowsCommandsMixin:
    """Productive local GGUF workflows with deterministic offline fallbacks."""

    def _resolve_kg_arg(self, name_or_path: str) -> Path:
        cand = Path(name_or_path).expanduser()
        if cand.is_file():
            return cand.resolve()
        kg_dir = self._get_kg_directory()
        for trial in (kg_dir / name_or_path, kg_dir / f"{name_or_path}.db"):
            if trial.is_file():
                return trial.resolve()
        built = Path(self.config.state_dir) / "built_kgs" / (name_or_path if name_or_path.endswith(".db") else f"{name_or_path}.db")
        if built.is_file():
            return built.resolve()
        raise FileNotFoundError(f"KG database not found: {name_or_path}")

    def do_viz_gen(self, args):
        """
        Generate AI-compiled offline graph visualizations in 6 formats (`qwen35-router` + deterministic renderers).

        Usage:
            viz_gen ["<prompt>"] [--mode 2d|3d|mermaid|dot|svg|dashboard] [--center <node>] [--max N] [--offline]

        Examples:
            viz_gen "show caching and cost optimization hubs as an interactive dashboard"
            viz_gen --mode mermaid --max 25
            viz_gen --mode svg --center prompt_caching --offline
            viz_gen --mode 3d --center caching --max 100
        """
        from node_ai.workflows.viz_generator import generate_visualization

        try:
            parts = shlex.split(args) if args.strip() else []
        except ValueError:
            parts = args.strip().split()

        mode, center, max_nodes, offline = None, None, None, False
        prompt_tokens = []
        i = 0
        while i < len(parts):
            tok = parts[i]
            if tok == "--mode" and i + 1 < len(parts):
                mode = parts[i + 1].lower()
                i += 2
            elif tok == "--center" and i + 1 < len(parts):
                center = parts[i + 1]
                i += 2
            elif tok == "--max" and i + 1 < len(parts):
                try:
                    max_nodes = int(parts[i + 1])
                except ValueError:
                    pass
                i += 2
            elif tok == "--offline":
                offline = True
                i += 1
            else:
                prompt_tokens.append(tok)
                i += 1

        prompt = " ".join(prompt_tokens).strip()
        try:
            res = generate_visualization(
                self.config.db_path,
                prompt,
                state_root=self.config.state_dir,
                router=getattr(self, "local_router", None),
                offline=offline,
                mode_override=mode,
                center_override=center,
                max_nodes_override=max_nodes,
            )
            self.console.print(
                f"[green]✓[/green] Generated [bold]{res['mode'].upper()}[/bold] visualization "
                f"({res['nodes']} nodes, {res['edges']} edges, compiler={res['compiler']})"
            )
            self.console.print(f"  [cyan]File:[/cyan] {res['path']}")
            if res["mode"] == "mermaid":
                preview = Path(res["path"]).read_text(encoding="utf-8")
                self.console.print(Panel(preview[:1200], title="Mermaid Preview", border_style="cyan"))
        except Exception as exc:
            self.console.print(f"[red]viz_gen failed: {exc}[/red]")

    def do_kg_build(self, args):
        """
        Build a clean SQLite KG from a Markdown/Python/JSON file or folder (`qwen35-router` + `qwen25-1m` or `--offline`).

        Writes strictly to `state_dir/built_kgs/<name>.db` (never mutates existing KGs).

        Usage:
            kg_build <source_path> [--name <kg_name>] [--offline]

        Examples:
            kg_build docs/reports --name reports-kg --offline
            kg_build repl/assistants --name assistants-kg
        """
        from node_ai.workflows.kg_builder import build_kg_from_source

        try:
            parts = shlex.split(args) if args.strip() else []
        except ValueError:
            parts = args.strip().split()

        if not parts:
            self.console.print("[yellow]Usage: kg_build <source_path> [--name <kg_name>] [--offline][/yellow]")
            return

        source_path = None
        kg_name = None
        offline = False
        max_files = 500
        preset = "generic"
        all_stacks = False
        i = 0
        while i < len(parts):
            tok = parts[i]
            if tok == "--name" and i + 1 < len(parts):
                kg_name = parts[i + 1]
                i += 2
            elif tok == "--max-files" and i + 1 < len(parts):
                try:
                    max_files = max(1, min(int(parts[i + 1]), 2000))
                except ValueError:
                    pass
                i += 2
            elif tok == "--preset" and i + 1 < len(parts):
                preset = parts[i + 1].strip().lower()
                i += 2
            elif tok == "--all-stacks":
                all_stacks = True
                i += 1
            elif tok == "--offline":
                offline = True
                i += 1
            elif source_path is None:
                source_path = tok
                i += 1
            else:
                i += 1

        if not source_path:
            self.console.print("[yellow]Please specify a source file or directory.[/yellow]")
            return
        if not kg_name:
            kg_name = "frontend_design_kg" if preset == "frontend-design" else (Path(source_path).stem or "custom_kg")

        try:
            if preset == "frontend-design":
                from node_ai.workflows.frontend_kg_builder import build_frontend_design_kg
                res = build_frontend_design_kg(
                    source_path,
                    kg_name=kg_name,
                    state_root=self.config.state_dir,
                    include_all_stacks=all_stacks,
                )
            else:
                res = build_kg_from_source(
                    source_path,
                    kg_name,
                    state_root=self.config.state_dir,
                    router=getattr(self, "local_router", None),
                    offline=offline,
                    max_files=max_files,
                )
            self.console.print(
                f"[green]✓[/green] Built KG [bold]{res['kg_name']}.db[/bold] "
                f"({res['nodes']} nodes, {res['edges']} edges from {res['files_processed']} files)"
            )
            self.console.print(f"  [dim]Pass1={res['pass1_mode']} | Pass2={res['pass2_mode']}[/dim]")
            self.console.print(f"  [cyan]Path:[/cyan] {res['db_path']}")
            if res.get("dashboard_path"):
                self.console.print(f"  [cyan]Dashboard:[/cyan] {res['dashboard_path']}")
            self.console.print(f"  [dim]Tip: run `use {res['db_path']}` to inspect it immediately.[/dim]")
        except Exception as exc:
            self.console.print(f"[red]kg_build failed: {exc}[/red]")

    def do_bridge_kgs(self, args):
        """
        Discover cross-KG bridge edges & conflicts between two KGs (`qwen25-1m` or deterministic `--offline`).

        Writes reviewable proposals strictly to `state_dir/proposals/`.

        Usage:
            bridge_kgs <kg_a> <kg_b> [--offline] [--max N]

        Examples:
            bridge_kgs unified-kg.db code_kg.db --offline
            bridge_kgs claude-api-kg.db unified-master.db
        """
        from node_ai.workflows.cross_kg_auditor import discover_cross_kg_bridges

        try:
            parts = shlex.split(args) if args.strip() else []
        except ValueError:
            parts = args.strip().split()

        offline = "--offline" in parts
        max_props = 20
        positional = []
        i = 0
        while i < len(parts):
            tok = parts[i]
            if tok == "--offline":
                i += 1
            elif tok == "--max" and i + 1 < len(parts):
                try:
                    max_props = max(1, min(int(parts[i + 1]), 50))
                except ValueError:
                    pass
                i += 2
            else:
                positional.append(tok)
                i += 1

        if len(positional) < 2:
            self.console.print("[yellow]Usage: bridge_kgs <kg_a> <kg_b> [--offline] [--max N][/yellow]")
            return

        try:
            path_a = self._resolve_kg_arg(positional[0])
            path_b = self._resolve_kg_arg(positional[1])
            report = discover_cross_kg_bridges(
                path_a,
                path_b,
                state_root=self.config.state_dir,
                router=getattr(self, "local_router", None),
                offline=offline,
                max_proposals=max_props,
            )
            table = Table(
                title=f"Cross-KG Bridge Proposals ({report['kg_a']} <-> {report['kg_b']}, via {report['synthesizer']})"
            )
            table.add_column("From", style="cyan")
            table.add_column("Relation", style="magenta")
            table.add_column("To", style="green")
            table.add_column("Score", justify="right")
            table.add_column("Rationale", style="white")
            for p in report["proposals"][:15]:
                table.add_row(p["from_name"][:26], p["relation"], p["to_name"][:26], f"{p['score']:.2f}", p["rationale"][:60])
            self.console.print(table)
            self.console.print(f"[green]✓[/green] Saved {report['proposal_count']} proposals → {report['proposal_path']}")
        except Exception as exc:
            self.console.print(f"[red]bridge_kgs failed: {exc}[/red]")

    def do_search_all(self, args):
        """
        Search across all KGs in NLKE_KG_ROOT (`qwen35-router` dispatcher + federated RAG via `lfm25-8b`).

        Usage:
            search_all <query> [--top-kgs N] [--limit N] [--no-llm]

        Examples:
            search_all prompt caching --no-llm
            search_all how do I optimize agent batching? --top-kgs 4
        """
        from node_ai.workflows.multi_kg_search import search_all_kgs

        raw = args.strip()
        if not raw:
            self.console.print("[yellow]Usage: search_all <query> [--top-kgs N] [--limit N] [--no-llm][/yellow]")
            return

        tokens = raw.split()
        top_kgs, limit, no_llm = 3, 10, False
        q_tokens = []
        i = 0
        while i < len(tokens):
            tok = tokens[i]
            if tok == "--top-kgs" and i + 1 < len(tokens):
                try:
                    top_kgs = int(tokens[i + 1])
                except ValueError:
                    pass
                i += 2
            elif tok == "--limit" and i + 1 < len(tokens):
                try:
                    limit = int(tokens[i + 1])
                except ValueError:
                    pass
                i += 2
            elif tok == "--no-llm":
                no_llm = True
                i += 1
            else:
                q_tokens.append(tok)
                i += 1

        query = " ".join(q_tokens).strip()
        try:
            res = search_all_kgs(
                query,
                self._get_kg_directory(),
                state_root=self.config.state_dir,
                top_kgs=top_kgs,
                limit=limit,
                router=getattr(self, "local_router", None),
                no_llm=no_llm,
            )
            self.console.print(
                f"[cyan]Searched {len(res['selected_kgs'])}/{res.get('catalog_size', 0)} KGs[/cyan] "
                f"({', '.join(res['selected_kgs'])}) [dim]dispatcher={res['dispatcher']}[/dim]"
            )
            table = Table(title=f"Federated Multi-KG Results ({len(res['hits'])})")
            table.add_column("KG", style="magenta")
            table.add_column("Node", style="cyan")
            table.add_column("Score", justify="right")
            table.add_column("Excerpt", style="white")
            for h in res["hits"]:
                table.add_row(h["source_kg"], f"{h['name']} [{h['id']}]", f"{h.get('score', 0.0):.2f}", (h.get("description") or "")[:80])
            self.console.print(table)
            if res.get("answer"):
                self.console.print(f"\n[bold green]Local RAG ({res.get('synthesizer')}):[/bold green]")
                self.console.print(Markdown(res["answer"]))
        except Exception as exc:
            self.console.print(f"[red]search_all failed: {exc}[/red]")

    def do_enrich_kg(self, args):
        """
        Draft neighbor-grounded descriptions for under-documented nodes (`lfm25-8b` or `--offline`).

        Writes reviewable proposals strictly to `state_dir/proposals/` (source KG stays read-only).

        Usage:
            enrich_kg [--limit N] [--offline]
        """
        from node_ai.workflows.kg_enrichment import draft_missing_descriptions

        parts = args.strip().split()
        offline = "--offline" in parts
        limit = 15
        if "--limit" in parts:
            idx = parts.index("--limit")
            if idx + 1 < len(parts):
                try:
                    limit = int(parts[idx + 1])
                except ValueError:
                    pass
        try:
            report = draft_missing_descriptions(
                self.config.db_path,
                state_root=self.config.state_dir,
                limit=limit,
                router=getattr(self, "local_router", None),
                offline=offline,
            )
            self.console.print(
                f"[green]✓[/green] Drafted {report['proposal_count']} description proposals "
                f"(generator={report['generator']}) → {report['proposal_path']}"
            )
            for p in report["proposals"][:5]:
                self.console.print(f"  [cyan]{p['name']}[/cyan]: {p['proposed_description']}")
        except Exception as exc:
            self.console.print(f"[red]enrich_kg failed: {exc}[/red]")

    def do_distill_memory(self, args):
        """
        Distill recent REPL interaction logs into reusable insights (`gemma4-e4b` or `--offline`).

        Usage:
            distill_memory [--save] [--offline]
        """
        from node_ai.workflows.kg_enrichment import distill_session_memory

        parts = args.strip().split()
        save = "--save" in parts
        offline = "--offline" in parts
        try:
            res = distill_session_memory(
                state_root=self.config.state_dir,
                router=getattr(self, "local_router", None),
                offline=offline,
                save=save,
            )
            self.console.print(
                f"[cyan]Inspected {res['events_inspected']} logged interaction(s)[/cyan] "
                f"[dim](distiller={res['distiller']})[/dim]"
            )
            for ins in res["insights"]:
                self.console.print(f"  [green]• {ins['key']}[/green]: {ins['value']}")
            if res["saved"]:
                self.console.print(f"[green]✓[/green] Saved {len(res['saved_ids'])} entries into state_dir/memory.db (IDs: {res['saved_ids']})")
            elif res["insights"]:
                self.console.print("[dim]Pass `--save` to persist these insights into state_dir/memory.db.[/dim]")
        except Exception as exc:
            self.console.print(f"[red]distill_memory failed: {exc}[/red]")
