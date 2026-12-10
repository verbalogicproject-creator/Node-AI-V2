"""Stdlib command interface; legacy UI and providers are never eager imports."""
import argparse
from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
import sys

from .contracts import GenerationMessage, GenerationRequest, QueryRequest, Response, ServiceError, StructuredOutputSpec
from . import services

NAMES = tuple(item.name for item in services.CAPABILITIES)
PATH_FLAGS = ("--kg-root", "--db", "--env-file", "--state-dir")


def option_positions(argv):
    """Option tokens before --, excluding values consumed by known options."""
    index = 0
    values = (*PATH_FLAGS, "--limit", "--intent", "--budget-tokens", "--expected-digest", "--receipt", "--backup", "--expected-sha256", "--input", "--system-input", "--model", "--provider", "--profile", "--response-schema", "--endpoint", "--api-key-file", "--max-output-tokens", "--temperature", "--timeout-seconds", "--reasoning-effort", "--cascade", "--query", "--drop", "--id", "--category", "--key", "--value", "--tags", "--entry-id", "--workflow", "--prompt", "--center", "--mode", "--max-nodes", "--top-kgs", "--name", "--max-proposals", "--out", "--max-files", "--preset")
    while index < len(argv):
        arg = argv[index]
        if arg == "--":
            return
        if arg in values:
            index += 2
            continue
        if arg.startswith("--"):
            yield index, arg
        index += 1


def wants_workspace(argv):
    """Recognize new syntax without interpreting legacy option values."""
    index = 0
    while index < len(argv):
        arg = argv[index]
        if arg in PATH_FLAGS:
            index += 2
            continue
        if any(arg.startswith(flag + "=") for flag in PATH_FLAGS):
            index += 1
            continue
        if arg in ("--command", "--interactive", "--session-file") or arg.startswith(("--command=", "--session-file=")):
            return False
        if arg == "--json":
            index += 1
            continue
        return arg in NAMES or arg in ("-h", "--help", "--doctor") or not arg.startswith("-")
    return False


class Parser(argparse.ArgumentParser):
    def __init__(self, *args, **kwargs):
        kwargs["allow_abbrev"] = False
        super().__init__(*args, **kwargs)

    def error(self, message):
        # Do not echo arbitrary argv, which may include an accidentally pasted key.
        raise ServiceError("INVALID_ARGUMENT", "Invalid arguments; use --help for accepted commands and options.", 2)


def _common(parser):
    for flag in PATH_FLAGS:
        parser.add_argument(flag, default=argparse.SUPPRESS)
    parser.add_argument("--json", action="store_true", default=argparse.SUPPRESS,
                        help="Versioned JSON output, including structured errors")


