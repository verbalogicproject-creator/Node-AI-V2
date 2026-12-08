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
            audit_kg --full         Serialize entire KG for long-context audit (`qwen25-1m` / active LLM)
            audit_kg --offline      Run deterministic structural audit only (zero network)
            audit_kg --json         Emit deterministic audit report as JSON
        """
        offline = "--offline" in args
        as_json = "--json" in args
        full_mode = "--full" in args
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

        extra_full = ""
        llm = self._active_llm()
        if full_mode:
            from node_ai.workflows.cross_kg_auditor import serialize_kg_compact
            ser = serialize_kg_compact(self.config.db_path, max_nodes=1200)
            self.console.print(
                f"[dim]Whole-KG serialization: {ser['node_count']} nodes (~{ser['estimated_tokens']:,} tokens; "
                f"fits_64k={ser['fits_64k']}, fits_256k={ser['fits_256k']})[/dim]"
            )
            extra_full = f"\n\nFull Compact KG Dump:\n{ser['text'][:60000]}"
            router = getattr(self, "local_router", None)
            if router is not None and router.is_reachable():
                llm = router.for_role("long_ctx")

        label = self._llm_label(llm)
        if not llm._ensure_initialized():
            self.console.print(f"[dim]LLM ({label}) not configured; deterministic audit shown above.[/dim]")
            return

        prompt = (
            "Analyze this Knowledge Graph structural audit digest and propose:\n"
            "1. Top missing bridge relationships to connect orphans/clusters\n"
            "2. Duplicate or conflicting node definitions to merge/clarify\n"
            "3. Highest-priority enrichment actions\n\n"
            f"Audit Digest (JSON):\n{json.dumps(report, indent=2)}{extra_full}"
        )
        self.console.print(f"[dim]Requesting structured KG audit proposals from {label}...[/dim]")
        response = llm.chat(prompt, "", mode="chat")
        self.console.print(f"\n[bold green]{label} Audit Proposals:[/bold green]")
        self.console.print(Markdown(response))
        self.console.print()

    def do_memory(self, args):
        """
        Inspect, record, recall, or forget entries in isolated `state_dir/memory.db`.

        Usage:
            memory                                Show isolated memory status
            memory inspect [--limit N]            List recent memory entries
            memory record <key> :: <value>        Record a user-auditable memory note
            memory recall <query>                 Search saved memory entries
            memory forget <id>                    Delete a memory entry by numeric ID
        """
        from node_ai import memory_store

        raw = args.strip()
        parts = raw.split(None, 1)
        action = parts[0].lower() if parts else "status"
        rest = parts[1].strip() if len(parts) > 1 else ""
        protected = [self.config.db_path, self._default_db_path]

        try:
            if action == "status":
                info = memory_store.status(self.config.state_dir, protected_sources=protected)
                self.console.print(Panel(json.dumps(info, indent=2), title="Isolated Memory Store"))
                return
            if action == "inspect":
                limit = 20
                if "--limit" in rest:
                    toks = rest.split()
                    idx = toks.index("--limit")
                    if idx + 1 < len(toks):
                        limit = int(toks[idx + 1])
                data = memory_store.inspect_entries(limit=limit, state_root=self.config.state_dir, protected_sources=protected)
                entries = data["entries"]
                if not entries:
                    self.console.print("[dim]No memory entries recorded yet.[/dim]")
                    return
                table = Table(title=f"Memory Entries ({len(entries)})")
                table.add_column("ID", style="dim", justify="right")
                table.add_column("Key", style="cyan")
                table.add_column("Value", style="white")
                table.add_column("Tags", style="yellow")
                for e in entries:
                    table.add_row(str(e["id"]), e["key"], e["value"][:80], e["tags"])
                self.console.print(table)
                return
            if action == "record":
                if "::" in rest:
                    k, v = rest.split("::", 1)
                elif "=" in rest:
                    k, v = rest.split("=", 1)
                else:
                    self.console.print("[yellow]Usage: memory record <key> :: <value>[/yellow]")
                    return
                res = memory_store.record(k.strip(), v.strip(), state_root=self.config.state_dir, protected_sources=protected)
                self.console.print(f"[green]✓[/green] Recorded memory #{res['id']} ({res['key']})")
                return
            if action == "recall" and rest:
                data = memory_store.recall(rest, state_root=self.config.state_dir, protected_sources=protected)
                matches = data["matches"]
                if not matches:
                    self.console.print("[yellow]No matching memory entries.[/yellow]")
                    return
                for m in matches:
                    self.console.print(f"  [cyan]#{m['id']} {m['key']}[/cyan]: {m['value']}")
                return
            if action == "forget" and rest.isdigit():
                res = memory_store.forget(int(rest), state_root=self.config.state_dir, protected_sources=protected)
                msg = f"[green]✓[/green] Deleted memory #{res['id']}" if res["deleted"] else f"[yellow]Memory #{res['id']} not found.[/yellow]"
                self.console.print(msg)
                return
            self.console.print("[yellow]Usage: memory [status | inspect | record <k> :: <v> | recall <q> | forget <id>][/yellow]")
        except Exception as exc:
            self.console.print(f"[red]Memory error: {exc}[/red]")

    def do_lab(self, args):
        """
        Inspect, plan, or run approval-gated Stage-2 lab workflows.

        Usage:
            lab                             List registered lab workflows
            lab workflows                   List workflows and steps
            lab plan <workflow_id>          Preview plan without executing
            lab run <workflow_id> --approve Execute read-only workflow and emit receipt in state_dir/lab/
        """
        from node_ai import lab_runner

        parts = args.strip().split()
        action = parts[0].lower() if parts else "workflows"
        try:
            if action in ("status", "workflows"):
                data = lab_runner.list_workflows()
                table = Table(title="Stage-2 Approval-Gated Lab Workflows")
                table.add_column("ID", style="cyan")
                table.add_column("Effect", style="yellow")
                table.add_column("Description", style="white")
                for wf in data["workflows"]:
                    table.add_row(wf["id"], wf["effect"], wf["description"])
                self.console.print(table)
                return
            if action == "plan" and len(parts) >= 2:
                plan = lab_runner.plan_workflow(parts[1])
                self.console.print(Panel(json.dumps(plan, indent=2), title=f"Lab Plan: {parts[1]}"))
                return
            if action == "run" and len(parts) >= 2:
                approved = "--approve" in parts
                receipt = lab_runner.run_workflow(
                    parts[1], approved=approved, db_path=self.config.db_path, state_root=self.config.state_dir
                )
                self.console.print(
                    f"[green]✓[/green] Lab workflow '{receipt['workflow_id']}' finished in "
                    f"{receipt['elapsed_ms']}ms → {receipt['receipt_path']}"
                )
                return
            self.console.print("[yellow]Usage: lab [workflows | plan <id> | run <id> --approve][/yellow]")
        except Exception as exc:
            self.console.print(f"[red]{exc}[/red]")
