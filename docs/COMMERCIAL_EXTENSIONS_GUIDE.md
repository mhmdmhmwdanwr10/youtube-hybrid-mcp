# Commercial Extensions & Paid Script Packs Guide (`yt_mcp.plugins`)

`youtube-hybrid-mcp` uses a **Core + Extensions** architecture:
- **Core (`youtube-hybrid-mcp` on PyPI, MIT):** Multi-user BYOK OAuth, Quota Ledger, Data/Analytics/Transcript clients, FFmpeg media prep, and 16 bundled skills.
- **Commercial Add-ons / Scripts (Paid Packages or Standalone Scripts):** Sold separately on Gumroad, LemonSqueezy, CodeCanyon, or private PyPI indexes without modifying core code.

---

## Option 1: Distributing a Paid Python Wheel (`.whl` via Private Index / Direct ZIP)

In your paid add-on's `pyproject.toml`, register the `yt_mcp.plugins` entry point:

```toml
[project]
name = "yt-mcp-pro-pack"
version = "1.0.0"
dependencies = ["youtube-hybrid-mcp>=0.5.0"]

[project.entry-points."yt_mcp.plugins"]
pro_pack = "yt_mcp_pro_pack:register_plugin"
```

Implement `register_plugin(mcp, ctx, *, read_only: bool = False)`:

```python
from yt_mcp.server.context import READ_ONLY_ANNOTATIONS, WRITE_NON_IDEMPOTENT_ANNOTATIONS, json_ok, run_safe

def register_plugin(mcp, ctx, *, read_only: bool = False):
    # Verify customer license key cleanly from env var (fail closed if invalid)
    # e.g., verify HMAC / Ed25519 offline license signature before registering premium tools.

    @mcp.tool(
        name="pro_thumbnail_audit",
        description="[PRO] Advanced competitor thumbnail audit.",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def pro_thumbnail_audit(video_id: str, channel: str | None = None) -> str:
        return run_safe(lambda: json_ok({"video_id": video_id, "tier": "pro"}))

    if not read_only:
        @mcp.tool(
            name="pro_batch_localize",
            description="[PRO] Auto-translate video metadata into 10 languages.",
            annotations=WRITE_NON_IDEMPOTENT_ANNOTATIONS,
        )
        def pro_batch_localize(video_id: str) -> str:
            return run_safe(lambda: json_ok({"video_id": video_id, "status": "ok"}))

    return {"version": "1.0.0", "commercial": True}
```

Buyers simply install your `.whl` into the same Python environment (`pip install yt_mcp_pro_pack-1.0.0-py3-none-any.whl`) and `youtube-hybrid-mcp` automatically discovers it.

---

## Option 2: Standalone Paid `.py` Scripts (CodeCanyon / Script Marketplaces)

For marketplaces where buyers download a `.zip` script folder instead of installing wheels:
1. Ship one or more `.py` files exposing `register_plugin(mcp, ctx, *, read_only=False)`.
2. Buyers configure their MCP client environment variables (explicit opt-in required for security):
   ```env
   YOUTUBE_MCP_ENABLE_LOCAL_PLUGINS=1
   YOUTUBE_MCP_PLUGINS_DIR=/path/to/bought-scripts
   ```
3. Verify loaded plugins at runtime by calling the built-in read-only MCP tool `list_installed_plugins`.

---

## Publishing Core (`youtube-hybrid-mcp`) to PyPI

```bash
# 1. Build source distribution & universal wheel cleanly
python -m build

# 2. Verify metadata, README rendering, and SPDX license
twine check dist/*

# 3. Upload using your PyPI API token (username: __token__, password: pypi-...)
twine upload dist/*
```

Alternatively, push a Git tag `v0.5.0` to GitHub after configuring **Trusted Publishing** on PyPI for `.github/workflows/publish.yml`.
