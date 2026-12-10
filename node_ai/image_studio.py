"""Pinned Windows diffusion components, model-specific recipes, and isolated render jobs."""

import json
import os
import shutil
import sqlite3
import struct
import subprocess
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from threading import Event, Thread
from uuid import uuid4
from zipfile import ZipFile

from node_ai.bridges import digest
from node_ai_runtime import state_dir

COMPONENTS = json.loads(
    (Path(__file__).parent / "assets/image-components.json").read_text(encoding="utf-8")
)
PROFILES = {
    "klein": {
        "file": "flux-2-klein-9b-Q4_K_M.gguf",
        "components": ["klein_encoder", "klein_vae"],
        "preview": [768, 768, 4, 1.0],
        "final": [1024, 1024, 4, 1.0],
        "license": "flux-non-commercial-license",
        "template": "Describe the subject, placement, material, directional lighting, and camera angle in prose. Specify empty space for page copy.",
        "example": "A brushed aluminum instrument occupies the right third of a dark workbench. Side light grazes its face. The left half is empty charcoal tabletop.",
        "sources": [
            "https://huggingface.co/black-forest-labs/FLUX.2-klein-9B",
            "https://github.com/leejet/stable-diffusion.cpp/blob/master/docs/models/flux2.md",
        ],
    },
    "qwen": {
        "file": "qwen-image-2.1-Q4_K_M.gguf",
        "components": ["qwen_encoder", "qwen_vae"],
        "preview": [768, 768, 20, 6.0],
        "final": [1024, 1024, 40, 6.0],
        "edit_requires": "qwen_vision",
        "comparison": "The sd-cli reference uses CFG 6. Diffusers documents 40 steps and guidance disabled as a separate baseline. Compare CFG 1 and 6 at a fixed seed before selecting a machine default.",
        "license": "qwen-research",
        "template": "Specify the deliverable, quote exact lettering, describe placement and hierarchy. For editing, identify the target and details to retain.",
        "example": "A cream enamel plate. Center the words “NODE AI” on one line, with one blue circle below. Four brass screws sit near its corners.",
        "sources": [
            "https://huggingface.co/Qwen/Qwen-Image-2.1",
            "https://huggingface.co/docs/diffusers/v0.43.0/api/pipelines/qwenimage21",
            "https://huggingface.co/Qwen/Qwen-Image-2.1-PE-T2I/blob/main/system_prompt.txt",
            "https://github.com/leejet/stable-diffusion.cpp/blob/master/docs/models/qwen_image_2.1.md",
        ],
    },
}


FAMILIES = {
    **PROFILES,
    "qwen-turbo": {
        **PROFILES["qwen"],
        "preview": [768, 768, 8, 1.0],
        "final": [1024, 1024, 8, 1.0],
        "components_family": "qwen",
        "sigma_schedule": "qwen-image-2.1-turbo",
    },
    "z-image-turbo": {
        "components": ["zimage_encoder", "zimage_vae"],
        "components_family": "zimage",
        "preview": [768, 768, 8, 1.0],
        "final": [1024, 1024, 8, 1.0],
        "template": "Describe the subject, composition, lighting and colors.",
        "example": "A red ceramic teapot on a pale blue table in sunlight.",
        "sources": ["https://github.com/leejet/stable-diffusion.cpp/blob/master/docs/models/z_image.md"],
    },
    "klein-base": {
        **PROFILES["klein"],
        "preview": [768, 768, 20, 4.0],
        "final": [1024, 1024, 20, 4.0],
        "components_family": "klein",
    },
}


def roots():
    models = Path(os.environ.get("NODE_AI_IMAGE_MODELS", "D:/RAG-pipeline/models"))
    return models, models / "node-ai-image-runtime"


def recipe(model, state):
    from .image_catalog import profiles

    catalog = profiles(state)
    if model not in catalog:
        raise ValueError(f"Unknown image model {model}. Use image list.")
    return catalog[model]


def setup(model, state=None):
    _, managed = roots()
    managed.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(managed / "setup.lock.db", timeout=0)) as lock:
        try:
            lock.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            raise ValueError(
                "An image component installation is already running"
            ) from exc
        return _install(model, state)


