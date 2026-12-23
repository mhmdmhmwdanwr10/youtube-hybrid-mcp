from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import socket
import subprocess
import sys
from pathlib import Path

from yt_mcp.auth.oauth import OAuthManager
from yt_mcp.browser.studio_controller import _is_cdp_port_open, write_studio_cdp_state
from yt_mcp.clients.youtube_data import _execute_with_retry
from yt_mcp.config.profiles import ProfileManager
from yt_mcp.config.settings import Settings
from yt_mcp.quota.ledger import QuotaLedger
from yt_mcp.security.validators import redact_secrets
from yt_mcp.server.app import run_http, run_stdio
from yt_mcp.studio_bridge.skill_tools import get_skills_root


def find_chrome_executable() -> str | None:
    """Locate Google Chrome executable across Windows, macOS, and Linux."""
    for candidate in ("chrome", "google-chrome", "google-chrome-stable", "chromium", "msedge"):
        found = shutil.which(candidate)
        if found:
            return found
    if os.name == "nt":
        win_paths = [
            Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Google" / "Chrome" / "Application" / "chrome.exe",
            Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Google" / "Chrome" / "Application" / "chrome.exe",
            Path(os.environ.get("LOCALAPPDATA", "")) / "Google" / "Chrome" / "Application" / "chrome.exe",
        ]
        for p in win_paths:
            if p.exists():
                return str(p)
    return None


def build_studio_chrome_command(
    *,
    port: int = 9222,
    settings: Settings | None = None,
    url: str = "https://studio.youtube.com",
) -> list[str]:
    """Build Chrome launch args using the isolated Creator profile & fixed CDP port (no personal Chrome nag prompts)."""
    cfg = settings or Settings.from_env()
    profile_dir = (cfg.home_dir / "chrome-profile").resolve()
    exe = find_chrome_executable() or "chrome"
    return [
        exe,
        f"--remote-debugging-port={int(port)}",
        f"--user-data-dir={profile_dir}",
        "--no-first-run",
        "--no-default-browser-check",
        url,
    ]


