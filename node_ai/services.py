"""Read-only Phase 1 services; no provider calls, state creation or UI imports.

The literal graph search is deliberately not an embedding/FTS retrieval claim.
Later retrievers can implement the same boundary without changing consumers.
"""
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import sqlite3
import time

from .contracts import Capability, QueryRequest, ServiceError


CAPABILITIES = (
    Capability("self", ("build","query","status","coverage","conflicts"), (), "Published source-backed home graph."),
    Capability("patch", ("propose","show","apply","undo"), (), "Reviewable workspace changes with digest-bound undo."),
    Capability("image", ("doctor","setup","generate","edit"), (), "Local GGUF image generation and artifact receipts."),
    Capability("impact", ("query",), (), "Source-located Python and TypeScript impact analysis."),
    Capability("bridges", ("list", "show", "accept", "reject"), (), "Review graph-revision-bound bridges."),
    Capability("query", ("literal-graph-search",), ("hybrid-retrieval", "context-packets"),
               "Literal substring search over normalized nodes; no semantic score or generated answer."),
    Capability("studio", ("status", "graphs"), ("recipes", "build", "evaluate", "publish", "rollback"),
               "Graph inspection only. Existing Production Studio contracts are unchanged."),
    Capability("train", ("status", "catalog"), ("recipes", "run", "compare", "qualify"),
               "Historical research catalog, not newly reproduced model quality or device training."),
    Capability("lab", ("status", "workflows", "plan", "run"), ("cancel", "verify"),
               "Approval-gated read-only KG/cascade workflow planner and receipt-emitting runner (state_dir/lab/)."),
    Capability("memory", ("status", "inspect", "record", "recall", "forget"), ("propose",),
               "Isolated user-auditable memory store at state_dir/memory.db; source KGs are never mutated."),
    Capability("providers", ("status", "generate"), ("probe", "stream"),
               "Bounded non-streaming generation is available for the local loopback endpoint (default) or, via "
               "--provider, one of nvidia/gemini/anthropic/openai/openrouter; status makes no live/authentication claim."),
    Capability("playground", ("runtime", "experts", "explain", "run", "ablate"), (),
               "Declared local serving lanes and their conflicts (runtime); a deterministic "
               "expert-cascade registry, planner, and runner (experts/explain/run/ablate) over "
               "an external research-evidence ledger and two external graph domain packs. No "
               "endpoint is contacted for runtime, and run/ablate call only local subprocesses "
               "or read local files -- no model is loaded or qualified anywhere in this surface."),
    Capability("doctor", ("inspect",), (), "Offline resource inspection, not live provider qualification."),
    Capability("atlas", ("status", "check", "context"), (),
               "Official Atlas engine; stale context is refused, never silently refreshed."),
    Capability("codex", ("status", "query", "show", "ask", "sources", "conflicts", "coverage", "indexes", "visualize", "publish", "rollback", "update"),
               ("dense-index", "rerank", "generated-answer"),
               "Deterministic local Codex retrieval plus digest-locked publication/rollback; model-backed stages remain gated."),
    Capability("profiles", ("list", "show"), (),
               "Inspect owner-governed inference profiles and sampling/token policy bounds."),
    Capability("miners", ("list", "status"), (),
               "Inspect the 15-miner KG enrichment catalog and isolated state_dir/miner_results.db runs (read-only)."),
    Capability("tools", ("list", "categories"), (),
               "Inspect the categorized catalog of standalone analyzers, embedders, miners, and gates in tools/."),
    Capability("viz", ("generate",), (),
               "Compile natural-language graph briefs into offline AntV G6 2D, Three.js 3D, Mermaid, DOT, SVG, or HTML dashboards."),
    Capability("search-all", ("run",), (),
               "Federated multi-KG search across NLKE_KG_ROOT with local qwen35-router dispatch and optional lfm25-8b RAG."),
    Capability("build-kg", ("run",), (),
               "Ingest Markdown/Python/JSON sources into a fresh SQLite KG under state_dir/built_kgs/ (source files read-only)."),
    Capability("bridge-kgs", ("run",), (),
               "Compare two read-only KGs and write cross-KG bridge edge proposals under state_dir/proposals/."),
    Capability("os", ("run",), (),
               "Conversational OS Harness operating Node-AI-V2 via 20 permission-tiered tools (GPT-6-Luna or local --jinja)."),
    Capability("summarize", ("run",), (),
               "Summarize the active KG, a workspace file/folder, or a multi-KG topic (with --offline deterministic outline)."),
    Capability("scaffold", ("run",), (),
               "Generate a KG-grounded multi-file project blueprint and write only when --approve is explicitly passed."),
    Capability("review", ("run",), (),
               "Run deterministic Python AST + KG-grounded code review on a file or directory."),
)


