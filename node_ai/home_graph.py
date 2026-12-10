"""Publish and inspect the source-derived Node-AI home graph."""

import ast
import json
import re
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from node_ai_runtime import PROJECT_ROOT, state_dir


def home(state=None):
    return Path(state or state_dir()) / "built_kgs" / "Node-AI.db"


def build(state=None):
    from node_ai.command_router import build_command_registry
    from node_ai.os_harness import OS_TOOL_SPECS
    from node_ai.services import CAPABILITIES
    from node_ai.user_settings import DEFAULT_SETTINGS

    try:
        from repl.ui.smart_completer import SLASH_COMMANDS
    except ModuleNotFoundError:
        tree = ast.parse((PROJECT_ROOT / "repl/ui/smart_completer.py").read_bytes())
        SLASH_COMMANDS = next(
            ast.literal_eval(n.value)
            for n in tree.body
            if isinstance(n, ast.AnnAssign)
            and isinstance(n.target, ast.Name)
            and n.target.id == "SLASH_COMMANDS"
        )
    from node_ai.cli import build_parser
    from node_ai.command_router import _top_level_commands
    from node_ai.image_catalog import profiles
    from node_ai.image_studio import doctor
    from node_ai.runtime_registry import LANES

    parsers = _top_level_commands(build_parser())

    path = home(state)
    path.parent.mkdir(parents=True, exist_ok=True)
    candidate = path.with_suffix("." + uuid4().hex)
    try:
        with closing(sqlite3.connect(candidate)) as db, db:
            db.executescript("""
                CREATE TABLE nodes(id TEXT PRIMARY KEY,name TEXT,type TEXT,description TEXT,source TEXT);
                CREATE TABLE edges(from_node TEXT REFERENCES nodes(id),to_node TEXT REFERENCES nodes(id),type TEXT,
                                   PRIMARY KEY(from_node,to_node,type));
                CREATE TABLE meta(key TEXT PRIMARY KEY,value TEXT);
                CREATE VIRTUAL TABLE search USING fts5(id UNINDEXED,name,description,tokenize='porter unicode61');
                PRAGMA foreign_keys=ON;
            """)
            hashes = {}

            def add(kind, name, description, source):
                key = f"{kind}:{name}"
                db.execute(
                    "INSERT OR IGNORE INTO nodes VALUES(?,?,?,?,?)",
                    (key, name, kind, description, source),
                )
                file = PROJECT_ROOT / source.split("#")[0]
                if file.is_file() and str(file) not in hashes:
                    hashes[str(file)] = sha256(file.read_bytes()).hexdigest()
                return key

            def edge(a, b, relation):
                db.execute(
                    "INSERT OR IGNORE INTO edges VALUES(?,?,?)", (a, b, relation)
                )

            for cap in CAPABILITIES:
                add("capability", cap.name, cap.proof_limit, "node_ai/services.py")
            for route in build_command_registry().commands:
                key = add(
                    "command",
                    "node-ai " + " ".join(route.cli_prefix),
                    route.description
                    + " "
                    + parsers[route.cli_prefix[0]].format_usage().strip()
                    + " "
                    + json.dumps(route.to_dict()),
                    "node_ai/command_router.py",
                )
                cap = add(
                    "capability",
                    route.cli_prefix[0],
                    route.description,
                    "node_ai/cli.py",
                )
                edge(cap, key, "exposed_as")
            for name, desc in SLASH_COMMANDS.items():
                add("slash", name, desc, "repl/ui/smart_completer.py")
            for file in [
                *sorted((PROJECT_ROOT / "repl/handlers").glob("*.py")),
                PROJECT_ROOT / "node_ai/engineering_ui.py",
                PROJECT_ROOT / "node_ai/workflows/design_interview.py",
                PROJECT_ROOT / "node_ai/workflows/plan_workflow.py",
            ]:
                tree = ast.parse(file.read_bytes())
                for fn in (
                    node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)
                ):
                    dispatched = set()
                    for cmp in (
                        node for node in ast.walk(fn) if isinstance(node, ast.Compare)
                    ):
                        if not isinstance(cmp.left, ast.Name) or cmp.left.id != "cmd":
                            continue
                        dispatched.update(
                            n.value
                            for n in ast.walk(cmp)
                            if isinstance(n, ast.Constant)
                            and isinstance(n.value, str)
                            and n.value in SLASH_COMMANDS
                        )
                    for command in dispatched:
                        symbol = add(
                            "symbol",
                            file.stem + "." + fn.name,
                            "Slash command handler",
                            file.relative_to(PROJECT_ROOT).as_posix()
                            + f"#L{fn.lineno}",
                        )
                        edge("slash:" + command, symbol, "implemented_by")
                for node in ast.walk(ast.parse(file.read_bytes())):
                    if isinstance(node, ast.FunctionDef) and node.name.startswith(
                        "do_"
                    ):
                        add(
                            "repl",
                            node.name[3:],
                            ast.get_docstring(node) or node.name,
                            file.relative_to(PROJECT_ROOT).as_posix()
                            + f"#L{node.lineno}",
                        )
            ledger = PROJECT_ROOT / "docs/capabilities.json"
            entries = (
                json.loads(ledger.read_text(encoding="utf-8"))["commands"]
                if ledger.is_file()
                else []
            )
            for entry in entries:
                target = "repl:" + entry["command"]
                ref = add(
                    "reference",
                    entry["command"],
                    json.dumps(entry),
                    "docs/capabilities.json",
                )
                if db.execute("SELECT 1 FROM nodes WHERE id=?", (target,)).fetchone():
                    edge(target, ref, "documented_by")
            for name, value in DEFAULT_SETTINGS.items():
                key = add(
                    "setting",
                    name,
                    f"Factory default {json.dumps(value)}. Change with /settings set {name} <value>.",
                    "node_ai/user_settings.py",
                )
                edge("slash:/settings", key, "configures")
            menu_source = "repl/ui/settings_menu.py"
            for node in ast.walk(ast.parse((PROJECT_ROOT / menu_source).read_bytes())):
                if (
                    not isinstance(node, ast.Call)
                    or not isinstance(node.func, ast.Attribute)
                    or node.func.attr != "add_row"
                ):
                    continue
                if len(node.args) != 4 or not all(
                    isinstance(node.args[i], ast.Constant) for i in (0, 1, 3)
                ):
                    continue
                number, label, hint = [node.args[i].value for i in (0, 1, 3)]
                if isinstance(number, str) and number.isdigit():
                    row = add(
                        "menu",
                        label,
                        f"/settings option {number}. {hint}",
                        menu_source + f"#L{node.lineno}",
                    )
                    edge("slash:/settings", row, "exposes")
                    for value in ast.walk(node.args[2]):
                        if (
                            isinstance(value, ast.Constant)
                            and isinstance(value.value, str)
                            and value.value in DEFAULT_SETTINGS
                        ):
                            edge(row, "setting:" + value.value, "configures")
            for spec in OS_TOOL_SPECS:
                key = add(
                    "tool",
                    spec["name"],
                    f"Tier {spec['tier']}. {spec['description']} "
                    + json.dumps(spec["parameters"]),
                    "node_ai/os_harness.py",
                )
                edge("slash:/tools", key, "lists")
                if spec["tier"] == 3:
                    edge(key, "setting:tier3_policy", "configured_by")
            for lane in LANES:
                for endpoint in lane.endpoints:
                    add(
                        "runtime",
                        endpoint.alias or endpoint.role,
                        endpoint.note,
                        "node_ai/runtime_registry.py",
                    )
            catalog = profiles(state)
            preset_file = Path(state or state_dir()) / "image-presets.json"
            user_presets = json.loads(preset_file.read_text(encoding="utf-8")) if preset_file.exists() else {}
            for name, profile in catalog.items():
                key = add(
                    "image_model",
                    name,
                    json.dumps(profile, ensure_ascii=False),
                    "node_ai/image_studio.py",
                )
                edge("slash:/image", key, "supports")
                edge("slash:/imagen-gen", key, "supports")
                for title, settings in user_presets.get(name, {}).items():
                    public = {k: v for k, v in settings.items() if k != "master"}
                    entry = add("preset", f"{name} saved {title}", json.dumps(public), "local image presets")
                    edge(key, entry, "configured_by")
                observed = doctor(name, state)
                observation = {
                    k: observed[k]
                    for k in (
                        "checked",
                        "gpu",
                        "missing",
                        "files",
                        "runtime_probe",
                        "last_success",
                    )
                }
                edge(
                    key,
                    add(
                        "installation",
                        name + " availability",
                        json.dumps(observation),
                        "local image doctor",
                    ),
                    "observed_as",
                )
                if profile["family"] == "unconfigured":
                    continue
                for preset in ("preview", "final"):
                    width, height, steps, cfg = profile[preset]
                    recipe = f"{name} {preset}: {width} x {height}, {steps} Euler steps, CFG {cfg}. CPU offload. Configured preset."
                    edge(
                        key,
                        add(
                            "preset",
                            name + " " + preset,
                            recipe,
                            "node_ai/image_studio.py",
                        ),
                        "configured_by",
                    )
                edge(
                    key,
                    add(
                        "prompt",
                        name + " prompting",
                        profile["template"] + " Example: " + profile["example"],
                        "node_ai/image_studio.py",
                    ),
                    "prompted_with",
                )
                for url in profile["sources"]:
                    edge(
                        key,
                        add("source", url, url, "node_ai/image_studio.py"),
                        "documented_by",
                    )
                for component in (
                    list(profile.get("overrides", {}))
                    + profile["components"]
                    + ([profile["edit_requires"]] if "edit_requires" in profile else [])
                ):
                    edge(
                        key,
                        add(
                            "component", component, component, "node_ai/image_studio.py"
                        ),
                        "requires",
                    )
            for title, desc, source, command in (
                (
                    "design asset",
                    "Render two seeded previews and review the selected PNG for a project. /design asset <project> assets/hero.png <model> <prompt>",
                    "node_ai/design_asset.py",
                    "/design",
                ),
                (
                    "cascade ablation",
                    "Compare the contribution of a stage with node-ai playground ablate --cascade ID --drop STAGE --query TEXT",
                    "node_ai/cascade.py",
                    "node-ai playground ablate",
                ),
                (
                    "reviewed bridges",
                    "Inspect a proposed connection between project graphs, evidence, and approval using node-ai bridges show.",
                    "node_ai/bridges.py",
                    "node-ai bridges show",
                ),
            ):
                node = add("workflow", title, desc, source)
                edge(
                    ("slash:" if command.startswith("/") else "command:") + command,
                    node,
                    "supports",
                )
            for name in ("/design", "/plan"):
                key = add(
                    "workflow",
                    name + " resume",
                    "Recover interrupted work. Check output hashes, reconcile pending writes, ask before repeating uncertain shell commands.",
                    "node_ai/workflows/build_run.py#resume",
                )
                edge("slash:" + name, key, "supports")
            for file in sorted((PROJECT_ROOT / "tests_baseline").glob("test*.py")):
                for test in ast.walk(ast.parse(file.read_bytes())):
                    if not isinstance(
                        test, ast.FunctionDef
                    ) or not test.name.startswith("test_"):
                        continue
                    if "resume" not in test.name and "interrupted" not in test.name:
                        continue
                    key = add(
                        "test",
                        test.name,
                        "Defined regression coverage",
                        file.relative_to(PROJECT_ROOT).as_posix() + f"#L{test.lineno}",
                    )
                    for prefix in ("/design", "/plan"):
                        edge(
                            "workflow:" + prefix + " resume",
                            key,
                            "has_related_test",
                        )
            for file in sorted(
                (Path(state or state_dir()) / "runs").glob("*/record.json")
            ):
                record = json.loads(file.read_text(encoding="utf-8"))
                if (
                    record.get("kind") in {"design", "plan"}
                    and record.get("status") == "verified"
                ):
                    command = "slash:/" + record["kind"]
                    summary = f"Verified {len(record['done'])} steps in run {record['id']}. Plan revision {record['revision']}."
                    edge(
                        command,
                        add("receipt", record["id"], summary, "local build journal"),
                        "verified_by",
                    )
            rendered = {}
            for file in sorted(
                (Path(state or state_dir()) / "images").glob("*/receipt.json")
            ):
                receipt = json.loads(file.read_text(encoding="utf-8"))
                model = "image_model:" + str(receipt.get("model", ""))
                if (
                    receipt.get("status") == "rendered"
                    and db.execute(
                        "SELECT 1 FROM nodes WHERE id=?", (model,)
                    ).fetchone()
                ):
                    if receipt.get("output_sha256"):
                        rendered[receipt["output_sha256"]] = (
                            "receipt:" + file.parent.name
                        )
                    safe = {
                        k: receipt.get(k)
                        for k in (
                            "model",
                            "task",
                            "seed",
                            "width",
                            "height",
                            "steps",
                            "seconds",
                            "request_seconds",
                            "cfg",
                            "mmap",
                            "peak_device_memory_mib",
                            "time",
                            "hashes",
                            "profile",
                        )
                    }
                    evidence = add(
                        "receipt",
                        file.parent.name,
                        json.dumps(safe),
                        "local render receipt",
                    )
                    edge(model, evidence, "verified_by")
                    name, preset = receipt["model"], receipt.get("profile")
                    settings = [
                        receipt.get(k) for k in ("width", "height", "steps", "cfg")
                    ]
                    if (
                        preset in {"preview", "final"}
                        and catalog[name].get(preset) == settings
                    ):
                        edge("preset:" + name + " " + preset, evidence, "verified_by")
            if rendered:
                for file in (Path(state or state_dir()) / "changes").glob(
                    "*/record.json"
                ):
                    record = json.loads(file.read_text(encoding="utf-8"))
                    if record["status"] != "applied":
                        continue
                    for item in record["items"]:
                        receipt = rendered.get(item.get("applied_hash"))
                        if item.get("accepted") and receipt:
                            asset = str(Path(record["root"]) / item["to"])
                            node = add(
                                "asset",
                                asset,
                                "Reviewed project image change " + record["id"],
                                "local change journal",
                            )
                            edge(node, receipt, "generated_by")
            db.execute("INSERT INTO search SELECT id,name,description FROM nodes")
            db.executemany(
                "INSERT INTO meta VALUES(?,?)",
                [
                    ("schema", "node-ai-home-v1"),
                    ("built", datetime.now(timezone.utc).isoformat()),
                    ("sources", json.dumps(hashes)),
                ],
            )
            if (
                db.execute("PRAGMA integrity_check").fetchone()[0] != "ok"
                or db.execute("PRAGMA foreign_key_check").fetchone()
            ):
                raise ValueError("Home graph validation failed")
        if path.exists():
            with closing(
                sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
            ) as previous:
                if previous.execute(
                    "SELECT value FROM meta WHERE key='schema'"
                ).fetchone() != ("node-ai-home-v1",):
                    raise ValueError("Existing Node-AI.db has a different schema")
            # Publishing into the existing database lets an open Windows REPL keep its reader.
            deadline = time.monotonic() + 8

            def bounded(status, remaining, total):
                if (
                    status in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)
                    and time.monotonic() > deadline
                ):
                    raise ValueError(
                        "Home graph is busy. Retry after the current query."
                    )

            with (
                closing(sqlite3.connect(candidate)) as source,
                closing(sqlite3.connect(path)) as dest,
            ):
                source.backup(dest, pages=256, progress=bounded, sleep=0.1)
        else:
            candidate.replace(path)
    finally:
        candidate.unlink(missing_ok=True)
    return inspect("status", "", state)


