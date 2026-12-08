"""Early configuration and read-only baseline diagnostics (stdlib only)."""
from __future__ import annotations

import argparse
from contextlib import closing
import importlib.util
import json
import os
from pathlib import Path
import re
import shlex
import sqlite3
import sys

PROJECT_ROOT = Path(__file__).resolve().parent
_PROVENANCE = {}
_PATH_KEYS = ("NLKE_KG_ROOT", "NLKE_NODE_AI_DB", "NLKE_UNIFIED_DB",
              "NLKE_CODE_KG_DB", "NLKE_ERROR_DB", "NLKE_DOC_EMBEDDINGS_DB",
              "NLKE_STATE_DIR")


def _dotenv(path):
    """Read literal single-line dotenv assignments; never evaluate shell code."""
    values = {}
    for number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        key, sep, raw = line.partition("=")
        key = key.strip()
        if not sep or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
            raise ValueError(f"Invalid dotenv assignment at {path}:{number}")
        raw = raw.strip()
        if raw.startswith(("'", '"')):
            try:
                parts = shlex.split(raw, comments=True, posix=True)
            except ValueError:
                raise ValueError(f"Invalid dotenv quoting at {path}:{number}") from None
            if len(parts) != 1:
                raise ValueError(f"Invalid dotenv value at {path}:{number}")
            value = parts[0]
        else:
            value = re.split(r"\s+#", raw, maxsplit=1)[0].rstrip()
        values[key] = value
    return values


def bootstrap(argv=None):
    """Load env then apply CLI overrides before shared_config is imported."""
    parser = argparse.ArgumentParser(add_help=False)
    for flag in ("kg-root", "db", "env-file", "state-dir"):
        parser.add_argument("--" + flag)
    parser.add_argument("--doctor", action="store_true")
    parser.add_argument("--json", action="store_true")
    opts, opts.remaining_args = parser.parse_known_args(argv)
    provenance = {"env_file": None, "env_file_source": "none", "paths": {}}
    exported = set(os.environ)
    if opts.env_file:
        env_file = Path(opts.env_file).expanduser().resolve()
        if not env_file.is_file():
            parser.error(f"Environment file does not exist: {env_file}")
        source = "explicit"
    else:
        env_file = PROJECT_ROOT / ".env"
        source = "project"
        if not env_file.is_file():
            env_file = PROJECT_ROOT.parent / "node-ai-unified" / ".env"
            source = "donor-fallback"
    if env_file.is_file():
        try:
            env_values = _dotenv(env_file)
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
        for key, value in env_values.items():
            os.environ.setdefault(key, value)
        provenance.update(env_file=str(env_file), env_file_source=source)
        for key in _PATH_KEYS:
            if key in env_values and key not in exported:
                # A dotenv relative path is relative to that file, never the caller cwd.
                p = Path(os.environ[key]).expanduser()
                if not p.is_absolute():
                    os.environ[key] = str((env_file.parent / p).resolve())
                provenance["paths"][key] = source
    for key in _PATH_KEYS:
        if key in exported:
            provenance["paths"][key] = "environment"
    for attr, key in (("kg_root", "NLKE_KG_ROOT"),
                      ("db", "NLKE_NODE_AI_DB"), ("state_dir", "NLKE_STATE_DIR")):
        value = getattr(opts, attr)
        if value is not None:
            os.environ[key] = str(Path(value).expanduser().resolve())
            provenance["paths"][key] = "cli"
    _PROVENANCE.clear()
    _PROVENANCE.update(provenance)
    opts.config_provenance = provenance
    return opts


def state_dir():
    env_state = os.environ.get("NLKE_STATE_DIR")
    if env_state is not None:
        return Path(env_state).expanduser().resolve()
    xdg = os.environ.get("XDG_STATE_HOME")
    if xdg is not None:
        base = Path(xdg)
    else:
        try:
            base = Path.home() / ".local" / "state"
        except RuntimeError:
            base = Path.cwd() / ".local" / "state"
    return (base / "node-ai").expanduser().resolve()


