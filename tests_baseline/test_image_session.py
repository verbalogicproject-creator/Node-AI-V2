from types import SimpleNamespace
from pathlib import Path

from repl.commands import image_session


def test_prompt_variants_and_final_follow_selected_receipt(tmp_path, monkeypatch):
    replies = iter(["1", "1", "a bowl", "/variants 3", "/pick 2", "/final", "/model", "2", "1", "/back"])
    monkeypatch.setattr("builtins.input", lambda _: next(replies))
    monkeypatch.setattr(image_session, "doctor", lambda *_: {"missing": []})
    jobs = []

    def render(model, prompt, state, profile="preview", **opts):
        out = Path(state) / "images" / str(len(jobs)) / "render.png"
        out.parent.mkdir(parents=True)
        receipt = dict(model=model, prompt=prompt, profile=profile, width=768, height=768,
                       mmap=False, steps=4, cfg=1, status="rendered", request_seconds=1,
                       output=str(out), **{"seed": opts["seed"]})
        receipt.update({k: opts[k] for k in ("width", "height") if k in opts})
        jobs.append(receipt)
        return receipt

    monkeypatch.setattr(image_session, "render", render)
    image_session.run(SimpleNamespace(config=SimpleNamespace(state_dir=tmp_path)))
    assert len(jobs) == 5
    assert jobs[-1]["seed"] == jobs[2]["seed"]
    assert jobs[-1]["width"] == 1024
    assert jobs[-1]["prompt"] == "a bowl"
    assert list(tmp_path.rglob("comparison.html"))

def test_session_custom_model_pasted_path(tmp_path, monkeypatch):
    checkpoint = tmp_path / "my model.gguf"
    checkpoint.write_bytes(b"GGUF" + (3).to_bytes(4, "little") + (1).to_bytes(8, "little") + bytes(8))
    replies = iter(["3", f'"{checkpoint}"', "standalone"])
    monkeypatch.setattr("builtins.input", lambda _: next(replies))
    monkeypatch.setattr(image_session, "doctor", lambda *_: {"missing": []})
    monkeypatch.setattr("node_ai.home_graph.build", lambda *_: None)
    name = image_session.choose(tmp_path)
    assert image_session.profiles(tmp_path)[name]["file"] == str(checkpoint)


def test_cancel_batch_and_recover_history(tmp_path, monkeypatch):
    replies = iter(["1", "1", "a bowl", "/variants 2", "/history", "/pick 1", "/final", "/back"])
    monkeypatch.setattr("builtins.input", lambda _: next(replies))
    monkeypatch.setattr(image_session, "doctor", lambda *_: {"missing": []})
    jobs = []

    def render(model, prompt, state, **opts):
        jobs.append(opts)
        if len(jobs) == 3:
            raise KeyboardInterrupt
        out = state / "images" / str(len(jobs)) / "render.png"
        out.parent.mkdir(parents=True)
        return dict(model=model, prompt=prompt, profile=opts.get("profile", "preview"),
                    width=768, height=768, steps=4, cfg=1, mmap=False, seed=opts["seed"],
                    output=str(out), status="rendered", request_seconds=1)

    monkeypatch.setattr(image_session, "render", render)
    image_session.run(SimpleNamespace(config=SimpleNamespace(state_dir=tmp_path)))
    assert jobs[-1]["profile"] == "final"
    assert len(list(tmp_path.rglob("receipt.json"))) == 3


def test_verified_roster_slots(tmp_path, monkeypatch, capsys):
    catalog = {key: {"family": "custom"} for key in
               ["klein", "qwen", "another", "z-image-turbo", "qwen-ad-encoder"]}
    monkeypatch.setattr(image_session, "profiles", lambda state: catalog)
    monkeypatch.setattr(image_session, "doctor", lambda *args, **kwargs: {"missing": [], "last_success": True})
    for slot, model in [("3", "qwen-ad-encoder"), ("4", "z-image-turbo")]:
        monkeypatch.setattr("builtins.input", lambda prompt: slot)
        assert image_session.choose(tmp_path) == model
        assert "5 Load a local GGUF" in capsys.readouterr().out
