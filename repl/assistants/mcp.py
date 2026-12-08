"""Model Context Protocol (MCP) JSON-RPC 2.0 stdio client integration for Node AI REPL."""
from __future__ import annotations

import json
from pathlib import Path
import shlex
import subprocess
from typing import Any, Dict, List, Optional

from rich.console import Console


class MCPAssistant:
    """
    MCP (Model Context Protocol) client over newline-delimited JSON-RPC 2.0 stdio.

    Reads configured servers from `~/.node_ai/mcp_servers.json` (or custom `config_path`),
    supports live `tools/list` discovery and `tools/call` execution against stdio MCP
    servers with strict timeout and clean subprocess teardown.
    """

    TIMEOUT_SECONDS = 15.0

    def __init__(self, console: Console = None, silent: bool = True, config_path: Optional[Path] = None):
        self.console = console or Console()
        self._silent = silent
        self._servers: Dict[str, Dict[str, Any]] = {}
        self._initialized = False
        self.available_tools: Dict[str, List[Dict[str, Any]]] = {}
        if config_path is not None:
            self.config_path = Path(config_path)
        else:
            try:
                self.config_path = Path.home() / ".node_ai" / "mcp_servers.json"
            except RuntimeError:
                self.config_path = Path.cwd() / ".node_ai" / "mcp_servers.json"

    def _ensure_initialized(self):
        """Lazy initialization of MCP server definitions (zero subprocesses on startup)."""
        if self._initialized:
            return
        self._initialized = True
        if not self.config_path.exists():
            if not self._silent:
                self.console.print("[dim]No MCP servers configured[/dim]")
            return
        try:
            self._discover_servers()
        except Exception as exc:
            if not self._silent:
                self.console.print(f"[yellow]⚠ MCP initialization failed: {exc}[/yellow]")

    def _discover_servers(self):
        with open(self.config_path, encoding="utf-8") as handle:
            config = json.load(handle)

        servers_config = config.get("servers", {})
        enabled = config.get("enabled")
        if enabled is None:
            enabled = list(servers_config.keys())

        for server_name in enabled:
            if server_name in servers_config:
                scfg = servers_config[server_name]
                self._servers[server_name] = {
                    "name": server_name,
                    "type": scfg.get("type", "stdio"),
                    "command": scfg.get("command"),
                    "args": scfg.get("args", []),
                    "cwd": scfg.get("cwd"),
                    "connected": False,
                }
                self.available_tools[server_name] = self._fallback_tool_list(server_name)

    @staticmethod
    def _fallback_tool_list(server_name: str) -> List[Dict[str, Any]]:
        tool_lists = {
            "nlke-unified": [
                {"name": "unified_query", "description": "Query unified knowledge graph"},
                {"name": "want_to", "description": "Goal-based tool discovery"},
                {"name": "can_it", "description": "Capability check"},
            ],
            "nlke-ml": [
                {"name": "hybrid_search", "description": "Semantic + keyword search"},
                {"name": "semantic_similarity", "description": "Compute similarity between concepts"},
                {"name": "cluster_by_topic", "description": "Find related nodes"},
            ],
            "nlke-intent": [
                {"name": "want_to", "description": "Goal-based tool discovery"},
                {"name": "alternatives", "description": "Find alternative approaches"},
                {"name": "optimize_for", "description": "Tool optimization by criteria"},
            ],
        }
        return tool_lists.get(server_name, [])

    @staticmethod
    def _build_argv(server_cfg: Dict[str, Any]) -> List[str]:
        cmd = server_cfg.get("command")
        extra_args = server_cfg.get("args") or []
        if isinstance(cmd, list):
            return [str(x) for x in cmd] + [str(x) for x in extra_args]
        if isinstance(cmd, str) and cmd.strip():
            parts = shlex.split(cmd, posix=False)
            return [p.strip('"') for p in parts] + [str(x) for x in extra_args]
        raise ValueError(f"MCP server '{server_cfg.get('name')}' has no stdio command configured.")

    def _stdio_exchange(self, server_name: str, requests: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Execute a bounded JSON-RPC 2.0 handshake + request batch over stdio."""
        scfg = self._servers[server_name]
        if scfg.get("type", "stdio") != "stdio":
            raise ValueError(f"Unsupported MCP transport '{scfg.get('type')}'; only stdio is supported.")
        argv = self._build_argv(scfg)
        handshake = [
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {"name": "node-ai-v2-repl", "version": "2.0.0"},
                },
            },
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
        ]
        wire_in = "\n".join(json.dumps(msg) for msg in (handshake + requests)) + "\n"
        proc = subprocess.run(
            argv,
            input=wire_in,
            capture_output=True,
            text=True,
            cwd=scfg.get("cwd") or None,
            timeout=self.TIMEOUT_SECONDS,
        )
        responses: List[Dict[str, Any]] = []
        for line in (proc.stdout or "").splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            try:
                responses.append(json.loads(stripped))
            except ValueError:
                continue
        if responses:
            scfg["connected"] = True
        return responses

    def list_tools(self, server: str, *, live: bool = False) -> List[Dict[str, Any]]:
        """List tools available on server (optionally querying live stdio server via tools/list)."""
        self._ensure_initialized()
        if server not in self._servers:
            return []
        if live and self._servers[server].get("command"):
            try:
                resps = self._stdio_exchange(server, [{"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}])
                for item in resps:
                    if item.get("id") == 2 and isinstance(item.get("result"), dict):
                        tools = item["result"].get("tools") or []
                        self.available_tools[server] = tools
                        return tools
            except Exception:
                pass
        return self.available_tools.get(server, [])

    def call_tool(self, server: str, tool: str, args: Dict[str, Any]) -> Dict[str, Any]:
        """Call an MCP tool over JSON-RPC 2.0 stdio transport."""
        self._ensure_initialized()
        if server not in self._servers:
            raise ValueError(f"Unknown MCP server: {server}")

        scfg = self._servers[server]
        if not scfg.get("command"):
            return {
                "server": server,
                "tool": tool,
                "args": args,
                "status": "not_configured",
                "executed": False,
                "result": "MCP server has no stdio 'command' configured in mcp_servers.json.",
            }

        try:
            resps = self._stdio_exchange(
                server,
                [{
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {"name": tool, "arguments": args or {}},
                }],
            )
            match = next((r for r in resps if r.get("id") == 2), None)
            if match is None:
                return {
                    "server": server,
                    "tool": tool,
                    "args": args,
                    "status": "no_response",
                    "executed": False,
                    "result": "MCP server returned no JSON-RPC response for tools/call.",
                }
            if "error" in match:
                return {
                    "server": server,
                    "tool": tool,
                    "args": args,
                    "status": "error",
                    "executed": True,
                    "error": match["error"],
                }
            return {
                "server": server,
                "tool": tool,
                "args": args,
                "status": "ok",
                "executed": True,
                "result": match.get("result"),
            }
        except subprocess.TimeoutExpired:
            return {
                "server": server,
                "tool": tool,
                "args": args,
                "status": "timeout",
                "executed": False,
                "result": f"MCP stdio call timed out after {self.TIMEOUT_SECONDS}s.",
            }
        except Exception as exc:
            return {
                "server": server,
                "tool": tool,
                "args": args,
                "status": "error",
                "executed": False,
                "result": f"MCP stdio error: {type(exc).__name__}: {exc}",
            }

    def list_servers(self) -> List[str]:
        self._ensure_initialized()
        return list(self._servers.keys())

    def get_status(self) -> Dict[str, Any]:
        self._ensure_initialized()
        return {
            "configured": self.config_path.exists(),
            "transport": "json-rpc-2.0-stdio",
            "servers_available": len(self._servers),
            "servers": list(self._servers.keys()),
            "total_tools": sum(len(tools) for tools in self.available_tools.values()),
        }