def _database_status(path):
    result = {"path": str(path), "exists": path.is_file()}
    if not result["exists"]:
        result["status"] = "missing"
        return result
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
            names = {row[0] for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            result["tables"] = sorted(names)
            node_table = next((n for n in ("nodes", "unified_nodes", "entities", "kg_nodes", "kg_entities", "content_nodes")
                               if n in names), None)
            if node_table:
                result["node_table"] = node_table
                result["node_columns"] = [row[1] for row in conn.execute(
                    'PRAGMA table_info("' + node_table + '")')]
                result["status"] = "graph-candidate"
            else:
                result["status"] = "support-database"
    except sqlite3.Error as exc:
        result["status"] = "unreadable"
        result["error"] = type(exc).__name__
    return result


def doctor_report():
    """Inspect configured resources; do not import providers or contact servers."""
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        from shared_config import get_kg_paths
        paths = get_kg_paths()
    graphs = [_database_status(p) for p in sorted(paths.kg_root.glob("*.db"))]
    index_paths = [
        paths.kg_root / "miner_results.db",
        PROJECT_ROOT.parent / "kgs" / "miner_results.db",
        PROJECT_ROOT.parent / "graph" / "reasoning-graph" / "systems" / "eco-system" / "extra" / "kgs" / "miner_results.db",
        state_dir() / "miner_results.db",
    ]
    miner_env = os.environ.get("NLKE_MINER_RESULTS_DB")
    if miner_env:
        index_paths.insert(0, Path(miner_env).expanduser().resolve())
    return {
        "schema_version": 1,
        "interpreter": {"executable": sys.executable, "version": sys.version.split()[0]},
        "config": {**{name: str(getattr(paths, name)) for name in
                    ("kg_root", "node_ai", "unified_master", "code_kg", "error_db",
                     "doc_embeddings")}, "state_dir": str(state_dir())},
        "provenance": dict(_PROVENANCE),
        "dependencies": {name: importlib.util.find_spec(name) is not None
                         for name in ("anthropic", "numpy", "sklearn", "rich", "dotenv")},
        "providers": {
            "openai": {
                "configured": bool(os.environ.get("OPENAI_API_KEY")),
                "default_model": os.environ.get("NODE_AI_OPENAI_MODEL", "gpt-6-luna"),
                "reasoning_effort": os.environ.get("NODE_AI_REASONING_EFFORT", "medium"),
                "primary": True,
                "client_initialized": False,
                "live_request_succeeded": None,
            },
            "anthropic": {
                "configured": bool(os.environ.get("ANTHROPIC_API_KEY")),
                "client_initialized": False,
                "live_request_succeeded": None,
            },
        },
        "graphs": [item for item in graphs if item["status"] == "graph-candidate"],
        "support_databases": [item for item in graphs if item["status"] != "graph-candidate"],
        "primary_database": _database_status(paths.node_ai),
        "indexes": [{"path": str(p), "exists": p.is_file(),
                     "compatibility": "not-verified" if p.is_file() else "unavailable"}
                    for p in dict.fromkeys(index_paths)],
    }


def print_doctor(json_output=False):
    report = doctor_report()
    if json_output:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print("Node AI baseline diagnostics")
        for key, value in report["config"].items():
            print(f"  {key}: {value}")
        print("  environment source:", report["provenance"].get("env_file_source", "not-bootstrapped"))
        print("  dependencies:", ", ".join(f"{k}={'available' if v else 'missing'}"
                                              for k, v in report["dependencies"].items()))
        print("  primary database:", report["primary_database"]["status"])
        print("  graph candidates:", len(report["graphs"]))
        openai_info = report["providers"]["openai"]
        print(
            f"  OpenAI (primary) configured: {openai_info['configured']} "
            f"(model={openai_info['default_model']}, effort={openai_info['reasoning_effort']})"
        )
        print("  Anthropic configured:", report["providers"]["anthropic"]["configured"])
        print("  live provider check: not performed")
    return report


if __name__ == "__main__":
    options = bootstrap()
    print_doctor(options.json)
