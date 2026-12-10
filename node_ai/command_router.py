"""Fail-closed natural-language command proposals derived from the real CLI."""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass, field
import json
import re
from typing import Any, Iterable

from .contracts import ServiceError, StructuredOutputSpec


MAX_PROPOSAL_CHARACTERS = 16384
MAX_MESSAGE_CHARACTERS = 512
MAX_ARGUMENTS = 16
MAX_PROMPT_COMMANDS = 12
_COMMON_DESTINATIONS = {"help", "kg_root", "db", "env_file", "state_dir", "json", "action"}


@dataclass(frozen=True)
class ArgumentSpec:
    name: str
    kind: str
    required: bool
    positional: bool
    option: str | None
    choices: tuple[str, ...] = ()
    minimum: float | None = None
    maximum: float | None = None
    max_length: int | None = None


@dataclass(frozen=True)
class CommandSpec:
    id: str
    cli_prefix: tuple[str, ...]
    effect: str
    enabled: bool
    description: str
    arguments: tuple[ArgumentSpec, ...]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class CommandRegistry:
    commands: tuple[CommandSpec, ...]
    schema_version: str = field(default="node-ai-command-registry-v1", init=False)

    def get(self, command_id: str) -> CommandSpec | None:
        return next((item for item in self.commands if item.id == command_id), None)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def prompt_catalog(self, command_ids: Iterable[str]) -> dict[str, Any]:
        requested = tuple(command_ids)
        if not 1 <= len(requested) <= MAX_PROMPT_COMMANDS or len(set(requested)) != len(requested):
            raise ServiceError("ROUTER_CATALOG_INVALID", "Router prompt catalogs require 1–12 unique command IDs.", 2)
        selected = []
        for command_id in requested:
            spec = self.get(command_id)
            if spec is None or not spec.enabled:
                raise ServiceError("ROUTER_CATALOG_INVALID", "Router prompt catalogs may contain only enabled registered commands.", 2)
            selected.append(spec.to_dict())
        return {"schema_version": "node-ai-router-prompt-catalog-v1", "commands": selected}

    def structured_output(self, command_ids: Iterable[str]) -> StructuredOutputSpec:
        """Build the exact proposal schema for one bounded prompt catalog."""
        requested = tuple(command_ids)
        self.prompt_catalog(requested)
        branches = [_invoke_schema(self.get(command_id)) for command_id in requested]
        branches.extend((_message_schema("clarify", "question"), _message_schema("refuse", "reason")))
        return StructuredOutputSpec.from_json_schema({"type": "object", "anyOf": branches})


@dataclass(frozen=True)
class RouteDecision:
    action: str
    disposition: str
    command: str | None = None
    arguments: dict[str, Any] = field(default_factory=dict)
    effect: str | None = None
    requires_approval: bool = False
    argv: tuple[str, ...] = ()
    message: str | None = None
    reason_code: str | None = None
    schema_version: str = field(default="node-ai-route-decision-v1", init=False)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class _Policy:
    effect: str
    enabled: bool
    description: str
    allowed_arguments: tuple[str, ...] = ()
    required_arguments: tuple[str, ...] = ()


