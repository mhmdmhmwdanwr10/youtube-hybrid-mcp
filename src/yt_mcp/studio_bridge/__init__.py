"""Contracts and fallback advisor bridging MCP API tools with YouTube Studio browser skills."""

from yt_mcp.studio_bridge.contracts import StudioAnalyticsSnapshot, StudioHandoffPlan
from yt_mcp.studio_bridge.fallback_advisor import advise_studio_handoff

__all__ = [
    "StudioAnalyticsSnapshot",
    "StudioHandoffPlan",
    "advise_studio_handoff",
]