def capability(name):
    return next(item.to_dict() for item in CAPABILITIES if item.name == name)


def configured_paths():
    # Existing shared_config warns about missing optional graphs on import.
    # Such diagnostics must not contaminate machine-readable stdout.
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        from shared_config import get_kg_paths
        return get_kg_paths()


def query_graph(path, request: QueryRequest):
    """Bounded literal search, preserving graph adapter schema and read-only rules."""
    request.validate()
    source = Path(path).expanduser().resolve()
    if not source.is_file():
        raise ServiceError("SOURCE_MISSING", "Configured source graph is missing; run doctor.")
    from repl.graph_access import GraphSchemaError, open_graph_connection
    deadline = time.monotonic() + 5.0
    try:
        with closing(open_graph_connection(source)) as conn:
            conn.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
            rows = conn.execute(
                "SELECT CAST(id AS TEXT) AS id, CAST(name AS TEXT) AS name, "
                "CAST(type AS TEXT) AS type, substr(CAST(description AS TEXT),1,1200) AS excerpt "
                "FROM nodes WHERE instr(lower(CAST(name AS TEXT)), lower(?)) > 0 "
                "OR instr(lower(CAST(description AS TEXT)), lower(?)) > 0 "
                "ORDER BY CASE WHEN lower(CAST(name AS TEXT)) = lower(?) THEN 0 ELSE 1 END, "
                "CAST(name AS TEXT), CAST(id AS TEXT) LIMIT ?",
                (request.text.strip(), request.text.strip(), request.text.strip(), request.limit),
            ).fetchall()
    except GraphSchemaError:
        raise ServiceError("UNSUPPORTED_GRAPH", "Source does not implement a supported graph schema.") from None
    except sqlite3.OperationalError as exc:
        code = "QUERY_TIMEOUT" if "interrupted" in str(exc).lower() else "SOURCE_UNREADABLE"
        raise ServiceError(code, "Graph query could not complete; inspect the source with doctor.") from None
    except (sqlite3.Error, OSError):
        raise ServiceError("SOURCE_UNREADABLE", "Cannot read the configured graph.") from None
    return {
        "schema_version": "node-ai-graph-query-v1",
        "profile": "literal-v1", "query": request.text.strip(), "limit": request.limit,
        "source_uri": source.as_uri(), "snapshot_bound": False,
        "case_folding": "sqlite-ascii", "ranking": "exact-name-first-then-name-and-id",
        "matches": [{**dict(row), "citation": {"source_uri": source.as_uri(), "node_id": row["id"]}}
                    for row in rows],
    }


def graph_catalog(root):
    from repl.graph_access import inspect_graph
    root = Path(root).expanduser().resolve()
    if not root.is_dir():
        raise ServiceError("KG_ROOT_MISSING", "Configured KG root is missing; run doctor.")
    graphs = []
    for path in sorted(root.glob("*.db")):
        try:
            schema = inspect_graph(path)
            graphs.append({"name": path.name, "supported": schema["supported"],
                           "reason": schema["reason"], "node_table": schema.get("node_table")})
        except (ValueError, OSError, sqlite3.Error):
            graphs.append({"name": path.name, "supported": False, "reason": "Unreadable source"})
    return {"root": str(root), "graphs": graphs, "read_only": True}