def inspect(action, question="", state=None):
    path = home(state)
    if action == "build":
        return build(state)
    if not path.is_file():
        return {"available": False, "path": str(path), "next": "node-ai self build"}
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        if action == "status":
            return {
                "available": True,
                "path": str(path),
                "built": db.execute(
                    "SELECT value FROM meta WHERE key='built'"
                ).fetchone()[0],
                "counts": dict(
                    db.execute("SELECT type,count(*) FROM nodes GROUP BY type")
                ),
            }
        if action == "coverage":
            return {
                "without_verification": [
                    r[0]
                    for r in db.execute(
                        "SELECT name FROM nodes WHERE type IN ('capability','workflow','image_model') AND id NOT IN(SELECT from_node FROM edges WHERE type='verified_by')"
                    )
                ]
            }
        if action == "conflicts":
            hashes = json.loads(
                db.execute("SELECT value FROM meta WHERE key='sources'").fetchone()[0]
            )
            declared = {
                r[0]
                for r in db.execute("SELECT name FROM nodes WHERE type='reference'")
            }
            actual = {
                r[0] for r in db.execute("SELECT name FROM nodes WHERE type='repl'")
            }
            return {
                "undocumented_handlers": sorted(actual - declared),
                "documented_without_handler": sorted(declared - actual),
                "changed_sources": [
                    f
                    for f, h in hashes.items()
                    if not Path(f).is_file()
                    or sha256(Path(f).read_bytes()).hexdigest() != h
                ],
            }
        for mentioned in re.findall(r"(?<![\w/])/[a-z][\w-]*", question.lower()):
            if not db.execute(
                "SELECT 1 FROM nodes WHERE type='slash' AND name=?", (mentioned,)
            ).fetchone():
                return {
                    "matches": [],
                    "message": "No registered command found: " + mentioned,
                }
        words = [
            w
            for w in re.findall(r"[\w]+", question.lower())
            if w
            not in {
                "can",
                "i",
                "you",
                "what",
                "my",
                "do",
                "how",
                "the",
                "is",
                "to",
                "a",
                "of",
                "does",
                "node",
                "ai",
            }
        ]
        if not words:
            if action == "palette":
                return {
                    "matches": [
                        dict(row)
                        for row in db.execute(
                            "SELECT * FROM nodes WHERE type='slash' ORDER BY name"
                        )
                    ]
                }
            return {"matches": []}
        exact = db.execute(
            "SELECT * FROM nodes WHERE lower(name)=lower(?)", (question,)
        ).fetchall()
        if (
            not exact
            and question.startswith("/")
            and not any(c.isspace() for c in question)
        ):
            return {"matches": [], "message": "No registered command found"}
        filter_types = (
            " AND nodes.type IN ('command','slash','workflow','repl')"
            if action == "palette"
            else ""
        )
        rows = (
            exact
            or db.execute(
                "SELECT nodes.* FROM search JOIN nodes ON nodes.id=search.id WHERE search MATCH ?"
                + filter_types
                + " ORDER BY bm25(search,0,6,1) LIMIT 8",
                (" OR ".join('"' + w + '"' for w in words[:16]),),
            ).fetchall()
        )
        return {
            "matches": [
                {
                    **dict(row),
                    "relationships": [
                        dict(e)
                        for e in db.execute(
                            "SELECT type,to_node FROM edges WHERE from_node=? LIMIT 24",
                            (row["id"],),
                        )
                    ],
                }
                for row in rows
            ]
        }
