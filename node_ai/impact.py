"""Source-located static impact analysis for local Python and TypeScript workspaces."""
import ast
from collections import defaultdict, deque
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
from uuid import uuid4

from node_ai_runtime import state_dir

SKIP = {".git", ".venv", "venv", "node_modules", "dist", "build", "__pycache__", ".tox"}


def sources(root):
    for directory, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP and not d.startswith(".") and not d.startswith("scaffold_"))
        for name in sorted(names):
            path = Path(directory, name)
            if path.suffix in {".py", ".ts", ".tsx"} or name in {"tsconfig.json", "package.json", "package-lock.json"}:
                if path.resolve().is_relative_to(root):
                    yield path


def python_graph(files):
    definitions, edges, unresolved = {}, [], []
    bases = defaultdict(list)
    calls = []
    bindings = {}
    mock_edges = []
    for path, source in files.items():
        if not path.endswith(".py"):
            continue
        module = path[:-3].replace("/", ".").removesuffix(".__init__")
        try:
            tree = ast.parse(source)
        except (ValueError, SyntaxError) as exc:
            unresolved.append({"file": path, "reason": str(exc)})
            continue
        imports = {}
        def walk(node, owner, cls, command=None):
            location = {"file": path, "line": getattr(node, "lineno", 1)}
            if command:
                location["command"] = command
            if isinstance(node, ast.If) and isinstance(node.test, ast.Compare):
                test = node.test
                if (isinstance(test.left, ast.Name) and test.left.id == "cmd" and len(test.ops) == 1
                        and isinstance(test.ops[0], ast.Eq) and isinstance(test.comparators[0], ast.Constant)
                        and isinstance(test.comparators[0].value, str) and test.comparators[0].value.startswith("/")):
                    for child in node.body:
                        walk(child, owner, cls, test.comparators[0].value)
                    for child in node.orelse:
                        walk(child, owner, cls, command)
                    return
            if isinstance(node, ast.ImportFrom):
                parts = module.split(".")
                if node.level and not path.endswith("/__init__.py"):
                    parts.pop()
                prefix = parts[:len(parts) - node.level + 1] if node.level else []
                prefix += [node.module] if node.module else []
                for alias in node.names:
                    imports[alias.asname or alias.name] = ".".join([*prefix, alias.name])
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    imports[alias.asname or alias.name.split(".")[0]] = alias.name if alias.asname else alias.name.split(".")[0]
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                owner += "." + node.name
                definitions[owner] = location
                if isinstance(node, ast.ClassDef):
                    cls = owner
                    for base in node.bases:
                        calls.append((owner, ast.unparse(base), module, imports, cls, "inherits", location))
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                for target in targets:
                    if isinstance(target, ast.Name) and isinstance(node.value, ast.Call):
                        bindings[owner, target.id] = ast.unparse(node.value.func)
                    if isinstance(target, ast.Attribute) and isinstance(node.value, ast.Call) and ast.unparse(node.value.func).endswith(("Mock","MagicMock")):
                        mock_edges.append((owner, ast.unparse(target), module, imports, cls, "mocks", location))
            elif isinstance(node, ast.Call):
                calls.append((owner, ast.unparse(node.func), module, imports, cls, "calls", location))
                if ast.unparse(node.func).endswith("patch") and node.args and isinstance(node.args[0], ast.Constant):
                    calls.append((owner, str(node.args[0].value), module, imports, cls, "mocks", location))
            for child in ast.iter_child_nodes(node):
                walk(child, owner, cls, command)
        walk(tree, module, "")
    for owner, raw, module, aliases, cls, kind, loc in sorted(calls + mock_edges, key=lambda c: c[5] != "inherits"):
        head, _, tail = raw.partition(".")
        candidates = [aliases.get(head, head) + ("." + tail if tail else ""), module + "." + raw]
        if head in {"self", "cls", "super()"}:
            parents = deque([cls])
            seen = set()
            while parents:
                parent = parents.popleft()
                if parent in seen:
                    continue
                seen.add(parent)
                if head != "super()" or parent != cls:
                    candidates.append(parent + "." + tail)
                parents.extend(bases[parent])
        if (owner, head) in bindings:
            typ = bindings[owner, head]
            parent = aliases.get(typ, module + "." + typ)
            for candidate in (parent, *bases[parent]):
                candidates.append(candidate + "." + tail)
        target = next((c for c in candidates if c in definitions), None)
        if target:
            edges.append({"source": owner, "target": target, "relation": kind, **loc})
            if kind == "inherits":
                bases[owner].append(target)
        elif "." in raw:
            unresolved.append({"source": owner, "expression": raw[:150], **loc})
    return definitions, edges, unresolved