_READ = "read-only"
_POLICIES = {
    **{route: _Policy(effect, False, "Explicit engineering command.")
       for route,effect in (
          ("design.use-image","local-file-write"),
          ("self.build","local-file-write"),("self.query",_READ),("self.status",_READ),("self.coverage",_READ),("self.conflicts",_READ),
          ("patch.propose","local-file-write"),("patch.show",_READ),("patch.apply","local-file-write"),("patch.undo","local-file-write"),
          ("image.add","database-change"),("image.list",_READ),("image.doctor",_READ),("image.setup","local-file-write"),("image.generate","local-file-write"),("image.edit","local-file-write"))},
    "impact": _Policy("local-file-write", False, "Preparing the workspace impact index requires an explicit command."),
    **{"bridges." + action: _Policy("database-change" if action in {"accept", "reject"} else _READ, False,
                                     "Bridge review uses an explicit workspace command.")
       for action in ("list", "show", "accept", "reject")},
    "query": _Policy(_READ, True, "Search the active graph.", ("text", "limit"), ("text",)),
    "studio.status": _Policy(_READ, True, "Inspect Studio capability status."),
    "studio.graphs": _Policy(_READ, True, "List graph sources and compatibility."),
    "train.status": _Policy(_READ, True, "Inspect training capability status."),
    "train.catalog": _Policy(_READ, True, "Inspect the research catalog."),
    "lab.status": _Policy(_READ, True, "Inspect agent-lab capability status."),
    "lab.workflows": _Policy(_READ, True, "List registered approval-gated lab workflows."),
    "lab.plan": _Policy(_READ, True, "Preview one lab workflow execution plan without running it.", ("workflow",), ("workflow",)),
    "lab.run": _Policy("local-file-write", False, "Lab workflow execution requires explicit user approval and is never model-routable."),
    "memory.status": _Policy(_READ, True, "Inspect isolated state_dir/memory.db status."),
    "memory.inspect": _Policy(_READ, True, "Inspect recent isolated memory entries.", ("limit",)),
    "memory.recall": _Policy(_READ, True, "Search isolated memory entries by keyword.", ("query", "limit"), ("query",)),
    "memory.record": _Policy("database-change", False, "Recording persistent memory is never model-routable."),
    "memory.forget": _Policy("database-change", False, "Deleting persistent memory is never model-routable."),
    "providers.status": _Policy(_READ, True, "Inspect provider configuration without a request."),
    "providers.generate": _Policy("provider-request", False, "Live provider generation is not enabled for natural-language routing."),
    "playground.runtime": _Policy(_READ, True, "Inspect declared local model-serving lanes."),
    "playground.experts": _Policy(_READ, True, "List registered expert cards."),
    "playground.explain": _Policy(_READ, True, "Show a cascade's stages and predicted cost without running it.", ("cascade",)),
    "playground.run": _Policy(_READ, True, "Run a deterministic expert cascade and return its receipt.", ("cascade", "query"), ("query",)),
    "playground.ablate": _Policy(_READ, True, "Run a cascade with one non-terminal stage's contribution removed.", ("cascade", "query", "drop"), ("query", "drop")),
    "doctor": _Policy(_READ, True, "Inspect local configuration and resources."),
    "atlas.status": _Policy(_READ, True, "Inspect Atlas availability."),
    "atlas.check": _Policy(_READ, True, "Check Atlas freshness."),
    "atlas.context": _Policy(_READ, True, "Retrieve bounded Atlas context.", ("intent", "budget_tokens"), ("intent",)),
    "codex.status": _Policy(_READ, True, "Inspect codex.db identity and integrity."),
    "codex.query": _Policy(_READ, True, "Search Codex knowledge.", ("text", "limit"), ("text",)),
    "codex.show": _Policy(_READ, True, "Show one Codex knowledge record.", ("text",), ("text",)),
    "codex.ask": _Policy(_READ, True, "Retrieve deterministic Codex evidence.", ("text", "limit"), ("text",)),
    "codex.sources": _Policy(_READ, True, "List codex.db sources."),
    "codex.conflicts": _Policy(_READ, True, "List retained Codex source conflicts."),
    "codex.coverage": _Policy(_READ, True, "Inspect Codex source coverage."),
    "codex.indexes": _Policy(_READ, True, "Inspect Codex database indexes."),
    "codex.visualize": _Policy(
        "local-file-write", True, "Create a bounded local graph visualization.",
        ("text", "visual_limit", "edge_limit", "mode", "scope", "center", "depth", "layout"),
    ),
    "codex.publish": _Policy("database-change", False, "Database publication is never model-routable."),
    "codex.rollback": _Policy("database-change", False, "Database rollback is never model-routable."),
    "codex.update": _Policy("source-update", False, "Source update is never model-routable."),
    "profiles.list": _Policy(_READ, True, "List all owner-governed inference profiles."),
    "profiles.show": _Policy(_READ, True, "Show policy bounds for one inference profile.", ("profile_id",), ("profile_id",)),
    "miners.list": _Policy(_READ, True, "List registered KG enrichment miners."),
    "miners.status": _Policy(_READ, True, "Inspect completed miner runs in state_dir/miner_results.db."),
    "tools.list": _Policy(_READ, True, "List cataloged standalone tools in tools/.", ("category",)),
    "tools.categories": _Policy(_READ, True, "List standalone tool categories."),
    "viz": _Policy(
        "local-file-write", True, "Generate an offline graph visualization (2D/3D/Mermaid/DOT/SVG/Dashboard).",
        ("prompt", "mode", "center", "max_nodes", "offline"),
    ),
    "search-all": _Policy(_READ, True, "Search across multiple Knowledge Graphs in NLKE_KG_ROOT.", ("text", "top_kgs", "limit", "no_llm"), ("text",)),
    "build-kg": _Policy("local-file-write", False, "Building a new SQLite KG writes local files and is never model-routable."),
    "bridge-kgs": _Policy("local-file-write", False, "Cross-KG bridge proposal generation writes local files and is never model-routable."),
    "os": _Policy("provider-request", False, "Conversational OS Harness invokes models/tools directly and is never recursively model-routable."),
    "summarize": _Policy(_READ, True, "Summarize active KG, workspace path, or multi-KG topic.", ("target", "offline", "local"), ("target",)),
    "scaffold": _Policy("local-file-write", False, "Scaffolding writes files when approved and is never model-routable."),
    "review": _Policy(_READ, True, "Run deterministic Python AST + KG code review on a path.", ("path", "offline", "local"), ("path",)),
}

