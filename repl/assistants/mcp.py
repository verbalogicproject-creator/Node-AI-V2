"""Model Context Protocol (MCP) assistant integration for Node AI REPL."""
import json
from pathlib import Path
from typing import Any, Dict, List

from rich.console import Console


class MCPAssistant:
    """
    MCP (Model Context Protocol) server integration (Sprint 6.7).

    Provides discovery and status reporting for configured MCP servers.
    Follows lazy initialization pattern like HaikuAssistant/GeminiAssistant.
    """

    def __init__(self, console: Console = None, silent: bool = True):
        self.console = console or Console()
        self._silent = silent
        self._servers = {}
        self._initialized = False
        self.available_tools = {}
        try:
            self.config_path = Path.home() / ".node_ai" / "mcp_servers.json"
        except RuntimeError:
            self.config_path = Path.cwd() / ".node_ai" / "mcp_servers.json"

    def _ensure_initialized(self):
        """Lazy initialization of MCP connections."""
        if self._initialized:
            return

        self._initialized = True

        if not self.config_path.exists():
            if not self._silent:
                self.console.print("[dim]No MCP servers configured[/dim]")
            return

        try:
            self._discover_servers()
        except Exception as e:
            if not self._silent:
                self.console.print(f"[yellow]⚠ MCP initialization failed: {e}[/yellow]")

    def _discover_servers(self):
        """Discover MCP servers from config."""
        try:
            with open(self.config_path, encoding="utf-8") as f:
                config = json.load(f)

            enabled = config.get("enabled", [])
            servers_config = config.get("servers", {})

            for server_name in enabled:
                if server_name in servers_config:
                    server_config = servers_config[server_name]
                    self._servers[server_name] = {
                        "name": server_name,
                        "type": server_config.get("type", "stdio"),
                        "command": server_config.get("command"),
                        "connected": False,
                    }

                    if not self._silent:
                        self.console.print(f"[green]✓ Configured MCP server: {server_name}[/green]")

                    self.available_tools[server_name] = self._get_tool_list(server_name)

        except Exception as e:
            if not self._silent:
                self.console.print(f"[yellow]⚠ MCP server discovery failed: {e}[/yellow]")

    def _get_tool_list(self, server_name: str) -> List[Dict]:
        """Get list of tools available on server (placeholder)."""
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

    def call_tool(self, server: str, tool: str, args: Dict) -> Any:
        """Call MCP tool on specified server."""
        self._ensure_initialized()

        if server not in self._servers:
            raise ValueError(f"Unknown MCP server: {server}")

        return {
            "server": server,
            "tool": tool,
            "args": args,
            "status": "unimplemented",
            "executed": False,
            "result": "No tool executed; MCP transport is not implemented.",
            "note": "Full MCP protocol implementation pending",
        }

    def list_servers(self) -> List[str]:
        """List available MCP servers."""
        self._ensure_initialized()
        return list(self._servers.keys())

    def list_tools(self, server: str) -> List[Dict]:
        """List tools available on server."""
        self._ensure_initialized()
        return self.available_tools.get(server, [])

    def get_status(self) -> Dict:
        """Get MCP system status."""
        self._ensure_initialized()
        return {
            "configured": self.config_path.exists(),
            "servers_available": len(self._servers),
            "servers": list(self._servers.keys()),
            "total_tools": sum(len(tools) for tools in self.available_tools.values()),
        }