# Status-row id -> adapter module. Note "google" (this pre-existing status label,
# unchanged here) vs. the adapter's own provider_id "gemini" (module name, and what
# `generate_remote` and `--provider` expect) are deliberately different identifiers;
# see docs/providers/REMOTE-PROVIDER-ADAPTERS.md's "Configure" section.
_REMOTE_ADAPTER_MODULES = {
    "anthropic": "node_ai.providers.anthropic",
    "openai": "node_ai.providers.openai",
    "openrouter": "node_ai.providers.openrouter",
    "google": "node_ai.providers.gemini",
    "nvidia": "node_ai.providers.nvidia",
}


def _adapter_importable(module_name):
    import importlib
    try:
        importlib.import_module(module_name)
    except ImportError:
        return False
    return True


def provider_status():
    def executable(name):
        found = shutil.which(name)
        if found:
            return found
        try:
            candidate = Path.home() / ".local" / "bin" / name
        except RuntimeError:
            return None
        return str(candidate) if candidate.is_file() and os.access(candidate, os.X_OK) else None

    providers = []
    for name, keys in (
        ("anthropic", ("ANTHROPIC_API_KEY",)),
        ("openai", ("OPENAI_API_KEY",)),
        ("openrouter", ("OPENROUTER_API_KEY",)),
        ("google", ("GEMINI_AI_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY")),
        ("nvidia", ("NVIDIA_API_KEY",)),
    ):
        providers.append({"id": name, "transport": "api", "configured": any(bool(os.environ.get(k)) for k in keys),
                          "remote_adapter_available": _adapter_importable(_REMOTE_ADAPTER_MODULES[name]),
                          "authentication_verified": False, "live_request_succeeded": None,
                          "stage2_execution_available": False})
    for name in ("codex", "claude"):
        binary = executable(name)
        providers.append({"id": name, "transport": "cli", "executable_present": binary is not None,
                          "executable": binary, "authentication_verified": False,
                          "live_request_succeeded": None, "stage2_execution_available": False})
    from .generation import inspect_local_configuration
    local = inspect_local_configuration(
        os.environ.get("NODE_AI_LOCAL_URL"),
        os.environ.get("NODE_AI_LOCAL_API_KEY_FILE"),
        os.environ.get("NODE_AI_LOCAL_MODEL"),
    )
    providers.append({"id": "local-openai", "transport": "loopback-http", **local,
                      "authentication_verified": False, "live_request_succeeded": None,
                      "stage2_execution_available": local["valid"]})
    return {"providers": providers, "network_requests": 0,
            "policy": "No automatic remote, subscription or paid fallback.",
            "legacy_anthropic": "Existing Stage 1 Haiku commands remain separate; not probed here."}


def playground_runtime():
    """Declared local serving lanes and the conflicts between them.

    Imported lazily so the registry's filesystem probes never run for an unrelated command.
    """
    from .runtime_registry import runtime_status
    return runtime_status()


def playground_experts():
    """Every registered expert card. Pure metadata; no ledger is loaded, no process runs."""
    from .experts import expert_cards
    return {"schema_version": "node-ai-expert-registry-v1", "experts": [item.to_dict() for item in expert_cards()]}


def playground_explain(cascade_id):
    """What a cascade would run and its predicted resource cost, without running it."""
    from .cascade import plan
    return plan(cascade_id).to_dict()


def playground_run(cascade_id, query):
    """Execute a cascade against its declared corpus and emit a receipt."""
    from .cascade import run
    return run(cascade_id, query).to_dict()


def playground_ablate(cascade_id, query, drop):
    """Execute a cascade with one stage's contribution removed, for marginal-gain inspection."""
    from .cascade import ablate
    return ablate(cascade_id, query, drop=drop).to_dict()