_LIMITS = {
    "text": (None, None, 512),
    "intent": (None, None, 512),
    "center": (None, None, 512),
    "limit": (1, 100, None),
    "budget_tokens": (256, 8000, None),
    "visual_limit": (1, 5000, None),
    "edge_limit": (1, 20000, None),
    "depth": (1, 3, None),
}


def _argument_schema(spec: ArgumentSpec) -> dict[str, Any]:
    if spec.kind == "choice":
        value: dict[str, Any] = {"type": "string", "enum": list(spec.choices)}
    elif spec.kind in {"integer", "number", "boolean"}:
        value = {"type": spec.kind}
    else:
        value = {"type": "string", "minLength": 1}
    if spec.minimum is not None:
        value["minimum"] = spec.minimum
    if spec.maximum is not None:
        value["maximum"] = spec.maximum
    if spec.max_length is not None:
        value["maxLength"] = spec.max_length
    return value


def _invoke_schema(spec: CommandSpec | None) -> dict[str, Any]:
    if spec is None or not spec.enabled:
        raise ServiceError("ROUTER_CATALOG_INVALID", "Router schemas may contain only enabled registered commands.", 2)
    properties = {argument.name: _argument_schema(argument) for argument in spec.arguments}
    arguments: dict[str, Any] = {
        "type": "object",
        "properties": properties,
        "additionalProperties": False,
    }
    required = [argument.name for argument in spec.arguments if argument.required]
    if required:
        arguments["required"] = required
    return {
        "type": "object",
        "properties": {
            "action": {"type": "string", "const": "invoke"},
            "command": {"type": "string", "const": spec.id},
            "arguments": arguments,
        },
        "required": ["action", "command", "arguments"],
        "additionalProperties": False,
    }


def _message_schema(action: str, field_name: str) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "action": {"type": "string", "const": action},
            field_name: {"type": "string", "minLength": 1, "maxLength": MAX_MESSAGE_CHARACTERS},
        },
        "required": ["action", field_name],
        "additionalProperties": False,
    }


