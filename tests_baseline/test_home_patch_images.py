"""Regression coverage for published capability facts, change review, and custom image models."""

import struct
import zlib
from pathlib import Path

import pytest

from node_ai import changes, home_graph, image_catalog, image_studio
from node_ai.cli import build_parser
from node_ai.engineering_ui import dispatch


def gguf(path):
    path.write_bytes(struct.pack("<4sIQQ", b"GGUF", 3, 1, 0))
    return path


def test_custom_model_cli_and_graph(tmp_path, monkeypatch):
    root = tmp_path / "model folder"
    root.mkdir()
    model = gguf(root / "different image.gguf")
    state = tmp_path / "state"
    monkeypatch.setenv("NODE_AI_IMAGE_MODELS", str(root))
    monkeypatch.setattr(image_studio.shutil, "which", lambda name: None)

    def invoke(*args):
        opts = build_parser().parse_args(["image", *map(str, args)])
        opts.state_dir = state
        return dispatch(opts)

    result = invoke("add", model, "--model", "my-model", "--family", "klein")
    assert result["status"] == "registered"
    assert invoke("list")["models"]["my-model"]["file"] == str(model)
    info = invoke("doctor", "--model", "my-model")
    assert info["files"]["diffusion"] == str(model)
    assert "klein_encoder" in info["missing"] and info["last_success"] is None
    found = home_graph.inspect("query", "my-model", state)["matches"]
    assert found[0]["type"] == "image_model"
    assert any(e["type"] == "observed_as" for e in found[0]["relationships"])
    with pytest.raises(ValueError, match="already registered"):
        invoke("add", model, "--model", "my-model", "--family", "qwen")
    model.unlink()
    assert "diffusion" in invoke("doctor", "--model", "my-model")["missing"]


