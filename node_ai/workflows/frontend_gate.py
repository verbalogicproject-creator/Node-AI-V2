"""Tier-1 read-only post-scaffold Frontend Quality Gate.

Audits scaffolded HTML/CSS/JS/TSX files for:
  1. Banned AI-slop copy tells (inspired by `taste-skill/references/copy-tells.md`).
  2. Accessibility & craft essentials (`lang`, `<title>`, `focus-visible`, `prefers-reduced-motion`).
  3. Optional `taste-skill/scripts/copy-lint.mjs` execution if Node.js is available.
Strictly read-only: never modifies target files.
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import subprocess
from typing import Any, Dict, List


_BANNED_AI_COPY = (
    "delve",
    "elevate your workflow",
    "seamless experience",
    "unleash the power",
    "revolutionize your",
    "game-changer",
    "cutting-edge solution",
    "harness the power",
    "next-generation platform",
    "supercharge your",
)

_DECORATIVE_SLOP_MARKERS = (
    "backdrop-filter: blur(",
    "animate-bounce",
    "linear-gradient(135deg, #6366f1",
)

_WEB_EXTS = frozenset({".html", ".htm", ".css", ".scss", ".js", ".jsx", ".ts", ".tsx", ".vue", ".svelte"})


def run_frontend_gate(target_dir: str | Path, *, run_node_lint: bool = True) -> Dict[str, Any]:
    """Audit a scaffolded frontend directory and return structured pass/warn/fail findings."""
    root = Path(target_dir).expanduser().resolve()
    if not root.exists():
        return {"ok": False, "error": f"Target path not found: {root}", "findings": []}

    files = [root] if root.is_file() else [
        p for p in sorted(root.rglob("*"))
        if p.is_file() and p.suffix.lower() in _WEB_EXTS and "node_modules" not in p.parts
    ][:80]

    findings: List[Dict[str, str]] = []
    has_html = False
    has_css = False
    has_focus_visible = False
    has_reduced_motion = False

    for fp in files:
        rel = fp.name if root.is_file() else str(fp.relative_to(root))
        text = fp.read_text(encoding="utf-8", errors="replace")
        low = text.lower()
        ext = fp.suffix.lower()

        if ext in {".html", ".htm"}:
            has_html = True
            if "<html" in low and "lang=" not in low:
                findings.append({"severity": "warn", "rule": "a11y-lang", "file": rel, "detail": "Missing `lang` attribute on <html>."})
            if "<head" in low and "<title" not in low:
                findings.append({"severity": "warn", "rule": "a11y-title", "file": rel, "detail": "Missing <title> inside <head>."})
            if re.search(r"<img(?![^>]*\balt=)[^>]*>", low):
                findings.append({"severity": "fail", "rule": "a11y-img-alt", "file": rel, "detail": "<img> tag missing alt attribute."})

        if ext in {".css", ".scss", ".html"}:
            if ext in {".css", ".scss"} or "<style" in low:
                has_css = True
            if "focus-visible" in low or ":focus" in low:
                has_focus_visible = True
            if "prefers-reduced-motion" in low:
                has_reduced_motion = True

        for phrase in _BANNED_AI_COPY:
            if phrase in low:
                findings.append({
                    "severity": "fail",
                    "rule": "anti-slop-copy",
                    "file": rel,
                    "detail": f"Banned AI-slop phrase detected: '{phrase}'.",
                })

        for marker in _DECORATIVE_SLOP_MARKERS:
            if marker in low:
                findings.append({
                    "severity": "warn",
                    "rule": "anti-slop-style",
                    "file": rel,
                    "detail": f"Decorative slop pattern detected: '{marker}'.",
                })

    if has_css and not has_focus_visible:
        findings.append({
            "severity": "warn",
            "rule": "a11y-focus",
            "file": "(project)",
            "detail": "No :focus or :focus-visible styling detected in stylesheets.",
        })
    if has_css and not has_reduced_motion:
        findings.append({
            "severity": "warn",
            "rule": "a11y-reduced-motion",
            "file": "(project)",
            "detail": "No @media (prefers-reduced-motion: reduce) rule detected.",
        })

    # Optional taste-skill copy-lint.mjs integration when Node.js + script exist
    node_lint_ran = False
    if run_node_lint and shutil.which("node"):
        lint_script = Path(
            os.environ.get(
                "NODE_AI_TASTE_COPY_LINT",
                r"D:\fronend-design\taste-skill-main\taste-skill-main\skills\taste-skill\scripts\copy-lint.mjs",
            )
        )
        if lint_script.is_file():
            try:
                proc = subprocess.run(
                    ["node", str(lint_script), str(root)],
                    capture_output=True,
                    text=True,
                    timeout=10,
                    encoding="utf-8",
                    errors="replace",
                )
                node_lint_ran = True
                if proc.returncode != 0 and (proc.stdout or proc.stderr):
                    findings.append({
                        "severity": "warn",
                        "rule": "taste-copy-lint",
                        "file": "(copy-lint.mjs)",
                        "detail": (proc.stdout or proc.stderr).strip()[:400],
                    })
            except Exception:
                pass

    fails = [f for f in findings if f["severity"] == "fail"]
    warns = [f for f in findings if f["severity"] == "warn"]
    return {
        "ok": len(fails) == 0,
        "target": str(root),
        "files_scanned": len(files),
        "fail_count": len(fails),
        "warn_count": len(warns),
        "node_copy_lint_ran": node_lint_ran,
        "findings": findings[:30],
    }
