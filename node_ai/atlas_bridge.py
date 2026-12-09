"""Read-only Context-Atlas bridge for Node-AI-V2 OS Harness.

Discovers `.atlas/context/project-atlas.json`, `.atlas/context/wiki-context-graph.json`,
or curated markdown atlases under a workspace root (and optionally queries `atlas_core`
from `D:\\RAG-pipeline\\context-atlas` if configured via `NODE_AI_ATLAS_SRC`).
Strictly read-only: never writes to `.atlas/`.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
from typing import Any, Dict, List


_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9_-]{1,}")


def _score_text(text: str, terms: List[str]) -> int:
    if not terms:
        return 1
    low = (text or "").lower()
    return sum(1 for t in terms if t in low)


def query_workspace_atlas(
    workspace_root: str | Path,
    query: str = "",
    *,
    limit: int = 10,
) -> Dict[str, Any]:
    """Return bounded, cited context items from `.atlas/` artifacts if present."""
    root = Path(workspace_root).expanduser().resolve()
    bounded = max(1, min(int(limit), 20))
    terms = [t for t in _TOKEN_RE.findall((query or "").lower()) if len(t) >= 2][:8]

    items: List[Dict[str, Any]] = []
    sources: List[str] = []

    atlas_dir = root / ".atlas" / "context"
    project_json = atlas_dir / "project-atlas.json"
    if project_json.is_file():
        sources.append(str(project_json))
        try:
            data = json.loads(project_json.read_text(encoding="utf-8", errors="replace"))
            # Support common Context-Atlas shapes: modules, files, pages, entries, sections
            for bucket in ("pages", "modules", "entries", "sections", "files", "nodes"):
                seq = data.get(bucket) if isinstance(data, dict) else None
                if not isinstance(seq, list):
                    continue
                for entry in seq[:400]:
                    if not isinstance(entry, dict):
                        continue
                    title = str(entry.get("title") or entry.get("name") or entry.get("path") or entry.get("id") or "")
                    body = str(entry.get("summary") or entry.get("description") or entry.get("excerpt") or entry.get("role") or "")
                    sc = _score_text(f"{title} {body}", terms)
                    if sc > 0:
                        items.append({
                            "source": "project-atlas.json",
                            "bucket": bucket,
                            "title": title[:140],
                            "excerpt": body[:450],
                            "path": str(entry.get("path") or entry.get("address") or ""),
                            "score": sc,
                        })
        except Exception:
            pass

    wiki_json = atlas_dir / "wiki-context-graph.json"
    if wiki_json.is_file():
        sources.append(str(wiki_json))
        try:
            data = json.loads(wiki_json.read_text(encoding="utf-8", errors="replace"))
            nodes = data.get("nodes") if isinstance(data, dict) else None
            if isinstance(nodes, list):
                for n in nodes[:400]:
                    if not isinstance(n, dict):
                        continue
                    title = str(n.get("title") or n.get("name") or n.get("id") or "")
                    body = str(n.get("summary") or n.get("description") or "")
                    sc = _score_text(f"{title} {body}", terms)
                    if sc > 0:
                        items.append({
                            "source": "wiki-context-graph.json",
                            "bucket": "wiki_node",
                            "title": title[:140],
                            "excerpt": body[:450],
                            "path": str(n.get("address") or n.get("path") or ""),
                            "score": sc,
                        })
        except Exception:
            pass

    # Also check `docs/atlas/*.md` if published
    docs_atlas = root / "docs" / "atlas"
    if docs_atlas.is_dir():
        for md in sorted(docs_atlas.glob("*.md"))[:30]:
            sources.append(str(md))
            try:
                text = md.read_text(encoding="utf-8", errors="replace")
                sc = _score_text(f"{md.stem} {text[:3000]}", terms)
                if sc > 0:
                    items.append({
                        "source": md.name,
                        "bucket": "docs_atlas",
                        "title": md.stem,
                        "excerpt": " ".join(text.splitlines()[:10])[:450],
                        "path": str(md),
                        "score": sc,
                    })
            except Exception:
                pass

    items.sort(key=lambda x: (-int(x["score"]), x["title"]))
    atlas_core_src = os.environ.get("NODE_AI_ATLAS_SRC") or r"D:\RAG-pipeline\context-atlas\packages\atlas-core\src"
    return {
        "workspace": str(root),
        "query": query,
        "sources_checked": sources[:10],
        "atlas_core_available": Path(atlas_core_src).is_dir(),
        "count": min(len(items), bounded),
        "items": items[:bounded],
    }