def index_path(root, state):
    key = sha256(str(root).encode()).hexdigest()[:20]
    return Path(state) / "impact" / (key + ".json")


def prepare(root, state):
    files = {p.relative_to(root).as_posix(): p.read_bytes() for p in sources(root)}
    revisions = {path: sha256(data).hexdigest() for path, data in files.items()}
    cache = index_path(root, state)
    helper = Path(__file__).parent / "ts_impact" / "index.cjs"
    ts_available = (helper.parent / "node_modules/typescript/package.json").is_file()
    analyzer = sha256(Path(__file__).read_bytes() + helper.read_bytes()).hexdigest()
    identity = [analyzer, ts_available, revisions]
    if cache.exists():
        old = json.loads(cache.read_text(encoding="utf-8"))
        if old["identity"] == identity:
            return old
    defs, edges, missing = python_graph(files)
    diagnostics = []
    if any(p.endswith((".ts", ".tsx")) for p in files):
        if ts_available:
            proc = subprocess.run(["node", str(helper), str(root)], input=json.dumps(list(files)), text=True,
                                  encoding="utf-8", capture_output=True, timeout=120)
            if proc.returncode:
                raise ValueError("TypeScript analysis failed: " + proc.stderr[:300])
            ts = json.loads(proc.stdout)
            defs.update(ts["definitions"])
            edges.extend(ts["edges"])
            diagnostics.extend(ts["diagnostics"])
            missing.extend(ts["unresolved"])
        else:
            diagnostics.append("Install the pinned TypeScript analyzer with npm ci in node_ai/ts_impact.")
    data = dict(identity=identity, definitions=defs, edges=edges, unresolved=missing, diagnostics=diagnostics)
    cache.parent.mkdir(parents=True, exist_ok=True)
    temp = cache.with_suffix("." + uuid4().hex)
    temp.write_text(json.dumps(data), encoding="utf-8")
    temp.replace(cache)
    return data


def query(symbol, root, state=None, *, prepared=False):
    root = Path(root).resolve(strict=True)
    if not root.is_dir() or not symbol.strip():
        raise ValueError("A directory and nonempty symbol are required")
    state = state or state_dir()
    if prepared:
        data = json.loads(index_path(root, state).read_text(encoding="utf-8"))
        current = {p.relative_to(root).as_posix(): sha256(p.read_bytes()).hexdigest() for p in sources(root)}
        helper = Path(__file__).parent / "ts_impact" / "index.cjs"
        analyzer = sha256(Path(__file__).read_bytes() + helper.read_bytes()).hexdigest()
        if current != data["identity"][2] or analyzer != data["identity"][0]:
            raise ValueError("Stale impact index")
    else:
        data = prepare(root, state)
    defs = data["definitions"]
    matches = [symbol] if symbol in defs else sorted(k for k in defs if k.endswith("." + symbol))
    result = {"matches": matches, "diagnostics": data["diagnostics"], "paths": []}
    if len(matches) != 1:
        return result
    name = matches[0]
    result["definition"] = defs[name]
    incoming = defaultdict(list)
    for edge in data["edges"]:
        incoming[edge["target"]].append(edge)
    queue = deque([(name, [])])
    visited = {name}
    while queue and len(result["paths"]) < 100:
        target, route = queue.popleft()
        for edge in incoming[target]:
            path = [edge, *route]
            result["paths"].append(path)
            if edge["source"] not in visited and len(path) < 5:
                visited.add(edge["source"])
                queue.append((edge["source"], path))
            if len(result["paths"]) >= 100:
                break
    result["commands"] = sorted({edge["command"] for route in result["paths"] for edge in route if "command" in edge})
    result["tests"] = [
        {"file": path[0]["file"], "line": path[0]["line"], "source": path[0]["source"],
         "relation": "mocks" if any(e["relation"] == "mocks" for e in path) else "references"}
        for path in result["paths"] if any(part.startswith("test") or part == "__tests__"
                                           for part in Path(path[0]["file"]).parts)]
    result["unresolved"] = [u for u in data["unresolved"] if u.get("expression", "").endswith("." + name.split(".")[-1])][:30]
    return result
