#!/usr/bin/env python3
"""
rag_answer — generation stage on top of MinerRetriever.

Full local RAG stack: BM25 + dense + graph + BGE rerank → LFM2-8B / Phi-4-mini
via OpenAI-compatible /v1/chat/completions (llama-swap on :8090 by default,
direct LFM2 on :8146 for dev).

Public API:
    from rag_answer import generate
    for chunk in generate(q, kg_path, task="answer", stream=True):
        print(chunk, end="", flush=True)

Task presets:
    routing    — phi4-mini, 200 tok, JSON-in-content (pack-picker for miner queries)
    answer     — lfm-8b, 800 tok, one grounded paragraph with [N] citations
    synthesis  — lfm-8b, 1500 tok, multi-paragraph + tradeoffs, [N] citations

Endpoints (in precedence order):
    1. CLI --endpoint URL
    2. env LLM_ENDPOINT
    3. http://127.0.0.1:8090  (llama-swap; production)

Design notes:
    - Pure stdlib + numpy (miner_retriever already pulls numpy). No requests/openai.
    - SSE parsed line-by-line from urllib response.
    - Evidence pack ~120-150 tok/hit; k=10 default fits in 4K context easily.
    - Routing task pivots to JSON-in-content because llama.cpp jinja parser does
      not recognize Phi-4-mini's <|tool_call|> markers → tool_calls[] never fires.
    - JSONL log at ./logs/rag_answer.jsonl (relative to CWD, not /tmp — Termux quirk).
"""
from __future__ import annotations
import os
import sys
import json
import time
import re
import urllib.request
import urllib.error
from typing import Iterator, List, Optional, Dict, Any, Union

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from miner_retriever import MinerRetriever, RetrievalHit  # noqa: E402


DEFAULT_ENDPOINT = "http://127.0.0.1:8090"
DEFAULT_LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs", "rag_answer.jsonl")


# ---- Task presets ----------------------------------------------------------

TASK_PRESETS: Dict[str, Dict[str, Any]] = {
    "answer": {
        "model": os.environ.get("NODE_AI_RAG_ANSWER_MODEL", "lfm25-8b"),
        "max_tokens": 800,
        "temperature": 0.2,
        "system": (
            "You are a precise research assistant answering from a knowledge-graph evidence pack. "
            "Cite every factual claim as [N] using the numbered evidence below. "
            "If the evidence is insufficient to answer, say so explicitly — do not invent facts, "
            "node names, or relationships that are not in the pack. "
            "Answer in one focused paragraph."
        ),
    },
    "synthesis": {
        "model": os.environ.get("NODE_AI_RAG_SYNTHESIS_MODEL", "qwen25-1m"),
        "max_tokens": 1500,
        "temperature": 0.3,
        "system": (
            "You are a research analyst synthesizing across a knowledge-graph evidence pack. "
            "Write a multi-paragraph answer that: (a) explains each side of the question, "
            "(b) surfaces tradeoffs when present, (c) cites every claim as [N] from the "
            "numbered evidence. Do not invent nodes, relationships, or tradeoffs not grounded "
            "in the pack. If the pack is thin on a dimension, name that gap rather than hiding it."
        ),
    },
    "routing": {
        "model": os.environ.get("NODE_AI_RAG_ROUTER_MODEL", "qwen35-router"),
        "max_tokens": 200,
        "temperature": 0.0,
        "system": (
            "You are a query router for a knowledge-graph miner. Given a user question and an "
            "evidence pack of top KG hits, choose 1-3 miner query packs from this list:\n"
            "  gravity_wells         — highest-PageRank / hub nodes\n"
            "  bridges               — bridge nodes linking clusters\n"
            "  orphans               — low-degree nodes needing enrichment\n"
            "  variants              — nodes with 'variant' / 'alt' relations\n"
            "  cross_kg              — nodes echoed across multiple KGs\n"
            "  topology_metrics      — betweenness / pagerank / gravity summary\n"
            "Respond with ONLY a JSON object on one line, no prose:\n"
            '  {"packs": ["gravity_wells", ...], "reason": "<short>"}\n'
            "If none apply, return {\"packs\": [], \"reason\": \"<why>\"}."
        ),
    },
}