def _install(model, state=None):
    _, managed = roots()
    profile = recipe(model, state)
    keys = [] if os.environ.get("NODE_AI_IMAGE_CLI") else ["runtime", "cuda"]
    for key in [
        *profile["components"],
        *([profile["edit_requires"]] if "edit_requires" in profile else []),
    ]:
        if key.split("_", 1)[1] not in profile.get("overrides", {}):
            keys.append(key)
    managed.mkdir(parents=True, exist_ok=True)
    required = sum(
        COMPONENTS[k]["size"]
        for k in keys
        if not (managed / COMPONENTS[k]["file"]).is_file()
    )
    if shutil.disk_usage(managed).free < required + 2 * 1024**3:
        raise ValueError("Insufficient disk space for selected components")

    def install(key):
        spec = COMPONENTS[key]
        target = managed / spec["file"]
        if not target.is_file() or digest(target) != spec["sha256"]:
            temp = managed / (target.name + ".download.part")
            try:
                from .image_download import download

                download(spec["url"], temp, spec["size"])
                if (
                    temp.stat().st_size != spec["size"]
                    or digest(temp) != spec["sha256"]
                ):
                    temp.unlink(missing_ok=True)
                    raise ValueError("Component verification failed: " + key)
                temp.replace(target)
            except subprocess.CalledProcessError as exc:
                raise ValueError(
                    f"Download failed for {key}; retry setup to resume (curl {exc.returncode})."
                ) from exc
        if key in {"runtime", "cuda"}:
            with ZipFile(target) as archive:
                for entry in archive.infolist():
                    if entry.is_dir() or Path(entry.filename).suffix.lower() not in {
                        ".dll",
                        ".exe",
                    }:
                        continue
                    dest = managed / "bin" / Path(entry.filename).name
                    dest.parent.mkdir(exist_ok=True)
                    tmp = dest.with_suffix("." + uuid4().hex + ".tmp")
                    try:
                        with archive.open(entry) as src, tmp.open("wb") as dst:
                            shutil.copyfileobj(src, dst)
                        tmp.replace(dest)
                    finally:
                        tmp.unlink(missing_ok=True)
        return key

    with ThreadPoolExecutor(max_workers=2) as workers:
        installed = list(workers.map(install, keys))
    return {"installed": installed, "status": doctor(model, state)}


