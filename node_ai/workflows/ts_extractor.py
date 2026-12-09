"""Optional Tree-sitter multi-language AST extractor + deterministic CLI command-surface extractor.

Works with zero third-party dependencies (graceful fallback to regex/AST) and automatically
upgrades to Tree-sitter AST parsing when `tree_sitter` + `tree_sitter_language_pack` are installed.
"""
from __future__ import annotations

from pathlib import Path
import re
from typing import Dict, List, Tuple


_EXT_TO_TS_LANG: Dict[str, str] = {
    ".py": "python",
    ".js": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".jsx": "javascript",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".rs": "rust",
    ".go": "go",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".hpp": "cpp",
    ".cs": "c_sharp",
    ".java": "java",
    ".kt": "kotlin",
    ".sh": "bash",
    ".bash": "bash",
}

# Deterministic CLI command-surface patterns across major languages & parser frameworks
_CLI_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("argparse", re.compile(r"""add_parser\(\s*['"]([a-zA-Z0-9_:-]+)['"]""")),
    ("click/typer", re.compile(r"""@\w+\.command\(\s*(?:name\s*=\s*)?['"]([a-zA-Z0-9_:-]+)['"]""")),
    ("commander", re.compile(r"""\.command\(\s*['"]([a-zA-Z0-9_:-]+)(?:\s+[^'"]*)?['"]""")),
    ("cobra", re.compile(r"""Use\s*:\s*['"]([a-zA-Z0-9_:-]+)(?:\s+[^'"]*)?['"]""")),
    ("clap", re.compile(r"""#\[command\([^\]]*name\s*=\s*"([a-zA-Z0-9_:-]+)"[^\]]*\)\]""")),
    ("picocli", re.compile(r"""@Command\([^)]*name\s*=\s*"([a-zA-Z0-9_:-]+)"[^)]*\)""")),
    ("system.commandline", re.compile(r"""new\s+Command\(\s*"([a-zA-Z0-9_:-]+)"\s*""")),
    ("getopts", re.compile(r"""\bgetopts\s+['"]([^'"]+)['"]""")),
)

_FALLBACK_SYMBOL_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("function", re.compile(r"""^\s*(?:pub\s+)?(?:async\s+)?(?:fn|func)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(""", re.MULTILINE)),
    ("class", re.compile(r"""^\s*(?:pub\s+)?(?:struct|trait|enum|interface|class|record)\s+([A-Za-z_][A-Za-z0-9_]*)""", re.MULTILINE)),
)


def is_treesitter_available() -> bool:
    try:
        import tree_sitter  # noqa: F401
        import tree_sitter_language_pack  # noqa: F401
        return True
    except Exception:
        return False


def extract_cli_commands(text: str, rel_path: str) -> List[Dict[str, str]]:
    """Deterministically extract CLI subcommands / option specs from source text."""
    found: List[Dict[str, str]] = []
    seen = set()
    for framework, pat in _CLI_PATTERNS:
        for m in pat.finditer(text):
            cmd = m.group(1).strip()
            if not cmd or (framework, cmd) in seen:
                continue
            seen.add((framework, cmd))
            found.append({
                "name": cmd,
                "type": "cli_command",
                "framework": framework,
                "description": f"CLI command `{cmd}` ({framework}) declared in `{rel_path}`.",
            })
            if len(found) >= 25:
                return found
    return found


def extract_symbols_optional_ts(fp: Path, text: str, rel_path: str) -> Tuple[List[Dict[str, str]], str]:
    """Extract symbols via Tree-sitter when installed, else deterministic regex fallback.

    Returns `(symbols, parser_mode)` where `parser_mode` is `'tree-sitter'` or `'regex-fallback'`.
    """
    ext = fp.suffix.lower()
    ts_lang = _EXT_TO_TS_LANG.get(ext)
    symbols: List[Dict[str, str]] = []

    if ts_lang and is_treesitter_available():
        try:
            from tree_sitter_language_pack import get_parser

            parser = get_parser(ts_lang)
            tree = parser.parse(text.encode("utf-8", errors="replace"))
            wanted_types = {
                "function_definition", "function_declaration", "function_item", "method_declaration",
                "class_definition", "class_declaration", "struct_item", "trait_item", "interface_declaration",
            }
            stack = [tree.root_node]
            seen = set()
            while stack and len(symbols) < 40:
                node = stack.pop()
                if node.type in wanted_types:
                    name_node = node.child_by_field_name("name")
                    if name_node is not None:
                        sym = name_node.text.decode("utf-8", errors="replace").strip()
                        if sym and sym not in seen:
                            seen.add(sym)
                            kind = "class" if any(k in node.type for k in ("class", "struct", "trait", "interface")) else "function"
                            symbols.append({
                                "name": sym,
                                "type": kind,
                                "description": f"{ts_lang} {kind} `{sym}` in `{rel_path}` (tree-sitter).",
                            })
                for child in reversed(node.children):
                    stack.append(child)
            return symbols, "tree-sitter"
        except Exception:
            pass

    # Deterministic fallback for Rust/Go/C/C++/C#/Java/Kotlin/Bash
    seen = set()
    for kind, pat in _FALLBACK_SYMBOL_PATTERNS:
        for m in pat.finditer(text):
            sym = m.group(1).strip()
            if sym and sym not in seen:
                seen.add(sym)
                symbols.append({
                    "name": sym,
                    "type": kind,
                    "description": f"{ext.lstrip('.')} {kind} `{sym}` in `{rel_path}`.",
                })
                if len(symbols) >= 35:
                    break
    return symbols, "regex-fallback"