# ---- Evidence packing ------------------------------------------------------

def _hit_sources(hit: RetrievalHit) -> str:
    """Compact list of which retrieval legs contributed to this hit."""
    seen = []
    for e in hit.evidence:
        if e.source in ("bm25", "dense", "graph", "rerank") and e.source not in seen:
            seen.append(e.source)
    return ",".join(seen) or "unknown"


def _hit_related(hit: RetrievalHit, limit: int = 3) -> str:
    """Any related node names surfaced by graph-leg expansion, if present."""
    names: List[str] = []
    for e in hit.evidence:
        if e.source == "graph" and e.rationale:
            # graph rationale looks like "expanded via <name>" or "pagerank=... via <name>"
            m = re.findall(r"(?:via|neighbor)\s+([A-Z][^;,]{2,40})", e.rationale)
            for n in m:
                n = n.strip()
                if n and n not in names:
                    names.append(n)
                    if len(names) >= limit:
                        return ", ".join(names)
    return ", ".join(names)


def pack_evidence(hits: List[RetrievalHit], max_desc_chars: int = 220) -> str:
    """Compact evidence pack. ~120-150 tokens per hit for typical KG nodes."""
    if not hits:
        return "(no evidence retrieved)"
    lines = []
    for i, h in enumerate(hits, start=1):
        desc = (h.description or "").strip().replace("\n", " ")
        if len(desc) > max_desc_chars:
            desc = desc[: max_desc_chars - 1].rstrip() + "…"
        srcs = _hit_sources(h)
        related = _hit_related(h)
        tail = f" | Related: {related}" if related else ""
        typ = f"  ({h.type})" if h.type else ""
        lines.append(f"[{i}] {h.name}{typ}\n    {desc}\n    Sources: {srcs}{tail}")
    return "\n".join(lines)


# ---- SSE streaming ---------------------------------------------------------

def _post_sse(endpoint: str, payload: Dict[str, Any], timeout: int = 300):
    """POST JSON, yield parsed SSE data-line dicts. Non-streaming callers pass stream=False."""
    url = endpoint.rstrip("/") + "/v1/chat/completions"
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=body,
        headers={"Content-Type": "application/json", "Accept": "text/event-stream"},
    )
    resp = urllib.request.urlopen(req, timeout=timeout)
    if not payload.get("stream"):
        yield json.loads(resp.read().decode("utf-8"))
        return
    for raw in resp:
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        if not line or not line.startswith("data:"):
            continue
        data = line[5:].lstrip()
        if data == "[DONE]":
            break
        try:
            yield json.loads(data)
        except json.JSONDecodeError:
            continue


# ---- Logging ---------------------------------------------------------------

def _log_run(record: Dict[str, Any], log_path: str = DEFAULT_LOG) -> None:
    try:
        os.makedirs(os.path.dirname(log_path), exist_ok=True)
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, default=str) + "\n")
    except Exception:
        pass  # never let logging kill a run


# ---- Public API ------------------------------------------------------------

