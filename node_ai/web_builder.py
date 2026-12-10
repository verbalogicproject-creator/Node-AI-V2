"""Versioned React starters assembled from plain JSON design specifications."""
import base64
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from uuid import uuid4

from .changes import plan, change
from .engineering_ui import review

ASSETS = Path(__file__).parent / "assets"
STARTERS = ("portfolio", "landing", "dashboard")
DASHBOARD = """
function Dashboard(){
  const [items,set] = useState<string[]>(()=>JSON.parse(localStorage.getItem("records") || "[]"));
  const [filter,search] = useState("");
  const [draft,type] = useState("");
  function save(next:string[]){ localStorage.setItem("records",JSON.stringify(next)); set(next); }
  return <><form onSubmit={e=>{e.preventDefault();if(draft.trim()){save([...items,draft.trim()]);type("")}}}>
  <label>New record <input value={draft} onChange={e=>type(e.target.value)}/></label><button>Add record</button></form>
  <label>Filter <input value={filter} onChange={e=>search(e.target.value)}/></label>
  {!items.length && <p>No records yet.</p>}
  {items.map((value,i)=>value.toLowerCase().includes(filter.toLowerCase()) &&
  <article key={i}><input aria-label="Edit record" value={value} onChange={e=>save(items.map((v,j)=>i===j?e.target.value:v))}/>
  <button onClick={()=>save(items.filter((_,j)=>i!==j))}>Delete</button></article>)}</>
}
"""
PORTFOLIO = """<section aria-label="Projects">{spec.sections.map(s=><details key={s.title}><summary>{s.title}</summary><p>{s.body}</p></details>)}<a href={spec.contact}>Contact</a></section>"""
LANDING = """<><nav><a href="#features">Explore features</a></nav><section id="features">{spec.sections.map(s=><article key={s.title}><h2>{s.title}</h2><p>{s.body}</p></article>)}</section></>"""


def sources(spec):
    starter = spec["starter"]
    if starter not in STARTERS or spec["version"] != 1 or not re.fullmatch(r"#[0-9a-fA-F]{6}", spec["accent"]):
        raise ValueError("Invalid starter version, type or accent")
    body = {"landing": LANDING, "portfolio": PORTFOLIO, "dashboard": "<Dashboard/>"}[starter]
    return {
        "package.json": (ASSETS / "web-starter-package.json").read_text(),
        "package-lock.json": (ASSETS / "web-starter-lock.json").read_text(),
        "tsconfig.json": json.dumps({"compilerOptions":{"jsx":"react-jsx","module":"ESNext","moduleResolution":"Bundler","resolveJsonModule":True,"target":"ES2022","strict":True},"include":["src"]}),
        "index.html": '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>'+html.escape(spec["title"])+'</title><div id="root"></div><script type="module" src="/src/main.tsx"></script></html>',
        "src/design.json": json.dumps(spec, ensure_ascii=False, indent=2),
        "src/main.tsx": 'import {createRoot} from "react-dom/client";\nimport {useState} from "react";\nimport spec from "./design.json";\nimport "./style.css";\n'+(DASHBOARD if starter=="dashboard" else "")+'\ncreateRoot(document.getElementById("root")!).render(<main><h1>{spec.title}</h1>'+body+'</main>);',
        "src/style.css": "body{margin:0;background:#faf9f5;color:#212421;font:1.1rem/1.6 system-ui}main{max-width:65rem;margin:auto;padding:clamp(1rem,6vw,5rem)}h1{font: bold clamp(2.4rem,7vw,6rem)/1.05 Georgia;overflow-wrap:anywhere}article,details,form{padding:1rem 0;border-bottom:1px solid #aaa}input,button{font:inherit;max-width:100%;box-sizing:border-box}button,summary,a{cursor:pointer;color:"+spec["accent"]+"}input,button{margin:.3rem;padding:.45rem}",
    }


def asset_patch(state, receipt, dest, project):
    folder = (Path(state) / "images").resolve()
    path = Path(receipt)
    if not path.is_absolute():
        path = folder / path / "receipt.json"
    path = path.resolve(strict=True)
    if path.parent.parent != folder or path.name != "receipt.json":
        raise ValueError("Choose a local image job receipt")
    data = json.loads(path.read_text(encoding="utf-8"))
    output = path.parent / "render.png"
    raw = output.read_bytes()
    if (output.resolve().parent != path.parent or data.get("status") != "rendered" or
        hashlib.sha256(raw).hexdigest() != data.get("output_sha256") or Path(dest).suffix.lower() != ".png"):
        raise ValueError("Image receipt verification failed")
    return plan(project, state, [{"path":dest,"base64":base64.b64encode(raw).decode()}])


def interactive(repl, brief):
    state = Path(repl.config.state_dir)
    brief = brief.strip() or input("Describe your site or app > ").strip()
    suggested = next((s for s in STARTERS if s in brief.lower()), "landing")
    starter = input(f"Starter [{suggested}] (portfolio / landing / dashboard) > ").strip() or suggested
    title = input(f"Page title [{brief}] > ").strip() or brief
    spec = dict(version=1, starter=starter, title=title,
                accent=input("Accent hex [#245640] > ").strip() or "#245640",
                sections=[dict(title="Overview",body=brief)], contact="")
    if starter == "portfolio":
        spec["contact"] = "mailto:" + input("Contact email > ").strip()
    while starter != "dashboard":
        heading = input("Add section or project title (Enter to finish) > ").strip()
        if not heading:
            break
        spec["sections"].append(dict(title=heading,body=input("Description > ")))
    root = Path(input("Destination project directory > ")).expanduser().resolve()
    files = sources(spec)
    stage = state / "web-builds" / uuid4().hex
    for name, content in files.items():
        path = stage / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    print(f"Staged project: {stage}")
    npm = shutil.which("npm.cmd") or shutil.which("npm")
    if not npm:
        raise ValueError("Install Node.js with npm to build the staged project")
    for args in (["ci","--ignore-scripts"],["run","build"]):
        subprocess.run([npm,*args], cwd=stage, check=True)
    shutil.copyfile(ASSETS / "web-preview.js", stage / ".preview.mjs")
    scratch = stage / ".browser-temp"
    scratch.mkdir(exist_ok=True)
    subprocess.run(["node", ".preview.mjs"], cwd=stage, check=True,
                   env={**os.environ, "TEMP":str(scratch), "TMP":str(scratch)})
    print("Verified desktop and mobile previews:", stage / "desktop.png", stage / "mobile.png")
    record = plan(root,state,[dict(path=k,content=v) for k,v in files.items()])
    selected = review(repl,record)
    if selected:
        change(state,record["id"],"apply",selected)
        print("Applied project files. Undo with /undo",record["id"])
