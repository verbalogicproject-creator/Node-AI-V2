"""External graph-lookup domain packs, normalized into one shape.

Two genuinely different, both-working systems, deliberately not one wrapper with two
`--domain-pack` arguments:

- `full_original_system` — this repo's audit-derived subsystem/entry-point/discrepancy catalog,
  queried via `query-full-original-system.py` (`flags/query_factory`), which emits the
  `query-result/v1` envelope.
- `eco_corpus_kg` — the eco-system's own Phase D corpus KG (`.ctx`/`.pb`/code corpus), queried
  via `eco-query.py`'s NLKE `--want-to` primitive, which emits a bare JSON array with a
  different field vocabulary.

Both live outside `node_ai`'s own package tree (one on `/storage/emulated/0`, a FUSE mount; the
other a sibling module in the parent repo) and are never vendored -- consumed as subprocesses,
same discipline `runtime_registry.py` already applies to the Termux serving lanes: declared, not
imported, and every failure mode degrades to an honest empty result rather than raising.

`eco-query.py` also has an `-q`/hybrid auto-query mode (`classify_intent`-routed); it is
deliberately NOT used here. Verified live 2026-09-15: it attempts to lazily spawn a local
embedding model server bound to `:8090` -- the same port `runtime_registry.py`'s `llama-swap`
lane declares -- and crashes with an unhandled traceback when that spawn fails. `--want-to` is
the side-effect-free NLKE structural-match primitive and was verified clean.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any, Callable

SCHEMA_VERSION = "node-ai-graph-hit-v1"

_TIMEOUT_SECONDS = 15
_MAX_OUTPUT_BYTES = 1_048_576


def _pack_root(env_var: str, fallback_rel: tuple[str, ...]) -> str:
    override = os.environ.get(env_var)
    if override:
        return str(Path(override).expanduser().resolve())
    return str(Path(__file__).resolve().parents[1].joinpath(*fallback_rel))


@dataclass(frozen=True)
class GraphHit:
    node_id: str
    label: str
    kind: str
    score: float | None
    pack_id: str


@dataclass(frozen=True)
class DomainPack:
    id: str
    description: str
    cwd: str
    argv_template: tuple[str, ...]  # "{term}" is replaced with the query text, verbatim, as one argv element
    output_contract: str  # "query-result-v1" | "bare-node-array"
    python_executable: str = sys.executable


_PACKS = (
    DomainPack(
        "full_original_system",
        "Audit-derived subsystem/entry-point/discrepancy catalog for this repo.",
        _pack_root("NODE_AI_FULL_SYSTEM_PACK_ROOT", ("external", "full-original-system")),
        ("query-full-original-system.py", "--json", "--find", "--term", "{term}", "--limit", "5"),
        "query-result-v1",
    ),
    DomainPack(
        "eco_corpus_kg",
        "The eco-system's own Phase D corpus KG (.ctx/.pb/code corpus), via eco-query.py --want-to.",
        _pack_root("NODE_AI_ECO_CORPUS_PACK_ROOT", ("external", "eco-system")),
        ("eco-query.py", "--want-to", "{term}", "--json"),
        "bare-node-array",
    ),
)


def domain_packs() -> tuple[DomainPack, ...]:
    return _PACKS


def get_domain_pack(pack_id: str) -> DomainPack | None:
    return next((item for item in _PACKS if item.id == pack_id), None)


def _coerce_score(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _normalize_query_result_v1(payload: Any, pack_id: str) -> tuple[GraphHit, ...]:
    if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
        return ()
    hits = []
    for item in payload["items"]:
        if not isinstance(item, dict):
            continue
        node_id, label = item.get("id"), item.get("label")
        if not isinstance(node_id, str) or not isinstance(label, str):
            continue
        hits.append(GraphHit(node_id, label, str(item.get("kind") or ""), _coerce_score(item.get("score")), pack_id))
    return tuple(hits)


def _normalize_bare_node_array(payload: Any, pack_id: str) -> tuple[GraphHit, ...]:
    if not isinstance(payload, list):
        return ()
    hits = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        node_id, name = item.get("node_id"), item.get("name")
        if not isinstance(node_id, str) or not isinstance(name, str):
            continue
        hits.append(GraphHit(node_id, name, str(item.get("node_type") or ""), _coerce_score(item.get("score")), pack_id))
    return tuple(hits)


_NORMALIZERS = {
    "query-result-v1": _normalize_query_result_v1,
    "bare-node-array": _normalize_bare_node_array,
}


def query_pack(pack_id: str, term: str, *, runner: Callable[..., Any] | None = None) -> tuple[GraphHit, ...]:
    """Run one bounded subprocess query against an external domain pack.

    `runner=` is the offline test seam (mirrors the `opener=`/`ledger=` seams used elsewhere in
    this package): it replaces `subprocess.run`, so no test spawns the real external tool. Every
    failure mode -- unknown pack, empty term, missing tool, timeout, non-zero exit, oversized or
    malformed output -- degrades to an empty tuple rather than raising, matching
    `runtime_registry`'s "absent is a normal offline state" discipline. `term` is passed as a
    single argv element, never through a shell, so no substring of it can inject another flag.
    """
    pack = get_domain_pack(pack_id)
    if pack is None or not isinstance(term, str) or not term.strip():
        return ()
    argv = [pack.python_executable, *(part.replace("{term}", term) for part in pack.argv_template)]
    execute = runner or subprocess.run
    try:
        completed = execute(argv, cwd=pack.cwd, capture_output=True, text=True, timeout=_TIMEOUT_SECONDS)
    except (OSError, subprocess.TimeoutExpired, subprocess.SubprocessError):
        return ()
    if completed.returncode != 0 or len(completed.stdout.encode("utf-8", "replace")) > _MAX_OUTPUT_BYTES:
        return ()
    try:
        payload = json.loads(completed.stdout)
    except ValueError:
        return ()
    normalize = _NORMALIZERS.get(pack.output_contract)
    return normalize(payload, pack.id) if normalize else ()
