"""AI and MCP assistant clients for Node AI REPL."""
from .openai_assistant import OpenAIAssistant
from .haiku import HaikuAssistant
from .gemini import GeminiAssistant
from .mcp import MCPAssistant

__all__ = ["OpenAIAssistant", "HaikuAssistant", "GeminiAssistant", "MCPAssistant"]
