"""Google OAuth 2.0 browser authentication client for Gemini API access."""
from .oauth_base import BaseOAuth2Client, _safe_home


class GoogleOAuth(BaseOAuth2Client):
    """
    Google OAuth 2.0 authentication for Gemini API access.

    Stores tokens locally in ~/.node_ai/google_auth.json using a loopback server
    on localhost:8766.
    """

    PROVIDER_LABEL = "Google"
    CALLBACK_TITLE = "Google OAuth - Node AI"
    AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
    TOKEN_URL = "https://oauth2.googleapis.com/token"
    CLIENT_ID = "node-ai-gemini"
    REDIRECT_PORT = 8766
    REDIRECT_URI = f"http://localhost:{REDIRECT_PORT}/callback"
    DEFAULT_SCOPES = ["https://www.googleapis.com/auth/generative-language"]
    EXTRA_AUTH_PARAMS = {
        "access_type": "offline",
        "prompt": "consent",
    }
    TOKEN_DIR = _safe_home() / ".node_ai"
    TOKEN_FILE = TOKEN_DIR / "google_auth.json"