def _registry_error() -> ServiceError:
    return ServiceError("ROUTER_REGISTRY_DRIFT", "The CLI command surface and router policy are out of sync.")


def _top_level_commands(parser: argparse.ArgumentParser):
    actions = [item for item in parser._actions if isinstance(item, argparse._SubParsersAction)]
    if len(actions) != 1:
        raise _registry_error()
    return actions[0].choices


def _route_actions(name: str, parser: argparse.ArgumentParser):
    action = next((item for item in parser._actions if item.dest == "action" and item.choices), None)
    if action is None:
        return ((name, (name,)),)
    return tuple((f"{name}.{choice}", (name, choice)) for choice in action.choices)


def _argument_spec(action: argparse.Action, required: bool) -> ArgumentSpec:
    positional = not action.option_strings
    option = None if positional else next((item for item in action.option_strings if item.startswith("--")), action.option_strings[0])
    if action.choices:
        kind = "choice"
        choices = tuple(str(item) for item in action.choices)
    elif isinstance(action, argparse._StoreTrueAction):
        kind, choices = "boolean", ()
    elif action.type is int:
        kind, choices = "integer", ()
    elif action.type is float:
        kind, choices = "number", ()
    else:
        kind, choices = "text", ()
    minimum, maximum, max_length = _LIMITS.get(action.dest, (None, None, 512 if kind == "text" else None))
    return ArgumentSpec(action.dest, kind, required, positional, option, choices, minimum, maximum, max_length)


def build_command_registry(parser: argparse.ArgumentParser | None = None) -> CommandRegistry:
    """Generate routes from argparse and require an explicit policy for every route."""
    if parser is None:
        from .cli import build_parser
        parser = build_parser()
    commands = _top_level_commands(parser)
    discovered = []
    route_sources = {}
    for name, subparser in commands.items():
        actions = {item.dest: item for item in subparser._actions if item.dest not in _COMMON_DESTINATIONS}
        for route_id, prefix in _route_actions(name, subparser):
            discovered.append(route_id)
            route_sources[route_id] = (prefix, actions)
    if set(discovered) != set(_POLICIES) or len(discovered) != len(set(discovered)):
        raise _registry_error()
    specs = []
    for route_id in discovered:
        policy = _POLICIES[route_id]
        prefix, actions = route_sources[route_id]
        if not set(policy.allowed_arguments).issubset(actions) or not set(policy.required_arguments).issubset(policy.allowed_arguments):
            raise _registry_error()
        arguments = tuple(_argument_spec(actions[name], name in policy.required_arguments) for name in policy.allowed_arguments)
        specs.append(CommandSpec(route_id, prefix, policy.effect, policy.enabled, policy.description, arguments))
    return CommandRegistry(tuple(specs))


