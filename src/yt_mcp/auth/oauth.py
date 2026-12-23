from __future__ import annotations

from collections.abc import Callable
from typing import Any
from urllib.parse import parse_qs, urlparse

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

from yt_mcp.auth.scopes import get_scopes_for_profile
from yt_mcp.config.settings import ChannelProfile
from yt_mcp.security.validators import redact_secrets, restrict_file_permissions


class AuthenticationError(RuntimeError):
    """Raised when credentials are missing, expired without refresh, or invalid."""


class OAuthManager:
    """Handles OAuth2 Desktop authorization and JSON token lifecycle (never uses pickle)."""

    def authorize_profile(
        self,
        profile: ChannelProfile,
        *,
        open_browser: bool = True,
        port: int = 0,
    ) -> Credentials:
        if not profile.client_secret_path.exists():
            raise AuthenticationError(
                f"Missing client_secret.json for profile '{profile.slug}' at '{profile.client_secret_path}'."
            )
        scopes = get_scopes_for_profile(profile.include_monetary_scope)
        try:
            flow = InstalledAppFlow.from_client_secrets_file(
                str(profile.client_secret_path),
                scopes=scopes,
            )
            creds = flow.run_local_server(
                host="127.0.0.1",
                port=port,
                open_browser=open_browser,
                prompt="consent",
                access_type="offline",
            )
            self._save_token(profile, creds)
            return creds
        except Exception as exc:
            raise AuthenticationError(
                f"OAuth authorization failed for profile '{profile.slug}': {redact_secrets(str(exc))}"
            ) from exc

    def authorize_profile_headless(
        self,
        profile: ChannelProfile,
        *,
        input_fn: Callable[[str], str] = input,
        redirect_uri: str = "http://127.0.0.1:8080/",
    ) -> Credentials:
        """Manual OAuth2 flow for SSH/WSL/Docker environments without a local browser."""
        if not profile.client_secret_path.exists():
            raise AuthenticationError(
                f"Missing client_secret.json for profile '{profile.slug}' at '{profile.client_secret_path}'."
            )
        scopes = get_scopes_for_profile(profile.include_monetary_scope)
        try:
            flow = InstalledAppFlow.from_client_secrets_file(
                str(profile.client_secret_path),
                scopes=scopes,
                redirect_uri=redirect_uri,
            )
            auth_url, expected_state = flow.authorization_url(prompt="consent", access_type="offline")
            print(f"\nOpen this URL in any browser to authorize '{profile.slug}':\n{auth_url}\n", flush=True)
            pasted = input_fn("Paste the full redirect URL (or authorization code): ").strip()
            if not pasted:
                raise AuthenticationError("No redirect URL or authorization code provided.")
            if pasted.startswith(("http://", "https://")):
                # Extract 'code' instead of forwarding an http:// redirect URI to oauthlib,
                # which otherwise raises InsecureTransportError in loopback headless mode.
                parsed = urlparse(pasted)
                qs = parse_qs(parsed.query)
                if "error" in qs:
                    raise AuthenticationError(f"OAuth authorization rejected: {qs['error'][0]}")
                returned_state = (qs.get("state") or [None])[0]
                if returned_state is not None and expected_state and returned_state != expected_state:
                    raise AuthenticationError("OAuth state mismatch; possible CSRF or stale redirect URL.")
                auth_code = (qs.get("code") or [None])[0]
                if not auth_code:
                    raise AuthenticationError("Redirect URL does not contain an authorization 'code' parameter.")
                flow.fetch_token(code=auth_code)
            else:
                flow.fetch_token(code=pasted)
            creds = flow.credentials
            self._save_token(profile, creds)
            return creds
        except AuthenticationError:
            raise
        except Exception as exc:
            raise AuthenticationError(
                f"Headless OAuth authorization failed for '{profile.slug}': {redact_secrets(str(exc))}"
            ) from exc

    def get_valid_credentials(self, profile: ChannelProfile) -> Credentials:
        if not profile.token_path.exists():
            raise AuthenticationError(
                f"Profile '{profile.slug}' is not authenticated yet. "
                f"Run 'yt-mcp auth --profile {profile.slug}' in a terminal to sign in."
            )

        scopes = get_scopes_for_profile(profile.include_monetary_scope)
        try:
            creds = Credentials.from_authorized_user_file(str(profile.token_path), scopes=scopes)
        except Exception as exc:
            raise AuthenticationError(
                f"Corrupted token.json for '{profile.slug}'. Re-run 'yt-mcp auth --profile {profile.slug}': "
                f"{redact_secrets(str(exc))}"
            ) from exc

        if creds and creds.valid:
            return creds

        if creds and creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
                self._save_token(profile, creds)
                return creds
            except Exception as exc:
                err_text = redact_secrets(str(exc))
                extra_hint = (
                    " (Note: Google Cloud Testing-mode OAuth refresh tokens expire every 7 days or when revoked.)"
                    if "invalid_grant" in err_text
                    else ""
                )
                raise AuthenticationError(
                    f"Failed to refresh token for '{profile.slug}'. "
                    f"Re-run 'yt-mcp auth --profile {profile.slug}': {err_text}{extra_hint}"
                ) from exc

        raise AuthenticationError(
            f"Credentials for '{profile.slug}' are invalid or lack a refresh token. "
            f"Run 'yt-mcp auth --profile {profile.slug}'."
        )

    def build_data_service(self, profile: ChannelProfile) -> Any:
        creds = self.get_valid_credentials(profile)
        return build("youtube", "v3", credentials=creds, cache_discovery=False)

    def build_analytics_service(self, profile: ChannelProfile) -> Any:
        creds = self.get_valid_credentials(profile)
        return build("youtubeAnalytics", "v2", credentials=creds, cache_discovery=False)

    @staticmethod
    def _save_token(profile: ChannelProfile, creds: Credentials) -> None:
        profile.token_path.parent.mkdir(parents=True, exist_ok=True)
        profile.token_path.write_text(creds.to_json(), encoding="utf-8")
        restrict_file_permissions(profile.token_path, is_dir=False)
