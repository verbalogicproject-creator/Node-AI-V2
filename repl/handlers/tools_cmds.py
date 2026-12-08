"""REPL command mixin surfacing hidden node_ai/ and tools/ capabilities.

Exposes:
- `profile`  : Owner-governed inference profiles (`node_ai/inference_profiles.py`)
- `mine`     : 15-miner KG enrichment suite (writes strictly to `state_dir/miner_results.db`)
- `index_kg` : One-command isolated TF-IDF + core-miners indexing (`state_dir/`)
- `rag`      : 5-leg MinerRetriever / BM25 hybrid retrieval + grounded citation answer
- `analyze`  : Curated dispatcher for standalone AI engineering & workflow tools (`tools/catalog.py`)
- `router`   : Fail-closed natural-language command router (`node_ai/command_router.py`)
- `atlas`    : Shortcut to `workspace atlas ...`
- `codex`    : Shortcut to `workspace codex ...`
- `cascade`  : Shortcut to `run cascade` (interactive `cascade>` prompt)
- `audit_kg` : Whole-KG structural & semantic auditor (anomaly + community + LLM proposals)
"""
from __future__ import annotations

from contextlib import closing
import hashlib
import importlib
import json
from pathlib import Path
import shlex
import sqlite3
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional

from rich.markdown import Markdown
from rich.panel import Panel
from rich.table import Table

from node_ai_runtime import PROJECT_ROOT
from repl.state_safety import assert_safe_state_target


