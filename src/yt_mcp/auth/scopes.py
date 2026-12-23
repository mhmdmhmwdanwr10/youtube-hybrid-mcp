from __future__ import annotations

CORE_SCOPES: list[str] = [
    "https://www.googleapis.com/auth/youtube.force-ssl",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]

MONETARY_SCOPE = "https://www.googleapis.com/auth/yt-analytics-monetary.readonly"


def get_scopes_for_profile(include_monetary: bool = False) -> list[str]:
    scopes = list(CORE_SCOPES)
    if include_monetary:
        scopes.append(MONETARY_SCOPE)
    return scopes
