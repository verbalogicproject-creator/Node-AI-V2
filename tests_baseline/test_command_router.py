"""Offline natural-language command-router foundation tests."""
from __future__ import annotations

import argparse
import json

import pytest

from node_ai.cli import build_parser
from node_ai.command_router import (
    MAX_PROMPT_COMMANDS,
    RouteDecision,
    build_command_registry,
    deterministic_shortcut,
    execute_eligible_route,
    validate_router_proposal,
)
from node_ai.contracts import ServiceError


ENGINEERING_ROUTES = {
    "design.use-image": "local-file-write",
    "image.add": "database-change",
    "image.list": "read-only",
    "self.query": "read-only",
    "self.build": "local-file-write",
    "self.status": "read-only",
    "self.coverage": "read-only",
    "self.conflicts": "read-only",
    "patch.propose": "local-file-write",
    "patch.show": "read-only",
    "patch.apply": "local-file-write",
    "patch.undo": "local-file-write",
    "image.doctor": "read-only",
    "image.setup": "local-file-write",
    "image.generate": "local-file-write",
    "image.edit": "local-file-write"
}


EXPECTED_ROUTES = set(ENGINEERING_ROUTES) | {
    "impact", "bridges.list", "bridges.show", "bridges.accept", "bridges.reject",
    "query",
    "studio.status", "studio.graphs",
    "train.status", "train.catalog",
    "lab.status", "lab.workflows", "lab.plan", "lab.run",
    "memory.status", "memory.inspect", "memory.recall", "memory.record", "memory.forget",
    "providers.status", "providers.generate",
    "playground.runtime", "playground.experts", "playground.explain", "playground.run", "playground.ablate",
    "doctor",
    "atlas.status", "atlas.check", "atlas.context",
    "codex.status", "codex.query", "codex.show", "codex.ask",
    "codex.sources", "codex.conflicts", "codex.coverage", "codex.indexes",
    "codex.visualize", "codex.publish", "codex.rollback", "codex.update",
    "profiles.list", "profiles.show",
    "miners.list", "miners.status",
    "tools.list", "tools.categories",
    "viz", "search-all", "build-kg", "bridge-kgs",
    "os", "summarize", "scaffold", "review",
}


def invoke(command, **arguments):
    return json.dumps({"action": "invoke", "command": command, "arguments": arguments})


def assert_code(code, call, *args):
    with pytest.raises(ServiceError) as caught:
        call(*args)
    assert caught.value.code == code


def test_registry_is_generated_from_all_current_cli_routes_and_classifies_effects():
    registry = build_command_registry()
    assert {item.id for item in registry.commands} == EXPECTED_ROUTES
    assert len(registry.commands) == len(EXPECTED_ROUTES)
    disabled = {item.id: item.effect for item in registry.commands if not item.enabled}
    assert disabled == {
        **ENGINEERING_ROUTES,
        "impact": "local-file-write", "bridges.accept": "database-change", "bridges.reject": "database-change",
        "bridges.list": "read-only", "bridges.show": "read-only",
        "providers.generate": "provider-request",
        "codex.publish": "database-change",
        "codex.rollback": "database-change",
        "codex.update": "source-update",
        "lab.run": "local-file-write",
        "memory.record": "database-change",
        "memory.forget": "database-change",
        "build-kg": "local-file-write",
        "bridge-kgs": "local-file-write",
        "os": "provider-request",
        "scaffold": "local-file-write",
    }
    assert registry.get("codex.visualize").effect == "local-file-write"


def test_registry_fails_closed_when_cli_surface_drifts():
    parser = build_parser()
    subparsers = next(item for item in parser._actions if isinstance(item, argparse._SubParsersAction))
    subparsers.add_parser("unexpected")
    assert_code("ROUTER_REGISTRY_DRIFT", build_command_registry, parser)


