"""Interactive local image generation workspace."""
import json
import os
import secrets
from pathlib import Path

from node_ai.changes import atomic
from node_ai.image_catalog import profiles, register
from node_ai.image_studio import doctor, render


def choose(state):
    catalog = profiles(state)
    labels = {"klein": "FLUX.2 Klein 9B", "qwen": "Qwen-Image 2.1",
              "qwen-ad-encoder": "Qwen-Image 2.1 + AD encoder",
              "z-image-turbo": "Z-Image Turbo Q6_K", None: "Load a local GGUF"}
    featured = [name for name in labels if name in catalog and
                (name in {"klein", "qwen"} or doctor(name, state, probe=False)["last_success"])]
    names = [*featured, None, *(name for name in catalog if name not in featured)]
    for i, name in enumerate(names, 1):
        print(i, labels.get(name, name) if name in featured or name is None else name)
    index = int(input("Choose model > "))
    if not 1 <= index <= len(names):
        raise ValueError("Choose a listed number")
    model = names[index - 1]
    if model is None:
        path = input("GGUF path (Enter to browse) > ").strip().strip('"')
        if not path:
            from tkinter.filedialog import askopenfilename
            path = askopenfilename(filetypes=[("GGUF model", "*.gguf")])
        if not path:
            raise ValueError("Selection cancelled")
        family = input("Family (klein / klein-base / qwen / qwen-turbo / z-image-turbo / standalone / custom) > ").strip()
        components = {}
        if family != "standalone":
            keys = ["vae", "encoder"]
            if family in {"qwen", "qwen-turbo", "custom"}:
                keys.append("vision")
            if family == "custom":
                keys.extend(["clip_l", "clip_g", "t5xxl"])
            for key in keys:
                value = input(f"{key} override (Enter to skip) > ").strip().strip('"')
                if value:
                    components[key] = value
        model = register(state, None, path, family, components)["model"]
        from node_ai.home_graph import build
        build(state)
    if profiles(state)[model]["family"] == "unconfigured":
        raise ValueError("Choose Load a local GGUF and register this checkpoint with its model family")
    missing = doctor(model, state)["missing"]
    if missing:
        print("Missing components:", ", ".join(missing))
    return model


def configure(settings, state, model):
    path = state / "image-presets.json"
    saved = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    presets = saved.setdefault(model, {})
    print("Model presets:", " / ".join(f"{k} {profiles(state)[model][k]}" for k in ("preview", "final")), "(width, height, steps, CFG)")
    print("Saved presets:", ", ".join(presets) or "none")
    choice = input("1 Defaults / 2 Customize / saved preset name [1] > ").strip()
    if choice in presets:
        return presets[choice].copy()
    if choice in {"", "1"}:
        return presets.get("@default", {}).copy()
    if choice != "2":
        raise ValueError("Unknown settings choice")
    result = settings.copy()
    quality = input(f"Quality: preview / final [{result.get('profile', 'preview')}] > ").strip()
    if quality and quality not in {"preview", "final"}:
        raise ValueError("Choose preview or final")
    if quality:
        result["profile"] = quality
    shape = input("Shape: square / portrait / landscape (Enter keeps dimensions) > ").strip()
    if shape:
        ratios = {"square": (1, 1), "portrait": (.75, 1), "landscape": (1, .75)}
        if shape not in ratios:
            raise ValueError("Unknown shape")
        side = profiles(state)[model][result.get("profile", "preview")][0]
        result.update(zip(("width", "height"), (round(side * r / 32) * 32 for r in ratios[shape])))
    for key, cast in (("width", int), ("height", int), ("steps_override", int),
                      ("cfg_override", float), ("seed", int), ("master", str), ("mmap", int)):
        value = input(f"{key} [{result.get(key, 'model default')}] (Enter keeps, - resets) > ").strip()
        if value == "-":
            result.pop(key, None)
        elif value:
            result[key] = cast(value)
    if result.get("profile", "preview") not in {"preview", "final"}:
        raise ValueError("Choose preview or final")
    if any(not 32 <= result[k] <= 4096 or result[k] % 32 for k in ("width", "height") if k in result):
        raise ValueError("Dimensions must be multiples of 32 between 32 and 4096")
    if not 1 <= result.get("steps_override", 1) <= 200 or not 0 <= result.get("cfg_override", 1) <= 30:
        raise ValueError("Steps must be 1..200 and CFG must be 0..30")
    if result.get("mmap", 0) not in (0, 1):
        raise ValueError("Use 0 or 1 for mmap")
    if name := input("Save as preset (@default sets model default, Enter skips) > ").strip():
        presets[name] = result
        atomic(path, json.dumps(saved).encode())
    return result


