"""CPU GGUF evaluation on the frozen specialist cases."""
import argparse
import json
import socket
import subprocess
import time
import urllib.request
from pathlib import Path

import numpy as np
from tiny_specialists import load, save


def run(lab,model,split):
    data=load(lab/"frozen.json")
    ids=list(data["nodes"])
    name=model.stem.lower()
    embedding="embedding" in name or "minilm" in name
    with socket.socket() as s:
        s.bind(("127.0.0.1",0))
        port=s.getsockname()[1]
    url=f"http://127.0.0.1:{port}"
    def api(route,body=None):
        req=urllib.request.Request(url+route,data=json.dumps(body).encode() if body is not None else None,
                                   headers={"Content-Type":"application/json"})
        with urllib.request.urlopen(req,timeout=60) as response:
            return json.load(response)
    cmd=[str(lab/"runner/llama-server.exe"),"-m",str(model),"--port",str(port),"-ngl","0","-t","4","-c","4096","-np","1"]
    if embedding:
        cmd+=["--embedding","--pooling","mean","-ub","2048"]
    start=time.monotonic()
    rows=[]
    receipt=dict(model=model.name,split=split,command=cmd,rows=rows)
    with (lab/(name+".log")).open("w") as log:
        process=subprocess.Popen(cmd,stdout=log,stderr=log)
        try:
            for _ in range(150):
                if process.poll() is not None:raise RuntimeError("load failed; see model log")
                try:
                    if api("/health").get("status")=="ok":break
                except OSError:time.sleep(.2)
            receipt["load_seconds"]=time.monotonic()-start
            if embedding:
                def vectors(texts):
                    items=api("/v1/embeddings",dict(input=texts,model="local"))["data"]
                    mat=np.asarray([x["embedding"] for x in sorted(items,key=lambda i:i["index"])])
                    return mat/np.maximum(np.linalg.norm(mat,axis=1,keepdims=True),1e-12)
                docs=[" ".join(str(v or "") for v in data["nodes"][n])[:900] for n in ids]
                matrix=np.vstack([vectors(docs[i:i+4]) for i in range(0,len(ids),4)])
            for case in data["cases"]:
                track=case["track"]
                if case["split"]!=split or (embedding and track!="retrieve") or (not embedding and track=="retrieve"):continue
                if "functiongemma" in name and track!="tool" or "flan" in name and track!="graph":continue
                t=time.monotonic()
                if embedding:
                    pred=[ids[i] for i in np.argsort(-(matrix@vectors([case["query"]])[0]))[:10]]
                    correct=pred[0]==case["gold"]
                else:
                    instruction=('Return JSON only. Choose {"tool":"query","text":"..."}, {"tool":"self.query","value":"..."}, or {"tool":null}.'
                                 if track=="tool" else 'Return JSON only with anchor (exact capability or command name), relation "exposed_as", direction "in" or "out".')
                    prompt=instruction+"\n"+case["query"]
                    if "flan" in name:
                        pred=api("/completion",dict(prompt=prompt,n_predict=64,temperature=0,seed=42))["content"]
                    else:
                        payload=dict(messages=[dict(role="user",content=prompt)],max_tokens=96,temperature=0,seed=42)
                        if track=="tool":
                            payload["messages"][0]["content"]=case["query"]
                            payload["tools"]=[dict(type="function",function=dict(name=tool,description=desc,
                                parameters=dict(type="object",properties={key:dict(type="string")},required=[key])))
                                for tool,key,desc in [("self_query","value","Look up a term in the home graph"),
                                                      ("query","text","Search the active graph")]]
                        msg=api("/v1/chat/completions",payload)["choices"][0]["message"]
                        pred=msg.get("content") or ""
                        if track=="tool" and msg.get("tool_calls"):
                            calls=msg["tool_calls"]
                            if len(calls)==1:
                                fun=calls[0]["function"]
                                try:
                                    pred=json.dumps({"tool":{"self_query":"self.query"}.get(fun["name"],fun["name"]),
                                                     **json.loads(fun["arguments"])})
                                except (TypeError, ValueError):pred=str(fun)
                        elif track=="tool" and pred.strip():
                            # The evaluated side effect is whether a tool was proposed.
                            pred=json.dumps({"tool":None})
                    correct=False
                    try:
                        obj=json.loads(pred)
                        if track=="tool":correct=obj==case["gold"]
                        elif obj["direction"] in ("in","out") and obj["relation"]=="exposed_as":
                            anchors={i for i,v in data["nodes"].items() if obj["anchor"] in (i,v[0])}
                            if len(anchors)==1:
                                index=0 if obj["direction"]=="out" else 2
                                found={e[2-index] for e in data["edges"] if e[index] in anchors and e[1]=="exposed_as"}
                                correct=found==set(case["gold"])
                    except (KeyError,ValueError,TypeError):pass
                rows.append(dict(query=case["query"],track=track,output=pred,correct=correct,seconds=time.monotonic()-t))
        except Exception as exc:
            receipt["error"]=str(exc)
        finally:
            process.terminate()
            process.wait()
            save(lab/(name+"-"+split+".json"),receipt)
    print(model.name,len(rows),sum(r["correct"] for r in rows),receipt.get("error",""),flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("split",choices=["dev","test"])
    parser.add_argument("--lab",type=Path,default=Path("D:/RAG-pipeline/tiny-model-lab"))
    parser.add_argument("--models",type=Path,default=Path("D:/RAG-pipeline/models/2"))
    args=parser.parse_args()
    for model in sorted(args.models.glob("*.gguf")):run(args.lab,model,args.split)
