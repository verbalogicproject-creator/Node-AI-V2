"""State-local catalog of user-supplied diffusion checkpoints."""

import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path

from node_ai_runtime import state_dir


def profiles(state=None):
    from .image_studio import FAMILIES, PROFILES

    catalog = {name: {**value, "family": name} for name, value in PROFILES.items()}
    path = Path(state or state_dir()).resolve() / "image-models.sqlite3"
    if path.is_file():
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            for name, payload in db.execute(
                "SELECT name,payload FROM models ORDER BY name"
            ):
                entry = json.loads(payload)
                catalog[name] = {**FAMILIES.get(entry["family"], {}), **entry}
    return catalog


def register(state, name, location, family, components=None, *, cpu_text_encoder=False, max_vram_gib=None):
    from .image_studio import FAMILIES, PROFILES

    path = Path(location).expanduser().resolve(strict=True)
    if name is None:
        name = re.sub(r"[^a-z0-9_-]+", "-", path.stem.lower()).strip("-")[:58]
        if not name[:1].isalpha() or name in PROFILES:
            name = "user-" + name
    if family is None:
        family = next(
            (k for k, v in PROFILES.items() if path.name.lower() == v["file"].lower()),
            "unconfigured",
        )
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", name or "") or name in PROFILES:
        raise ValueError(
            "Choose an unused lowercase model name, starting with a letter"
        )
    if family not in {*FAMILIES, "standalone", "unconfigured", "custom"}:
        raise ValueError("Choose --family klein, qwen, custom, or standalone")
    if path.suffix.lower() != ".gguf" or not path.is_file():
        raise ValueError("Supply a local .gguf diffusion checkpoint")
    with path.open("rb") as stream:
        header = stream.read(24)
        metadata_prefix = stream.read(64)
    if (
        len(header) != 24
        or header[:4] != b"GGUF"
        or int.from_bytes(header[4:8], "little") not in (2, 3)
        or not int.from_bytes(header[8:16], "little")
    ):
        raise ValueError("Invalid or unsupported GGUF header")
    # llama.cpp writes general.architecture first for Qwen3-VL encoders.
    architecture_key = (20).to_bytes(8, "little") + b"general.architecture"
    qwen3vl = (8).to_bytes(4, "little") + (7).to_bytes(8, "little") + b"qwen3vl"
    if metadata_prefix.startswith(architecture_key + qwen3vl):
        raise ValueError("This Qwen3-VL GGUF is a text encoder. Select the diffusion checkpoint and supply this file as the encoder override.")
    overrides = {}
    for key, value in (components or {}).items():
        allowed = {"vae", "encoder", "vision"} if family in FAMILIES else set()
        if family == "custom":
            allowed = {"vae", "encoder", "vision", "clip_l", "clip_g", "t5xxl"}
        if key not in allowed:
            raise ValueError(
                "Component overrides require a compatible split-checkpoint family"
            )
        component = Path(value).expanduser().resolve(strict=True)
        if not component.is_file():
            raise ValueError(f"Missing {key} component")
        overrides[key] = str(component)
    if "vision" in overrides and family not in {"qwen", "qwen-turbo", "custom"}:
        raise ValueError("The vision override applies to Qwen GGUF editing")
    entry = {
        "file": str(path),
        "family": family,
        "overrides": overrides,
        "license": "user-supplied",
    }
    if cpu_text_encoder:
        entry["cpu_text_encoder"] = True
    if max_vram_gib is not None:
        if not 1 <= max_vram_gib <= 1024:
            raise ValueError("Specify a VRAM budget between 1 and 1024 GiB")
        entry["max_vram_gib"] = max_vram_gib
    if family == "unconfigured":
        entry["components"] = []
    elif family not in FAMILIES:
        entry.update(
            components=[],
            preview=[512, 512, 20, 7.0],
            final=[768, 768, 30, 7.0],
            template="Describe the image in the checkpoint author's recommended style.",
            example="A sunlit ceramic bowl on a wooden table.",
            sources=[],
        )
    folder = Path(state or state_dir()).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(folder / "image-models.sqlite3")) as db, db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS models(name TEXT PRIMARY KEY,payload TEXT NOT NULL)"
        )
        try:
            old = db.execute(
                "SELECT payload FROM models WHERE name=?", (name,)
            ).fetchone()
            if old and json.loads(old[0]) == entry:
                return {"model": name, **entry, "status": "registered"}
            if (
                old
                and json.loads(old[0])["family"] == "unconfigured"
                and json.loads(old[0])["file"] == str(path)
            ):
                db.execute(
                    "UPDATE models SET payload=? WHERE name=?",
                    (json.dumps(entry), name),
                )
            else:
                db.execute("INSERT INTO models VALUES(?,?)", (name, json.dumps(entry)))
        except sqlite3.IntegrityError:
            raise ValueError("Model name already registered") from None
    return {"model": name, **entry, "status": "registered"}
