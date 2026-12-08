"""REPL command mixin for governed workspace shortcuts, fail-closed router, and KG auditing.

Exposes:
- `router`   : Fail-closed natural-language command router (`node_ai/command_router.py`)
- `atlas`    : Shortcut to `workspace atlas ...`
- `codex`    : Shortcut to `workspace codex ...`
- `cascade`  : Shortcut to `run cascade` (interactive `cascade>` prompt)
- `audit_kg` : Whole-KG structural & semantic auditor (anomaly + community + LLM proposals)
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List

from rich.markdown import Markdown
from rich.panel import Panel
from rich.table import Table


class GovernanceCommandsMixin:
    """Governed router, workspace shortcuts (atlas/codex/cascade), and KG structural auditor."""

    def do_router(self, args):
        """
        Control the fail-closed natural-language command router (`node_ai/command_router.py`).

        Usage:
            router                  Show router status and enabled routes
            router on|off           Enable or disable smart NL routing in REPL fallback
            router routes           List all registered CLI routes and effect policies
            router route <text>     Dry-run deterministic + policy-validated routing for a phrase
        """
        from node_ai.command_router import build_command_registry, deterministic_shortcut

        raw = args.strip()
        parts = raw.split(None, 1)
        action = parts[0].lower() if parts else "status"
        rest = parts[1].strip() if len(parts) > 1 else ""

        if action == "status":
            enabled = getattr(self, "smart_router_enabled", False)
            registry = build_command_registry()
            routable = sum(1 for c in registry.commands if c.enabled)
            self.console.print(
                f"[cyan]Smart Command Router:[/cyan] "
                f"{'[green]ON[/green]' if enabled else '[yellow]OFF (deterministic shortcuts + regex NL active)[/yellow]'}"
            )
            self.console.print(
                f"[dim]Registered routes: {len(registry.commands)} total, {routable} model-routable, "
                f"{len(registry.commands) - routable} fail-closed disabled[/dim]"
            )
            return

        if action == "on":
            self.smart_router_enabled = True
            self.console.print("[green]✓[/green] Smart command router enabled (non-read-only proposals require approval).")
            return

        if action == "off":
            self.smart_router_enabled = False
            self.console.print("[yellow]✓[/yellow] Smart command router disabled (offline NL fallback active).")
            return

        if action == "routes":
            registry = build_command_registry()
            table = Table(title="Fail-Closed Command Router Registry")
            table.add_column("Route ID", style="cyan")
            table.add_column("Effect", style="yellow")
            table.add_column("Model-Routable", justify="center")
            table.add_column("Description", style="white")
            for cmd in registry.commands:
                table.add_row(
                    cmd.id,
                    cmd.effect,
                    "[green]yes[/green]" if cmd.enabled else "[red]no[/red]",
                    cmd.description,
                )
            self.console.print(table)
            return

        if action == "route" and rest:
            decision = deterministic_shortcut(rest)
            if decision is None:
                self.console.print(
                    "[yellow]No deterministic shortcut matched.[/yellow] "
                    "[dim]With 'router on' and a local/active model, this query routes via router-strict JSON Schema.[/dim]"
                )
                return
            self.console.print(Panel(json.dumps(decision.to_dict(), indent=2), title="Deterministic Route Proposal"))
            return

        self.console.print("[yellow]Usage: router [status | on | off | routes | route <text>][/yellow]")

    def do_atlas(self, args):
        """
        Inspect or query the freshness-checked Project Atlas (shortcut for `workspace atlas`).

        Usage:
            atlas                   Show Atlas status
            atlas check             Verify Atlas freshness
            atlas context --intent "<topic>" [--budget-tokens 1800]
        """
        sub = args.strip() or "status"
        self.do_workspace(f"atlas {sub}")

    def do_codex(self, args):
        """
        Query, inspect, or visualize the Codex knowledge database (shortcut for `workspace codex`).

        Usage:
            codex                           Show codex.db status
            codex query "<text>" [--limit N]
            codex ask "<question>"
            codex show <id>
            codex sources | conflicts | coverage | indexes
            codex visualize [--mode 2d|3d] [--scope overview|clusters|neighborhood] [--center <id>]
        """
        sub = args.strip() or "status"
        self.do_workspace(f"codex {sub}")

    def do_cascade(self, args):
        """
        Enter interactive `cascade>` expert-runner mode (shortcut for `run cascade`).

        Usage:
            cascade                 Enter interactive cascade> mode
            cascade experts         List registered expert cards
            cascade explain         Explain bound cascade stages without I/O
            cascade <question>      Run a one-shot query against the bound cascade
        """
        raw = args.strip()
        if not raw:
            self.do_run("cascade")
            return
        self._dispatch_cascade_mode_line(raw)

    def do_audit_kg(self, args):
        """
        Audit the active KG for structural anomalies, orphan nodes, and missing bridges.

        Usage:
            audit_kg                Run structural audit + LLM proposals (if LLM available)
            audit_kg --offline      Run deterministic structural audit only (zero network)
            audit_kg --json         Emit deterministic audit report as JSON
        """
        offline = "--offline" in args
        as_json = "--json" in args
        nodes = self.db_conn.execute(
            "SELECT CAST(id AS TEXT), CAST(name AS TEXT), CAST(type AS TEXT), CAST(description AS TEXT) FROM nodes"
        ).fetchall()
        edges = self.db_conn.execute(
            "SELECT CAST(from_node AS TEXT), CAST(to_node AS TEXT), CAST(type AS TEXT) FROM edges"
        ).fetchall()

        degree: Dict[str, int] = {n[0]: 0 for n in nodes}
        name_buckets: Dict[str, List[str]] = {}
        empty_desc = 0
        for nid, name, _ntype, desc in nodes:
            key = (name or "").strip().lower()
            if key:
                name_buckets.setdefault(key, []).append(nid)
            if not (desc or "").strip():
                empty_desc += 1
        dangling_edges = 0
        for src, dst, _etype in edges:
            if src in degree and dst in degree:
                degree[src] += 1
                degree[dst] += 1
            else:
                dangling_edges += 1

        orphans = [n[1] or n[0] for n in nodes if degree.get(n[0], 0) == 0]
        duplicates = {k: ids for k, ids in name_buckets.items() if len(ids) > 1}
        top_hubs = sorted(
            ((n[1] or n[0], degree.get(n[0], 0)) for n in nodes),
            key=lambda kv: -kv[1],
        )[:10]

        report = {
            "schema_version": "node-ai-kg-audit-v1",
            "db": Path(self.config.db_path).name,
            "node_count": len(nodes),
            "edge_count": len(edges),
            "orphan_count": len(orphans),
            "orphan_sample": orphans[:15],
            "empty_description_count": empty_desc,
            "dangling_edge_count": dangling_edges,
            "duplicate_name_groups": len(duplicates),
            "duplicate_name_sample": list(duplicates.keys())[:10],
            "top_hubs": [{"name": name, "degree": deg} for name, deg in top_hubs],
        }

        if as_json:
            self.console.print(json.dumps(report, indent=2))
            return

        table = Table(title=f"KG Structural Audit ({report['db']})")
        table.add_column("Metric", style="cyan")
        table.add_column("Value", style="white", justify="right")
        table.add_row("Total Nodes", f"{report['node_count']:,}")
        table.add_row("Total Edges", f"{report['edge_count']:,}")
        table.add_row("Orphan Nodes (degree 0)", f"{report['orphan_count']:,}")
        table.add_row("Empty Descriptions", f"{report['empty_description_count']:,}")
        table.add_row("Dangling Edges", f"{report['dangling_edge_count']:,}")
        table.add_row("Duplicate Node Names", f"{report['duplicate_name_groups']:,}")
        self.console.print(table)

        if offline:
            return

        llm = self._active_llm()
        label = self._llm_label(llm)
        if not llm._ensure_initialized():
            self.console.print(f"[dim]LLM ({label}) not configured; deterministic audit shown above.[/dim]")
            return

        prompt = (
            "Analyze this Knowledge Graph structural audit digest and propose:\n"
            "1. Top missing bridge relationships to connect orphans/clusters\n"
            "2. Duplicate or conflicting node definitions to merge/clarify\n"
            "3. Highest-priority enrichment actions\n\n"
            f"Audit Digest (JSON):\n{json.dumps(report, indent=2)}"
        )
        self.console.print(f"[dim]Requesting structured KG audit proposals from {label}...[/dim]")
        response = llm.chat(prompt, "", mode="chat")
        self.console.print(f"\n[bold green]{label} Audit Proposals:[/bold green]")
        self.console.print(Markdown(response))
        self.console.print()
