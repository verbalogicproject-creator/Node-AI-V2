"""Replay five pinned changes on parent source trees. No target code is executed."""
import argparse
import io
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter
import zipfile

from node_ai.impact import query

CASES = (
    ("node-ai", "30d3ecb", "DesignInterviewRunner._call_llm", "node_ai/workflows/design_interview.py"),
    ("node-ai", "90d8402", "parse_design_args", "tests_baseline/test_design_interview.py"),
    ("node-ai", "ac48232", "request_question_batch", "node_ai/workflows/design_interview.py"),
    ("ts-extras","2adc96a","assertDefined","test/assert-defined.ts"),
    ("ts-extras","b060b1d","assertPresent","test/assert-present.ts"),
)


def evaluate(ts_repo, folder):
    results = []
    for repo, change, symbol, labeled in CASES:
        source = Path.cwd() if repo == "node-ai" else ts_repo
        revision = subprocess.check_output(["git","-C",str(source),"rev-parse",change+"^"],text=True).strip()
        root = folder/change
        root.mkdir()
        archive = subprocess.check_output(["git","-C",str(source),"archive","--format=zip",revision])
        with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
            for entry in bundle.namelist():
                if entry.endswith((".py",".ts",".tsx","tsconfig.json","package.json")):
                    dest = (root/entry).resolve()
                    if not dest.is_relative_to(root):
                        raise ValueError("Invalid archive path")
                    dest.parent.mkdir(parents=True,exist_ok=True)
                    dest.write_bytes(bundle.read(entry))
        start = perf_counter()
        result = query(symbol,root,folder/"index")
        cold = perf_counter()-start
        start = perf_counter()
        result = query(symbol,root,folder/"index")
        warm = perf_counter()-start
        paths = sorted({r[0]["file"] for r in result["paths"] if len(r)==1})
        start = perf_counter()
        raw = subprocess.run(["rg","-l","-w","--sort","path","--",symbol.split(".")[-1],"."],cwd=root,
                             stdout=subprocess.PIPE,text=True,timeout=60,check=True)
        matches = [Path(v).as_posix() for v in raw.stdout.splitlines()]
        results.append({"repo":repo,"change":change,"parent":revision,"symbol":symbol,"labeled_caller_file":labeled,
                        "impact_found":labeled in paths,"impact_direct_files":paths,"impact_unresolved":len(result["unresolved"]),
                        "impact_cold_ms":round(cold*1000,2),"impact_warm_ms":round(warm*1000,2),
                        "rg_found":labeled in matches,"rg_candidate_files":len(matches),"rg_ms":round((perf_counter()-start)*1000,2)})
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ts-repo",required=True,type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as temp:
        print(json.dumps(evaluate(args.ts_repo,Path(temp)),indent=2))
