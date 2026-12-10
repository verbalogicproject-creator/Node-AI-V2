"""Offline before/after specialist benchmark. Run with --help for local paths."""
import argparse
import hashlib
import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path

import numpy as np


def save(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def freeze(args):
    out = args.lab / "frozen.json"
    if out.exists():
        raise ValueError("Frozen snapshot already exists")
    with closing(sqlite3.connect(args.graph.resolve().as_uri()+"?mode=ro",uri=True)) as db:
        nodes = {n:[k,t,d] for n,k,t,d in db.execute("SELECT id,name,type,description FROM nodes ORDER BY id")}
        edges = db.execute("SELECT from_node,type,to_node FROM edges ORDER BY 1,2,3").fetchall()
    families = sorted({a for a,r,b in edges if r=="exposed_as"})
    cases=[]
    for split, group in [("dev",families[::2]),("test",families[1::2])]:
        bank={"retrieve":[],"tool":[],"graph":[]}
        for family in group:
            names = [b for a,r,b in edges if a==family and r=="exposed_as"]
            name=nodes[family][0]
            for q in [f"What is the {name} capability?",f"Describe support for {name}",f"How does Node-AI describe {name}?"]:
                bank["retrieve"].append((q,family,family))
            for node in names:
                title=nodes[node][0]
                bank["retrieve"].extend([(f"Show the syntax for {title}",node,family),(f"How do I invoke {title}?",node,family)])
                bank["graph"].append((f"Which capability exposes {title}?",[family],family))
                bank["tool"].extend([(f"Look up {title} in the home graph",{"tool":"self.query","value":title},family),
                                     (f"Find {title} in the active graph",{"tool":"query","text":title},family)])
            bank["graph"].append((f"Which commands expose {name}?",names,family))
            bank["graph"].append((f"Which capabilities expose {name}?",[],family))
            bank["tool"].append((f"Explain {name} without using a tool",{"tool":None},family))
        import random
        for track,count in [("retrieve",60),("tool",30),("graph",30)]:
            pool=bank[track]
            random.Random(42).shuffle(pool)
            if len(pool)<count:
                raise ValueError(f"Only {len(pool)} {track} cases")
            cases.extend(dict(split=split,track=track,query=q,gold=g,family=f) for q,g,f in pool[:count])
    save(out,dict(graph_sha256=digest(args.graph),nodes=nodes,edges=edges,cases=cases))


def encoder(lab):
    from safetensors.numpy import load_file
    from tokenizers import Tokenizer
    tok=Tokenizer.from_file(str(lab/"potion/tokenizer.json"))
    weights=next(iter(load_file(str(lab/"potion/model.safetensors")).values()))
    def embed(texts):
        vectors=[]
        for row in tok.encode_batch(texts,add_special_tokens=False):
            vec=weights[row.ids].mean(axis=0) if row.ids else np.zeros(weights.shape[1])
            vectors.append(vec/max(np.linalg.norm(vec),1e-12))
        return np.array(vectors)
    return embed


def score(args,data,split):
    import sys
    sys.path.insert(0,str(args.miners))
    from miner_retriever import MinerRetriever
    if digest(args.graph)!=data["graph_sha256"]:
        raise ValueError("Source graph revision changed")
    engine=MinerRetriever(str(args.graph.resolve()),str(args.results))
    from sklearn.feature_extraction.text import TfidfVectorizer
    ids=list(data["nodes"])
    titles=[data["nodes"][n][0] for n in ids]
    docs=[" ".join(str(x or "") for x in data["nodes"][n])[:1000] for n in ids]
    lexical=TfidfVectorizer().fit(docs)
    matrix=lexical.transform(docs)
    embed=encoder(args.lab)
    document_vectors=embed(docs)
    from tokenizers import Tokenizer
    import onnxruntime as ort
    tokenizer=Tokenizer.from_file(str(args.lab/"mini/tokenizer.json"))
    tokenizer.enable_truncation(256)
    tokenizer.enable_padding()
    opts=ort.SessionOptions()
    opts.intra_op_num_threads=4
    session=ort.InferenceSession(str(args.lab/"mini/model.onnx"),opts,providers=["CPUExecutionProvider"])
    records=[]
    for case in data["cases"]:
        if case["track"]!="retrieve" or case["split"]!=split:
            continue
        q=case["query"]
        lex=(matrix@lexical.transform([q]).T).toarray().ravel()
        arms={}
        for label,g,n in [("bm25",False,False),("topology",True,False),("fusion",True,True)]:
            hits=engine.query(q,k=10,use_dense=False,use_graph=g,use_n2v=n,use_rerank=False)
            arms[label]=[ids.index(h.node_id) for h in hits]
        top=np.asarray(arms["fusion"],dtype=int)
        if not len(top):
            records.append(dict(query=q,gold=case["gold"],rankings={k:[] for k in ["bm25","topology","fusion","mini","potion","rule","tuned"]}))
            continue
        encoded=tokenizer.encode_batch([(q,docs[i]) for i in top])
        inputs={k:np.array([getattr(e,attr) for e in encoded],dtype=np.int64)
                for k,attr in [("input_ids","ids"),("attention_mask","attention_mask"),("token_type_ids","type_ids")]
                if k in {x.name for x in session.get_inputs()}}
        start=time.perf_counter()
        logits=session.run(None,inputs)[0].ravel()
        vector=embed([q])[0]
        predictions={**arms,"tfidf":np.argsort(-lex)[:10],"mini":top[np.argsort(-logits)],"potion":np.argsort(-(document_vectors@vector))[:10]}
        expected="command" if any(word in q.lower() for word in ("invoke","syntax","command")) else "capability"
        predictions["rule"]=sorted(top,key=lambda i:data["nodes"][ids[i]][1]!=expected)
        head=args.lab/"ranking-head.npz"
        if head.exists():
            weights=np.load(head)["weights"]
            scores=[np.dot(weights,features(logit,q,titles[i],data["nodes"][ids[i]][1])) for i,logit in zip(top,logits)]
            predictions["tuned"]=top[np.argsort(-np.asarray(scores))]
        records.append(dict(query=q,gold=case["gold"],rankings={k:[ids[i] for i in v] for k,v in predictions.items()},
                            score_seconds=time.perf_counter()-start))
    engine.close()
    save(args.lab/(split+"-retrieval.json"),records)
    print({k:sum(r["rankings"][k][0]==r["gold"] for r in records) for k in records[0]["rankings"]})


def features(logit, query, name, kind):
    import re
    words=lambda text:set(re.findall(r"[a-z0-9]+",text.lower()))
    asks_command=any(w in query.lower() for w in ("syntax","invoke","command","invocation"))
    return [float(logit), len(words(query)&words(name))/max(len(words(name)),1),
            int(name.lower() in query.lower()), int((kind=="command") == asks_command)]


def train(args):
    """Fit a pairwise logistic ranking head using synthetic training-only families."""
    from sklearn.linear_model import LogisticRegression
    import onnxruntime as ort
    from tokenizers import Tokenizer
    tok=Tokenizer.from_file(str(args.lab/"mini/tokenizer.json"))
    tok.enable_padding()
    tok.enable_truncation(256)
    session=ort.InferenceSession(str(args.lab/"mini/model.onnx"),providers=["CPUExecutionProvider"])
    examples=[]
    X=[]
    y=[]
    for family in ("notebook","calendar","warehouse","catalogue","mailbox","composer","billing","bookmarks"):
        docs=[(family,"capability"),(f"node-ai {family} list","command"),(f"node-ai {family} open","command"),
              (f"test_{family}_open","test"),(f"{family} availability","installation")]
        for target in range(3):
            name=docs[target][0]
            questions=([f"Which feature provides {family}?",f"Describe the purpose of {family}"] if target==0
                       else [f"Give the invocation for {name}",f"Show command syntax for {name}"])
            for q in questions:
                encoded=tok.encode_batch([(q," ".join(d)) for d in docs])
                inputs={i.name:np.array([getattr(e,{"input_ids":"ids","attention_mask":"attention_mask","token_type_ids":"type_ids"}[i.name]) for e in encoded],dtype=np.int64) for i in session.get_inputs()}
                logits=session.run(None,inputs)[0].ravel()
                ranked=np.argsort(-logits)
                feats=np.array([features(l,q,*d) for l,d in zip(logits,docs)])
                for neg in [i for i in ranked if i!=target][:2]:
                    diff=feats[target]-feats[neg]
                    X.extend([diff,-diff]);y.extend([1,0])
                    examples.append(dict(query=q,preferred=name,negative=docs[neg][0]))
    save(args.lab/"training.json",examples)
    model=LogisticRegression(fit_intercept=False,C=1).fit(X,y)
    np.savez(args.lab/"ranking-head.npz",weights=model.coef_[0])


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("action",choices=["freeze","doctor","baseline","train","compare"])
    p.add_argument("--lab",type=Path,default=Path("D:/RAG-pipeline/tiny-model-lab"))
    p.add_argument("--miners",type=Path,default=Path("D:/RAG-pipeline/graph/reasoning-graph/systems/eco-system/extra/node-ai/tools"))
    p.add_argument("--results",type=Path,default=Path("D:/RAG-pipeline/node-ai-miner-results.db"))
    p.add_argument("--models",type=Path,default=Path("D:/RAG-pipeline/models/2"))
    p.add_argument("--graph",type=Path,default=Path.home()/".local/state/node-ai/built_kgs/Node-AI.db")
    args=p.parse_args()
    if args.action=="freeze":
        freeze(args)
    elif args.action=="doctor":
        files=[*args.models.glob("*.gguf"),*args.lab.glob("mini/*"),*args.lab.glob("potion/*")]
        save(args.lab/"artifacts.json",{str(f):digest(f) for f in files if f.is_file()})
    elif args.action=="train":
        train(args)
    else:
        score(args,load(args.lab/"frozen.json"),"dev" if args.action=="baseline" else "test")


if __name__=="__main__":
    main()