def build_parser():
    parser = Parser(prog="node-ai", description="Local-first graph research workspace. This phase is read-only and offline.",
                    epilog="No arguments: legacy REPL. Legacy automation: --command 'query words --keyword'. REPL: workspace <command>.")
    _common(parser)
    commands = parser.add_subparsers(dest="command", required=True, parser_class=Parser)
    from .engineering_ui import register
    register(commands, _common)
    impact = commands.add_parser("impact", help="Trace Python and TypeScript callers")
    _common(impact)
    impact.add_argument("symbol")
    impact.add_argument("--root", default=".")
    bridges = commands.add_parser("bridges", help="Review directed cross-KG bridges")
    _common(bridges)
    bridges.add_argument("action", choices=("list", "show", "accept", "reject"))
    bridges.add_argument("bridge_id", nargs="?")
    query = commands.add_parser("query", help="Literal graph search with node citations")
    _common(query)
    query.add_argument("text", help="Literal text; quote multi-word queries")
    query.add_argument("--limit", type=int, default=10, help="1–100 results; default 10")
    for name, choices, help_text in (
        ("studio", ("status", "graphs"), "Inspect graph engineering and source catalog"),
        ("train", ("status", "catalog"), "Inspect research; training is not yet enabled"),
    ):
        sub = commands.add_parser(name, help=help_text)
        _common(sub)
        sub.add_argument("action", nargs="?", choices=choices, default="status")
    lab_cmd = commands.add_parser("lab", help="Approval-gated read-only KG/cascade workflow planner and runner")
    _common(lab_cmd)
    lab_cmd.add_argument("action", nargs="?", choices=("status", "workflows", "plan", "run"), default="status")
    lab_cmd.add_argument("--workflow", default=argparse.SUPPRESS, help="Workflow ID for lab plan/run")
    lab_cmd.add_argument("--approve", action="store_true", default=False, help="Explicitly approve lab run execution")
    mem_cmd = commands.add_parser("memory", help="Isolated user-auditable memory store (state_dir/memory.db)")
    _common(mem_cmd)
    mem_cmd.add_argument("action", nargs="?", choices=("status", "inspect", "record", "recall", "forget"), default="status")
    mem_cmd.add_argument("--key", default=argparse.SUPPRESS, help="Memory key for memory record")
    mem_cmd.add_argument("--value", default=argparse.SUPPRESS, help="Memory value for memory record")
    mem_cmd.add_argument("--tags", default=argparse.SUPPRESS, help="Optional comma-separated tags for memory record")
    mem_cmd.add_argument("--query", default=argparse.SUPPRESS, help="Search query for memory recall")
    mem_cmd.add_argument("--entry-id", type=int, default=argparse.SUPPRESS, help="Entry ID for memory forget")
    mem_cmd.add_argument("--limit", type=int, default=20, help="Max entries for inspect/recall (1-100)")
    providers = commands.add_parser("providers", help="Inspect providers or run bounded local/remote generation")
    _common(providers)
    providers.add_argument("action", nargs="?", choices=("status", "generate"), default="status")
    providers.add_argument("--provider", choices=("local", "nvidia", "gemini", "anthropic", "openai", "openrouter"),
                           default=argparse.SUPPRESS, help="Adapter to run generate against; default local")
    providers.add_argument("--input", default=argparse.SUPPRESS,
                           help="UTF-8 prompt file, or - for stdin; default stdin")
    providers.add_argument("--system-input", default=argparse.SUPPRESS,
                           help="Optional UTF-8 system-message file")
    providers.add_argument("--model", default=argparse.SUPPRESS,
                           help="Model alias; local defaults to NODE_AI_LOCAL_MODEL, required for a remote --provider")
    providers.add_argument("--response-schema", default=argparse.SUPPRESS,
                           help="JSON Schema file constraining the response; --provider local only")
    providers.add_argument("--endpoint", default=argparse.SUPPRESS,
                           help="Loopback HTTP base URL; defaults to NODE_AI_LOCAL_URL")
    providers.add_argument("--api-key-file", default=argparse.SUPPRESS,
                           help="Private bearer-token file; defaults to NODE_AI_LOCAL_API_KEY_FILE")
    providers.add_argument("--max-output-tokens", type=int, default=argparse.SUPPRESS,
                           help="1–2048; default 256")
    providers.add_argument("--temperature", type=float, default=argparse.SUPPRESS,
                           help="0–2; default 0")
    providers.add_argument("--timeout-seconds", type=float, default=argparse.SUPPRESS,
                           help="1–120; default 45")
    providers.add_argument("--reasoning-effort",
                           choices=("none", "minimal", "low", "medium", "high", "xhigh", "max"),
                           default=argparse.SUPPRESS,
                           help="Reasoning effort for --provider openai (omits temperature when active)")
    providers.add_argument("--profile",
                           choices=("router-strict", "extract-structured", "answer-grounded", "plan", "creative", "chat"),
                           default=argparse.SUPPRESS,
                           help="Owner-governed inference profile enforcing sampling/token/timeout policy bounds")
    playground = commands.add_parser("playground", help="Inspect declared local model-serving lanes and run the deterministic expert cascade")
    _common(playground)
    playground.add_argument("action", nargs="?", choices=("runtime", "experts", "explain", "run", "ablate"), default="runtime")
    playground.add_argument("--cascade", default="research-ledger",
                            help="Registered cascade id; explain/run/ablate only. Default: research-ledger")
    playground.add_argument("--query", default=argparse.SUPPRESS,
                            help="Query text for run/ablate; required by both, unused elsewhere")
    playground.add_argument("--drop", default=argparse.SUPPRESS,
                            help="Expert id to remove for ablate; required by ablate, unused elsewhere")
    doctor = commands.add_parser("doctor", help="Configuration and resource diagnostics")
    _common(doctor)
    doctor.add_argument("--live", action="store_true", default=False,
                        help="Opt-in live reachability probe for configured cloud keys and loopback llama-swap")
    profiles_cmd = commands.add_parser("profiles", help="Inspect owner-governed inference profiles")
    _common(profiles_cmd)
    profiles_cmd.add_argument("action", nargs="?", choices=("list", "show"), default="list")
    profiles_cmd.add_argument("--id", dest="profile_id", default=argparse.SUPPRESS,
                              help="Profile ID for profiles show")
    miners_cmd = commands.add_parser("miners", help="Inspect the 15-miner KG enrichment catalog and run status")
    _common(miners_cmd)
    miners_cmd.add_argument("action", nargs="?", choices=("list", "status"), default="list")
    tools_cmd = commands.add_parser("tools", help="Inspect the categorized catalog of standalone scripts in tools/")
    _common(tools_cmd)
    tools_cmd.add_argument("action", nargs="?", choices=("list", "categories"), default="list")
    tools_cmd.add_argument("--category", default=argparse.SUPPRESS,
                           help="Filter tools by category (miners, analyzers, retrieval, viz, codex, embedders, gates, ingestion)")
    viz_cmd = commands.add_parser("viz", help="Generate offline 2D/3D/Mermaid/DOT/SVG/Dashboard graph visualizations")
    _common(viz_cmd)
    viz_cmd.add_argument("--prompt", default="", help="Natural-language visualization brief")
    viz_cmd.add_argument("--mode", choices=("2d", "3d", "mermaid", "dot", "svg", "dashboard"), default=argparse.SUPPRESS)
    viz_cmd.add_argument("--center", default=argparse.SUPPRESS, help="Center node ID or name for neighborhood focus")
    viz_cmd.add_argument("--max-nodes", type=int, default=argparse.SUPPRESS, help="Max nodes to render (5-500)")
    viz_cmd.add_argument("--offline", action="store_true", default=False, help="Force deterministic offline spec compiler")
    search_all_cmd = commands.add_parser("search-all", help="Federated multi-KG search across NLKE_KG_ROOT")
    _common(search_all_cmd)
    search_all_cmd.add_argument("text", help="Search question or topic")
    search_all_cmd.add_argument("--top-kgs", type=int, default=3, help="Number of KGs to query (1-6)")
    search_all_cmd.add_argument("--limit", type=int, default=10, help="Max fused results (1-25)")
    search_all_cmd.add_argument("--no-llm", action="store_true", default=False, help="Skip local LLM synthesis")
    build_kg_cmd = commands.add_parser("build-kg", help="Ingest Docs/Repo into a fresh SQLite KG under state_dir/built_kgs/")
    _common(build_kg_cmd)
    build_kg_cmd.add_argument("source", help="Source Markdown/Python/JSON/JS/TS/CSS/CSV file or directory")
    build_kg_cmd.add_argument("--name", required=True, help="Output KG name (saved under state_dir/built_kgs/<name>.db)")
    build_kg_cmd.add_argument("--offline", action="store_true", default=False, help="Use deterministic parser only")
    build_kg_cmd.add_argument("--max-files", type=int, default=500, help="Max source files to ingest (default: 500)")
    build_kg_cmd.add_argument("--preset", choices=("generic", "frontend-design"), default="generic",
                              help="Curated domain builder preset (default: generic)")
    build_kg_cmd.add_argument("--all-stacks", action="store_true", default=False,
                              help="Include non-web mobile/desktop stacks in frontend-design preset")
    bridge_cmd = commands.add_parser("bridge-kgs", help="Discover cross-KG bridges and emit proposals under state_dir/proposals/")
    _common(bridge_cmd)
    bridge_cmd.add_argument("kg_a", help="First read-only KG path")
    bridge_cmd.add_argument("kg_b", help="Second read-only KG path")
    bridge_cmd.add_argument("--max-proposals", type=int, default=25, help="Max bridge proposals (1-50)")
    bridge_cmd.add_argument("--offline", action="store_true", default=False, help="Use deterministic lexical/Jaccard matching only")
    os_cmd = commands.add_parser("os", help="Run one conversational OS Harness turn (GPT-6-Luna or local --jinja)")
    _common(os_cmd)
    os_cmd.add_argument("request", help="Natural-language request for the OS Harness")
    os_cmd.add_argument("--local", action="store_true", default=False, help="Force local tool-calling model (llama31-8b-q4)")
    os_cmd.add_argument("--approve", action="store_true", default=False, help="Approve Tier-3 host-mutating tools")
    sum_cmd = commands.add_parser("summarize", help="Summarize active KG, file/folder, or multi-KG topic")
    _common(sum_cmd)
    sum_cmd.add_argument("target", help="Target: kg | <path> | topic:<query>")
    sum_cmd.add_argument("--offline", action="store_true", default=False, help="Deterministic extractive outline only")
    sum_cmd.add_argument("--local", action="store_true", default=False, help="Use local long-context model (qwen25-1m)")
    scaf_cmd = commands.add_parser("scaffold", help="Generate KG-grounded multi-file project blueprint (approval-gated write)")
    _common(scaf_cmd)
    scaf_cmd.add_argument("spec", help="Project/module specification")
    scaf_cmd.add_argument("--out", required=True, help="Destination output directory")
    scaf_cmd.add_argument("--offline", action="store_true", default=False, help="Use deterministic package blueprint")
    scaf_cmd.add_argument("--local", action="store_true", default=False, help="Use local coder model (llama31-8b-q4)")
    scaf_cmd.add_argument("--approve", action="store_true", default=False, help="Explicitly write scaffolded files to disk")
    rev_cmd = commands.add_parser("review", help="Run deterministic Python AST + KG-grounded code review")
    _common(rev_cmd)
    rev_cmd.add_argument("path", help="Python file or directory to review")
    rev_cmd.add_argument("--offline", action="store_true", default=False, help="Static AST review only (no LLM)")
    rev_cmd.add_argument("--local", action="store_true", default=False, help="Use local critic model (gemma4-e4b)")
    atlas = commands.add_parser("atlas", help="Inspect or query the official freshness-checking Atlas")
    _common(atlas)
    atlas.add_argument("action", nargs="?", choices=("status", "check", "context"), default="status")
    atlas.add_argument("--intent")
    atlas.add_argument("--budget-tokens", type=int, default=1800)
    codex = commands.add_parser("codex", help="Query the local Codex knowledge database")
    _common(codex)
    codex.add_argument("action", nargs="?", choices=("status", "query", "show", "ask", "sources", "conflicts", "coverage", "indexes", "visualize", "publish", "rollback", "update"), default="status")
    codex.add_argument("text", nargs="?", help="Query text or record identifier")
    codex.add_argument("--limit", type=int, default=10, help="1–100 retrieval results; default 10")
    codex.add_argument("--visual-limit", type=int, help="2D: 1–5000 nodes, default 1500; 3D: 1–160 nodes, default and hard maximum 160")
    codex.add_argument("--edge-limit", type=int, help="2D: 1–20000 edges, default 5000; 3D: 1–320 edges, default and hard maximum 320")
    codex.add_argument("--output", help="Visualization HTML path; defaults under the Node AI state directory")
    codex.add_argument("--mode", choices=("2d", "3d"), default="2d",
                       help="2D overview/cluster/neighborhood or bounded 3D neighborhood; default 2d")
    codex.add_argument("--scope", choices=("overview", "clusters", "neighborhood"), default="overview",
                       help="Projection scope; positional text or --center selects a neighborhood")
    codex.add_argument("--center", help="Exact node ID, name, or alias for a bounded neighborhood")
    codex.add_argument("--depth", type=int, default=1, help="Neighborhood depth: 1–3 in 2D, 1–2 in 3D; default 1")
    codex.add_argument("--layout", choices=("semantic", "radial"), default="semantic",
                       help="Deterministic 2D layout; 3D uses its fixed spatial-neighborhood layout")
    codex.add_argument("--check", action="store_true", help="Check update state without changing sources")
    codex.add_argument("--expected-digest", help="Approved 64-character logical digest required for publication")
    codex.add_argument("--replace-existing", action="store_true", help="Preserve a digest-named backup before replacing a different codex.db")
    codex.add_argument("--backup", help="Digest-named codex.db rollback source inside the configured KG root")
    codex.add_argument("--expected-sha256", help="Approved 64-character candidate file digest for publish or backup file digest for rollback")
    codex.add_argument("--receipt", help="Optional atomic JSON publication or rollback receipt path")
    return parser