def test_prompt_catalog_is_bounded_enabled_and_deduplicated():
    registry = build_command_registry()
    catalog = registry.prompt_catalog(("query", "codex.visualize"))
    assert catalog["schema_version"] == "node-ai-router-prompt-catalog-v1"
    assert [item["id"] for item in catalog["commands"]] == ["query", "codex.visualize"]
    for bad in [(), ("query", "query"), ("missing",), ("providers.generate",), tuple(["query"] * (MAX_PROMPT_COMMANDS + 1))]:
        assert_code("ROUTER_CATALOG_INVALID", registry.prompt_catalog, bad)


def test_per_catalog_schema_has_disjoint_typed_invoke_clarify_and_refuse_branches():
    registry = build_command_registry()
    spec = registry.structured_output(("query", "codex.visualize"))
    schema = spec.schema()
    assert schema["type"] == "object"
    assert len(schema["anyOf"]) == 4
    query, visualize, clarify, refuse = schema["anyOf"]
    assert query["properties"]["action"]["const"] == "invoke"
    assert query["properties"]["command"]["const"] == "query"
    query_arguments = query["properties"]["arguments"]
    assert query_arguments["required"] == ["text"]
    assert query_arguments["properties"]["text"] == {
        "type": "string", "minLength": 1, "maxLength": 512,
    }
    assert query_arguments["properties"]["limit"] == {
        "type": "integer", "minimum": 1, "maximum": 100,
    }
    assert query_arguments["additionalProperties"] is False
    assert visualize["properties"]["command"]["const"] == "codex.visualize"
    assert clarify["properties"]["action"]["const"] == "clarify"
    assert clarify["properties"]["question"]["maxLength"] == 512
    assert refuse["properties"]["action"]["const"] == "refuse"
    assert refuse["properties"]["reason"]["maxLength"] == 512
    assert all(branch["additionalProperties"] is False for branch in schema["anyOf"])


def test_zero_argument_schema_still_requires_an_empty_arguments_object():
    registry = build_command_registry()
    branch = registry.structured_output(("providers.status",)).schema()["anyOf"][0]
    arguments = branch["properties"]["arguments"]
    assert branch["required"] == ["action", "command", "arguments"]
    assert arguments == {
        "type": "object",
        "properties": {},
        "additionalProperties": False,
    }


def test_catalog_schema_is_stable_bounded_and_reuses_catalog_validation():
    registry = build_command_registry()
    first = registry.structured_output(("atlas.context", "atlas.status", "codex.query"))
    second = registry.structured_output(("atlas.context", "atlas.status", "codex.query"))
    assert first.schema_sha256 == second.schema_sha256
    assert first.schema_json == second.schema_json
    assert len(first.schema_json.encode("utf-8")) < 32768
    assert "expected" not in first.schema_json
    for bad in [(), ("query", "query"), ("providers.generate",), ("missing",)]:
        assert_code("ROUTER_CATALOG_INVALID", registry.structured_output, bad)


def test_read_only_proposal_builds_typed_argv_accepted_by_real_parser():
    decision = validate_router_proposal(invoke("query", text="Caching Policy", limit=3))
    assert decision.to_dict() == {
        "action": "invoke",
        "disposition": "eligible",
        "command": "query",
        "arguments": {"text": "Caching Policy", "limit": 3},
        "effect": "read-only",
        "requires_approval": False,
        "argv": ("query", "--limit", "3", "--json", "--", "Caching Policy"),
        "message": None,
        "reason_code": None,
        "schema_version": "node-ai-route-decision-v1",
    }
    parsed = build_parser().parse_args(decision.argv)
    assert parsed.command == "query"
    assert parsed.text == "Caching Policy"
    assert parsed.limit == 3
    assert parsed.json is True