def _unique_json_object(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("duplicate JSON object key")
        value[key] = item
    return value


def _reject_json_constant(_value):
    raise ValueError("non-standard JSON constant")


def _parse(raw: str) -> dict[str, Any]:
    if not isinstance(raw, str) or not raw.strip() or len(raw) > MAX_PROPOSAL_CHARACTERS or "\x00" in raw:
        raise ServiceError("ROUTER_PROPOSAL_INVALID", "Router proposal must be bounded non-empty JSON without NUL.", 2)
    try:
        value = json.loads(raw, object_pairs_hook=_unique_json_object, parse_constant=_reject_json_constant)
    except ValueError:
        raise ServiceError("ROUTER_PROPOSAL_INVALID", "Router proposal must be exactly one JSON object without Markdown.", 2) from None
    if not isinstance(value, dict):
        raise ServiceError("ROUTER_PROPOSAL_INVALID", "Router proposal must be a JSON object.", 2)
    return value


def _bounded_message(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > MAX_MESSAGE_CHARACTERS or "\x00" in value:
        raise ServiceError("ROUTER_PROPOSAL_INVALID", f"Router {label} must be bounded non-empty text.", 2)
    return value.strip()


def _validate_argument(spec: ArgumentSpec, value: Any):
    if spec.kind == "integer":
        valid = type(value) is int
    elif spec.kind == "number":
        valid = type(value) in {int, float} and not isinstance(value, bool)
    elif spec.kind == "boolean":
        valid = type(value) is bool
    else:
        valid = isinstance(value, str) and bool(value.strip()) and "\x00" not in value
    if not valid:
        raise ServiceError("ROUTER_ARGUMENT_INVALID", f"Argument {spec.name} has an invalid type or value.", 2)
    if spec.choices and value not in spec.choices:
        raise ServiceError("ROUTER_ARGUMENT_INVALID", f"Argument {spec.name} is outside its accepted choices.", 2)
    if spec.minimum is not None and value < spec.minimum:
        raise ServiceError("ROUTER_ARGUMENT_INVALID", f"Argument {spec.name} is below its minimum.", 2)
    if spec.maximum is not None and value > spec.maximum:
        raise ServiceError("ROUTER_ARGUMENT_INVALID", f"Argument {spec.name} exceeds its maximum.", 2)
    if spec.max_length is not None and len(value) > spec.max_length:
        raise ServiceError("ROUTER_ARGUMENT_INVALID", f"Argument {spec.name} exceeds its text limit.", 2)


def _cross_validate(command_id: str, arguments: dict[str, Any]):
    if command_id == "codex.visualize":
        if "text" in arguments and "center" in arguments:
            raise ServiceError("ROUTER_ARGUMENT_INVALID", "Choose text or center for a visualization, not both.", 2)
        if arguments.get("mode") == "3d":
            if not (arguments.get("text") or arguments.get("center")):
                raise ServiceError("ROUTER_ARGUMENT_INVALID", "A 3D visualization requires an exact center.", 2)
            if arguments.get("scope", "neighborhood") != "neighborhood":
                raise ServiceError("ROUTER_ARGUMENT_INVALID", "A 3D visualization must use neighborhood scope.", 2)
            if arguments.get("depth", 1) > 2:
                raise ServiceError("ROUTER_ARGUMENT_INVALID", "A 3D visualization depth cannot exceed 2.", 2)
            if arguments.get("visual_limit", 160) > 160 or arguments.get("edge_limit", 320) > 320:
                raise ServiceError("ROUTER_ARGUMENT_INVALID", "A 3D visualization exceeds the mobile-safe bounds.", 2)


def _argv(spec: CommandSpec, arguments: dict[str, Any]) -> tuple[str, ...]:
    values = list(spec.cli_prefix)
    positionals = []
    for argument in spec.arguments:
        if argument.name not in arguments:
            continue
        value = arguments[argument.name]
        if argument.positional:
            positionals.append(str(value))
        elif argument.kind == "boolean":
            if value:
                values.append(argument.option)
        else:
            values.extend((argument.option, str(value).lower() if isinstance(value, bool) else str(value)))
    values.append("--json")
    if positionals:
        values.append("--")
        values.extend(positionals)
    return tuple(values)


def validate_router_proposal(raw: str, registry: CommandRegistry | None = None) -> RouteDecision:
    """Validate a model/shortcut proposal and return a plan; never execute it."""
    registry = registry or build_command_registry()
    value = _parse(raw)
    action = value.get("action")
    if action == "clarify":
        if set(value) != {"action", "question"}:
            raise ServiceError("ROUTER_PROPOSAL_INVALID", "Clarification proposals require exactly action and question.", 2)
        return RouteDecision("clarify", "clarification-required", message=_bounded_message(value["question"], "question"))
    if action == "refuse":
        if set(value) != {"action", "reason"}:
            raise ServiceError("ROUTER_PROPOSAL_INVALID", "Refusal proposals require exactly action and reason.", 2)
        return RouteDecision("refuse", "refused", message=_bounded_message(value["reason"], "reason"), reason_code="MODEL_REFUSAL")
    if action != "invoke" or set(value) != {"action", "command", "arguments"}:
        raise ServiceError("ROUTER_PROPOSAL_INVALID", "Invoke proposals require exactly action, command, and arguments.", 2)
    command_id = value["command"]
    arguments = value["arguments"]
    if not isinstance(command_id, str) or not isinstance(arguments, dict) or len(arguments) > MAX_ARGUMENTS:
        raise ServiceError("ROUTER_PROPOSAL_INVALID", "Invoke command or arguments are invalid.", 2)
    spec = registry.get(command_id)
    if spec is None:
        return RouteDecision("refuse", "refused", command=command_id, message="The proposed command is not registered.", reason_code="COMMAND_UNKNOWN")
    if not spec.enabled:
        return RouteDecision("refuse", "refused", command=command_id, effect=spec.effect, message="The proposed command is not enabled for natural-language routing.", reason_code="COMMAND_UNAVAILABLE")
    argument_specs = {item.name: item for item in spec.arguments}
    if not set(arguments).issubset(argument_specs):
        raise ServiceError("ROUTER_ARGUMENT_INVALID", "The proposal contains an unregistered command argument.", 2)
    missing = [item.name for item in spec.arguments if item.required and item.name not in arguments]
    if missing:
        raise ServiceError("ROUTER_ARGUMENT_INVALID", "The proposal is missing a required command argument.", 2)
    for name, value_item in arguments.items():
        _validate_argument(argument_specs[name], value_item)
    _cross_validate(command_id, arguments)
    approval = spec.effect != _READ
    return RouteDecision(
        "invoke", "approval-required" if approval else "eligible",
        command_id, dict(arguments), spec.effect, approval, _argv(spec, arguments),
    )


def execute_eligible_route(decision: RouteDecision, executor):
    """Pass one validated read-only plan to an injected executor."""
    if (
        not isinstance(decision, RouteDecision)
        or decision.action != "invoke"
        or decision.disposition != "eligible"
        or decision.effect != _READ
        or decision.requires_approval
        or not decision.argv
    ):
        raise ServiceError(
            "ROUTER_EXECUTION_BLOCKED",
            "Only validated read-only eligible routes may reach an executor.",
            2,
        )
    if not callable(executor):
        raise ServiceError("ROUTER_EXECUTOR_INVALID", "Router executor must be callable.", 2)
    return executor(decision.argv)


def deterministic_shortcut(text: str, registry: CommandRegistry | None = None) -> RouteDecision | None:
    """Handle a few unambiguous phrases without a model; return None otherwise."""
    normalized = _bounded_message(text, "input")
    phrase = normalized.rstrip(".?!")
    lowered = phrase.casefold()
    if lowered in {"what providers are configured", "show provider status", "provider status"}:
        proposal = {"action": "invoke", "command": "providers.status", "arguments": {}}
    elif lowered in {"what did i do last", "show what i did last"}:
        return RouteDecision("refuse", "refused", message="A typed history-read command is not implemented.", reason_code="CAPABILITY_UNAVAILABLE")
    else:
        match = re.fullmatch(r"(?:(?:can you|please) )?(?:find|search for|look up) (.+)", phrase, re.IGNORECASE)
        if match:
            proposal = {"action": "invoke", "command": "query", "arguments": {"text": match.group(1).strip()}}
        else:
            match = re.fullmatch(
                r"(?:(?:can you|please) )?(?:export|make|create) (?:a )?3d graph "
                r"(?:around|for|of) (.+?)(?: related nodes)?",
                phrase,
                re.IGNORECASE,
            )
            if not match:
                return None
            proposal = {"action": "invoke", "command": "codex.visualize", "arguments": {
                "mode": "3d", "scope": "neighborhood", "center": match.group(1).strip(),
            }}
    return validate_router_proposal(json.dumps(proposal), registry)
