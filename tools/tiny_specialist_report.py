"""Summarize per-query receipts without rerunning models or training."""
from pathlib import Path
import json
import sys
import statistics

lab=Path(sys.argv[1]) if len(sys.argv)>1 else Path("D:/RAG-pipeline/tiny-model-lab")
report={}
for split in ("dev","test"):
    rows=json.loads((lab/f"{split}-retrieval.json").read_text(encoding="utf-8"))
    arms={}
    for arm in rows[0]["rankings"]:
        arms[arm]=dict(n=len(rows),top1=sum(r["rankings"][arm][:1]==[r["gold"]] for r in rows),
                       recall10=sum(r["gold"] in r["rankings"][arm] for r in rows))
    for path in sorted(lab.glob(f"*-{split}.json")):
        data=json.loads(path.read_text(encoding="utf-8"))
        for track in sorted({r["track"] for r in data["rows"]}):
            part=[r for r in data["rows"] if r["track"]==track]
            times=sorted(r["seconds"]*1000 for r in part)
            arms[f"{data['model']} / {track}"]=dict(n=len(part),correct=sum(r["correct"] for r in part),
                load_seconds=data["load_seconds"],p50_ms=statistics.median(times),
                p95_ms=times[__import__("math").ceil(.95*len(times))-1])
        if data.get("error"):arms[data["model"]]=dict(error=data["error"],completed=len(data["rows"]))
    report[split]=arms
rows=json.loads((lab/"test-retrieval.json").read_text(encoding="utf-8"))
pairs=[(r["rankings"]["tuned"][:1]==[r["gold"]],r["rankings"]["mini"][:1]==[r["gold"]]) for r in rows]
report["tuned_vs_original"]={"wins":pairs.count((True,False)),"losses":pairs.count((False,True)),
                             "ties":sum(a==b for a,b in pairs)}
(lab/"leaderboard.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