def _is_tcp_port_busy(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", int(port)), timeout=0.25):
            return True
    except OSError:
        return False


def pick_studio_cdp_port(preferred_port: int = 9222) -> int:
    """Choose preferred_port if free or already running CDP, else pick next available port."""
    candidates = [int(preferred_port)]
    for candidate in range(9223, 9231):
        if candidate not in candidates:
            candidates.append(candidate)
    for port in candidates:
        if _is_cdp_port_open(port) or not _is_tcp_port_busy(port):
            return port
    return int(preferred_port)


def launch_studio_chrome(*, settings: Settings, port: int = 9222) -> int:
    """Launch isolated Creator Chrome on an available CDP port and record studio-cdp.json."""
    chosen_port = pick_studio_cdp_port(port)
    profile_dir = (settings.home_dir / "chrome-profile").resolve()
    profile_dir.mkdir(parents=True, exist_ok=True)
    if not _is_cdp_port_open(chosen_port):
        cmd = build_studio_chrome_command(port=chosen_port, settings=settings)
        if cmd[0] == "chrome" and find_chrome_executable() is None:
            raise FileNotFoundError("Google Chrome binary not found on PATH.")
        subprocess.Popen(cmd, start_new_session=True)
    write_studio_cdp_state(settings.home_dir, chosen_port)
    return chosen_port


def _cmd_studio_chrome(args: argparse.Namespace) -> int:
    settings = Settings.from_env()
    try:
        chosen_port = launch_studio_chrome(settings=settings, port=args.port)
    except FileNotFoundError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1
    profile_dir = (settings.home_dir / "chrome-profile").resolve()
    print(f"[OK] Dedicated Creator Chrome ready on port {chosen_port} with profile: {profile_dir}")
    print(f"Saved CDP port to: {settings.home_dir / 'studio-cdp.json'}")
    print(f"Connect chrome-devtools-mcp with: --browserUrl http://127.0.0.1:{chosen_port}")
    return 0


def build_client_snippets(
    *,
    command: str = "uvx",
    args: list[str] | None = None,
    http_url: str = "http://127.0.0.1:8000/mcp",
) -> dict[str, str]:
    cmd_args = args if args is not None else ["youtube-hybrid-mcp"]

    mcp_json = json.dumps(
        {
            "mcpServers": {
                "youtube-hybrid": {
                    "command": command,
                    "args": cmd_args,
                }
            }
        },
        indent=2,
    )

    chrome_profile = str((Settings.from_env().home_dir / "chrome-profile").resolve())
    browser_mcp_json = json.dumps(
        {
            "mcpServers": {
                "youtube-hybrid": {
                    "command": command,
                    "args": cmd_args,
                },
                "chrome-devtools": {
                    "command": "npx",
                    "args": ["-y", "chrome-devtools-mcp@latest", f"--user-data-dir={chrome_profile}"],
                },
            }
        },
        indent=2,
    )

    codex_toml = (
        "[mcp_servers.youtube-hybrid]\n"
        f'command = "{command}"\n'
        f"args = {json.dumps(cmd_args)}\n"
    )

    langchain_langgraph = (
        "from langchain_mcp_adapters.client import MultiServerMCPClient\n\n"
        "client = MultiServerMCPClient({\n"
        '    "youtube_hybrid": {\n'
        '        "transport": "stdio",\n'
        f'        "command": "{command}",\n'
        f"        \"args\": {json.dumps(cmd_args)},\n"
        "    }\n"
        "})\n"
        "# tools = await client.get_tools()  # Ready for LangGraph create_react_agent\n"
    )

    crewai = (
        "from crewai_tools import MCPServerAdapter\n"
        "from mcp import StdioServerParameters\n\n"
        "server_params = StdioServerParameters(\n"
        f'    command="{command}",\n'
        f"    args={json.dumps(cmd_args)},\n"
        ")\n"
        "with MCPServerAdapter(server_params) as youtube_tools:\n"
        "    # Pass youtube_tools to your CrewAI Agent\n"
        "    pass\n"
    )

    return {
        "mcp_json": mcp_json,
        "browser_mcp_json": browser_mcp_json,
        "codex_toml": codex_toml,
        "langchain_langgraph": langchain_langgraph,
        "crewai": crewai,
        "streamable_http_url": http_url,
    }


def _cmd_init(args: argparse.Namespace) -> int:
    settings = Settings.from_env()
    pm = ProfileManager(settings.home_dir)
    lang = args.lang

    was_interactive = not (args.slug and args.name and args.secret)
    slug = args.slug
    display_name = args.name
    secret_raw = args.secret
    aliases_raw = args.aliases

    if not slug:
        prompt = "اختر اسماً مختصراً للقناة (مثل main_ch): " if lang == "ar" else "Channel slug (e.g. main_ch): "
        slug = input(prompt).strip()
    if not display_name:
        prompt = "اسم القناة للعرض: " if lang == "ar" else "Channel display name: "
        display_name = input(prompt).strip() or slug
    if not secret_raw:
        prompt = (
            "مسار ملف client_secret.json (من Google Cloud Console): "
            if lang == "ar"
            else "Path to Google Cloud client_secret.json: "
        )
        secret_raw = input(prompt).strip().strip('"')

    aliases = [a.strip() for a in (aliases_raw or "").split(",") if a.strip()]
    profile = pm.add_profile(
        slug=slug,
        display_name=display_name,
        client_secret_src=Path(secret_raw),
        aliases=aliases,
        include_monetary_scope=bool(args.monetary),
    )

    if not args.skip_auth:
        oauth = OAuthManager()
        if not args.use_existing_token:
            if args.headless:
                oauth.authorize_profile_headless(profile)
            else:
                oauth.authorize_profile(profile, open_browser=True)
        try:
            svc = oauth.build_data_service(profile)
            res = _execute_with_retry(lambda: svc.channels().list(part="snippet", mine=True).execute())
            items = res.get("items", [])
            if items:
                ch_id = items[0]["id"]
                ch_title = items[0]["snippet"]["title"]
                profile = pm.update_profile_channel_info(profile.slug, ch_id, ch_title)
        except Exception as exc:
            print(f"[WARN] Could not fetch channel metadata yet: {redact_secrets(str(exc))}")

    snippets = build_client_snippets()
    if lang == "ar":
        print(f"\n✅ تم إعداد القناة '{profile.display_name}' [{profile.slug}] بنجاح في {settings.home_dir}")
    else:
        print(f"\n[OK] Configured channel '{profile.display_name}' [{profile.slug}] under {settings.home_dir}")

    should_setup_chrome = False
    if not args.headless and not getattr(args, "skip_chrome", False):
        if getattr(args, "setup_chrome", False):
            should_setup_chrome = True
        elif was_interactive and not args.skip_auth:
            prompt = (
                "فتح نافذة Chrome الآن لتسجيل الدخول في الاستوديو مرة واحدة؟ [Y/n]: "
                if lang == "ar"
                else "Open Creator Chrome now for 1-time Studio sign-in? [Y/n]: "
            )
            ans = input(prompt).strip().lower()
            should_setup_chrome = ans in {"", "y", "yes", "نعم"}

    if should_setup_chrome:
        try:
            chosen_port = launch_studio_chrome(
                settings=settings,
                port=int(getattr(args, "chrome_port", 9222)),
            )
            if lang == "ar":
                print(f"[OK] تم تشغيل Chrome الكريتور على المنفذ {chosen_port} — سجّل الدخول بحساب القناة مرة واحدة فقط.")
            else:
                print(f"[OK] Creator Chrome ready on CDP port {chosen_port} — sign in once to persist Studio session.")
        except Exception as exc:
            print(f"[WARN] Could not launch Creator Chrome: {redact_secrets(str(exc))}")

    if lang == "ar":
        print("\n--- إعداد Antigravity / Claude Desktop / Cursor (JSON) ---")
    else:
        print("\n--- Antigravity / Claude Desktop / Cursor (mcpServers JSON) ---")
    print(snippets["mcp_json"])
    print("\n--- Optional Browser Pairing (Chrome DevTools MCP - Isolated Creator Profile) ---")
    print(snippets["browser_mcp_json"])
    print("\n--- OpenAI Codex (~/.codex/config.toml) ---")
    print(snippets["codex_toml"])
    print("\n--- LangChain / LangGraph ---")
    print(snippets["langchain_langgraph"])
    print("\n--- CrewAI ---")
    print(snippets["crewai"])
    return 0


def _cmd_auth(args: argparse.Namespace) -> int:
    settings = Settings.from_env()
    pm = ProfileManager(settings.home_dir)
    profile = pm.resolve(args.profile)
    oauth = OAuthManager()
    if args.headless:
        oauth.authorize_profile_headless(profile)
    else:
        oauth.authorize_profile(profile, open_browser=True)
    svc = oauth.build_data_service(profile)
    res = _execute_with_retry(lambda: svc.channels().list(part="snippet", mine=True).execute())
    items = res.get("items", [])
    if items:
        pm.update_profile_channel_info(profile.slug, items[0]["id"], items[0]["snippet"]["title"])
        print(f"[OK] Authenticated '{items[0]['snippet']['title']}' ({items[0]['id']}) -> {profile.slug}")
    else:
        print(f"[OK] Token saved for profile '{profile.slug}'.")
    return 0


def _cmd_quota(args: argparse.Namespace) -> int:
    settings = Settings.from_env()
    pm = ProfileManager(settings.home_dir)
    profile = pm.resolve(args.profile)
    ledger = QuotaLedger(
        settings.home_dir / "state.sqlite",
        daily_limit=settings.daily_quota_limit,
        fallback_threshold=settings.fallback_threshold,
    )
    status = ledger.get_status(profile.client_id_hash or profile.slug)
    print(json.dumps({"profile": profile.slug, **status}, indent=2, ensure_ascii=False))
    return 0


def _cmd_doctor(_args: argparse.Namespace) -> int:
    settings = Settings.from_env()
    pm = ProfileManager(settings.home_dir)
    profiles = pm.list_profiles()
    try:
        skills_ok = get_skills_root().exists()
    except FileNotFoundError:
        skills_ok = False

    profile_reports = []
    for p in profiles:
        has_analytics_scope = False
        if p.token_path.exists():
            try:
                tok_data = json.loads(p.token_path.read_text(encoding="utf-8"))
                scopes = tok_data.get("scopes") or []
                has_analytics_scope = any("yt-analytics" in str(s) for s in scopes)
            except Exception:
                has_analytics_scope = False
        profile_reports.append(
            {
                "slug": p.slug,
                "display_name": p.display_name,
                "channel_id": p.channel_id,
                "has_client_secret": p.client_secret_path.exists(),
                "has_token_json": p.token_path.exists(),
                "has_analytics_scope": has_analytics_scope,
            }
        )

    report = {
        "home_dir": str(settings.home_dir),
        "allowed_media_dir": str(settings.allowed_media_dir) if settings.allowed_media_dir else None,
        "allowed_media_dir_configured": bool(settings.allowed_media_dir),
        "skills_available": skills_ok,
        "ffmpeg_available": bool(shutil.which("ffmpeg")),
        "yt_dlp_available": importlib.util.find_spec("yt_dlp") is not None,
        "active_profile": pm.get_active_slug(),
        "profiles": profile_reports,
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(
        prog="yt-mcp",
        description="YouTube Hybrid MCP Server CLI (Multi-User BYOK + Studio Skills)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Interactive setup wizard & client snippet generator")
    p_init.add_argument("--slug", default=None)
    p_init.add_argument("--name", default=None)
    p_init.add_argument("--secret", default=None)
    p_init.add_argument("--aliases", default="")
    p_init.add_argument("--monetary", action="store_true")
    p_init.add_argument("--headless", action="store_true")
    p_init.add_argument("--skip-auth", action="store_true")
    p_init.add_argument("--use-existing-token", action="store_true")
    p_init.add_argument("--setup-chrome", action="store_true", help="Launch Creator Chrome right away for 1-time Studio sign-in")
    p_init.add_argument("--skip-chrome", action="store_true", help="Skip Creator Chrome prompt during interactive init")
    p_init.add_argument("--chrome-port", type=int, default=9222)
    p_init.add_argument("--lang", choices=["en", "ar"], default="en")

    p_serve = sub.add_parser("serve", help="Start the MCP server")
    p_serve.add_argument("--transport", choices=["stdio", "streamable-http"], default="stdio")
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8000)
    p_serve.add_argument("--token", default=None)
    p_serve.add_argument("--token-file", default=None)
    p_serve.add_argument("--allow-remote", action="store_true")
    p_serve.add_argument(
        "--allow-extension-origin",
        action="append",
        default=[],
        help="Allow a chrome-extension://<ID> origin in streamable-http mode (repeatable)",
    )
    p_serve.add_argument("--read-only", action="store_true", help="Expose only read-only tools")
    p_serve.add_argument("--toolsets", default=None, help="Comma-separated toolsets to load")

    p_auth = sub.add_parser("auth", help="Authenticate or refresh OAuth token for a profile")
    p_auth.add_argument("--profile", default=None)
    p_auth.add_argument("--headless", action="store_true")

    p_quota = sub.add_parser("quota", help="Show daily YouTube Data API quota usage")
    p_quota.add_argument("--profile", default=None)

    sub.add_parser("doctor", help="Inspect environment, tools, and channel profiles")

    p_skills = sub.add_parser("install-skills", help="Install bundled skills into Claude/Cursor/Codex/Antigravity or custom folder")
    p_skills.add_argument("--target", choices=["claude", "cursor", "codex", "antigravity", "custom"], default="claude")
    p_skills.add_argument("--dest", default=None)

    p_chrome = sub.add_parser("studio-chrome", help="Launch dedicated Creator Chrome profile with remote debugging (eliminates Yes/No prompts)")
    p_chrome.add_argument("--port", type=int, default=9222)

    args = parser.parse_args(argv)
    if args.command == "init":
        return _cmd_init(args)
    if args.command == "serve":
        parsed_toolsets = [t.strip() for t in args.toolsets.split(",") if t.strip()] if args.toolsets else None
        if args.transport == "streamable-http":
            run_http(
                host=args.host,
                port=args.port,
                bearer_token=args.token,
                token_file=Path(args.token_file) if args.token_file else None,
                allow_remote=args.allow_remote,
                allowed_extension_origins=args.allow_extension_origin,
                read_only=bool(args.read_only),
                toolsets=parsed_toolsets,
            )
            return 0
        run_stdio(read_only=bool(args.read_only), toolsets=parsed_toolsets)
        return 0
    if args.command == "auth":
        return _cmd_auth(args)
    if args.command == "quota":
        return _cmd_quota(args)
    if args.command == "doctor":
        return _cmd_doctor(args)
    if args.command == "install-skills":
        return _cmd_install_skills(args)
    if args.command == "studio-chrome":
        return _cmd_studio_chrome(args)
    return 1


def _cmd_install_skills(args: argparse.Namespace) -> int:
    src_root = get_skills_root()
    if args.target == "custom":
        if not args.dest:
            print("[ERROR] --dest is required when --target=custom", file=sys.stderr)
            return 2
        dest_root = Path(args.dest).expanduser().resolve()
    elif args.target == "claude":
        dest_root = Path.home() / ".claude" / "skills"
    elif args.target == "codex":
        dest_root = Path.home() / ".codex" / "skills"
    elif args.target == "cursor":
        dest_root = Path.cwd() / ".cursor" / "skills"
    else:
        dest_root = Path.cwd() / ".agents" / "skills"

    dest_root.mkdir(parents=True, exist_ok=True)
    installed: list[str] = []
    for item in sorted(src_root.iterdir()):
        if item.is_dir() and (item / "SKILL.md").exists():
            target_dir = dest_root / item.name
            shutil.copytree(item, target_dir, dirs_exist_ok=True)
            installed.append(item.name)
    print(f"[OK] Installed {len(installed)} skills to '{dest_root}': {', '.join(installed)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
