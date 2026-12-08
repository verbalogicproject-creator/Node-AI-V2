"""Shared OAuth 2.0 browser-callback base client for Node AI REPL."""
import http.server
import json
import os
from pathlib import Path
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from typing import Any, Dict, List, Optional

from rich.console import Console


def _safe_home() -> Path:
    try:
        return Path.home()
    except RuntimeError:
        return Path.cwd()


class BaseOAuth2Client:
    """
    Reusable loopback OAuth 2.0 client with local token storage and refresh.

    Subclasses specify provider endpoints, client ID, loopback port, scopes,
    and token file location.
    """

    PROVIDER_LABEL: str = "OAuth"
    CALLBACK_TITLE: str = "Node AI Auth"
    AUTH_URL: str = ""
    TOKEN_URL: str = ""
    CLIENT_ID: str = ""
    REDIRECT_PORT: int = 8765
    REDIRECT_URI: str = "http://localhost:8765/callback"
    DEFAULT_SCOPES: List[str] = []
    EXTRA_AUTH_PARAMS: Dict[str, str] = {}
    TOKEN_DIR: Path = _safe_home() / ".node_ai"
    TOKEN_FILE: Path = TOKEN_DIR / "auth.json"

    def __init__(self, console: Console = None):
        self.console = console or Console()
        self._tokens: Optional[Dict[str, Any]] = None
        self._load_tokens()

    def _load_tokens(self):
        """Load tokens from file if they exist."""
        if self.TOKEN_FILE.exists():
            try:
                with open(self.TOKEN_FILE, "r", encoding="utf-8") as f:
                    self._tokens = json.load(f)
            except Exception:
                self._tokens = None

    def _save_tokens(self, tokens: Dict[str, Any]):
        """Save tokens to file with restrictive permissions where supported."""
        self.TOKEN_DIR.mkdir(parents=True, exist_ok=True)
        with open(self.TOKEN_FILE, "w", encoding="utf-8") as f:
            json.dump(tokens, f, indent=2)
        try:
            os.chmod(self.TOKEN_FILE, 0o600)
        except OSError:
            pass
        self._tokens = tokens

    def _clear_tokens(self):
        """Clear stored tokens."""
        if self.TOKEN_FILE.exists():
            os.remove(self.TOKEN_FILE)
        self._tokens = None

    def is_authenticated(self) -> bool:
        """Check if we have valid (non-expired) tokens."""
        if not self._tokens:
            return False
        expires_at = self._tokens.get("expiresAt", 0)
        if time.time() * 1000 > expires_at - 300000:
            return False
        return bool(self._tokens.get("accessToken"))

    def get_access_token(self) -> Optional[str]:
        """Get access token, refreshing if needed."""
        if not self._tokens:
            return None
        expires_at = self._tokens.get("expiresAt", 0)
        if time.time() * 1000 > expires_at - 300000:
            if self._tokens.get("refreshToken"):
                self._refresh_tokens()
        return self._tokens.get("accessToken") if self._tokens else None

    def _refresh_tokens(self) -> bool:
        """Refresh access token using refresh token."""
        if not self._tokens or not self._tokens.get("refreshToken"):
            return False
        try:
            data = urllib.parse.urlencode({
                "grant_type": "refresh_token",
                "refresh_token": self._tokens["refreshToken"],
                "client_id": self.CLIENT_ID,
            }).encode()
            req = urllib.request.Request(
                self.TOKEN_URL,
                data=data,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            with urllib.request.urlopen(req, timeout=30) as response:
                result = json.loads(response.read().decode())

            self._tokens["accessToken"] = result["access_token"]
            if "refresh_token" in result:
                self._tokens["refreshToken"] = result["refresh_token"]
            self._tokens["expiresAt"] = int(time.time() * 1000) + (result.get("expires_in", 3600) * 1000)
            self._save_tokens(self._tokens)
            return True
        except Exception as e:
            self.console.print(f"[red]{self.PROVIDER_LABEL} token refresh failed: {e}[/red]")
            return False

    def authenticate(self) -> bool:
        """Run full OAuth flow with browser authentication."""
        state = os.urandom(16).hex()
        auth_code = None
        error = None
        server_ready = threading.Event()
        callback_title = self.CALLBACK_TITLE

        class OAuthHandler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                pass

            def do_GET(self):
                nonlocal auth_code, error
                parsed = urllib.parse.urlparse(self.path)
                params = urllib.parse.parse_qs(parsed.query)

                if parsed.path == "/callback":
                    if params.get("state", [None])[0] != state:
                        error = "State mismatch - possible CSRF attack"
                        self._send_response("Authentication failed: State mismatch", 400)
                        return
                    if "error" in params:
                        error = params.get("error_description", params["error"])[0]
                        self._send_response(f"Authentication failed: {error}", 400)
                        return
                    if "code" in params:
                        auth_code = params["code"][0]
                        self._send_response(
                            "Authentication successful! You can close this tab and return to the terminal.",
                            200,
                        )
                    else:
                        error = "No authorization code received"
                        self._send_response("Authentication failed: No code", 400)
                else:
                    self._send_response("Not found", 404)

            def _send_response(self, message: str, status: int):
                self.send_response(status)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                html = f"""<!DOCTYPE html>
<html>
<head><title>{callback_title}</title></head>
<body style="font-family: sans-serif; text-align: center; padding: 50px;">
<h1>{'Success!' if status == 200 else 'Error'}</h1>
<p>{message}</p>
</body>
</html>"""
                self.wfile.write(html.encode())

        try:
            server = http.server.HTTPServer(("localhost", self.REDIRECT_PORT), OAuthHandler)
            server.timeout = 120
        except OSError as e:
            self.console.print(f"[red]Could not start OAuth server on port {self.REDIRECT_PORT}: {e}[/red]")
            return False

        def run_server():
            server_ready.set()
            server.handle_request()

        server_thread = threading.Thread(target=run_server)
        server_thread.start()
        server_ready.wait()

        auth_params = {
            "response_type": "code",
            "client_id": self.CLIENT_ID,
            "redirect_uri": self.REDIRECT_URI,
            "scope": " ".join(self.DEFAULT_SCOPES),
            "state": state,
            **self.EXTRA_AUTH_PARAMS,
        }
        auth_url = f"{self.AUTH_URL}?{urllib.parse.urlencode(auth_params)}"

        self.console.print(f"[cyan]Opening browser for {self.PROVIDER_LABEL} authentication...[/cyan]")
        self.console.print(f"[dim]If browser doesn't open, visit: {auth_url}[/dim]")
        webbrowser.open(auth_url)

        self.console.print("[yellow]Waiting for authentication (2 minute timeout)...[/yellow]")
        server_thread.join(timeout=120)
        server.server_close()

        if error:
            self.console.print(f"[red]Authentication failed: {error}[/red]")
            return False
        if not auth_code:
            self.console.print("[red]Authentication timed out or was cancelled.[/red]")
            return False
        return self._exchange_code(auth_code)

    def _exchange_code(self, auth_code: str) -> bool:
        """Exchange authorization code for tokens."""
        try:
            data = urllib.parse.urlencode({
                "grant_type": "authorization_code",
                "code": auth_code,
                "redirect_uri": self.REDIRECT_URI,
                "client_id": self.CLIENT_ID,
            }).encode()
            req = urllib.request.Request(
                self.TOKEN_URL,
                data=data,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            with urllib.request.urlopen(req, timeout=30) as response:
                result = json.loads(response.read().decode())

            tokens = {
                "accessToken": result["access_token"],
                "refreshToken": result.get("refresh_token", ""),
                "expiresAt": int(time.time() * 1000) + (result.get("expires_in", 3600) * 1000),
                "scopes": result.get("scope", " ".join(self.DEFAULT_SCOPES)).split(" "),
                "createdAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            }
            self._save_tokens(tokens)
            self.console.print(f"[green]{self.PROVIDER_LABEL} authentication successful![/green]")
            return True
        except Exception as e:
            self.console.print(f"[red]Token exchange failed: {e}[/red]")
            return False

    def get_status(self) -> Dict[str, Any]:
        """Get current authentication status."""
        if not self._tokens:
            return {"authenticated": False, "reason": "No tokens stored"}
        expires_at = self._tokens.get("expiresAt", 0)
        expires_datetime = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(expires_at / 1000))
        is_valid = self.is_authenticated()
        return {
            "authenticated": is_valid,
            "expires_at": expires_datetime,
            "expires_in_seconds": max(0, (expires_at - time.time() * 1000) / 1000),
            "scopes": self._tokens.get("scopes", []),
            "has_refresh_token": bool(self._tokens.get("refreshToken")),
        }

    def logout(self):
        """Clear stored tokens."""
        self._clear_tokens()
        self.console.print(f"[yellow]{self.PROVIDER_LABEL} logged out. Tokens cleared.[/yellow]")