def profiles_list():
    """List all owner-governed inference profiles."""
    from .inference_profiles import inference_profiles
    return {
        "schema_version": "node-ai-inference-profiles-v1",
        "profiles": [item.to_dict() for item in inference_profiles()],
    }


def profile_show(profile_id):
    """Show one owner-governed inference profile and its resolved default settings."""
    from .inference_profiles import get_inference_profile, resolve_inference_settings
    profile = get_inference_profile(profile_id)
    return {
        "schema_version": "node-ai-inference-profile-v1",
        "profile": profile.to_dict(),
        "defaults": resolve_inference_settings(profile.id).to_dict(),
    }


def miners_list():
    """List registered KG enrichment miners (no DB writes)."""
    from tools.catalog import MINERS
    return {
        "schema_version": "node-ai-miners-catalog-v1",
        "miners": [m.to_dict() for m in MINERS],
    }


def miners_status():
    """Inspect completed miner runs inside state_dir/miner_results.db (read-only)."""
    from node_ai_runtime import state_dir
    results_db = state_dir() / "miner_results.db"
    if not results_db.is_file():
        return {
            "schema_version": "node-ai-miners-status-v1",
            "results_db": str(results_db),
            "exists": False,
            "runs": [],
        }
    runs = []
    try:
        with closing(sqlite3.connect(results_db.as_uri() + "?mode=ro", uri=True)) as conn:
            for row in conn.execute(
                "SELECT run_id, miner_name, source_kg, node_count, edge_count, completed_at "
                "FROM miner_runs ORDER BY completed_at DESC LIMIT 50"
            ):
                runs.append({
                    "run_id": row[0],
                    "miner_name": row[1],
                    "source_kg": row[2],
                    "node_count": row[3],
                    "edge_count": row[4],
                    "completed_at": row[5],
                })
    except sqlite3.Error as exc:
        raise ServiceError("MINER_DB_UNREADABLE", f"Cannot read miner results database: {type(exc).__name__}") from None
    return {
        "schema_version": "node-ai-miners-status-v1",
        "results_db": str(results_db),
        "exists": True,
        "runs": runs,
    }


def tools_catalog(category=None):
    """Return categorized standalone tools catalog."""
    from tools.catalog import categories as _cats, catalog_summary, list_by_category
    if category:
        return {
            "schema_version": "node-ai-tools-catalog-v1",
            "category": category,
            "tools": [item.to_dict() for item in list_by_category(category)],
            "available_categories": list(_cats()),
        }
    return catalog_summary()


def memory_action(action, *, key=None, value=None, tags="", query=None, entry_id=None, limit=20):
    """Dispatch isolated Stage-2 memory operations under state_dir/memory.db."""
    from . import memory_store
    if action == "status":
        return {**capability("memory"), **memory_store.status()}
    if action == "inspect":
        return memory_store.inspect_entries(limit=limit)
    if action == "record":
        return memory_store.record(key or "", value or "", tags=tags or "")
    if action == "recall":
        return memory_store.recall(query or "", limit=limit)
    if action == "forget":
        if entry_id is None:
            raise ServiceError("INVALID_ARGUMENT", "memory forget requires --entry-id ID.", 2)
        return memory_store.forget(int(entry_id))
    raise ServiceError("INVALID_ARGUMENT", f"Unsupported memory action '{action}'.", 2)


def lab_action(action, *, workflow=None, approved=False, db_path=None):
    """Dispatch approval-gated Stage-2 lab workflow operations."""
    from . import lab_runner
    if action == "status":
        return {**capability("lab"), "workflow_count": len(lab_runner.WORKFLOWS)}
    if action == "workflows":
        return lab_runner.list_workflows()
    if action == "plan":
        if not workflow:
            raise ServiceError("INVALID_ARGUMENT", "lab plan requires --workflow ID.", 2)
        return lab_runner.plan_workflow(workflow)
    if action == "run":
        if not workflow:
            raise ServiceError("INVALID_ARGUMENT", "lab run requires --workflow ID.", 2)
        return lab_runner.run_workflow(workflow, approved=bool(approved), db_path=db_path)
    raise ServiceError("INVALID_ARGUMENT", f"Unsupported lab action '{action}'.", 2)