@pytest.mark.parametrize("command,arguments", [
    ("studio.status", {}), ("studio.graphs", {}),
    ("train.status", {}), ("train.catalog", {}),
    ("lab.status", {}), ("memory.status", {}),
    ("providers.status", {}), ("doctor", {}),
    ("atlas.status", {}), ("atlas.check", {}),
    ("atlas.context", {"intent": "find the RAG pipeline", "budget_tokens": 256}),
    ("codex.status", {}), ("codex.query", {"text": "approval", "limit": 5}),
    ("codex.show", {"text": "command:codex exec"}),
    ("codex.ask", {"text": "sandbox policy", "limit": 2}),
    ("codex.sources", {}), ("codex.conflicts", {}),
    ("codex.coverage", {}), ("codex.indexes", {}),
])
def test_every_enabled_read_only_route_produces_parser_accepted_argv(command, arguments):
    decision = validate_router_proposal(invoke(command, **arguments))
    assert decision.disposition == "eligible"
    assert decision.effect == "read-only"
    build_parser().parse_args(decision.argv)


def test_clarify_and_refuse_have_exact_bounded_schemas():
    clarify = validate_router_proposal('{"action":"clarify","question":"Which graph?"}')
    assert clarify.disposition == "clarification-required"
    assert clarify.message == "Which graph?"
    refuse = validate_router_proposal('{"action":"refuse","reason":"That capability is unavailable."}')
    assert refuse.disposition == "refused"
    assert refuse.reason_code == "MODEL_REFUSAL"
    for raw in [
        '{"action":"clarify","question":"Which?","extra":1}',
        '{"action":"refuse","reason":""}',
        '{"action":"answer","text":"invented"}',
    ]:
        assert_code("ROUTER_PROPOSAL_INVALID", validate_router_proposal, raw)


@pytest.mark.parametrize("raw", [
    "", "[]", "```json\n{}\n```", "{}", '{"action":"invoke"}',
    '{"action":"invoke","command":1,"arguments":{}}',
    '{"action":"invoke","command":"query","arguments":[]}',
    '{"action":"clarify","question":"x\\u0000y"}',
    '{"action":"clarify","action":"refuse","question":"which?"}',
    '{"action":"invoke","command":"query","arguments":{"text":"x","text":"y"}}',
    '{"action":"clarify","question":NaN}',
])
def test_malformed_or_non_contract_proposals_fail_closed(raw):
    assert_code("ROUTER_PROPOSAL_INVALID", validate_router_proposal, raw)


def test_payload_and_message_bounds_fail_closed():
    assert_code("ROUTER_PROPOSAL_INVALID", validate_router_proposal, " " * 16385)
    raw = json.dumps({"action": "clarify", "question": "x" * 513})
    assert_code("ROUTER_PROPOSAL_INVALID", validate_router_proposal, raw)


def test_unknown_and_protected_commands_are_refused_without_argv():
    unknown = validate_router_proposal(invoke("shell.run"))
    assert unknown.disposition == "refused"
    assert unknown.reason_code == "COMMAND_UNKNOWN"
    assert unknown.argv == ()
    for command, effect in [
        ("providers.generate", "provider-request"),
        ("codex.publish", "database-change"),
        ("codex.rollback", "database-change"),
        ("codex.update", "source-update"),
    ]:
        decision = validate_router_proposal(invoke(command))
        assert decision.disposition == "refused"
        assert decision.effect == effect
        assert decision.reason_code == "COMMAND_UNAVAILABLE"
        assert decision.argv == ()


@pytest.mark.parametrize("raw", [
    invoke("query", text="x", db="/tmp/other.db"),
    invoke("codex.visualize", center="x", output="/tmp/owned.html"),
    invoke("providers.status", api_key_file="/tmp/key"),
])
def test_unregistered_path_config_and_secret_arguments_are_rejected(raw):
    assert_code("ROUTER_ARGUMENT_INVALID", validate_router_proposal, raw)


@pytest.mark.parametrize("raw", [
    invoke("query"),
    invoke("query", text="x", limit=True),
    invoke("query", text="x", limit=0),
    invoke("query", text="x", limit=101),
    invoke("query", text="x" * 513),
    invoke("atlas.context", intent="x", budget_tokens=255),
    invoke("atlas.context", intent="x", budget_tokens=8001),
    invoke("codex.visualize", center="x", mode="4d"),
])
def test_missing_arguments_types_bounds_and_choices_are_rejected(raw):
    assert_code("ROUTER_ARGUMENT_INVALID", validate_router_proposal, raw)


