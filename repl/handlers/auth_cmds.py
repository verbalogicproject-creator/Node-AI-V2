"""OAuth and API key authentication commands for Anthropic and Google."""
import os
from pathlib import Path

from rich.table import Table


class AuthCommandsMixin:
    """OAuth and API key authentication commands for Anthropic and Google."""

    @staticmethod
    def _reset_provider_client(assistant):
        """Discard authenticated client state; do not retain credentials after logout."""
        client = assistant.client
        assistant.client = None
        assistant.api_available = False
        assistant._initialized = False
        assistant.conversation_history = []
        if hasattr(assistant, "live_verified"):
            assistant.live_verified = False
        if hasattr(assistant, "last_error"):
            assistant.last_error = "logged_out"
        if client is not None and hasattr(client, "close"):
            try:
                client.close()
            except Exception:
                pass

    def do_auth(self, args):
        """
        API key authentication for standalone multi-AI operation.

        Usage:
            auth                   - Show authentication status for all providers
            auth anthropic         - Configure Anthropic API key (Claude)
            auth google            - Configure Google API key (Gemini)
            auth status            - Show detailed auth status
            auth logout            - Clear all stored API keys
            auth logout anthropic  - Clear only Anthropic API key
            auth logout google     - Clear only Google API key

        This enables node_ai_repl.py to work as a STANDALONE multi-AI agent.
        API keys are stored securely in ~/.node_ai/ with chmod 600.

        Get API Keys from:
            - Anthropic: https://console.anthropic.com
            - Google: https://aistudio.google.com

        After authentication:
            - Claude: haiku, sonnet, opus
            - Gemini: gemini25-flash, gemini25-pro, gemini3-flash, gemini3-pro

        Key Storage:
            - Anthropic: ~/.node_ai/anthropic_api_key
            - Google: ~/.node_ai/gemini_api_key
        """
        args = args.strip().lower()
        if args in ("logout", "logout anthropic"):
            self._reset_provider_client(self.haiku)
        if args in ("logout", "logout google"):
            self._reset_provider_client(self.gemini)
            os.environ.pop("GOOGLE_API_KEY", None)
        if args.startswith("logout"):
            self.console.print("[dim]Clearing local session credentials only; dotenv is unchanged and may configure the next launch. This does not revoke provider keys.[/dim]")

        if not args:
            # Show quick status for both
            self._show_auth_overview()

        elif args == 'anthropic' or args == 'claude':
            # Anthropic OAuth flow
            self._auth_anthropic()

        elif args == 'google' or args == 'gemini':
            # Google OAuth flow
            self._auth_google()

        elif args == 'status':
            # Show detailed status
            self._show_auth_status()

        elif args == 'logout':
            # Clear all API keys
            anthropic_key_file = Path.home() / ".node_ai" / "anthropic_api_key"
            gemini_key_file = Path.home() / ".node_ai" / "gemini_api_key"
            if anthropic_key_file.exists():
                anthropic_key_file.unlink()
            if gemini_key_file.exists():
                gemini_key_file.unlink()
            if "ANTHROPIC_API_KEY" in os.environ:
                del os.environ["ANTHROPIC_API_KEY"]
            if "GEMINI_API_KEY" in os.environ:
                del os.environ["GEMINI_API_KEY"]
            self.console.print("[green]✓ All API keys cleared[/green]")
            self.console.print("Use 'auth anthropic' or 'auth google' to re-authenticate.")

        elif args == 'logout anthropic':
            anthropic_key_file = Path.home() / ".node_ai" / "anthropic_api_key"
            if anthropic_key_file.exists():
                anthropic_key_file.unlink()
            if "ANTHROPIC_API_KEY" in os.environ:
                del os.environ["ANTHROPIC_API_KEY"]
            self.console.print("[green]✓ Anthropic API key cleared[/green]")

        elif args == 'logout google':
            gemini_key_file = Path.home() / ".node_ai" / "gemini_api_key"
            if gemini_key_file.exists():
                gemini_key_file.unlink()
            if "GEMINI_API_KEY" in os.environ:
                del os.environ["GEMINI_API_KEY"]
            self.console.print("[green]✓ Google API key cleared[/green]")

        else:
            self.console.print(f"[red]Unknown auth command: {args}[/red]")
            self.console.print("Usage: auth [anthropic|google|status|logout]")

    def _show_auth_overview(self):
        """Show quick authentication overview."""
        self.console.print("\n[bold cyan]Authentication Status[/bold cyan]\n")

        table = Table(show_header=True)
        table.add_column("Provider", style="cyan")
        table.add_column("Status", width=15)
        table.add_column("Models Available")
        table.add_column("Command")

        # Anthropic status - check API key
        anthropic_key_file = Path.home() / ".node_ai" / "anthropic_api_key"
        anthro_auth = anthropic_key_file.exists() or os.environ.get("ANTHROPIC_API_KEY")
        anthro_status = "[green]✓ API Key[/green]" if anthro_auth else "[red]✗ Not configured[/red]"
        anthro_models = "haiku, sonnet, opus" if anthro_auth else "[dim]None[/dim]"
        anthro_cmd = "[dim]auth logout anthropic[/dim]" if anthro_auth else "[cyan]auth anthropic[/cyan]"
        table.add_row("Anthropic", anthro_status, anthro_models, anthro_cmd)

        # Google status - check API key
        gemini_key_file = Path.home() / ".node_ai" / "gemini_api_key"
        google_auth = gemini_key_file.exists() or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        google_status = "[green]✓ API Key[/green]" if google_auth else "[red]✗ Not configured[/red]"
        google_models = "gemini25-flash/pro, gemini3-flash/pro" if google_auth else "[dim]None[/dim]"
        google_cmd = "[dim]auth logout google[/dim]" if google_auth else "[cyan]auth google[/cyan]"
        table.add_row("Google", google_status, google_models, google_cmd)

        self.console.print(table)

        if not anthro_auth and not google_auth:
            self.console.print("\n[yellow]⚠ No authentication configured[/yellow]")
            self.console.print("Run [cyan]auth anthropic[/cyan] for Claude or [cyan]auth google[/cyan] for Gemini")

    def _auth_anthropic(self):
        """Authenticate with Anthropic using API key."""
        from rich.prompt import Prompt

        key_file = Path.home() / ".node_ai" / "anthropic_api_key"
        env_key = os.environ.get("ANTHROPIC_API_KEY")

        self.console.print("\n[bold cyan]Anthropic API Key Authentication[/bold cyan]\n")

        # Check if already have a key
        if env_key:
            self.console.print("[green]✓ Using ANTHROPIC_API_KEY from environment[/green]")
            self.console.print("Models available: haiku, sonnet, opus")
            return True

        if key_file.exists():
            key = key_file.read_text().strip()
            os.environ["ANTHROPIC_API_KEY"] = key
            self.console.print(f"[green]✓ Using API key from {key_file}[/green]")
            self.console.print("Models available: haiku, sonnet, opus")
            # Reinitialize haiku to use the key
            self.haiku._initialized = False
            return True

        # Prompt for key
        self.console.print("[yellow]No API key found.[/yellow]")
        self.console.print("Get one from: [cyan]https://console.anthropic.com[/cyan]\n")
        key = Prompt.ask("Enter your Anthropic API key", password=True)

        if key and key.startswith("sk-ant-"):
            key_file.parent.mkdir(parents=True, exist_ok=True)
            key_file.write_text(key)
            key_file.chmod(0o600)
            os.environ["ANTHROPIC_API_KEY"] = key
            self.console.print("\n[green]✓ API key saved securely[/green]")
            self.console.print("You can now use: chat, ask, codegen, collab")
            # Reinitialize haiku
            self.haiku._initialized = False
            return True
        else:
            self.console.print("[red]Invalid API key format (should start with sk-ant-)[/red]")
            return False

    def _auth_google(self):
        """Authenticate with Google using API key."""
        from rich.prompt import Prompt

        key_file = Path.home() / ".node_ai" / "gemini_api_key"
        env_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")

        self.console.print("\n[bold cyan]Google Gemini API Key Authentication[/bold cyan]\n")

        # Check if already have a key
        if env_key:
            self.console.print("[green]✓ Using GEMINI_API_KEY from environment[/green]")
            self.console.print("Models available: gemini25-flash, gemini25-pro, gemini3-flash, gemini3-pro")
            return True

        if key_file.exists():
            key = key_file.read_text().strip()
            os.environ["GEMINI_API_KEY"] = key
            self.console.print(f"[green]✓ Using API key from {key_file}[/green]")
            self.console.print("Models available: gemini25-flash, gemini25-pro, gemini3-flash, gemini3-pro")
            # Reinitialize gemini to use the key
            if hasattr(self, 'gemini'):
                self.gemini._initialized = False
            return True

        # Prompt for key
        self.console.print("[yellow]No API key found.[/yellow]")
        self.console.print("Get one from: [cyan]https://aistudio.google.com[/cyan]\n")
        key = Prompt.ask("Enter your Gemini API key", password=True)

        if key and key.startswith("AIza"):
            key_file.parent.mkdir(parents=True, exist_ok=True)
            key_file.write_text(key)
            key_file.chmod(0o600)
            os.environ["GEMINI_API_KEY"] = key
            self.console.print("\n[green]✓ API key saved securely[/green]")
            self.console.print("You can now use Gemini in: collab (multi-AI workflows)")
            # Reinitialize gemini
            if hasattr(self, 'gemini'):
                self.gemini._initialized = False
            return True
        else:
            self.console.print("[red]Invalid API key format (should start with AIza)[/red]")
            return False

    def _show_auth_status(self):
        """Show detailed authentication status."""
        self.console.print("\n[bold cyan]Detailed Authentication Status[/bold cyan]\n")

        # Anthropic
        self.console.print("[bold]Anthropic (Claude)[/bold]")
        anthropic_key_file = Path.home() / ".node_ai" / "anthropic_api_key"
        env_anthro = os.environ.get("ANTHROPIC_API_KEY")
        if anthropic_key_file.exists():
            key = anthropic_key_file.read_text().strip()
            masked = "[redacted]"
            self.console.print(f"  Status: [green]API Key Configured[/green]")
            self.console.print(f"  Key: {masked}")
            self.console.print(f"  Source: ~/.node_ai/anthropic_api_key")
            self.console.print(f"  Models: haiku, sonnet, opus")
        elif env_anthro:
            masked = env_anthro[:10] + "..." + env_anthro[-4:] if len(env_anthro) > 20 else "***"
            self.console.print(f"  Status: [green]API Key Configured[/green]")
            self.console.print(f"  Key: {masked}")
            self.console.print(f"  Source: ANTHROPIC_API_KEY environment variable")
            self.console.print(f"  Models: haiku, sonnet, opus")
        else:
            self.console.print(f"  Status: [red]Not Configured[/red]")
            self.console.print(f"  Run: [cyan]auth anthropic[/cyan]")

        self.console.print()

        # Google
        self.console.print("[bold]Google (Gemini)[/bold]")
        gemini_key_file = Path.home() / ".node_ai" / "gemini_api_key"
        env_gemini = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if gemini_key_file.exists():
            key = gemini_key_file.read_text().strip()
            masked = "[redacted]"
            self.console.print(f"  Status: [green]API Key Configured[/green]")
            self.console.print(f"  Key: {masked}")
            self.console.print(f"  Source: ~/.node_ai/gemini_api_key")
            self.console.print(f"  Models: gemini25-flash, gemini25-pro, gemini3-flash, gemini3-pro")
        elif env_gemini:
            masked = env_gemini[:10] + "..." + env_gemini[-4:] if len(env_gemini) > 20 else "***"
            self.console.print(f"  Status: [green]API Key Configured[/green]")
            self.console.print(f"  Key: {masked}")
            self.console.print(f"  Source: GEMINI_API_KEY environment variable")
            self.console.print(f"  Models: gemini25-flash, gemini25-pro, gemini3-flash, gemini3-pro")
        else:
            self.console.print(f"  Status: [red]Not Configured[/red]")
            self.console.print(f"  Run: [cyan]auth google[/cyan]")

        # Current models
        self.console.print(f"\n[dim]Current Claude Model: {self.haiku.MODEL}[/dim]")
        if hasattr(self, 'gemini'):
            self.console.print(f"[dim]Current Gemini Model: {self.gemini.current_model}[/dim]")

    def _reinit_haiku_with_oauth(self):
        """Reinitialize Haiku to use OAuth token."""
        token = self.oauth.get_access_token()
        if token:
            try:
                import anthropic
                self.haiku.client = anthropic.Anthropic(api_key=token)
                self.haiku.api_available = True
                self.haiku._initialized = True
                self.console.print("[green]✓ Claude now using OAuth authentication[/green]")
            except Exception as e:
                self.console.print(f"[red]Failed to initialize Claude with OAuth: {e}[/red]")

    def _reinit_gemini_with_oauth(self):
        """Reinitialize Gemini to use OAuth token."""
        token = self.google_oauth.get_access_token()
        if token:
            try:
                import google.generativeai as genai
                genai.configure(api_key=token)
                self.gemini._initialized = False  # Force re-init
                self.gemini._ensure_initialized()
                self.console.print("[green]✓ Gemini now using OAuth authentication[/green]")
            except Exception as e:
                self.console.print(f"[red]Failed to initialize Gemini with OAuth: {e}[/red]")