def _atlas(opts):
    from tools import atlas_context
    if opts.action != "context" and opts.intent is not None:
        raise ServiceError("INVALID_ARGUMENT", "--intent is only supported by atlas context.", 2)
    if not 256 <= opts.budget_tokens <= 8000:
        raise ServiceError("INVALID_ARGUMENT", "Atlas token budget must be between 256 and 8000.", 2)
    if opts.action == "status":
        result = services.capability("atlas")
        try:
            atlas_context.locate_skill()
            available = True
        except FileNotFoundError:
            available = False
        result.update(engine_present=available,
                      artifact_present=(atlas_context.PROJECT_ROOT / "docs/atlas/project-atlas.html").is_file(),
                      freshness="not-checked")
        return result
    if opts.action == "context" and not (opts.intent and opts.intent.strip()):
        raise ServiceError("INVALID_ARGUMENT", "atlas context requires a non-empty --intent.", 2)
    args = ["--check"] if opts.action == "check" else ["--intent", opts.intent, "--format", "json",
                                                      "--budget-tokens", str(opts.budget_tokens)]
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = atlas_context.main(args)
    if code:
        raise ServiceError("ATLAS_UNAVAILABLE", "Atlas missing, stale or invalid. Run tools/atlas_context.py --check for local diagnostics.", 2)
    try:
        packet = json.loads(out.getvalue())
    except ValueError:
        if opts.action == "context":
            raise ServiceError("ATLAS_INVALID_PACKET", "Atlas did not return structured context.", 2) from None
        return {"validated": True, "report": out.getvalue().strip()}
    if opts.action == "context":
        used = packet.get("estimated_tokens") if isinstance(packet, dict) else None
        if type(used) is not int or not 0 <= used <= opts.budget_tokens:
            raise ServiceError("ATLAS_BUDGET_EXCEEDED", "Atlas returned an invalid or oversized selected-context estimate.", 2)
    return packet


