"""AI and MCP assistant integrations for Node AI REPL."""
from .openai_assistant import OpenAIAssistant
from .haiku import HaikuAssistant
from .gemini import GeminiAssistant
from .local_assistant import LocalAssistant
from .local_router import LocalModelRouter
from .remote_assistant import RemoteProviderAssistant
from .mcp import MCPAssistant

__all__ = [
    "OpenAIAssistant",
    "HaikuAssistant",
    "GeminiAssistant",
    "LocalAssistant",
    "LocalModelRouter",
    "RemoteProviderAssistant",
    "MCPAssistant",
]