def viz_generate(db_path, *, prompt="", mode=None, center=None, max_nodes=None, offline=False):
    from .workflows.viz_generator import generate_visualization
    from repl.assistants.local_router import LocalModelRouter
    router = None if offline else LocalModelRouter()
    return generate_visualization(
        db_path,
        prompt or "",
        router=router,
        offline=bool(offline),
        mode_override=mode,
        center_override=center,
        max_nodes_override=max_nodes,
    )


def multi_kg_search(query, kg_root, *, top_kgs=3, limit=10, no_llm=False):
    from .workflows.multi_kg_search import search_all_kgs
    from repl.assistants.local_router import LocalModelRouter
    router = None if no_llm else LocalModelRouter()
    return search_all_kgs(query, kg_root, top_kgs=top_kgs, limit=limit, router=router, no_llm=bool(no_llm))


def build_kg(source_path, kg_name, *, offline=False, max_files=500, preset="generic", include_all_stacks=False):
    if str(preset or "generic").lower() == "frontend-design":
        from .workflows.frontend_kg_builder import build_frontend_design_kg
        return build_frontend_design_kg(
            source_path,
            kg_name=kg_name,
            include_all_stacks=bool(include_all_stacks),
        )
    from .workflows.kg_builder import build_kg_from_source
    from repl.assistants.local_router import LocalModelRouter
    router = None if offline else LocalModelRouter()
    return build_kg_from_source(source_path, kg_name, router=router, offline=bool(offline), max_files=max_files)


def bridge_kgs(kg_a, kg_b, *, offline=False, max_proposals=25):
    from .workflows.cross_kg_auditor import discover_cross_kg_bridges
    from repl.assistants.local_router import LocalModelRouter
    router = None if offline else LocalModelRouter()
    return discover_cross_kg_bridges(kg_a, kg_b, router=router, offline=bool(offline), max_proposals=max_proposals)


def generate_text(request, *, endpoint=None, api_key_file=None):
    """Execute one explicitly requested local generation through the shared contract.

    The API key file is optional (see generation.generate_local's docstring): llama-swap and
    the RAG stack require no authentication, and the endpoint validation, not the key, is what
    keeps this from ever reaching a remote provider.
    """
    from .generation import generate_local
    endpoint = endpoint or os.environ.get("NODE_AI_LOCAL_URL")
    api_key_file = api_key_file or os.environ.get("NODE_AI_LOCAL_API_KEY_FILE")
    if not endpoint:
        raise ServiceError(
            "PROVIDER_NOT_CONFIGURED",
            "Set the local endpoint (NODE_AI_LOCAL_URL or --endpoint).",
            2,
        )
    return generate_local(request, endpoint=endpoint, api_key_file=api_key_file).to_dict()


# Keyed by each adapter's own provider_id (matching its module name), not the
# "google" label provider_status() uses for the same underlying Gemini adapter.
_REMOTE_GENERATE_MODULES = {
    "nvidia": "node_ai.providers.nvidia",
    "gemini": "node_ai.providers.gemini",
    "anthropic": "node_ai.providers.anthropic",
    "openai": "node_ai.providers.openai",
    "openrouter": "node_ai.providers.openrouter",
}


def generate_remote(provider_id, request):
    """Execute one explicitly requested remote generation through the shared contract."""
    import importlib
    module_name = _REMOTE_GENERATE_MODULES.get(provider_id)
    if module_name is None:
        raise ServiceError("PROVIDER_NOT_CONFIGURED", f"Unknown remote provider '{provider_id}'.", 2)
    # No remote adapter maps structured_output onto its provider's native schema format, so a
    # spec would be silently dropped and the caller would believe a schema was enforced. Refuse
    # here rather than in cli.py so direct Python callers are covered by the same boundary.
    if request.structured_output is not None:
        raise ServiceError(
            "INVALID_ARGUMENT",
            f"Structured output applies only to --provider local; '{provider_id}' has no schema support.",
            2,
        )
    module = importlib.import_module(module_name)
    return module.generate(request).to_dict()