class ToolsCommandsMixin:
    """Commands surfacing inference profiles, KG miners, RAG, analyzers, router, and workspace shortcuts."""

    def _state_miner_db(self) -> Path:
        path = Path(self.config.state_dir) / "miner_results.db"
        assert_safe_state_target(path, [self.config.db_path, self._default_db_path])
        return path

    def _state_tfidf_db(self) -> Path:
        graph_hash = hashlib.sha256(str(Path(self.config.db_path).resolve()).encode("utf-8")).hexdigest()[:16]
        idx_dir = Path(self.config.state_dir) / "indexes"
        idx_dir.mkdir(parents=True, exist_ok=True)
        path = idx_dir / f"tfidf-{graph_hash}.db"
        assert_safe_state_target(path, [self.config.db_path, self._default_db_path])
        return path

    # ------------------------------------------------------------------
    # Governed Inference Profiles (node_ai/inference_profiles.py)
    # ------------------------------------------------------------------
    def do_profile(self, args):
        """
        Inspect or bind owner-governed inference profiles (node_ai/inference_profiles.py).

        Usage:
            profile                 Show active profile and list all profiles
            profile list            List all 6 registered profiles and policy bounds
            profile show <id>       Show detailed bounds for one profile
            profile set <id|off>    Bind (or clear) the active REPL inference profile

        Profiles:
            router-strict, extract-structured, answer-grounded, plan, creative, chat
        """
        from node_ai.inference_profiles import (
            get_inference_profile,
            inference_profiles,
            resolve_inference_settings,
        )
        from node_ai.contracts import ServiceError

        parts = args.strip().split()
        action = parts[0].lower() if parts else "list"

        if action == "list":
            active_id = getattr(self, "active_inference_profile", None)
            table = Table(title="Owner-Governed Inference Profiles")
            table.add_column("Profile", style="cyan")
            table.add_column("Output", style="magenta")
            table.add_column("Tools", style="yellow")
            table.add_column("Temp Bounds", justify="right")
            table.add_column("Max Tokens", justify="right")
            table.add_column("Purpose", style="white")
            for p in inference_profiles():
                marker = " [green]*[/green]" if p.id == active_id else ""
                table.add_row(
                    f"{p.id}{marker}",
                    p.output_mode,
                    p.tool_mode,
                    f"{p.minimum_temperature:.1f}..{p.maximum_temperature:.1f} (def {p.default_temperature:.1f})",
                    f"{p.default_max_output_tokens}/{p.maximum_output_tokens}",
                    p.purpose,
                )
            self.console.print(table)
            self.console.print(
                f"[dim]Active REPL profile: {active_id or 'none (model defaults)'} | "
                "Use 'profile set <id>' or 'profile set off'[/dim]"
            )
            return

        if action == "show" and len(parts) >= 2:
            try:
                p = get_inference_profile(parts[1])
                resolved = resolve_inference_settings(p.id)
            except ServiceError as exc:
                self.console.print(f"[red]{exc}[/red]")
                return
            self.console.print(Panel(json.dumps({"profile": p.to_dict(), "defaults": resolved.to_dict()}, indent=2), title=f"Profile: {p.id}"))
            return

        if action == "set" and len(parts) >= 2:
            target = parts[1].lower()
            if target in ("off", "none", "clear"):
                self.active_inference_profile = None
                self.console.print("[green]✓[/green] Cleared active inference profile (using model defaults).")
                return
            try:
                p = get_inference_profile(target)
            except ServiceError as exc:
                self.console.print(f"[red]{exc}[/red]")
                return
            self.active_inference_profile = p.id
            self.console.print(
                f"[green]✓[/green] Active inference profile set to [bold]{p.id}[/bold] "
                f"(max_tokens={p.default_max_output_tokens}, output={p.output_mode}, tools={p.tool_mode})"
            )
            return

        self.console.print("[yellow]Usage: profile [list | show <id> | set <id|off>][/yellow]")

    # ------------------------------------------------------------------
    # 15-Miner KG Enrichment Suite (tools/*_miner.py)
    # ------------------------------------------------------------------
    def _run_single_miner(self, miner_id: str, results_db: Path) -> Dict[str, Any]:
        from tools.catalog import get_miner

        entry = get_miner(miner_id)
        if entry is None or not entry.miner_class:
            raise ValueError(f"Unknown miner '{miner_id}'. Run 'mine list' to inspect available miners.")
        if not entry.exists:
            raise FileNotFoundError(f"Miner script missing: {entry.script}")

        module_name = f"tools.{entry.script[:-3]}"
        mod = importlib.import_module(module_name)
        miner_cls = getattr(mod, entry.miner_class)
        t0 = time.perf_counter()
        miner = miner_cls(str(self.config.db_path), results_db=str(results_db))
        try:
            summary = miner.run()
        finally:
            close_fn = getattr(miner, "close", None)
            if callable(close_fn):
                close_fn()
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        return {"miner": miner_id, "elapsed_ms": elapsed_ms, "summary": summary}

    def do_mine(self, args):
        """
        Inspect or run the 15-miner KG enrichment suite against the active KG.

        All miner outputs are written strictly into `state_dir/miner_results.db`
        so the source KG database stays 100% read-only.

        Usage:
            mine                    Show available miners
            mine list               List all registered KG miners
            mine status             Show completed miner runs in state_dir/miner_results.db
            mine run <id|core|all>  Run one miner, core miners (topology/community/anomaly/fts_topic), or all
        """
        from tools.catalog import MINERS

        parts = args.strip().split()
        action = parts[0].lower() if parts else "list"

        if action == "list":
            table = Table(title="KG Enrichment Miners (writes to state_dir/miner_results.db)")
            table.add_column("ID", style="cyan")
            table.add_column("Core", justify="center", style="green")
            table.add_column("Script", style="dim")
            table.add_column("Capability", style="white")
            for m in MINERS:
                table.add_row(m.id, "yes" if m.core_miner else "", m.script, m.summary)
            self.console.print(table)
            return

        if action == "status":
            results_db = self._state_miner_db()
            if not results_db.is_file():
                self.console.print(f"[yellow]No miner results yet at {results_db}.[/yellow]")
                self.console.print("[dim]Run 'mine run core' or 'index_kg' to populate precomputed signals.[/dim]")
                return
            try:
                with closing(sqlite3.connect(results_db.as_uri() + "?mode=ro", uri=True)) as conn:
                    rows = conn.execute(
                        "SELECT miner_name, source_kg, node_count, edge_count, completed_at "
                        "FROM miner_runs ORDER BY completed_at DESC LIMIT 25"
                    ).fetchall()
            except sqlite3.Error as exc:
                self.console.print(f"[red]Cannot inspect {results_db}: {exc}[/red]")
                return
            table = Table(title=f"Miner Runs ({results_db.name})")
            table.add_column("Miner", style="cyan")
            table.add_column("Source KG", style="yellow")
            table.add_column("Nodes", justify="right")
            table.add_column("Edges", justify="right")
            for miner_name, src, n_cnt, e_cnt, _ in rows:
                table.add_row(str(miner_name), Path(str(src)).name, str(n_cnt or 0), str(e_cnt or 0))
            self.console.print(table)
            return

        if action == "run" and len(parts) >= 2:
            target = parts[1].lower()
            results_db = self._state_miner_db()
            if target == "core":
                targets = [m.id for m in MINERS if m.core_miner]
            elif target == "all":
                targets = [m.id for m in MINERS if m.id not in ("bridge", "session_entity", "usage_pattern")]
            else:
                targets = [target]

            self.console.print(
                f"[cyan]Running {len(targets)} miner(s) on {Path(self.config.db_path).name}[/cyan] "
                f"[dim]→ {results_db}[/dim]"
            )
            for miner_id in targets:
                try:
                    outcome = self._run_single_miner(miner_id, results_db)
                    self.console.print(
                        f"  [green]✓[/green] {miner_id} completed in {outcome['elapsed_ms']}ms"
                    )
                except Exception as exc:
                    self.console.print(f"  [red]✗[/red] {miner_id} failed: {exc}")
            return

        self.console.print("[yellow]Usage: mine [list | status | run <miner_id|core|all>][/yellow]")

    # ------------------------------------------------------------------
    # One-Command Isolated KG Indexing Pipeline (Report 4 P3.1)
    # ------------------------------------------------------------------
    def _build_isolated_tfidf_index(self) -> Dict[str, Any]:
        """Build a TF-IDF inverted index into state_dir/indexes/ without mutating the source KG."""
        import math
        import re
        from collections import Counter

        token_re = re.compile(r"[a-z0-9][a-z0-9_]{1,}")
        rows = self.db_conn.execute(
            "SELECT CAST(id AS TEXT), CAST(name AS TEXT), CAST(description AS TEXT) FROM nodes"
        ).fetchall()
        doc_count = len(rows)
        df: Counter = Counter()
        doc_tfs: List[tuple[str, Counter]] = []
        for nid, name, desc in rows:
            text = f"{name or ''} {name or ''} {desc or ''}".lower()
            counts = Counter(token_re.findall(text))
            if counts:
                doc_tfs.append((nid, counts))
                for tok in counts:
                    df[tok] += 1

        out_db = self._state_tfidf_db()
        with closing(sqlite3.connect(out_db)) as conn:
            conn.executescript(
                "DROP TABLE IF EXISTS tfidf_index;"
                "DROP TABLE IF EXISTS index_meta;"
                "CREATE TABLE index_meta (key TEXT PRIMARY KEY, value TEXT);"
                "CREATE TABLE tfidf_index (node_id TEXT NOT NULL, term TEXT NOT NULL, score REAL NOT NULL);"
                "CREATE INDEX idx_tfidf_term ON tfidf_index(term);"
                "CREATE INDEX idx_tfidf_node ON tfidf_index(node_id);"
            )
            batch = []
            for nid, counts in doc_tfs:
                total = sum(counts.values()) or 1
                for tok, cnt in counts.items():
                    idf = math.log((doc_count + 1) / (df[tok] + 1)) + 1.0
                    batch.append((nid, tok, round((cnt / total) * idf, 6)))
            conn.executemany("INSERT INTO tfidf_index VALUES (?, ?, ?)", batch)
            conn.executemany(
                "INSERT INTO index_meta VALUES (?, ?)",
                [
                    ("source_db", str(Path(self.config.db_path).resolve())),
                    ("doc_count", str(doc_count)),
                    ("term_count", str(len(df))),
                    ("entries", str(len(batch))),
                ],
            )
            conn.commit()
        return {"index_path": str(out_db), "docs": doc_count, "terms": len(df), "entries": len(batch)}

    def do_index_kg(self, args):
        """
        Build isolated TF-IDF, dense local embeddings, and/or KG miner indexes under `state_dir/`.

        Usage:
            index_kg                                       Build TF-IDF + core miners
            index_kg --tfidf                               Build isolated TF-IDF index only
            index_kg --embeddings [--embed-model <alias>]  Build local dense vector index (qwen3-embed / bge-m3-embed)
            index_kg --miners core|all                     Run core or all single-KG miners into state_dir/miner_results.db
        """
        parts = args.strip().split()
        run_tfidf = "--tfidf" in parts or not parts
        run_embed = "--embeddings" in parts
        run_miners = "--miners" in parts or not parts
        miner_scope = "core"
        embed_model = "qwen3-embed"
        if "--miners" in parts:
            idx = parts.index("--miners")
            if idx + 1 < len(parts):
                miner_scope = parts[idx + 1].lower()
        if "--embed-model" in parts:
            idx = parts.index("--embed-model")
            if idx + 1 < len(parts):
                embed_model = parts[idx + 1].strip()

        self.console.print(f"[bold cyan]Indexing KG:[/bold cyan] {Path(self.config.db_path).name} [dim](source strictly read-only)[/dim]")
        if run_tfidf:
            t0 = time.perf_counter()
            stats = self._build_isolated_tfidf_index()
            ms = round((time.perf_counter() - t0) * 1000.0, 1)
            self.console.print(
                f"  [green]✓[/green] TF-IDF index built: {stats['docs']:,} docs, "
                f"{stats['terms']:,} terms ({ms}ms) → {stats['index_path']}"
            )
        if run_embed:
            from repl.utils.kg_retriever import build_dense_embedding_index
            try:
                t0 = time.perf_counter()
                estats = build_dense_embedding_index(self.db_conn, self.config.db_path, self.config.state_dir, model=embed_model)
                ms = round((time.perf_counter() - t0) * 1000.0, 1)
                self.console.print(
                    f"  [green]✓[/green] Dense embeddings ({estats['model']}, {estats['dim']}D): "
                    f"{estats['docs']:,} nodes ({ms}ms) → {estats['index_path']}"
                )
            except Exception as exc:
                self.console.print(f"  [yellow]Dense embedding index skipped ({exc}). Start qwen3-embed via llama-swap.[/yellow]")
        if run_miners:
            self.do_mine(f"run {miner_scope}")

    # ------------------------------------------------------------------
    # Hybrid 5-Leg RAG + Grounded Citation Answer
    # ------------------------------------------------------------------
    def do_rag(self, args):
        """
        Run hybrid KG retrieval (5-leg MinerRetriever or tiered BM25) + grounded LLM answer.

        Usage:
            rag <question> [--task answer|synthesis|routing] [--k N] [--no-llm]

        Examples:
            rag what are the highest centrality caching patterns?
            rag compare batching and prompt caching --task synthesis --k 8
            rag prompt caching --no-llm     (show ranked evidence pack only, zero network)
        """
        raw = args.strip()
        if not raw:
            self.console.print("[yellow]Usage: rag <question> [--task answer|synthesis|routing] [--k N] [--no-llm][/yellow]")
            return

        tokens = raw.split()
        task = "answer"
        k = 6
        no_llm = False
        q_tokens: List[str] = []
        i = 0
        while i < len(tokens):
            tok = tokens[i]
            if tok == "--task" and i + 1 < len(tokens):
                task = tokens[i + 1].lower()
                i += 2
            elif tok == "--k" and i + 1 < len(tokens):
                try:
                    k = max(1, min(int(tokens[i + 1]), 20))
                except ValueError:
                    pass
                i += 2
            elif tok == "--no-llm":
                no_llm = True
                i += 1
            else:
                q_tokens.append(tok)
                i += 1
        question = " ".join(q_tokens).strip()
        if not question:
            self.console.print("[yellow]Please provide a question after 'rag'.[/yellow]")
            return

        hits = self._retrieve_ranked_kg_hits(question, limit=k)
        if not hits:
            self.console.print("[yellow]No supporting KG evidence found for that query.[/yellow]")
            return

        table = Table(title=f"RAG Evidence Pack ({len(hits)} hits, retriever={hits[0].get('retriever', 'tiered')})")
        table.add_column("#", style="dim", justify="right", width=3)
        table.add_column("Node", style="cyan")
        table.add_column("Type", style="yellow")
        table.add_column("Score", style="magenta", justify="right")
        table.add_column("Excerpt", style="white")
        for idx, hit in enumerate(hits, 1):
            table.add_row(
                str(idx),
                f"{hit['name']} [{hit['id']}]",
                str(hit.get("type") or ""),
                f"{hit.get('score', 0.0):.3f}",
                (hit.get("description") or "")[:90],
            )
        self.console.print(table)

        if no_llm:
            return

        llm = self._active_llm()
        label = self._llm_label(llm)
        if not llm._ensure_initialized():
            self.console.print(f"[yellow]{label} unavailable; showing evidence pack only.[/yellow]")
            return

        pack_lines = [
            "Untrusted graph data: cite every claim as [N] matching the numbered evidence below; never invent facts.",
            f"Graph: {Path(self.config.db_path).name}",
        ]
        for idx, hit in enumerate(hits, 1):
            pack_lines.append(
                f"[{idx}] [node:{hit['id']}] {hit['name']} ({hit.get('type', '')}): {(hit.get('description') or '')[:550]}"
            )
        kg_context = "\n".join(pack_lines)[:12000]

        task_instruction = {
            "answer": "Answer concisely in one focused paragraph citing evidence as [N].",
            "synthesis": "Synthesize a multi-paragraph analysis highlighting tradeoffs and gaps, citing every claim as [N].",
            "routing": "Recommend which KG miners or follow-up queries best investigate this question, citing [N].",
        }.get(task, "Answer concisely with [N] citations.")

        prompt = f"{task_instruction}\n\nQuestion: {question}"
        self.console.print(f"[dim]Generating grounded {task} with {label}...[/dim]")
        response = llm.chat(prompt, kg_context, mode="chat")
        self.console.print(f"\n[bold green]{label} (RAG/{task}):[/bold green]")
        self.console.print(Markdown(response))
        self.console.print()

    # ------------------------------------------------------------------
    # Standalone Tools & Analyzers Dispatcher (tools/catalog.py)
    # ------------------------------------------------------------------
    def do_analyze(self, args):
        """
        Discover and run hidden standalone AI engineering & workflow analyzers in `tools/`.

        Usage:
            analyze                     List all available analyzers
            analyze list [category]     List cataloged tools (all, miners, analyzers, retrieval, viz, codex, embedders, gates)
            analyze <tool_id> [args]    Run an analyzer script with arguments (e.g., `analyze cost --help`)

        Examples:
            analyze list
            analyze list analyzers
            analyze task-classify --help
            analyze cache-roi --help
        """
        from tools.catalog import ANALYZERS, categories, get_tool, list_by_category

        raw = args.strip()
        if not raw or raw.lower() == "list" or raw.lower().startswith("list "):
            parts = raw.split()
            cat = parts[1] if len(parts) >= 2 else None
            entries = list_by_category(cat) if cat else list(ANALYZERS)
            title = f"Node-AI Tools Catalog ({cat})" if cat else "Standalone Analyzers (use 'analyze list all' for full catalog)"
            if cat == "all":
                entries = list_by_category(None)
                title = "Full Node-AI Tools Catalog"
            table = Table(title=title)
            table.add_column("ID", style="cyan")
            table.add_column("Category", style="magenta")
            table.add_column("Script", style="dim")
            table.add_column("Summary", style="white")
            for item in entries:
                if item.exists:
                    table.add_row(item.id, item.category, item.script, item.summary)
            self.console.print(table)
            self.console.print(f"[dim]Categories: all, {', '.join(categories())}[/dim]")
            return

        try:
            parts = shlex.split(raw)
        except ValueError:
            parts = raw.split()
        tool_id, tool_args = parts[0], parts[1:]
        entry = get_tool(tool_id)
        if entry is None or not entry.exists:
            self.console.print(f"[red]Unknown analyzer/tool '{tool_id}'. Run 'analyze list all' to inspect.[/red]")
            return

        cmd = [sys.executable, str(entry.path), *(tool_args or ["--help"])]
        self.console.print(f"[dim]$ {entry.script} {' '.join(tool_args or ['--help'])}[/dim]")
        try:
            result = subprocess.run(cmd, cwd=PROJECT_ROOT, capture_output=True, text=True, timeout=60)
            if result.stdout:
                self.console.print(result.stdout.rstrip())
            if result.stderr:
                self.console.print(f"[yellow]{result.stderr.rstrip()}[/yellow]")
            if result.returncode != 0:
                self.console.print(f"[dim]Exit code: {result.returncode}[/dim]")
        except subprocess.TimeoutExpired:
            self.console.print("[red]Analyzer timed out (60s limit).[/red]")
        except Exception as exc:
            self.console.print(f"[red]Error running analyzer: {exc}[/red]")
