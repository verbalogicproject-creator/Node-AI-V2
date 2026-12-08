"""Offline tests for the declared local serving-lane registry.

Nothing here may depend on the Termux tree existing: the package runs on hosts that have no
local model runtime at all, and a registry that only works on the one device it describes
would be useless as a contract.
"""
from __future__ import annotations

import socket
from unittest.mock import patch

import pytest

from node_ai import runtime_registry as registry


def test_schema_version_and_status_makes_no_reachability_claim():
    with patch("socket.socket.connect", side_effect=AssertionError("network forbidden")):
        status = registry.runtime_status()
    assert status["schema_version"] == "node-ai-runtime-registry-v1"
    assert status["network_requests"] == 0
    assert status["reachability_checked"] is False
    # The proof limit must say what was NOT established, not merely describe the output.
    assert "No endpoint was" in status["proof_limit"]


def test_every_lane_declares_a_policy_and_a_digest():
    for lane in registry.lanes():
        assert lane.policy, f"{lane.id} has no declared memory policy"
        assert len(lane.declared_sha256) == 64, f"{lane.id} digest is not a sha256"
        assert lane.endpoints, f"{lane.id} declares no endpoints"


def test_port_conflict_detector_finds_a_double_booked_port_in_a_non_multiplexed_lane():
    # Synthetic fixture, independent of the loader's current live state, so this proves the
    # detector itself works rather than re-asserting one snapshot of external configuration.
    fake_lane = registry.Lane(
        "fake", "min-ram-preflight", "irrelevant", "0" * 64,
        (
            registry.Endpoint("chat", 9001, "CPU", "a.gguf", "a"),
            registry.Endpoint("embed", 9001, "CPU", "b.gguf", "b"),
            registry.Endpoint("extract", 9002, "CPU", "c.gguf", "c"),
        ),
    )
    with patch.object(registry, "LANES", (fake_lane,)):
        conflicts = registry.port_conflicts()
    assert len(conflicts) == 1
    assert conflicts[0] == {"lane": "fake", "port": 9001, "claimants": ["chat:a", "embed:b"]}


def test_port_conflict_detector_ignores_a_multiplexing_proxy():
    fake_lane = registry.Lane(
        "fake", "ram-exclusive", "irrelevant", "0" * 64,
        (
            registry.Endpoint("chat", 9001, "GPUOpenCL", "a.gguf", "a"),
            registry.Endpoint("chat", 9001, "GPUOpenCL", "b.gguf", "b"),
        ),
        multiplexed=True,
    )
    with patch.object(registry, "LANES", (fake_lane,)):
        assert registry.port_conflicts() == []


def test_loader_lane_currently_has_no_port_conflicts():
    # Regression guard for the 2026-09-15 fix: four embedder/reranker configs moved off
    # 8160-8163 (each collided with a loader chat model) onto 8170-8173. llama-swap answering
    # for five models on one port deliberately is a proxy, not a clash, and is excluded already.
    conflicts = registry.port_conflicts()
    assert {item["lane"] for item in conflicts} == set()


def test_divergent_models_flags_the_reranker_context_gap():
    divergences = {item["model_file"]: item for item in registry.divergent_models()}
    reranker = divergences["bge-reranker-v2-m3-Q8_0.gguf"]
    assert "ctx_per_slot" in reranker["differs_on"]
    by_lane = {item["lane"]: item for item in reranker["placements"]}
    assert by_lane["rag-stack"]["ctx_per_slot"] == 2048
    assert by_lane["loader"]["ctx_per_slot"] == 512
    assert by_lane["loader"]["issues"], "a 512-token slot must be reported as an issue"
    assert not by_lane["rag-stack"]["issues"]


def test_an_undeclared_context_is_not_reported_as_a_divergence():
    # LFM2 differs by tenant across lanes, but the loader side declares no serving contract.
    # Reporting ctx_per_slot as divergent there would invent a conflict from our own gap.
    lfm = next(item for item in registry.divergent_models()
               if item["model_file"] == "LFM2-8B-A1B-Q4_0.gguf")
    assert lfm["differs_on"] == ["tenant"]
    assert any(item["ctx_per_slot"] is None for item in lfm["placements"])


@pytest.mark.parametrize(
    "ctx, parallel, batch, ubatch, expected",
    [
        (2048, 4, 2048, 2048, 0),
        (512, 1, 512, 512, 1),          # too narrow for a real chunk
        (2048, 4, 1024, 512, 1),        # batch != ubatch is silently clamped
        (512, 1, 1024, 512, 2),         # both faults at once
    ],
)
def test_serving_contract_reports_silent_degradation_modes(ctx, parallel, batch, ubatch, expected):
    contract = registry.ServingContract(ctx, parallel, batch, ubatch)
    assert len(contract.issues()) == expected


def test_source_state_distinguishes_absent_from_changed(tmp_path):
    source = tmp_path / "lane.yaml"
    source.write_text("models: {}\n", encoding="utf-8")
    import hashlib
    digest = hashlib.sha256(source.read_bytes()).hexdigest()

    matching = registry.Lane("t", "p", str(source), digest, ())
    state = registry.source_state(matching)
    assert state == {"source_present": True, "actual_sha256": digest, "digest_matches": True}

    drifted = registry.Lane("t", "p", str(source), "0" * 64, ())
    assert registry.source_state(drifted)["digest_matches"] is False

    # Absent must not be conflated with agreement, and must not raise on a host with no runtime.
    missing = registry.Lane("t", "p", str(tmp_path / "nope.yaml"), "0" * 64, ())
    assert registry.source_state(missing) == {
        "source_present": False, "actual_sha256": None, "digest_matches": None,
    }


def test_unbacked_backends_degrades_when_the_runtime_is_absent(monkeypatch, tmp_path):
    monkeypatch.setattr(registry, "_TERMUX_HOME", tmp_path)
    result = registry.unbacked_backends()
    assert result["checked"] is False
    assert result["endpoints"] == []


def test_unbacked_backends_reports_a_tenant_whose_library_is_missing(monkeypatch, tmp_path):
    lib = tmp_path / "llama.cpp" / "lib"
    lib.mkdir(parents=True)
    for name in ("libggml-opencl.so", "libggml-hexagon.so", "libggml-cpu.so"):
        (lib / name).write_bytes(b"")
    monkeypatch.setattr(registry, "_TERMUX_HOME", tmp_path)
    result = registry.unbacked_backends()
    assert result["checked"] is True
    assert result["available"]["Vulkan"] is False
    # Two loader models default to Vulkan, which this build does not provide.
    assert {item["alias"] for item in result["endpoints"]} == {"lfm2-8b-a1b-moe", "lfm2.5-2.6b"}


def test_embedding_and_rerank_contracts_keep_batch_equal_to_ubatch():
    """llama-server clamps both down when they differ, producing a second truncation mode."""
    for lane in registry.lanes():
        for endpoint in lane.endpoints:
            if endpoint.role not in ("embed", "embed-alt", "rerank"):
                continue
            contract = endpoint.serving
            if contract is None or contract.batch is None or contract.ubatch is None:
                continue
            assert contract.batch == contract.ubatch, (
                f"{lane.id}:{endpoint.port} declares batch != ubatch"
            )
