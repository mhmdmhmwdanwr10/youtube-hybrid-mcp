from __future__ import annotations

import importlib.util
import logging
from collections.abc import Callable
from importlib.metadata import entry_points
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer
from pydantic import BaseModel, Field

from yt_mcp.security.validators import redact_secrets
from yt_mcp.server.context import READ_ONLY_ANNOTATIONS, ServerContext, json_ok, run_safe

logger = logging.getLogger(__name__)

PLUGIN_ENTRYPOINT_GROUP = "yt_mcp.plugins"


class PluginDescriptor(BaseModel):
    name: str
    version: str = "unknown"
    source: str
    commercial: bool = False
    tools_added: list[str] = Field(default_factory=list)
    status: str = "loaded"
    error: str | None = None


def _snapshot_tool_names(mcp: MCPServer) -> set[str]:
    manager = getattr(mcp, "_tool_manager", None)
    if manager is not None and hasattr(manager, "list_tools"):
        return {t.name for t in manager.list_tools()}
    return set()


def _invoke_plugin_hook(
    *,
    name: str,
    source: str,
    hook: Callable[..., Any],
    mcp: MCPServer,
    ctx: ServerContext,
    read_only: bool,
) -> PluginDescriptor:
    before = _snapshot_tool_names(mcp)
    try:
        meta = hook(mcp, ctx, read_only=read_only)
    except Exception as exc:
        safe_err = redact_secrets(str(exc))
        logger.warning("Plugin '%s' (%s) failed to load: %s", name, source, safe_err)
        return PluginDescriptor(
            name=name,
            source=source,
            status="error",
            error=safe_err,
        )

    after = _snapshot_tool_names(mcp)
    added = sorted(after - before)
    meta_dict = meta if isinstance(meta, dict) else {}
    return PluginDescriptor(
        name=str(meta_dict.get("name") or name),
        version=str(meta_dict.get("version") or "unknown"),
        source=source,
        commercial=bool(meta_dict.get("commercial", False)),
        tools_added=added,
        status="loaded",
    )


def _load_local_script_plugins(
    mcp: MCPServer,
    ctx: ServerContext,
    *,
    read_only: bool,
) -> list[PluginDescriptor]:
    plugins_dir = ctx.settings.plugins_dir
    if not ctx.settings.enable_local_plugins or plugins_dir is None:
        return []
    resolved_dir = Path(plugins_dir).expanduser().resolve()
    if not resolved_dir.exists() or not resolved_dir.is_dir():
        return [
            PluginDescriptor(
                name="local_plugins_dir",
                source=str(resolved_dir),
                status="error",
                error=f"Configured YOUTUBE_MCP_PLUGINS_DIR does not exist: '{resolved_dir}'.",
            )
        ]

    loaded: list[PluginDescriptor] = []
    for py_file in sorted(resolved_dir.glob("*.py")):
        if py_file.name.startswith("_"):
            continue
        mod_name = f"yt_mcp_local_plugin_{py_file.stem}"
        try:
            spec = importlib.util.spec_from_file_location(mod_name, str(py_file))
            if spec is None or spec.loader is None:
                raise ImportError(f"Could not create module spec for '{py_file.name}'.")
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            hook = getattr(mod, "register_plugin", None)
            if not callable(hook):
                raise AttributeError(f"'{py_file.name}' must define callable register_plugin(mcp, ctx, *, read_only).")
            loaded.append(
                _invoke_plugin_hook(
                    name=py_file.stem,
                    source=f"local:{py_file.name}",
                    hook=hook,
                    mcp=mcp,
                    ctx=ctx,
                    read_only=read_only,
                )
            )
        except Exception as exc:
            safe_err = redact_secrets(str(exc))
            logger.warning("Local plugin script '%s' failed: %s", py_file.name, safe_err)
            loaded.append(
                PluginDescriptor(
                    name=py_file.stem,
                    source=f"local:{py_file.name}",
                    status="error",
                    error=safe_err,
                )
            )
    return loaded


def load_plugins(
    mcp: MCPServer,
    ctx: ServerContext,
    *,
    read_only: bool = False,
) -> list[PluginDescriptor]:
    """Discover and register installed entrypoint extensions and opt-in local script packs."""
    descriptors: list[PluginDescriptor] = []

    try:
        eps = list(entry_points(group=PLUGIN_ENTRYPOINT_GROUP))
    except Exception as exc:
        logger.warning("Failed enumerating '%s' entry points: %s", PLUGIN_ENTRYPOINT_GROUP, redact_secrets(str(exc)))
        eps = []

    for ep in eps:
        try:
            hook = ep.load()
        except Exception as exc:
            safe_err = redact_secrets(str(exc))
            descriptors.append(
                PluginDescriptor(name=ep.name, source="entrypoint", status="error", error=safe_err)
            )
            continue
        descriptors.append(
            _invoke_plugin_hook(
                name=ep.name,
                source="entrypoint",
                hook=hook,
                mcp=mcp,
                ctx=ctx,
                read_only=read_only,
            )
        )

    descriptors.extend(_load_local_script_plugins(mcp, ctx, read_only=read_only))

    @mcp.tool(
        name="list_installed_plugins",
        description="List installed free or commercial extensions (entry points and opt-in script packs) loaded into youtube-hybrid-mcp.",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def list_installed_plugins() -> str:
        return run_safe(
            lambda: json_ok(
                {
                    "entrypoint_group": PLUGIN_ENTRYPOINT_GROUP,
                    "local_plugins_enabled": ctx.settings.enable_local_plugins,
                    "plugins": [d.model_dump() for d in descriptors],
                }
            )
        )

    return descriptors