def research_catalog():
    from node_ai_runtime import PROJECT_ROOT
    try:
        data = json.loads((PROJECT_ROOT / "docs" / "research-catalog.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ServiceError("CATALOG_UNAVAILABLE", "Research catalog is missing or invalid.") from None
    return {"catalog": data, "qualification": "Historical evidence; no training or model evaluation performed.",
            "objective": {"current_parameters": "0.1M–4M", "target": "Approximately 100M-class defined-task capabilities",
                          "evaluation_tracks": ["model-only", "retrieval-and-tool-assisted-system"],
                          "equivalence_established": False}}


def run_os_request(request_text: str, *, local: bool = False, approved: bool = False):
    from node_ai.os_harness import OSHarnessContext, OSHarnessSession
    from node_ai_runtime import PROJECT_ROOT, state_dir as runtime_state_dir
    from repl.assistants import LocalModelRouter, OpenAIAssistant

    paths = configured_paths()
    llm = LocalModelRouter().for_role("os_agent") if local else OpenAIAssistant()
    ctx = OSHarnessContext(
        db_path=paths.node_ai,
        state_dir=runtime_state_dir(),
        kg_root=paths.kg_root,
        workspace_root=PROJECT_ROOT,
        approval_callback=(lambda _n, _p, _a: bool(approved)),
    )
    session = OSHarnessSession(llm, ctx)
    res = session.run_turn(request_text)
    return {
        "schema_version": "node-ai-os-turn-v1",
        "backend": res.backend,
        "rounds": res.rounds,
        "trace": res.trace,
        "answer": res.answer,
    }


def summarize_workflow(target: str, *, offline: bool = False, local: bool = False):
    from node_ai.workflows.productivity import summarize_target
    from node_ai_runtime import PROJECT_ROOT, state_dir as runtime_state_dir

    paths = configured_paths()
    llm = None
    if not offline:
        from repl.assistants import LocalModelRouter, OpenAIAssistant
        llm = LocalModelRouter().for_role("long_ctx") if local else OpenAIAssistant()
    return summarize_target(
        target,
        db_path=paths.node_ai,
        kg_root=paths.kg_root,
        workspace_root=PROJECT_ROOT,
        state_root=runtime_state_dir(),
        llm=llm,
        offline=offline,
    )


def scaffold_workflow(spec: str, out_dir: str, *, offline: bool = False, local: bool = False, approved: bool = False):
    from node_ai.workflows.productivity import scaffold_project
    from node_ai_runtime import PROJECT_ROOT

    paths = configured_paths()
    llm = None
    if not offline:
        from repl.assistants import LocalModelRouter, OpenAIAssistant
        llm = LocalModelRouter().for_role("coder_local") if local else OpenAIAssistant()
    return scaffold_project(
        spec,
        out_dir,
        db_path=paths.node_ai,
        workspace_root=PROJECT_ROOT,
        llm=llm,
        offline=offline,
        approved=approved,
    )


def review_workflow(target_path: str, *, offline: bool = False, local: bool = False):
    from node_ai.workflows.productivity import review_code_path
    from node_ai_runtime import PROJECT_ROOT

    paths = configured_paths()
    llm = None
    if not offline:
        from repl.assistants import LocalModelRouter, OpenAIAssistant
        llm = LocalModelRouter().for_role("critic") if local else OpenAIAssistant()
    return review_code_path(
        target_path,
        db_path=paths.node_ai,
        workspace_root=PROJECT_ROOT,
        llm=llm,
        offline=offline,
    )