def generate(
    query: str,
    kg_path: str,
    *,
    model: Optional[str] = None,
    task: str = "answer",
    endpoint: Optional[str] = None,
    k: int = 10,
    stream: bool = True,
    max_tokens: Optional[int] = None,
    temperature: Optional[float] = None,
    retriever: Optional[MinerRetriever] = None,
    system_override: Optional[str] = None,
    log_path: str = DEFAULT_LOG,
) -> Union[Iterator[str], str]:
    """
    Retrieve → pack evidence → generate.

    Returns an iterator of content deltas when stream=True, or the full string
    when stream=False.

    Args:
        query        — user question
        kg_path      — path to unified-kg.db (or per-KG db)
        model        — override task's default (lfm-8b or phi4-mini)
        task         — "answer" | "synthesis" | "routing"
        endpoint     — override env LLM_ENDPOINT
        k            — retrieval depth (default 10)
        stream       — SSE stream tokens vs single blocking call
        max_tokens   — override task preset
        temperature  — override task preset
        retriever    — reuse an existing MinerRetriever (avoids re-loading KG)
        system_override — replace task's system prompt entirely
        log_path     — where to append JSONL run records
    """
    if task not in TASK_PRESETS:
        raise ValueError(f"unknown task {task!r}; choose from {list(TASK_PRESETS)}")
    preset = TASK_PRESETS[task]
    model = model or preset["model"]
    max_tokens = max_tokens if max_tokens is not None else preset["max_tokens"]
    temperature = temperature if temperature is not None else preset["temperature"]
    system = system_override if system_override is not None else preset["system"]

    endpoint = endpoint or os.environ.get("LLM_ENDPOINT", DEFAULT_ENDPOINT)

    # --- Retrieval ---
    owns_retriever = retriever is None
    if owns_retriever:
        retriever = MinerRetriever(kg_path)
    t_ret0 = time.time()
    hits = retriever.query(query, k=k)
    retrieval_ms = (time.time() - t_ret0) * 1000

    evidence = pack_evidence(hits)
    user_content = f"Evidence:\n{evidence}\n\nQuestion: {query}"

    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user_content},
        ],
        "max_tokens": max_tokens,
        "temperature": temperature,
        "stream": bool(stream),
    }

    t_gen0 = time.time()

    def _finalize(full_text: str, tokens_in: int, tokens_out: int, first_tok_ms: Optional[float]):
        gen_ms = (time.time() - t_gen0) * 1000
        _log_run({
            "ts": time.time(),
            "query": query,
            "kg": os.path.basename(kg_path),
            "model": model,
            "task": task,
            "endpoint": endpoint,
            "k": k,
            "retrieval_ms": round(retrieval_ms, 1),
            "first_token_ms": round(first_tok_ms, 1) if first_tok_ms is not None else None,
            "generation_ms": round(gen_ms, 1),
            "tokens_in": tokens_in,
            "tokens_out": tokens_out,
            "cost_usd": 0.0,
            "hits_used": len(hits),
            "response_chars": len(full_text),
        }, log_path=log_path)
        if owns_retriever:
            try: retriever.close()
            except Exception: pass

    if stream:
        def _streamer() -> Iterator[str]:
            buf: List[str] = []
            tokens_out = 0
            first_tok_ms: Optional[float] = None
            tokens_in = 0
            try:
                for chunk in _post_sse(endpoint, payload):
                    # Each SSE chunk: {"choices":[{"delta":{"content":"..."}}],"usage":{...}?}
                    choices = chunk.get("choices") or []
                    if choices:
                        delta = choices[0].get("delta") or {}
                        text = delta.get("content") or ""
                        if text:
                            if first_tok_ms is None:
                                first_tok_ms = (time.time() - t_gen0) * 1000
                            buf.append(text)
                            tokens_out += 1
                            yield text
                    usage = chunk.get("usage") or {}
                    if usage:
                        tokens_in = usage.get("prompt_tokens", tokens_in)
                        tokens_out = usage.get("completion_tokens", tokens_out)
            finally:
                _finalize("".join(buf), tokens_in, tokens_out, first_tok_ms)
        return _streamer()
    else:
        # Non-streaming: single blocking POST
        first_tok_ms: Optional[float] = None
        result_text = ""
        tokens_in = 0
        tokens_out = 0
        try:
            for chunk in _post_sse(endpoint, payload):
                choices = chunk.get("choices") or []
                if choices:
                    msg = choices[0].get("message") or {}
                    result_text = msg.get("content") or ""
                usage = chunk.get("usage") or {}
                tokens_in = usage.get("prompt_tokens", 0)
                tokens_out = usage.get("completion_tokens", 0)
        finally:
            _finalize(result_text, tokens_in, tokens_out, first_tok_ms)
        return result_text


