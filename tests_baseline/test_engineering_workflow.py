from contextlib import closing
import io
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace

import pytest
from rich.console import Console

from node_ai import bridges, impact, memory_store
from node_ai.mcp_server import serve_stdio
from node_ai.workflows import plan_workflow as plan
from node_ai.workflows.build_run import build, lock
from node_ai.workflows.cross_kg_auditor import discover_cross_kg_bridges
from node_ai.working_context import WorkingContext
from tests_baseline.test_design_interview import _make_mock_builder
from tests_baseline.test_node_ai_wide_expansion import _make_sample_kg


@pytest.mark.parametrize("transcript", [False, True])
def test_plan_entry_preserves_all_three_sources(tmp_path, monkeypatch, transcript):
    goal = "compare FTS5 ranking"
    kg = _make_sample_kg(tmp_path / "repo.db")
    atlas = tmp_path / "docs/atlas/ranking.md"
    atlas.parent.mkdir(parents=True)
    atlas.write_text("Compare FTS5 at the cli boundary.", encoding="utf-8")
    memory_store.record("fts5", "FTS5 must stay offline", state_root=tmp_path)
    monkeypatch.setattr(plan, "PROJECT_ROOT", tmp_path)
    replies = iter([json.dumps({"questions": [{"question":"Metrics?", "options":{"A":"MRR"}}]}),
                    json.dumps({"questions":[], "ready_for_plan":True})])
    prompts = []
    def planner(prompt, kg_context):
        prompts.append(kg_context)
        return "# Retrieval plan\nUse [evidence:kg:rag:fts5] and keep FTS5 offline."
    monkeypatch.setattr(plan.GeneralPlanRunner, "_get_interview_llm", lambda self: SimpleNamespace(chat=lambda *a, **kw:next(replies)))
    monkeypatch.setattr(plan.GeneralPlanRunner, "_get_planner_llm", lambda self: SimpleNamespace(chat=planner))
    args = "--no-picker " + goal
    if transcript:
        (tmp_path / "known.md").write_text(goal, encoding="utf-8")
        args += " --from-transcript " + (tmp_path / "known.md").as_posix()
    responses = iter(["r", "also measure latency", "n"] if transcript else ["A", "s"])
    monkeypatch.setattr("builtins.input", lambda *a:next(responses))
    repl = SimpleNamespace(config=SimpleNamespace(db_path=kg,state_dir=tmp_path), console=Console(file=io.StringIO()))
    plan.run_interactive_plan_workflow(repl, args)
    assert "cli boundary" in prompts[-1] and "FTS5 must stay offline" in prompts[-1]
    assert "rag:fts5" in prompts[-1]
    assert len(list((tmp_path / "plans").glob("*.evidence.json"))) == (2 if transcript else 1)


