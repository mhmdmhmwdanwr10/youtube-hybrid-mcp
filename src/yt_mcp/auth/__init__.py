"""OAuth2 authentication and scope management (JSON token storage only, zero pickle)."""

from yt_mcp.auth.oauth import AuthenticationError, OAuthManager
from yt_mcp.auth.scopes import CORE_SCOPES, MONETARY_SCOPE, get_scopes_for_profile

__all__ = [
    "CORE_SCOPES",
    "MONETARY_SCOPE",
    "AuthenticationError",
    "OAuthManager",
    "get_scopes_for_profile",
]
