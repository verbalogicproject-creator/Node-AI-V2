"""Anthropic OAuth 2.0 browser authentication client."""
from .oauth_base import BaseOAuth2Client, _safe_home


class AnthropicOAuth(BaseOAuth2Client):
    """
    Anthropic OAuth 2.0 authentication for standalone agent operation.

    Stores tokens locally in ~/.node_ai/auth.json using a loopback server
    on localhost:8765.
    """

    PROVIDER_LABEL = "Anthropic"
    CALLBACK_TITLE = "Node AI Auth"
    AUTH_URL = "https://console.anthropic.com/oauth/authorize"
    TOKEN_URL = "https://api.anthropic.com/oauth/token"
    CLIENT_ID = "node-ai-repl"
    REDIRECT_PORT = 8765
    REDIRECT_URI = f"http://localhost:{REDIRECT_PORT}/callback"
    DEFAULT_SCOPES = ["user:inference"]
    TOKEN_DIR = _safe_home() / ".node_ai"
    TOKEN_FILE = TOKEN_DIR / "auth.json"
