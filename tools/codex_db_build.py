#!/usr/bin/env python3
"""Build a deterministic, provenance-complete Codex knowledge database."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile
from typing import Any, Iterable

from node_ai.codex_knowledge import DB_SCHEMA, _meaningful_terms

ROOT = Path(__file__).resolve().parents[1]
HELP = ROOT / "docs/codex-help/captures/codex-cli-0.153.3"
OFFICIAL = ROOT / "docs/codex-help/cache/official-2026-09-12"
LEDGER = ROOT / "docs/codex-help/official/source-ledger.json"
COVERAGE = ROOT / "docs/codex-help/official/coverage-codex-cli-0.153.3.json"
RUNTIME = HELP / "runtime/manifest.json"

DDL = """
PRAGMA foreign_keys=ON;
PRAGMA page_size=4096;
CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL) WITHOUT ROWID;
CREATE TABLE sources(id TEXT PRIMARY KEY,title TEXT NOT NULL,kind TEXT NOT NULL,version TEXT,locator TEXT NOT NULL,sha256 TEXT NOT NULL,license_status TEXT NOT NULL,line_count INTEGER NOT NULL CHECK(line_count>=0),raw_available INTEGER NOT NULL CHECK(raw_available IN(0,1))) WITHOUT ROWID;
CREATE TABLE nodes(id TEXT PRIMARY KEY,name TEXT NOT NULL,type TEXT NOT NULL,description TEXT NOT NULL DEFAULT '',source_id TEXT NOT NULL,source_line_start INTEGER,source_line_end INTEGER,FOREIGN KEY(source_id) REFERENCES sources(id)) WITHOUT ROWID;
CREATE TABLE edges(id TEXT PRIMARY KEY,source TEXT NOT NULL,target TEXT NOT NULL,edge_type TEXT NOT NULL,weight REAL NOT NULL DEFAULT 1.0,source_id TEXT NOT NULL,FOREIGN KEY(source) REFERENCES nodes(id),FOREIGN KEY(target) REFERENCES nodes(id),FOREIGN KEY(source_id) REFERENCES sources(id)) WITHOUT ROWID;
CREATE TABLE commands(id TEXT PRIMARY KEY,path TEXT NOT NULL UNIQUE,description TEXT NOT NULL,usage_json TEXT NOT NULL,source_id TEXT NOT NULL,FOREIGN KEY(id) REFERENCES nodes(id),FOREIGN KEY(source_id) REFERENCES sources(id)) WITHOUT ROWID;
CREATE TABLE options(id TEXT PRIMARY KEY,canonical_form TEXT NOT NULL,value_expression TEXT,description TEXT NOT NULL,default_value TEXT,possible_values_json TEXT NOT NULL,source_id TEXT NOT NULL,FOREIGN KEY(id) REFERENCES nodes(id),FOREIGN KEY(source_id) REFERENCES sources(id)) WITHOUT ROWID;
CREATE TABLE command_options(command_id TEXT NOT NULL,option_id TEXT NOT NULL,PRIMARY KEY(command_id,option_id),FOREIGN KEY(command_id) REFERENCES commands(id),FOREIGN KEY(option_id) REFERENCES options(id)) WITHOUT ROWID;
CREATE TABLE arguments(id TEXT PRIMARY KEY,command_id TEXT NOT NULL,name TEXT NOT NULL,description TEXT NOT NULL,default_value TEXT,possible_values_json TEXT NOT NULL,source_id TEXT NOT NULL,FOREIGN KEY(id) REFERENCES nodes(id),FOREIGN KEY(command_id) REFERENCES commands(id),FOREIGN KEY(source_id) REFERENCES sources(id)) WITHOUT ROWID;
CREATE TABLE aliases(alias TEXT NOT NULL,node_id TEXT NOT NULL,kind TEXT NOT NULL,PRIMARY KEY(alias,node_id),FOREIGN KEY(node_id) REFERENCES nodes(id)) WITHOUT ROWID;
CREATE TABLE features(id TEXT PRIMARY KEY,name TEXT NOT NULL UNIQUE,stage TEXT NOT NULL,effective INTEGER NOT NULL CHECK(effective IN(0,1)),source_id TEXT NOT NULL,source_line INTEGER NOT NULL,FOREIGN KEY(id) REFERENCES nodes(id),FOREIGN KEY(source_id) REFERENCES sources(id)) WITHOUT ROWID;
CREATE TABLE config_keys(id TEXT PRIMARY KEY,key TEXT NOT NULL UNIQUE,description TEXT NOT NULL,source_id TEXT NOT NULL,FOREIGN KEY(id) REFERENCES nodes(id),FOREIGN KEY(source_id) REFERENCES sources(id)) WITHOUT ROWID;
CREATE TABLE capabilities(id TEXT PRIMARY KEY,name TEXT NOT NULL,category TEXT NOT NULL,source_id TEXT NOT NULL,FOREIGN KEY(id) REFERENCES nodes(id),FOREIGN KEY(source_id) REFERENCES sources(id)) WITHOUT ROWID;
CREATE TABLE workflows(id TEXT PRIMARY KEY,title TEXT NOT NULL,content TEXT NOT NULL,source_id TEXT NOT NULL,line_start INTEGER,line_end INTEGER,FOREIGN KEY(id) REFERENCES nodes(id),FOREIGN KEY(source_id) REFERENCES sources(id)) WITHOUT ROWID;
CREATE TABLE examples(id TEXT PRIMARY KEY,title TEXT NOT NULL,content TEXT NOT NULL,source_id TEXT NOT NULL,line_start INTEGER,line_end INTEGER,FOREIGN KEY(id) REFERENCES nodes(id),FOREIGN KEY(source_id) REFERENCES sources(id)) WITHOUT ROWID;
CREATE TABLE constraints(id TEXT PRIMARY KEY,title TEXT NOT NULL,content TEXT NOT NULL,source_id TEXT NOT NULL,line_start INTEGER,line_end INTEGER,FOREIGN KEY(id) REFERENCES nodes(id),FOREIGN KEY(source_id) REFERENCES sources(id)) WITHOUT ROWID;
CREATE TABLE releases(id TEXT PRIMARY KEY,version TEXT NOT NULL,source_id TEXT NOT NULL,FOREIGN KEY(id) REFERENCES nodes(id),FOREIGN KEY(source_id) REFERENCES sources(id)) WITHOUT ROWID;
CREATE TABLE chunks(id TEXT PRIMARY KEY,node_id TEXT,source_id TEXT NOT NULL,title TEXT NOT NULL,content TEXT NOT NULL,line_start INTEGER NOT NULL,line_end INTEGER NOT NULL,content_sha256 TEXT NOT NULL,FOREIGN KEY(node_id) REFERENCES nodes(id),FOREIGN KEY(source_id) REFERENCES sources(id)) WITHOUT ROWID;
CREATE VIRTUAL TABLE chunks_fts USING fts5(chunk_id UNINDEXED,title,content,tokenize='unicode61');
CREATE TABLE chunk_terms(chunk_id TEXT NOT NULL,term TEXT NOT NULL,PRIMARY KEY(term,chunk_id),FOREIGN KEY(chunk_id) REFERENCES chunks(id)) WITHOUT ROWID;
CREATE TABLE conflicts(id TEXT PRIMARY KEY,subject TEXT NOT NULL,conflict_type TEXT NOT NULL,installed_claim TEXT NOT NULL,documentation_claim TEXT NOT NULL,disposition TEXT NOT NULL,source_id TEXT NOT NULL,FOREIGN KEY(source_id) REFERENCES sources(id)) WITHOUT ROWID;
CREATE TABLE unresolved_fragments(id TEXT PRIMARY KEY,source_id TEXT NOT NULL,line_start INTEGER NOT NULL,line_end INTEGER NOT NULL,classification TEXT NOT NULL,raw_text TEXT NOT NULL,reason TEXT NOT NULL,FOREIGN KEY(source_id) REFERENCES sources(id)) WITHOUT ROWID;
CREATE TABLE index_profiles(id TEXT PRIMARY KEY,kind TEXT NOT NULL,status TEXT NOT NULL,model TEXT,dimensions INTEGER,core_digest TEXT,locator TEXT,proof_limit TEXT NOT NULL) WITHOUT ROWID;
CREATE TABLE build_receipt(id TEXT PRIMARY KEY,logical_digest TEXT NOT NULL,input_digest TEXT NOT NULL,table_counts_json TEXT NOT NULL,integrity_check TEXT NOT NULL,foreign_key_violations INTEGER NOT NULL) WITHOUT ROWID;
CREATE INDEX edges_source ON edges(source);
CREATE INDEX edges_target ON edges(target);
CREATE INDEX chunks_source ON chunks(source_id,line_start);
CREATE INDEX nodes_id_nocase ON nodes(id COLLATE NOCASE);
CREATE INDEX nodes_name_nocase ON nodes(name COLLATE NOCASE);
CREATE INDEX aliases_alias_nocase ON aliases(alias COLLATE NOCASE);
"""


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def canon(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(value: Any) -> str:
    return hashlib.sha256((value if isinstance(value, bytes) else canon(value).encode())).hexdigest()


def sid(prefix: str, value: str) -> str:
    return prefix + ":" + hashlib.sha256(value.encode()).hexdigest()[:24]


def put_node(c, ident, name, kind, desc, source, start=None, end=None):
    c.execute("INSERT OR IGNORE INTO nodes VALUES(?,?,?,?,?,?,?)", (ident,name,kind,desc or "",source,start,end))


def put_edge(c, source, target, kind, evidence, weight=1.0):
    ident=sid("edge", f"{source}\0{target}\0{kind}\0{evidence}")
    c.execute("INSERT OR IGNORE INTO edges VALUES(?,?,?,?,?,?)", (ident,source,target,kind,float(weight),evidence))


def put_chunk(c, source, title, content, start, end, node=None):
    ident=sid("chunk", f"{source}\0{start}\0{end}\0{content}")
    c.execute("INSERT OR IGNORE INTO chunks VALUES(?,?,?,?,?,?,?,?)", (ident,node,source,title,content,start,end,hashlib.sha256(content.encode()).hexdigest()))
    c.execute("INSERT INTO chunks_fts(chunk_id,title,content) VALUES(?,?,?)", (ident,title,content))
    rank_content = content.split("Usage:", 1)[0] if node and node.startswith("command:") else content
    c.executemany(
        "INSERT INTO chunk_terms(chunk_id,term) VALUES(?,?)",
        ((ident, term) for term in sorted(set(_meaningful_terms(rank_content)))),
    )
    return ident


def add_source(c, ident, title, kind, version, locator, sha, license_status, lines, raw=True):
    c.execute("INSERT INTO sources VALUES(?,?,?,?,?,?,?,?,?)", (ident,title,kind,version,locator,sha,license_status,lines,int(raw)))
    node="source:"+ident
    put_node(c,node,title,"source",locator,ident,1,max(1,lines))
    return node


def help_sources(c, corpus, help_root):
    version=corpus["capture"]["codex_version"]
    command_nodes={}
    for doc in corpus["documents"]:
        rel=doc["source"]["file"]
        source_id="help:"+rel
        raw=(help_root/rel).read_text(encoding="utf-8")
        lines=len(raw.splitlines())
        add_source(c,source_id,"codex "+" ".join(doc["command_path"])+" --help","installed-help",version,(help_root/rel).relative_to(ROOT).as_posix(),doc["source"]["sha256"],"local-runtime-capture",lines)
        path="codex"+(" "+" ".join(doc["command_path"]) if doc["command_path"] else "")
        cmd_id="command:"+path
        pre="\n".join(x["text"] for x in doc["preamble"])
        source_ref=(doc["preamble"] or doc["usage"] or [{"source":{"line_start":1,"line_end":lines}}])[0]["source"]
        put_node(c,cmd_id,path,"command",pre,source_id,source_ref["line_start"],source_ref["line_end"])
        c.execute("INSERT INTO commands VALUES(?,?,?,?,?)",(cmd_id,path,pre,canon([u["text"] for u in doc["usage"]]),source_id))
        command_nodes[tuple(doc["command_path"])]=cmd_id
        c.execute("INSERT OR IGNORE INTO aliases VALUES(?,?,?)", (path.split()[-1], cmd_id, "command-leaf"))
        put_edge(c,"source:"+source_id,cmd_id,"DESCRIBES",source_id)
        put_chunk(c,source_id,path+" help",raw,1,max(1,lines),cmd_id)
        for opt in doc["options"]:
            ref=opt["source"]
            opt_id="option:"+path+":"+opt["name"]
            put_node(c,opt_id,opt["name"],"option",opt["description"],source_id,ref["line_start"],ref["line_end"])
            c.execute("INSERT INTO options VALUES(?,?,?,?,?,?,?)",(opt_id,opt["name"],opt.get("value_expression"),opt["description"],opt.get("default"),canon(opt.get("possible_values",[])),source_id))
            c.execute("INSERT INTO command_options VALUES(?,?)",(cmd_id,opt_id))
            put_edge(c,cmd_id,opt_id,"HAS_OPTION",source_id)
            for form in opt.get("forms",[]): c.execute("INSERT OR IGNORE INTO aliases VALUES(?,?,?)",(form,opt_id,"option-form"))
            put_chunk(c,source_id,path+" "+opt["raw_header"],opt["raw_header"]+"\n"+opt["description"],ref["line_start"],ref["line_end"],opt_id)
        for arg in doc["arguments"]:
            ref=arg["source"]
            arg_id="argument:"+path+":"+arg["name"]
            put_node(c,arg_id,arg["name"],"argument",arg["description"],source_id,ref["line_start"],ref["line_end"])
            c.execute("INSERT INTO arguments VALUES(?,?,?,?,?,?,?)",(arg_id,cmd_id,arg["name"],arg["description"],arg.get("default"),canon(arg.get("possible_values",[])),source_id))
            put_edge(c,cmd_id,arg_id,"HAS_ARGUMENT",source_id)
    for rel in corpus["relationships"]:
        if rel["type"] != "HAS_SUBCOMMAND":
            continue
        parent=tuple(rel["source"][1:]); child=tuple(rel["target"][1:])
        if parent in command_nodes and child in command_nodes:
            ev="help:"+rel["source_ref"]["file"]
            put_edge(c,command_nodes[parent],command_nodes[child],rel["type"],ev)
    # Help tables describe immediate children. Bind each alias to that child at
    # any depth; attaching it to the document command makes aliases lossy.
    for doc in corpus["documents"]:
        parent = tuple(doc["command_path"])
        for row in doc["commands"]:
            target = command_nodes.get(parent + (row["name"],))
            if target:
                for alias in row.get("aliases", []):
                    c.execute("INSERT OR IGNORE INTO aliases VALUES(?,?,?)", (alias, target, "command-alias"))
    return command_nodes


def chunks_by_heading(raw: str, headings: list[dict]) -> Iterable[tuple[str,str,int,int]]:
    lines=raw.splitlines()
    starts=sorted({max(1,int(h["line"])) for h in headings if int(h.get("level",9))<=3}) or [1]
    if starts[0] != 1: starts.insert(0,1)
    title_by={int(h["line"]):h["text"] for h in headings}
    for i,start in enumerate(starts):
        end=(starts[i+1]-1 if i+1<len(starts) else len(lines))
        title=title_by.get(start,"Document preamble")
        cursor=start
        while cursor<=end:
            stop=min(end,cursor+79)
            text="\n".join(lines[cursor-1:stop]).strip()
            if text: yield title,text,cursor,stop
            cursor=stop+1


def official_sources(c, corpus, ledger, cache_root):
    by_id={s["source_id"]:s for s in ledger["sources"]}
    for doc in corpus["documents"]:
        ident=doc["source_id"]; item=by_id[ident]; cap=item["capture"]
        raw_path=cache_root/doc["source"]["cache_file"]
        raw=raw_path.read_text(encoding="utf-8")
        source_id="docs:"+ident
        title=item["title"]
        src_node=add_source(c,source_id,title,"official-doc",None,item["url"],cap["sha256"],item["license"]["status"],cap["source_lines"])
        doc_node="document:"+ident
        put_node(c,doc_node,title,"document",item["url"],source_id,1,cap["source_lines"])
        put_edge(c,src_node,doc_node,"CONTAINS",source_id)
        c.execute("INSERT INTO capabilities VALUES(?,?,?,?)",(doc_node,title,item["category"],source_id))
        for title_part,text,start,end in chunks_by_heading(raw,doc["headings"]):
            section=sid("section",f"{ident}\0{start}\0{title_part}")
            put_node(c,section,title_part,"documentation-section",text[:1000],source_id,start,end)
            put_edge(c,doc_node,section,"HAS_SECTION",source_id)
            put_chunk(c,source_id,title+" — "+title_part,text,start,end,section)
        for j,block in enumerate(doc["code_blocks"]):
            start=int(block.get("line_start",block.get("line",1))); end=int(block.get("line_end",start))
            content=block.get("content") or block.get("text") or ""
            if not content: continue
            ex=sid("example",f"{ident}\0{start}\0{j}\0{content}")
            put_node(c,ex,f"{title} example {j+1}","example",content[:1000],source_id,start,end)
            c.execute("INSERT INTO examples VALUES(?,?,?,?,?,?)",(ex,f"{title} example {j+1}",content,source_id,start,end))
            put_edge(c,doc_node,ex,"HAS_EXAMPLE",source_id)
        for j,u in enumerate(doc["unparsed"]):
            start=int(u.get("line_number",u.get("line",1))); raw_text=u.get("raw") or u.get("content") or canon(u)
            uid=sid("unparsed",f"{ident}\0{start}\0{raw_text}")
            c.execute("INSERT INTO unresolved_fragments VALUES(?,?,?,?,?,?,?)",(uid,source_id,start,start,u.get("classification","unparsed"),raw_text,"Retained losslessly; no approved semantic adapter."))


def runtime_features(c, runtime, help_root):
    record=next(r for r in runtime["records"] if r["kind"]=="feature-state")
    source_id="runtime:features"
    raw=(help_root/"runtime"/record["stdout"]["path"]).read_text(encoding="utf-8")
    add_source(c,source_id,"codex features list","installed-runtime",None,(help_root/"runtime"/record["stdout"]["path"]).relative_to(ROOT).as_posix(),record["stdout"]["sha256"],"local-runtime-capture",len(raw.splitlines()))
    for feat in runtime["features"]:
        ident="feature:"+feat["name"]
        desc=f"stage={feat['stage']}; effective={str(feat['effective']).lower()}"
        put_node(c,ident,feat["name"],"feature",desc,source_id,feat["line"],feat["line"])
        c.execute("INSERT INTO features VALUES(?,?,?,?,?,?)",(ident,feat["name"],feat["stage"],int(feat["effective"]),source_id,feat["line"]))
        put_edge(c,"source:"+source_id,ident,"DECLARES_FEATURE",source_id)
        put_chunk(c,source_id,"Codex feature "+feat["name"],feat["name"]+" "+desc,feat["line"],feat["line"],ident)


def add_coverage(c, coverage):
    payload=canon(coverage)
    source_id="coverage:cross-source"
    add_source(c,source_id,"Codex cross-source coverage","derived-evidence",None,COVERAGE.relative_to(ROOT).as_posix(),digest(COVERAGE.read_bytes()),"project-generated",len(COVERAGE.read_text().splitlines()))
    for item in coverage["source_conflicts"]:
        ident=sid("conflict",item["subject"]+item["type"])
        c.execute("INSERT INTO conflicts VALUES(?,?,?,?,?,?,?)",(ident,item["subject"],item["type"],item["installed_evidence"],item["documentation_source_id"],item["disposition"],source_id))
        put_node(c,ident,item["subject"],"conflict",item["type"]+": "+item["disposition"],source_id,1,1)
        put_edge(c,"source:"+source_id,ident,"REPORTS_CONFLICT",source_id)
    c.execute("INSERT INTO index_profiles VALUES(?,?,?,?,?,?,?,?)",("fts5-bm25-v1","lexical","ready",None,None,None,"embedded:chunks_fts","Core deterministic lexical index."))
    c.execute("INSERT INTO index_profiles VALUES(?,?,?,?,?,?,?,?)",("graph-1hop-v1","graph","ready",None,None,None,"embedded:edges","Bounded typed one-hop expansion."))
    for ident,kind,model,dim,locator in (
        ("local-embeddinggemma-768","dense","embeddinggemma-300m-q8",768,"http://127.0.0.1:8145"),
        ("local-qwen3-1024","dense","qwen3-embedding-0.6b-q8_0",1024,"http://127.0.0.1:8146"),
        ("gemini-embedding-2-768","dense","gemini-embedding-2",768,"gemini-api"),
        ("local-bge-reranker","reranker","bge-reranker-v2-m3-q8",None,"http://127.0.0.1:8144")):
        c.execute("INSERT INTO index_profiles VALUES(?,?,?,?,?,?,?,?)",(ident,kind,"declared-not-built",model,dim,None,locator,"Requires separate measured build and applicable manual gate."))
    return payload


def logical_digest(c):
    tables=[r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name NOT LIKE '%_fts%' AND name NOT IN('build_receipt','chunk_terms') ORDER BY name")]
    h=hashlib.sha256()
    for table in tables:
        cols=[r[1] for r in c.execute(f"PRAGMA table_info({table})")]
        rows=c.execute(f"SELECT * FROM {table} ORDER BY "+",".join('"'+x+'"' for x in cols)).fetchall()
        h.update(canon({"table":table,"columns":cols,"rows":[list(r) for r in rows]}).encode())
    return h.hexdigest()


def build(output: Path, replace=False, official_cache=OFFICIAL):
    output=output.expanduser().resolve()
    if output.exists() and not replace: raise FileExistsError(f"refusing to replace {output}; pass --replace")
    help_corpus=load(HELP/"corpus.json"); official_corpus=load(official_cache/"corpus.json")
    ledger=load(LEDGER); coverage=load(COVERAGE); runtime=load(RUNTIME)
    inputs={"help":digest(help_corpus),"official":digest(official_corpus),"ledger":digest(ledger),"coverage":digest(coverage),"runtime":digest(runtime)}
    output.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp_name=tempfile.mkstemp(prefix=output.name+".",suffix=".tmp",dir=output.parent); os.close(fd); tmp=Path(tmp_name)
    try:
        conn=sqlite3.connect(tmp); conn.executescript(DDL)
        conn.executemany("INSERT INTO metadata VALUES(?,?)",[("schema_version",DB_SCHEMA),("build_tool","tools/codex_db_build.py"),("input_digest",digest(inputs)),("codex_version",help_corpus["capture"]["codex_version"]),("official_cache_policy","local-ignored"),("retrieval_default","exact+fts5-bm25+bounded-graph-1hop/v1")])
        help_sources(conn,help_corpus,HELP); official_sources(conn,official_corpus,ledger,official_cache); runtime_features(conn,runtime,HELP); add_coverage(conn,coverage)
        for key,val in (("coverage.installed_commands",coverage["commands"]["installed_count"]),("coverage.documented_installed_commands",coverage["commands"]["documented_installed_count"]),("coverage.installed_options",coverage["options"]["installed_distinct_count"]),("coverage.shared_options",coverage["options"]["shared_count"]),("coverage.unparsed_documentation_lines",coverage["unparsed"]["documentation_lines"])):
            conn.execute("INSERT INTO metadata VALUES(?,?)",(key,str(val)))
        conn.commit(); logical=logical_digest(conn); conn.execute("INSERT INTO metadata VALUES('logical_digest',?)",(logical,))
        counts={t:conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("sources","nodes","edges","commands","options","arguments","features","chunks","conflicts","unresolved_fragments")}
        integrity=conn.execute("PRAGMA integrity_check").fetchone()[0]; fk=len(conn.execute("PRAGMA foreign_key_check").fetchall())
        conn.execute("UPDATE index_profiles SET core_digest=? WHERE status='ready'",(logical,))
        conn.execute("INSERT INTO build_receipt VALUES(?,?,?,?,?,?)",("candidate-v1",logical,digest(inputs),canon(counts),integrity,fk)); conn.commit(); conn.execute("VACUUM"); conn.close()
        os.replace(tmp,output)
        return {"schema_version":"node-ai-codex-db-build-v1","output":str(output),"bytes":output.stat().st_size,"logical_digest":logical,"input_digest":digest(inputs),"counts":counts,"integrity_check":integrity,"foreign_key_violations":fk,"published":False}
    finally:
        if tmp.exists(): tmp.unlink()


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__); p.add_argument("--output",type=Path,required=True); p.add_argument("--replace",action="store_true"); p.add_argument("--official-cache",type=Path,default=OFFICIAL); p.add_argument("--receipt",type=Path)
    a=p.parse_args(argv); receipt=build(a.output,a.replace,a.official_cache)
    if a.receipt: a.receipt.write_text(json.dumps(receipt,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    print(json.dumps(receipt,sort_keys=True)); return 0
if __name__=="__main__": raise SystemExit(main())