@pytest.mark.parametrize("family", ["qwen", "z-image-turbo"])
def test_render_custom_profile_uses_registered_components(tmp_path, monkeypatch, family):
    monkeypatch.setenv("NODE_AI_IMAGE_MODELS", str(tmp_path))
    monkeypatch.setattr(image_studio.shutil, "which", lambda name: None)
    runtime = tmp_path / "runtime.exe"
    runtime.touch()
    monkeypatch.setenv("NODE_AI_IMAGE_CLI", str(runtime))
    weights = gguf(tmp_path / "alternative.gguf")
    vae = tmp_path / "vae.bin"
    vae.touch()
    image_catalog.register(
        tmp_path, "alt", weights, family, {"vae": vae, "encoder": weights},
        cpu_text_encoder=True, max_vram_gib=4,
    )
    captured = []

    def renderer(args, **kwargs):
        from subprocess import CompletedProcess

        if "--version" not in args:
            captured.extend(args)
            out = Path(args[args.index("-o") + 1])

            def chunk(kind, data):
                return (
                    struct.pack(">I", len(data))
                    + kind
                    + data
                    + struct.pack(">I", zlib.crc32(kind + data))
                )

            out.write_bytes(
                b"\x89PNG\r\n\x1a\n"
                + chunk(b"IHDR", struct.pack(">IIBBBBB", 768, 768, 8, 0, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(bytes(769 * 768)))
                + chunk(b"IEND", b"")
            )
        return CompletedProcess(args, 0, "test renderer", "")

    monkeypatch.setattr(image_studio.subprocess, "run", renderer)
    receipt = image_studio.render("alt", "A clay bowl", state=tmp_path)
    assert captured[captured.index("--diffusion-model") + 1] == str(weights)
    assert captured[captured.index("--vae") + 1] == str(vae)
    assert receipt["status"] == "rendered"
    assert image_studio.doctor("alt", tmp_path)["last_success"]
    assert "--llm_vision" not in captured
    assert captured[captured.index("--backend") + 1] == "te=cpu"
    assert captured[captured.index("--max-vram") + 1] == "4"
    if family == "qwen":
        with pytest.raises(ValueError, match="qwen_vision"):
            image_studio.render("alt", "Edit", reference=str(vae), state=tmp_path)
    else:
        assert receipt["steps"] == 8 and receipt["cfg"] == 1


def test_qwen3vl_encoder_in_diffusion_slot(tmp_path):
    model = tmp_path / "misleading-image-name.gguf"
    model.write_bytes(struct.pack("<4sIQQQ", b"GGUF", 3, 399, 1, 20)
                      + b"general.architecture" + struct.pack("<IQ", 8, 7) + b"qwen3vl")
    with pytest.raises(ValueError, match="encoder override"):
        image_catalog.register(tmp_path, "wrong-slot", model, "qwen-turbo")


def test_custom_validates_header_and_name(tmp_path):
    fake = tmp_path / "text.gguf"
    fake.write_text("pretend")
    with pytest.raises(ValueError, match="header"):
        image_catalog.register(tmp_path, "new", fake, "standalone")
    with pytest.raises(ValueError, match="name"):
        image_catalog.register(tmp_path, "qwen", fake, "standalone")


def test_patch_hunks_preserve_user_changes(tmp_path):
    root, state = tmp_path / "repo", tmp_path / "state"
    root.mkdir()
    file = root / "app.txt"
    original = "user edit\none\n2\n3\n4\n5\n6\n7\n8\nsecond\nend\n"
    file.write_bytes(original.encode())
    candidate = original.replace("one", "agent").replace("second", "other")
    record = changes.plan(root, state, [{"path": "app.txt", "content": candidate}])
    changes.change(state, record["id"], "apply", {"0": [0]})
    assert file.read_bytes().decode() == original.replace("one", "agent")
    file.write_bytes(file.read_bytes().replace(b"end", b"mine"))
    changes.change(state, record["id"], "undo")
    assert file.read_bytes().decode() == original.replace("end", "mine")


def test_home_rebuild_follows_registry(tmp_path, monkeypatch):
    from repl.ui.smart_completer import SLASH_COMMANDS

    monkeypatch.setenv("NODE_AI_IMAGE_MODELS", str(tmp_path))
    monkeypatch.setitem(
        SLASH_COMMANDS, "/fixture", "Usage /fixture <file>. Inspect a fixture."
    )
    home_graph.build(tmp_path)
    assert (
        "<file>"
        in home_graph.inspect("query", "/fixture", tmp_path)["matches"][0][
            "description"
        ]
    )
    monkeypatch.delitem(SLASH_COMMANDS, "/fixture")
    home_graph.build(tmp_path)
    assert not home_graph.inspect("query", "/fixture", tmp_path)["matches"]


def test_path_only_registration_and_later_family_binding(tmp_path):
    path = gguf(tmp_path / "New variant.gguf")
    first = image_catalog.register(tmp_path, None, path, None)
    assert first["model"] == "new-variant" and first["family"] == "unconfigured"
    bound = image_catalog.register(tmp_path, None, path, "custom", {"clip_l": path})
    assert bound["overrides"]["clip_l"] == str(path)
    profile = image_catalog.profiles(tmp_path)["new-variant"]
    assert profile["family"] == "custom"


def test_workspace_evidence_survives_restart(tmp_path):
    from types import SimpleNamespace

    from node_ai.working_context import persist, working_set

    cfg = SimpleNamespace(state_dir=tmp_path / "state", db_path=tmp_path / "graph.db")
    shell = SimpleNamespace(config=cfg, workspace_root=tmp_path / "project")
    first = working_set(shell)
    first.add("note", "Check the header", "user selection")
    first.pins.add("note")
    persist(shell)
    restored = working_set(
        SimpleNamespace(config=cfg, workspace_root=shell.workspace_root)
    )
    assert restored.items["note"]["text"] == "Check the header"
    assert restored.pins == {"note"}
    assert not working_set(
        SimpleNamespace(config=cfg, workspace_root=tmp_path / "other")
    ).items


def test_run_controls_and_timeline_survive_restart(tmp_path):
    import json

    from node_ai.run_inspector import control, pending, timeline

    run = "c" * 32
    root = tmp_path / "repo"
    folder = tmp_path / "runs" / run
    folder.mkdir(parents=True)
    record = {
        "id": run,
        "kind": "plan",
        "target": str(root),
        "config": {"idea": "fix parsing"},
        "done": {},
        "steps": [{"id": 1, "instruction": "fix"}],
        "status": "started",
        "pending": None,
        "trace": [],
    }
    (folder / "record.json").write_text(json.dumps(record), encoding="utf-8")
    control(tmp_path, run, "steer", "preserve CRLF")
    control(tmp_path, run, "cancel", "")
    assert [event["action"] for _, event in pending(folder, record)] == [
        "steer",
        "cancel",
    ]
    session = timeline(tmp_path, workspace=root)["runs"][0]
    assert session["goal"] == "fix parsing" and session["next_step"]["id"] == 1


def test_large_component_download_resumes_exact_ranges(tmp_path, monkeypatch):
    from subprocess import CompletedProcess

    from node_ai import image_download

    target = tmp_path / "partial"
    content = bytes(range(100))
    target.write_bytes(content[:5])

    interrupted = []
    monkeypatch.setattr(image_download.time, "sleep", lambda _: None)

    def transfer(args, **kwargs):
        first, last = map(int, args[args.index("--range") + 1].split("-"))
        if first == 5 and not interrupted:
            interrupted.append(first)
            raise image_download.subprocess.CalledProcessError(56, args)
        assert first >= 5
        return CompletedProcess(args, 0, content[first : last + 1] + b"206", b"")

    monkeypatch.setattr(image_download, "PARALLEL_THRESHOLD", 1)
    monkeypatch.setattr(image_download, "CHUNK_SIZE", 8)
    monkeypatch.setattr(image_download.subprocess, "run", transfer)
    image_download.download("fixture", target, len(content))
    assert interrupted == [5]
    assert target.read_bytes() == content


def test_agent_can_query_home_while_another_graph_is_active(tmp_path, monkeypatch):
    import json

    from node_ai.os_harness import OSHarnessContext, execute_os_tool

    monkeypatch.setenv("NODE_AI_IMAGE_MODELS", str(tmp_path))
    home_graph.build(tmp_path)
    project = tmp_path / "project.db"
    ctx = OSHarnessContext(project, tmp_path, tmp_path, tmp_path)
    output, event = execute_os_tool("kg_query", {"term": "/undo", "scope": "home"}, ctx)
    assert event["status"] == "ok"
    assert json.loads(output)["matches"][0]["name"] == "/undo"
    assert ctx.db_path == project and not project.exists()


def test_render_fingerprints_reused_and_invalidated(tmp_path, monkeypatch):
    weights = tmp_path / "weights.gguf"
    weights.write_bytes(b"first")
    files = {"diffusion": str(weights)}
    reads = []
    original_digest = image_studio.digest

    def counted(path):
        reads.append(path)
        return original_digest(path)

    monkeypatch.setattr(image_studio, "digest", counted)
    first = image_studio._render_hashes(files, tmp_path)
    assert image_studio._render_hashes(files, tmp_path) == first
    assert reads == [weights]
    weights.write_bytes(b"replacement")
    assert image_studio._render_hashes(files, tmp_path) != first
    assert reads == [weights, weights]
