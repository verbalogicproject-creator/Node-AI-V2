"""OAuth 2.0 loopback authentication helpers for Anthropic and Google."""
from .oauth_base import BaseOAuth2Client
from .anthropic_oauth import AnthropicOAuth
from .google_oauth import GoogleOAuth

__all__ = ["BaseOAuth2Client", "AnthropicOAuth", "GoogleOAuth"]