def run(repl):
    state = Path(repl.config.state_dir)
    selected = None
    batch = []
    model = None
    while True:
        try:
            if model is None:
                candidate = choose(state)
                settings = configure({}, state, candidate)
                model = candidate
            profile = settings.get("profile", "preview")
            w, h = profiles(state)[model][profile][:2]
            line = input(f"{model} {settings.get('width', w)}x{settings.get('height', h)} > ").strip()
            cmd, _, arg = line.partition(" ")
            if not line:
                continue
            if cmd == "/back":
                return
            if cmd == "/model":
                model = selected = None
                batch = []
                continue
            if cmd == "/settings":
                settings = configure(settings, state, model)
                continue
            if cmd == "/history":
                batch = []
                for path in sorted((state / "images").glob("*/receipt.json"), key=lambda p: p.stat().st_mtime, reverse=True):
                    row = json.loads(path.read_text(encoding="utf-8"))
                    if row.get("status") == "rendered":
                        batch.append(row)
                        print(len(batch), row["model"], row["prompt"], row["output"])
                continue
            if cmd == "/pick":
                index = int(arg)
                if not 1 <= index <= len(batch):
                    raise ValueError("Choose a listed image")
                selected = batch[index - 1]
                print(selected["output"])
                continue
            if cmd in {"/open", "/final", "/variants", "/edit", "/compare"} and not selected:
                raise ValueError("Generate or pick an image first")
            if cmd == "/prompt":
                print(selected["prompt"] if selected else settings.get("master", "No master prompt set"))
                continue
            if cmd == "/open":
                os.startfile(selected["output"])
                continue
            opts = settings.copy()
            master = opts.pop("master", "")
            prompt = " ".join(filter(None, [master, arg if cmd == "/edit" else line]))
            target = model
            count = 1
            parent = None
            if cmd in {"/final", "/variants", "/compare"}:
                target = selected["model"]
                prompt = selected["prompt"]
                parent = selected["output"]
                opts = {k: selected[k] for k in ("width", "height", "profile", "seed", "mmap")}
                opts.update(steps_override=selected["steps"], cfg_override=selected["cfg"])
                if selected.get("reference_image"):
                    opts["reference"] = selected["reference_image"]
                if cmd == "/variants":
                    count = int(arg or 3)
                    if not 1 <= count <= 16:
                        raise ValueError("Choose 1..16 variations")
                elif cmd == "/compare":
                    scales = [float(x) for x in (arg or "1 6").split()]
                    count = len(scales)
                else:
                    size = profiles(state)[target]["final"][0]
                    scale = size / max(opts["width"], opts["height"])
                    for key in ("width", "height"):
                        opts[key] = max(32, round(opts[key] * scale / 32) * 32)
                    opts["profile"] = "final"
                    del opts["steps_override"], opts["cfg_override"]
            elif cmd == "/edit":
                if not arg:
                    raise ValueError("Supply an edit instruction")
                parent = opts["reference"] = selected["output"]
            elif cmd.startswith("/"):
                print("/model /settings /variants N /pick N /final /open /edit instruction /compare CFG CFG /history /back")
                continue
            batch = []
            original = selected.get("original_prompt", prompt) if cmd in {"/final", "/variants", "/compare"} else (arg if cmd == "/edit" else line)
            applied_master = selected.get("master_prompt", "") if cmd in {"/final", "/variants", "/compare"} else master
            for i in range(count):
                if cmd == "/compare":
                    opts["cfg_override"] = scales[i]
                if cmd == "/variants" or "seed" not in opts:
                    opts["seed"] = secrets.randbelow(2**31)
                print(f"Rendering {i+1}/{count}: {prompt}", flush=True)
                selected = render(target, prompt, state=state, **opts)
                selected.update(original_prompt=original, parent_image=parent, master_prompt=applied_master, reference_image=opts.get("reference"))
                atomic(Path(selected["output"]).with_name("receipt.json"), json.dumps(selected, indent=2).encode())
                batch.append(selected)
                print(i+1, selected["output"], "seed", selected["seed"], selected["request_seconds"], "seconds")
            if len(batch) > 1:
                sheet = Path(batch[0]["output"]).with_name("comparison.html")
                cards = []
                for index, item in enumerate(batch, 1):
                    uri = Path(item["output"]).resolve().as_uri()
                    cards.append(f'<figure><img width="256" src="{uri}"><figcaption>{index} | seed {item["seed"]} | CFG {item["cfg"]} | {item["request_seconds"]}s</figcaption></figure>')
                sheet.write_text('<title>Node-AI comparison</title><main style="display:flex;flex-wrap:wrap">' + "".join(cards) + "</main>", encoding="utf-8")
                print("Comparison sheet:", sheet)
            print("/open · /variants 3 · /pick N · /final · /settings · /history · /back")
        except EOFError:
            return
        except KeyboardInterrupt:
            if model is None:
                return
            print("Interrupted. /back returns to chat.")
        except (OSError, ValueError, KeyError) as exc:
            print(exc)