def test_impact_mcp_refresh_and_typescript(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    py = root / "app.py"
    py.write_text("class Base:\n    def load(self): pass\nclass Runner(Base):\n    def start(self): self.load()\n", encoding="utf-8")
    (root/"core.ts").write_text("export class Store { read() {return 1} }", encoding="utf-8")
    (root/"index.ts").write_text("export {Store as DB} from './core'", encoding="utf-8")
    (root/"tsconfig.json").write_text('{"compilerOptions":{"baseUrl":".","paths":{"@db":["index.ts"]}}}', encoding="utf-8")
    (root/"app.tsx").write_text("import {DB} from '@db'; export function testStore(){return new DB().read()}", encoding="utf-8")
    result = impact.query("Base.load",root,tmp_path)
    assert result["paths"][0][0]["source"] == "app.Runner.start"
    if (Path(impact.__file__).parent/"ts_impact/node_modules/typescript").exists():
        ts = impact.query("Store.read",root,tmp_path)
        assert ts["paths"][0][0]["source"] == "app.tsx.testStore"
    def rpc(args):
        message = {"id":1,"method":"tools/call","params":{"name":"impact_query","arguments":args}}
        sink = io.StringIO()
        serve_stdio(root/"unused.db",io.StringIO(json.dumps(message)),sink,workspace=root,state=tmp_path)
        return json.loads(sink.getvalue())["result"]
    assert json.loads(rpc({"symbol":"Base.load"})["content"][0]["text"]) == result
    assert rpc({"symbol":"Base.load","root":"elsewhere"})["isError"]
    py.write_text("def changed(): pass",encoding="utf-8")
    assert rpc({"symbol":"Base.load"})["isError"]
    assert not impact.query("Base.load",root,tmp_path)["matches"]


def test_reviewed_bridge_revision(tmp_path):
    a,b = [_make_sample_kg(tmp_path / (name+".db")) for name in ("rule","check")]
    original = bridges.revisions([a,b])
    state = tmp_path / "state"
    discover_cross_kg_bridges(a,b,state_root=state,offline=True)
    edge = bridges.review("list",None,tmp_path,state)[0]
    hits = [{"source_kg":a.name,"id":edge["from_id"]}]
    assert not bridges.lookup(hits,tmp_path,state)
    bridges.review("accept",edge["id"],tmp_path,state)
    assert bridges.lookup(hits,tmp_path,state)[0]["to_id"] == edge["to_id"]
    assert bridges.revisions([a,b]) == original
    with closing(sqlite3.connect(b)) as conn, conn:
        conn.execute("UPDATE nodes SET description='changed'")
    assert not bridges.lookup(hits,tmp_path,state)


def test_context_preview_and_submit(tmp_path):
    file = tmp_path/"contract.py"
    file.write_text("first",encoding="utf-8")
    ctx = WorkingContext()
    ctx.add("contract","first","source",path=file)
    ctx.pins.add("contract")
    session = SimpleNamespace(llm=SimpleNamespace(context_window=8192),messages=[],last_response_id=None)
    assert ctx.preview(session)["selected"][0]["text"] in ctx.compose(session,"request")
    session.llm.context_window = 10
    with pytest.raises(ValueError): ctx.compose(session,"request")
    session.llm.context_window = 8192
    file.write_text("second",encoding="utf-8")
    with pytest.raises(ValueError): ctx.compose(session,"request")


def test_journal_denial_resume_and_execution_lock(tmp_path):
    target = tmp_path/"site"
    cfg = plan.DesignInterviewConfig("RAG design",tmp_path/"fixture.db",tmp_path/"state",tmp_path)
    runner = plan.DesignInterviewRunner(cfg,builder_llm=_make_mock_builder(target))
    runner.state.plan_markdown = "x"*9100 + "\nVerify the site."
    result = build(runner,target,lambda *_:False,None,"design")
    assert result["status"] == "denied" and not target.exists()
    folder = cfg.state_dir/"runs"/result["run_id"]
    assert json.loads((folder/"record.json").read_text(encoding="utf-8"))["plan"].endswith("Verify the site.")
    assert not memory_store.recall("RAG",state_root=cfg.state_dir)["matches"]
    with lock(folder), pytest.raises(ValueError):
        build(runner,target,lambda *_:True,None,"design",existing=result["run_id"])
    runner._builder_llm = _make_mock_builder(target)
    resumed = build(runner,target,lambda *_:True,None,"design",existing=result["run_id"])
    assert resumed["status"] == "verified"
    (target/"index.html").write_text("owner edit",encoding="utf-8")
    with pytest.raises(ValueError):
        build(runner,target,lambda *_:False,None,"design",existing=result["run_id"])



@pytest.mark.parametrize("crash", ["before_write", "after_write", "during_check"])
def test_reconcile_interrupted_effect(tmp_path, monkeypatch, crash):
    from node_ai.os_harness import OSHarnessSession, OSHarnessTurnResult, execute_os_tool
    cfg = plan.DesignInterviewConfig("Verify output",tmp_path/"graph.db",tmp_path/"state",tmp_path)
    runner = plan.GeneralPlanRunner(cfg, builder_llm=object())
    target = tmp_path/"target"
    check = 'python -c "print(42)"'
    manifest = [{"instruction":"Write output","checks":[check],"outputs":["out.txt"]}]
    runner.state.plan_markdown = "Plan\n```node-ai-steps\n" + json.dumps(manifest) + "\n```"
    args = {"output_dir":str(target),"files":[{"path":"out.txt","content":"expected"}]}
    attempt = 0
    def run(session, prompt):
        nonlocal attempt
        attempt += 1
        if attempt == 1 and crash == "before_write":
            session.ctx.approval_callback("scaffold_write_files","preview",args)
            raise KeyboardInterrupt
        _, receipt = execute_os_tool("scaffold_write_files",args,session.ctx)
        if attempt == 1 and crash == "after_write":
            raise KeyboardInterrupt
        session.on_trace(receipt)
        _, receipt = execute_os_tool("run_shell_command",{"command":check},session.ctx)
        if attempt == 1 and crash == "during_check":
            raise KeyboardInterrupt
        session.on_trace(receipt)
        return OSHarnessTurnResult(answer="finished")
    monkeypatch.setattr(OSHarnessSession,"run_turn",run)
    with pytest.raises(KeyboardInterrupt):
        build(runner,target,lambda *_:True,None,"plan")
    run_id = next((cfg.state_dir/"runs").iterdir()).name
    if crash == "during_check":
        with pytest.raises(ValueError,match="cancelled"):
            build(runner,target,lambda *_:False,None,"plan",existing=run_id)
    before = (target/"out.txt").stat().st_mtime_ns if (target/"out.txt").exists() else None
    result = build(runner,target,lambda *_:True,None,"plan",existing=run_id)
    assert result["status"] == "verified"
    if before is not None:
        assert (target/"out.txt").stat().st_mtime_ns == before


def test_failed_check_overrides_model_claim(tmp_path, monkeypatch):
    from node_ai.os_harness import OSHarnessTurnResult, OSHarnessSession, execute_os_tool
    cfg = plan.DesignInterviewConfig("Check failure",tmp_path/"graph.db",tmp_path/"state",tmp_path)
    runner = plan.GeneralPlanRunner(cfg,builder_llm=object())
    command = 'python -c "raise SystemExit(3)"'
    runner.state.plan_markdown = "```node-ai-steps\n" + json.dumps([{
        "instruction":"Run check", "checks":[command],"outputs":[]}]) + "\n```"
    def run(session,prompt):
        _, event = execute_os_tool("run_shell_command", {"command":command}, session.ctx)
        session.on_trace(event)
        return OSHarnessTurnResult(answer="All verified")
    monkeypatch.setattr(OSHarnessSession,"run_turn",run)
    result = build(runner,tmp_path,lambda *_:True,None,"plan")
    assert result["status"] == "failed" and result["trace"][0]["exit_code"] == 3
    assert not memory_store.recall("Check failure",state_root=cfg.state_dir)["matches"]