def test_bounded_3d_proposal_requires_approval_and_keeps_mobile_limits():
    decision = validate_router_proposal(invoke(
        "codex.visualize", center="approval policy", mode="3d", scope="neighborhood",
        depth=2, visual_limit=160, edge_limit=320,
    ))
    assert decision.disposition == "approval-required"
    assert decision.effect == "local-file-write"
    assert decision.requires_approval is True
    assert decision.argv == (
        "codex", "visualize", "--visual-limit", "160", "--edge-limit", "320",
        "--mode", "3d", "--scope", "neighborhood", "--center", "approval policy",
        "--depth", "2", "--json",
    )
    build_parser().parse_args(decision.argv)


@pytest.mark.parametrize("arguments", [
    {"mode": "3d"},
    {"mode": "3d", "center": "x", "scope": "overview"},
    {"mode": "3d", "center": "x", "depth": 3},
    {"mode": "3d", "center": "x", "visual_limit": 161},
    {"mode": "3d", "center": "x", "edge_limit": 321},
    {"mode": "3d", "center": "x", "text": "y"},
])
def test_unsafe_or_ambiguous_3d_proposals_are_rejected(arguments):
    assert_code("ROUTER_ARGUMENT_INVALID", validate_router_proposal, invoke("codex.visualize", **arguments))


def test_2d_write_proposal_uses_general_documented_bounds_but_still_requires_approval():
    decision = validate_router_proposal(invoke(
        "codex.visualize", center="x", mode="2d", scope="neighborhood",
        depth=3, visual_limit=5000, edge_limit=20000, layout="radial",
    ))
    assert decision.disposition == "approval-required"
    build_parser().parse_args(decision.argv)


def test_shortcuts_preserve_case_and_refuse_absent_history_capability():
    query = deterministic_shortcut("Can you find ExactNodeID?")
    assert query.command == "query"
    assert query.arguments == {"text": "ExactNodeID"}
    graph = deterministic_shortcut("Please export a 3D graph for Approval Policy related nodes.")
    assert graph.command == "codex.visualize"
    assert graph.arguments == {"mode": "3d", "scope": "neighborhood", "center": "Approval Policy"}
    assert graph.disposition == "approval-required"
    assert deterministic_shortcut("Show provider status").command == "providers.status"
    unavailable = deterministic_shortcut("What did I do last?")
    assert unavailable.reason_code == "CAPABILITY_UNAVAILABLE"
    assert deterministic_shortcut("please do several unclear things") is None


def test_injection_like_query_is_an_opaque_single_argument_and_never_executed():
    text = "--db /tmp/evil; rm -rf / $(touch nope)"
    decision = validate_router_proposal(invoke("query", text=text))
    assert decision.argv[-1] == text
    assert decision.argv[-2] == "--"
    assert len(decision.argv) == 4
    parsed = build_parser().parse_args(decision.argv)
    assert parsed.text == text


def test_only_eligible_read_only_plans_reach_an_injected_offline_executor():
    calls = []
    decision = validate_router_proposal(invoke("codex.status"))
    result = execute_eligible_route(decision, lambda argv: calls.append(argv) or {"ok": True})
    assert result == {"ok": True}
    assert calls == [("codex", "status", "--json")]
    blocked = validate_router_proposal(invoke("codex.visualize", center="x", mode="3d"))
    assert_code("ROUTER_EXECUTION_BLOCKED", execute_eligible_route, blocked, calls.append)
    assert_code("ROUTER_EXECUTION_BLOCKED", execute_eligible_route, RouteDecision("clarify", "clarification-required"), calls.append)
    assert_code("ROUTER_EXECUTOR_INVALID", execute_eligible_route, decision, None)
    assert calls == [("codex", "status", "--json")]


def test_tracked_full_exposure_registry_matches_runtime_cli_exactly():
    from pathlib import Path
    tracked = json.loads((Path(__file__).parents[1] / "docs/providers/command-router-registry-v1.json").read_text())
    assert tracked == json.loads(json.dumps(build_command_registry().to_dict()))