def _read_generation_input(source, label):
    """Read bounded UTF-8 input without placing prompt content in argv."""
    if source == "-":
        try:
            text = sys.stdin.read(32769)
        except OSError:
            raise ServiceError("GENERATION_INPUT_UNAVAILABLE", f"Cannot read generation {label} from stdin.", 2) from None
    else:
        from pathlib import Path
        path = Path(source).expanduser()
        try:
            if not path.is_file():
                raise OSError
            with path.open("r", encoding="utf-8") as handle:
                text = handle.read(32769)
        except (OSError, UnicodeError):
            raise ServiceError("GENERATION_INPUT_UNAVAILABLE", f"Cannot read generation {label} as a UTF-8 file.", 2) from None
    if len(text) > 32768:
        raise ServiceError("INVALID_GENERATION_REQUEST", f"Generation {label} exceeds 32768 characters.", 2)
    return text


def _unique_schema_keys(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("duplicate JSON object key")
        value[key] = item
    return value


def _reject_schema_constant(_value):
    raise ValueError("non-standard JSON constant")


def _read_response_schema(source):
    """Load one bounded JSON Schema file into the versioned structured-output contract."""
    if source == "-":
        raise ServiceError("INVALID_STRUCTURED_OUTPUT", "--response-schema requires a file path; stdin carries the prompt.", 2)
    raw = _read_generation_input(source, "response schema")
    if "\x00" in raw:
        raise ServiceError("INVALID_STRUCTURED_OUTPUT", "Response schema must not contain NUL.", 2)
    try:
        value = json.loads(raw, object_pairs_hook=_unique_schema_keys, parse_constant=_reject_schema_constant)
    except ValueError:
        raise ServiceError("INVALID_STRUCTURED_OUTPUT", "Response schema must be exactly one JSON object without duplicate keys.", 2) from None
    if not isinstance(value, dict):
        raise ServiceError("INVALID_STRUCTURED_OUTPUT", "Response schema must be a JSON object.", 2)
    return StructuredOutputSpec.from_json_schema(value)


def dispatch(opts):
    if opts.command in {"self", "patch", "image", "design"}:
        from .engineering_ui import dispatch as engineering_dispatch
        try:
            return engineering_dispatch(opts)
        except (ValueError, OSError) as exc:
            raise ServiceError("ENGINEERING_COMMAND_FAILED", str(exc), 1) from exc
    if opts.command == "impact":
        from .impact import query
        return query(opts.symbol, opts.root, getattr(opts, "state_dir", None))
    if opts.command == "bridges":
        from .bridges import review
        from node_ai_runtime import state_dir
        return review(opts.action, opts.bridge_id, getattr(opts, "kg_root", None) or services.configured_paths().kg_root,
                      getattr(opts, "state_dir", None) or state_dir())
    if opts.command == "query":
        return services.query_graph(services.configured_paths().node_ai, QueryRequest(opts.text, opts.limit))
    if opts.command == "doctor":
        from node_ai_runtime import doctor_report
        return doctor_report(live=bool(getattr(opts, "live", False)))
    if opts.command == "profiles":
        if opts.action == "show":
            profile_id = getattr(opts, "profile_id", None)
            if not profile_id:
                raise ServiceError("INVALID_ARGUMENT", "profiles show requires --id PROFILE_ID.", 2)
            return services.profile_show(profile_id)
        return services.profiles_list()
    if opts.command == "miners":
        if opts.action == "status":
            return services.miners_status()
        return services.miners_list()
    if opts.command == "tools":
        if opts.action == "categories":
            from tools.catalog import categories as _cats
            return {"schema_version": "node-ai-tools-categories-v1", "categories": list(_cats())}
        return services.tools_catalog(getattr(opts, "category", None))
    if opts.command == "viz":
        db_target = getattr(opts, "db", None) or services.configured_paths().node_ai
        return services.viz_generate(
            db_target,
            prompt=getattr(opts, "prompt", ""),
            mode=getattr(opts, "mode", None),
            center=getattr(opts, "center", None),
            max_nodes=getattr(opts, "max_nodes", None),
            offline=bool(getattr(opts, "offline", False)),
        )
    if opts.command == "search-all":
        return services.multi_kg_search(
            opts.text,
            services.configured_paths().kg_root,
            top_kgs=getattr(opts, "top_kgs", 3),
            limit=getattr(opts, "limit", 10),
            no_llm=bool(getattr(opts, "no_llm", False)),
        )
    if opts.command == "build-kg":
        return services.build_kg(
            opts.source,
            opts.name,
            offline=bool(getattr(opts, "offline", False)),
            max_files=getattr(opts, "max_files", 500),
            preset=getattr(opts, "preset", "generic"),
            include_all_stacks=bool(getattr(opts, "all_stacks", False)),
        )
    if opts.command == "bridge-kgs":
        return services.bridge_kgs(
            opts.kg_a,
            opts.kg_b,
            offline=bool(getattr(opts, "offline", False)),
            max_proposals=getattr(opts, "max_proposals", 25),
        )
    if opts.command == "os":
        return services.run_os_request(
            opts.request,
            local=bool(getattr(opts, "local", False)),
            approved=bool(getattr(opts, "approve", False)),
        )
    if opts.command == "summarize":
        return services.summarize_workflow(
            opts.target,
            offline=bool(getattr(opts, "offline", False)),
            local=bool(getattr(opts, "local", False)),
        )
    if opts.command == "scaffold":
        return services.scaffold_workflow(
            opts.spec,
            opts.out,
            offline=bool(getattr(opts, "offline", False)),
            local=bool(getattr(opts, "local", False)),
            approved=bool(getattr(opts, "approve", False)),
        )
    if opts.command == "review":
        return services.review_workflow(
            opts.path,
            offline=bool(getattr(opts, "offline", False)),
            local=bool(getattr(opts, "local", False)),
        )
    if opts.command == "playground":
        if opts.action == "runtime":
            return services.playground_runtime()
        if opts.action == "experts":
            return services.playground_experts()
        if opts.action == "explain":
            return services.playground_explain(opts.cascade)
        if opts.action == "run":
            if not hasattr(opts, "query") or not opts.query.strip():
                raise ServiceError("INVALID_ARGUMENT", "playground run requires --query TEXT.", 2)
            return services.playground_run(opts.cascade, opts.query)
        if opts.action == "ablate":
            if not hasattr(opts, "query") or not opts.query.strip():
                raise ServiceError("INVALID_ARGUMENT", "playground ablate requires --query TEXT.", 2)
            if not hasattr(opts, "drop") or not opts.drop.strip():
                raise ServiceError("INVALID_ARGUMENT", "playground ablate requires --drop EXPERT_ID.", 2)
            return services.playground_ablate(opts.cascade, opts.query, opts.drop)
    if opts.command == "providers":
        generation_options = ("input", "system_input", "model", "provider", "profile", "response_schema", "endpoint",
                              "api_key_file", "max_output_tokens", "temperature", "timeout_seconds",
                              "reasoning_effort")
        if opts.action == "status":
            if any(hasattr(opts, name) for name in generation_options):
                raise ServiceError("INVALID_ARGUMENT", "Generation options require providers generate.", 2)
            return services.provider_status()
        provider = getattr(opts, "provider", "local")
        if provider != "local" and (hasattr(opts, "endpoint") or hasattr(opts, "api_key_file")):
            raise ServiceError("INVALID_ARGUMENT", "--endpoint and --api-key-file apply only to --provider local.", 2)
        if provider != "local" and hasattr(opts, "response_schema"):
            raise ServiceError("INVALID_ARGUMENT", f"--response-schema applies only to --provider local; '{provider}' has no schema support.", 2)
        if provider != "openai" and hasattr(opts, "reasoning_effort"):
            raise ServiceError("INVALID_ARGUMENT", f"--reasoning-effort applies only to --provider openai; '{provider}' does not support it.", 2)
        # Resolved before any input is read so a bad schema never consumes the prompt on stdin.
        structured_output = None
        if hasattr(opts, "response_schema"):
            structured_output = _read_response_schema(opts.response_schema)
        messages = []
        if hasattr(opts, "system_input"):
            messages.append(GenerationMessage("system", _read_generation_input(opts.system_input, "system input")))
        messages.append(GenerationMessage("user", _read_generation_input(getattr(opts, "input", "-"), "prompt")))
        if provider == "local":
            model = getattr(opts, "model", None) or os.environ.get("NODE_AI_LOCAL_MODEL")
            if not model:
                raise ServiceError("PROVIDER_NOT_CONFIGURED", "Set NODE_AI_LOCAL_MODEL or pass --model.", 2)
        else:
            model = getattr(opts, "model", None)
            if not model:
                raise ServiceError("PROVIDER_NOT_CONFIGURED", f"--model is required for --provider {provider}.", 2)
        if hasattr(opts, "profile"):
            from .inference_profiles import resolve_inference_settings
            settings = resolve_inference_settings(
                opts.profile,
                temperature=getattr(opts, "temperature", None),
                max_output_tokens=getattr(opts, "max_output_tokens", None),
                timeout_seconds=getattr(opts, "timeout_seconds", None),
            )
            max_out = settings.max_output_tokens
            temp = settings.temperature
            timeout = settings.timeout_seconds
        else:
            max_out = getattr(opts, "max_output_tokens", 256)
            temp = getattr(opts, "temperature", 0.0)
            timeout = getattr(opts, "timeout_seconds", 45.0)
        request = GenerationRequest(
            tuple(messages), model,
            max_out,
            temp,
            timeout,
            structured_output=structured_output,
            reasoning_effort=getattr(opts, "reasoning_effort", None),
        )
        if provider == "local":
            return services.generate_text(
                request,
                endpoint=getattr(opts, "endpoint", None),
                api_key_file=getattr(opts, "api_key_file", None),
            )
        return services.generate_remote(provider, request)
    if opts.command == "memory":
        return services.memory_action(
            opts.action,
            key=getattr(opts, "key", None),
            value=getattr(opts, "value", None),
            tags=getattr(opts, "tags", ""),
            query=getattr(opts, "query", None),
            entry_id=getattr(opts, "entry_id", None),
            limit=getattr(opts, "limit", 20),
        )
    if opts.command == "lab":
        return services.lab_action(
            opts.action,
            workflow=getattr(opts, "workflow", None),
            approved=bool(getattr(opts, "approve", False)),
            db_path=getattr(opts, "db", None),
        )
    if opts.command == "studio" and opts.action == "graphs":
        return services.graph_catalog(services.configured_paths().kg_root)
    if opts.command == "train" and opts.action == "catalog":
        return services.research_catalog()
    if opts.command == "atlas":
        return _atlas(opts)
    if opts.command == "codex":
        from pathlib import Path
        from . import codex_knowledge, codex_publication
        if opts.action == "publish":
            candidate = getattr(opts, "db", None)
            if not candidate or not opts.expected_digest or not opts.expected_sha256:
                raise ServiceError(
                    "INVALID_ARGUMENT",
                    "codex publish requires --db CANDIDATE, --expected-digest LOGICAL_SHA256, and --expected-sha256 FILE_SHA256.",
                    2,
                )
            return codex_publication.publish(
                Path(candidate), services.configured_paths().kg_root, opts.expected_digest, opts.expected_sha256,
                replace=opts.replace_existing,
                receipt_path=Path(opts.receipt) if opts.receipt else None,
            )
        if opts.action == "rollback":
            if not opts.backup or not opts.expected_sha256:
                raise ServiceError("INVALID_ARGUMENT", "codex rollback requires --backup FILE and --expected-sha256 SHA256.", 2)
            return codex_publication.rollback(
                services.configured_paths().kg_root, Path(opts.backup), opts.expected_sha256,
                receipt_path=Path(opts.receipt) if opts.receipt else None,
            )
        path = codex_knowledge.resolve_db(getattr(opts, "db", None))
        if opts.action in ("query", "ask", "show") and not (opts.text and opts.text.strip()):
            raise ServiceError("INVALID_ARGUMENT", f"codex {opts.action} requires text or an identifier.", 2)
        if opts.action == "status":
            return codex_knowledge.status(path)
        if opts.action == "query":
            return codex_knowledge.query(path, opts.text, opts.limit)
        if opts.action == "show":
            return codex_knowledge.show(path, opts.text)
        if opts.action == "ask":
            return codex_knowledge.ask(path, opts.text, min(opts.limit, 20))
        if opts.action == "sources":
            return codex_knowledge.list_sources(path)
        if opts.action == "conflicts":
            return codex_knowledge.conflicts(path)
        if opts.action == "coverage":
            return codex_knowledge.coverage(path)
        if opts.action == "indexes":
            return codex_knowledge.indexes(path)
        if opts.action == "visualize":
            center = opts.center or opts.text
            scope = "neighborhood" if center and opts.scope == "overview" else opts.scope
            visual_limit = opts.visual_limit if opts.visual_limit is not None else (160 if opts.mode == "3d" else 1500)
            edge_limit = opts.edge_limit if opts.edge_limit is not None else (320 if opts.mode == "3d" else 5000)
            return codex_knowledge.visualize(
                path,
                Path(opts.output) if opts.output else None,
                visual_limit,
                edge_limit=edge_limit,
                scope=scope,
                center=center,
                depth=opts.depth,
                layout=opts.layout,
                mode=opts.mode,
            )
        if opts.action == "update":
            data = codex_knowledge.status(path)
            data.update(update_checked=bool(opts.check), update_performed=False,
                        update_policy="Capture, candidate rebuild, evaluation, diff, and publication are separate gated operations.")
            return data
    return services.capability(opts.command)


def _terminal(text):
    return "".join(c if c.isprintable() or c == "\n" else f"\\u{ord(c):04x}" for c in str(text))


def render(response, json_output=False):
    if json_output:
        print(json.dumps(response.to_dict(), ensure_ascii=True, sort_keys=True))
    elif response.error:
        print(f"{response.error['code']}: {_terminal(response.error['message'])}", file=sys.stderr)
    elif response.command == "query":
        data = response.data
        print(f"Literal graph search · {len(data['matches'])} result(s) · limit {data['limit']}")
        for item in data["matches"]:
            print(f"  [{_terminal(item['id'])}] {_terminal(item['name'])} ({_terminal(item['type'])})")
            if item["excerpt"]:
                print("    " + _terminal(item["excerpt"]).replace("\n", "\n    "))
        print("Source: " + _terminal(data["source_uri"]))
        print("Live source view; not a digest-bound snapshot or semantic ranking.")
    elif response.command == "codex" and isinstance(response.data, dict) and "matches" in response.data:
        data = response.data
        print(f"Codex knowledge · {len(data['matches'])} result(s) · {data['recipe']}")
        for item in data["matches"]:
            print(f"  [{_terminal(item['id'])}] {_terminal(item['name'])} ({_terminal(item['type'])})")
            if item.get("excerpt"):
                print("    " + _terminal(item["excerpt"][:300]).replace("\n", "\n    "))
            citation = item.get("citation", {})
            print(f"    source={_terminal(citation.get('source_id'))} lines={citation.get('line_start')}-{citation.get('line_end')} legs={','.join(item.get('legs', []))}")
        if data.get("no_evidence"):
            print("No supporting evidence found.")
    elif isinstance(response.data, dict) and "available_actions" in response.data:
        data = response.data
        print(f"{data['name']} · available: {', '.join(data['available_actions'])}")
        if data["planned_actions"]:
            print("Not built yet: " + ", ".join(data["planned_actions"]))
        print(data["proof_limit"])
        for key in ("engine_present", "artifact_present", "freshness"):
            if key in data:
                print(f"{key}: {data[key]}")
    else:
        print(json.dumps(response.data, indent=2, ensure_ascii=True, sort_keys=True))


def run(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    options = list(option_positions(argv))
    # Only an option, never a positional value following --, is an alias.
    legacy_doctor = any(arg == "--doctor" for _, arg in options)
    if legacy_doctor:
        argv[next(index for index, arg in options if arg == "--doctor")] = "doctor"
    json_output = any(arg == "--json" for _, arg in options)
    command = "unknown"
    try:
        opts = build_parser().parse_args(argv)
        json_output = getattr(opts, "json", False)
        command = opts.command
        from node_ai_runtime import bootstrap
        config_args = [value for flag in PATH_FLAGS for value in
                       ([flag, getattr(opts, flag[2:].replace("-", "_"))]
                        if hasattr(opts, flag[2:].replace("-", "_")) else [])]
        with redirect_stderr(io.StringIO()):
            try:
                bootstrap(config_args)
            except SystemExit:
                raise ServiceError("CONFIG_INVALID", "Cannot load configuration; check the env file and path options.", 2) from None
        data = dispatch(opts)
        if legacy_doctor and json_output:
            print(json.dumps(data, sort_keys=True))
        else:
            render(Response(command, data), json_output)
        return 0
    except ServiceError as exc:
        render(Response(command, error={"code": exc.code, "message": str(exc)}), json_output)
        return exc.exit_code
    except (OSError, ValueError):
        render(Response(command, error={"code": "RESOURCE_UNAVAILABLE", "message": "A local resource could not be inspected."}), json_output)
        return 1
    except KeyboardInterrupt:
        render(Response(command, error={"code": "CANCELLED", "message": "Command cancelled."}), json_output)
        return 130


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if wants_workspace(argv):
        return run(argv)
    from node_ai_repl import main as legacy_main
    original = sys.argv
    try:
        sys.argv = [original[0], *argv]
        return legacy_main(legacy_only=True)
    finally:
        sys.argv = original