def doctor(model, state=None, *, probe=True):
    models, managed = roots()
    profile = recipe(model, state)
    files = {
        "diffusion": models / profile["file"],
        "runtime": Path(
            os.environ.get("NODE_AI_IMAGE_CLI") or managed / "bin/sd-cli.exe"
        ),
    }
    for key in profile["components"] + (
        [profile["edit_requires"]] if "edit_requires" in profile else []
    ):
        files[key] = Path(
            profile.get("overrides", {}).get(
                key.split("_", 1)[1], managed / COMPONENTS[key]["file"]
            )
        )
    if profile["family"] == "custom":
        files.update({key: Path(value) for key, value in profile["overrides"].items()})
    missing = [key for key, path in files.items() if not path.is_file()]
    gpu = (
        subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=name,memory.total,memory.free",
                "--format=csv,noheader",
            ],
            check=False,
            capture_output=True,
            text=True,
        ).stdout.strip()
        if shutil.which("nvidia-smi")
        else "unknown"
    )
    runtime = {"status": "missing" if "runtime" in missing else "unprobed"}
    if probe and "runtime" not in missing:
        try:
            version = subprocess.run(
                [str(files["runtime"]), "--version"],
                check=False,
                capture_output=True,
                text=True,
                errors="replace",
                timeout=30,
            )
            code = version.returncode & 0xFFFFFFFF
            runtime = {
                "status": "available" if code == 0 else "failed",
                "exit_code": hex(code),
                "version": (version.stdout or version.stderr).strip()[:1200],
            }
            if code == 0xC0E90002:
                runtime["message"] = (
                    "Windows policy blocked the renderer or a dependency. See the Code Integrity event log."
                )
        except (OSError, subprocess.TimeoutExpired) as exc:
            runtime = {"status": "failed", "message": str(exc)}
    receipts = sorted(
        (Path(state or state_dir()) / "images").glob("*/receipt.json"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    last = None
    for path in receipts:
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if record.get("model") == model and record.get("status") == "rendered":
            last = {
                "path": str(path),
                "time": record.get("time"),
                "profile": record.get("profile"),
            }
            break
    return {
        "model": model,
        "checked": datetime.now(timezone.utc).isoformat(),
        "files": {k: str(v) for k, v in files.items()},
        "missing": missing,
        "runtime_probe": runtime,
        "last_success": last,
        "gpu": gpu,
        "profile_status": "unconfigured"
        if profile["family"] == "unconfigured"
        else "candidate",
        "recipe": profile,
    }


def verify_png(path, width, height):
    with path.open("rb") as stream:
        if stream.read(8) != b"\x89PNG\r\n\x1a\n":
            raise ValueError("Renderer did not produce a PNG")
        first, pixels = True, False
        while header := stream.read(8):
            if len(header) != 8:
                break
            size, kind = struct.unpack(">I4s", header)
            if size > 128 * 1024**2:
                break
            data = stream.read(size)
            if len(data) != size or stream.read(4) != struct.pack(
                ">I", zlib.crc32(data, zlib.crc32(kind))
            ):
                break
            if first and (
                kind != b"IHDR"
                or size != 13
                or struct.unpack(">II", data[:8]) != (width, height)
            ):
                break
            first = False
            pixels |= kind == b"IDAT" and size > 0
            if kind == b"IEND" and size == 0 and pixels:
                return
    raise ValueError("Unexpected or incomplete renderer PNG")


def _render_hashes(files, state):
    """Reuse receipt fingerprints while the file identity and timestamps match."""

    def signature(path):
        stat = path.stat()
        return json.dumps(
            [stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns]
        )

    hashes = {}
    with closing(
        sqlite3.connect(state / "image-fingerprints.sqlite3", timeout=30)
    ) as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS fingerprints(path TEXT PRIMARY KEY, signature TEXT, digest TEXT)"
        )
        for name, filename in files.items():
            path = Path(filename).resolve()
            before = signature(path)
            row = db.execute(
                "SELECT digest FROM fingerprints WHERE path=? AND signature=?",
                (str(path), before),
            ).fetchone()
            if row:
                hashes[name] = row[0]
                continue
            value = digest(path)
            if signature(path) != before:
                raise ValueError(
                    f"Image component changed while fingerprinting: {path}"
                )
            with db:
                db.execute(
                    "INSERT OR REPLACE INTO fingerprints VALUES(?,?,?)",
                    (str(path), before, value),
                )
            hashes[name] = value
    return hashes


def render(
    model,
    prompt,
    profile="preview",
    seed=42,
    width=None,
    height=None,
    reference=None,
    state=None,
    *,
    output=None,
    steps_override=None,
    cfg_override=None,
    mmap=False,
):
    request_start = time.monotonic()
    if output and (Path(output).suffix.lower() != ".png" or Path(output).exists()):
        raise ValueError("Select a new PNG output path")
    info = doctor(model, state)
    family = info["recipe"].get("components_family", info["recipe"]["family"])
    if family == "unconfigured":
        raise ValueError(
            f"Select a compatible --family using image add with the same file and --model {model}"
        )
    if info["runtime_probe"]["status"] == "failed":
        raise ValueError(
            info["runtime_probe"].get("message") or "Renderer version probe failed"
        )
    missing = [k for k in info["missing"] if k != "qwen_vision" or reference]
    if missing:
        raise ValueError(
            "Missing "
            + ", ".join(missing)
            + ". Run node-ai image setup --model "
            + model
        )
    if not prompt.strip():
        raise ValueError("Supply an image prompt")
    if reference and not Path(reference).is_file():
        raise ValueError("Reference image is missing")
    w, h, steps, cfg = info["recipe"][profile]
    steps = steps if steps_override is None else steps_override
    cfg = cfg if cfg_override is None else cfg_override
    if not 1 <= steps <= 200 or not 0 <= cfg <= 30:
        raise ValueError("Use 1..200 steps and a guidance scale of 0..30")
    w, h = w if width is None else width, h if height is None else height
    if any(n < 32 or n % 32 or n > 4096 for n in (w, h)):
        raise ValueError("Dimensions must be multiples of 32 within 32..4096")
    f = info["files"]
    job = Path(state or state_dir()) / "images" / uuid4().hex
    job.mkdir(parents=True)
    out = job / "render.png"
    args = [
        f["runtime"],
        "-m" if family == "standalone" else "--diffusion-model",
        f["diffusion"],
    ]
    if family == "custom":
        flags = {
            "vae": "--vae",
            "encoder": "--llm",
            "vision": "--llm_vision",
            "clip_l": "--clip_l",
            "clip_g": "--clip_g",
            "t5xxl": "--t5xxl",
        }
        for key in info["recipe"]["overrides"]:
            if key != "vision" or reference:
                args.extend([flags[key], f[key]])
    elif family != "standalone":
        args.extend(["--vae", f[family + "_vae"], "--llm", f[family + "_encoder"]])
    args += [
        "--offload-to-cpu",
        "--sampling-method",
        "euler",
        "--steps",
        str(steps),
        "--cfg-scale",
        str(cfg),
        "-W",
        str(w),
        "-H",
        str(h),
        "-s",
        str(seed),
        "-p",
        prompt,
        "-o",
        str(out),
    ]
    if info["recipe"].get("cpu_text_encoder"):
        args.extend(["--backend", "te=cpu"])
    if info["recipe"].get("max_vram_gib"):
        args.extend(["--max-vram", str(info["recipe"]["max_vram_gib"])])
    if mmap:
        args.append("--mmap")
    if info["recipe"].get("sigma_schedule"):
        if steps != 8:
            raise ValueError("The Qwen Turbo sigma schedule requires 8 steps")
        args.extend(["--sigmas", info["recipe"]["sigma_schedule"]])
    if reference:
        args.extend(["-r", str(Path(reference).resolve())])
        if family == "qwen":
            args.extend(["--llm_vision", f["qwen_vision"]])
    used_files = {k: v for k, v in f.items() if v in args}
    receipt = {
        "model": model,
        "task": "edit" if reference else "generate",
        "seed": seed,
        "width": w,
        "height": h,
        "steps": steps,
        "sigma_schedule": info["recipe"].get("sigma_schedule"),
        "mmap": mmap,
        "cpu_text_encoder": bool(info["recipe"].get("cpu_text_encoder")),
        "max_vram_gib": info["recipe"].get("max_vram_gib"),
        "cfg": cfg,
        "profile": profile,
        "prompt": prompt,
        "gpu": info["gpu"],
        "time": info["checked"],
        "hashes": _render_hashes(used_files, job.parent.parent),
        "output": str(out),
        "status": "started",
    }
    journal = job / "receipt.json"
    from .changes import atomic

    atomic(journal, json.dumps(receipt).encode("utf-8"))
    receipt["runtime"] = info["runtime_probe"]
    receipt["peak_device_memory_mib"] = None
    finished = Event()

    def sample():
        if shutil.which("nvidia-smi"):
            while not finished.is_set():
                try:
                    measurement = subprocess.run(
                        [
                            "nvidia-smi",
                            "-i",
                            "0",
                            "--query-gpu=memory.used",
                            "--format=csv,noheader,nounits",
                        ],
                        check=False,
                        capture_output=True,
                        text=True,
                        timeout=5,
                    )
                    usage = int(measurement.stdout.strip())
                    receipt["peak_device_memory_mib"] = max(
                        receipt["peak_device_memory_mib"] or 0, usage
                    )
                except (OSError, ValueError, subprocess.TimeoutExpired):
                    break
                finished.wait(1)

    sampler = Thread(target=sample, daemon=True)
    sampler.start()
    start = time.monotonic()
    try:
        with (job / "renderer.log").open("wb") as log:
            try:
                subprocess.run(args, stdout=log, stderr=subprocess.STDOUT, check=True)
            except subprocess.CalledProcessError as exc:
                raise ValueError(
                    f"Renderer exited with {exc.returncode}. See {job / 'renderer.log'}"
                ) from exc
        verify_png(out, w, h)
        receipt["output_sha256"] = digest(out)
        receipt["status"] = "rendered"
    except BaseException:
        receipt["status"] = "interrupted_or_failed"
        raise
    finally:
        finished.set()
        sampler.join(timeout=6)
        receipt["seconds"] = round(time.monotonic() - start, 3)
        receipt["request_seconds"] = round(time.monotonic() - request_start, 3)
        atomic(journal, json.dumps(receipt, indent=2).encode("utf-8"))
    if output:
        destination = Path(output).expanduser().resolve()
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("xb") as dest, out.open("rb") as src:
            shutil.copyfileobj(src, dest)
        receipt["exported"] = str(destination)
        atomic(journal, json.dumps(receipt, indent=2).encode("utf-8"))
    return receipt