# ---- Routing helper --------------------------------------------------------

def parse_routing_json(text: str) -> Dict[str, Any]:
    """Extract the {'packs':[...], 'reason': ...} JSON object from a routing response.
    Tolerates leading prose or code fences; returns {} on parse failure."""
    if not text:
        return {}
    # Try to find the first {...} block
    m = re.search(r"\{[^{}]*\"packs\"[^{}]*\}", text, re.DOTALL)
    if not m:
        # Fallback: strip code fences and try full parse
        stripped = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.MULTILINE).strip()
        try:
            obj = json.loads(stripped)
            return obj if isinstance(obj, dict) else {}
        except json.JSONDecodeError:
            return {}
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return {}


# ---- CLI -------------------------------------------------------------------

def _cli() -> int:
    import argparse
    p = argparse.ArgumentParser(description="rag_answer — generation stage on top of MinerRetriever")
    p.add_argument("--kg", required=True, help="path to KG db (e.g., .../kgs/unified-kg.db)")
    p.add_argument("--query", "-q", required=True)
    p.add_argument("--task", choices=list(TASK_PRESETS), default="answer")
    p.add_argument("--model", default=None, help="override: lfm-8b | phi4-mini")
    p.add_argument("--endpoint", default=None, help="override LLM_ENDPOINT (default http://127.0.0.1:8090)")
    p.add_argument("--k", type=int, default=10)
    p.add_argument("--max-tokens", type=int, default=None)
    p.add_argument("--temperature", type=float, default=None)
    p.add_argument("--no-stream", action="store_true")
    p.add_argument("--json-out", action="store_true",
                   help="print structured envelope {task,model,response,hits} instead of raw text")
    p.add_argument("--show-evidence", action="store_true",
                   help="print the evidence pack before the answer")
    args = p.parse_args()

    stream = not args.no_stream

    retriever = MinerRetriever(args.kg)
    try:
        if args.show_evidence:
            hits_preview = retriever.query(args.query, k=args.k)
            print("=" * 72, file=sys.stderr)
            print("EVIDENCE PACK", file=sys.stderr)
            print("=" * 72, file=sys.stderr)
            print(pack_evidence(hits_preview), file=sys.stderr)
            print("=" * 72, file=sys.stderr)
            print("ANSWER", file=sys.stderr)
            print("=" * 72, file=sys.stderr)
            # Re-use retriever; will re-query inside generate() — cheap
        result = generate(
            args.query, args.kg,
            model=args.model, task=args.task, endpoint=args.endpoint,
            k=args.k, stream=stream,
            max_tokens=args.max_tokens, temperature=args.temperature,
            retriever=retriever,
        )
        if stream:
            buf = []
            for chunk in result:  # type: ignore[union-attr]
                buf.append(chunk)
                if not args.json_out:
                    sys.stdout.write(chunk)
                    sys.stdout.flush()
            full = "".join(buf)
            if args.json_out:
                out = {"task": args.task, "model": args.model or TASK_PRESETS[args.task]["model"],
                       "query": args.query, "response": full}
                if args.task == "routing":
                    out["parsed"] = parse_routing_json(full)
                print(json.dumps(out, indent=2))
            else:
                print()  # trailing newline
        else:
            full = result  # type: ignore[assignment]
            if args.json_out:
                out = {"task": args.task, "model": args.model or TASK_PRESETS[args.task]["model"],
                       "query": args.query, "response": full}
                if args.task == "routing":
                    out["parsed"] = parse_routing_json(full)
                print(json.dumps(out, indent=2))
            else:
                print(full)
        return 0
    except urllib.error.URLError as e:
        print(f"ERROR: LLM endpoint unreachable: {e}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\n[interrupted]", file=sys.stderr)
        return 130
    finally:
        try: retriever.close()
        except Exception: pass


if __name__ == "__main__":
    sys.exit(_cli())
