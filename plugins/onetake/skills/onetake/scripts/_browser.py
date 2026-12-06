#!/usr/bin/env python3
# onetake · © 2026 Patrick (github.com/feitangyuan) · PolyForm Noncommercial 1.0.0 · lineage otk-7f3e1c
"""_browser.py — launch Chromium through Playwright, falling back to a system Chrome/Edge.

Playwright's own build comes from cdn.playwright.dev (`python -m playwright install chromium`). On a network
where that is blocked — or on a machine where it was never run — a Chrome or Edge that is already installed
renders just as well, so every script launches through here instead of calling p.chromium.launch directly.

  ONETAKE_BROWSER=chrome|msedge|chromium   force one (chromium = the bundled build, no fallback)

The ANGLE backend follows the platform: Metal on macOS, D3D11 on Windows, Vulkan on Linux.
"""
import os
import sys

ANGLE_BACKEND = "metal" if sys.platform == "darwin" else "d3d11" if sys.platform == "win32" else "vulkan"
GPU_ARGS = [f"--use-angle={ANGLE_BACKEND}", "--enable-gpu", "--ignore-gpu-blocklist", "--enable-gpu-rasterization"]

# A missing bundled build is reported this way by Playwright (the headless shell is a separate download).
MISSING = "Executable doesn't exist"


def _channels():
    forced = os.environ.get("ONETAKE_BROWSER", "").strip()
    if forced:
        return [] if forced == "chromium" else [forced]
    return ["chrome", "msedge"] if sys.platform in ("win32", "darwin") else ["chrome"]


async def launch(p, gpu=False, args=None, **kw):
    """async_playwright: `await launch(p, gpu=a.gpu)` in place of `await p.chromium.launch(args=...)`."""
    args = GPU_ARGS if gpu else (args or [])
    try:
        return await p.chromium.launch(args=args, **kw)
    except Exception as e:
        if MISSING not in str(e):
            raise
        last = e
        for ch in _channels():
            try:
                return await p.chromium.launch(args=args, channel=ch, **kw)
            except Exception as e2:
                last = e2
        raise last


def launch_sync(p, gpu=False, args=None, **kw):
    """sync_playwright: `launch_sync(p, gpu=...)` in place of `p.chromium.launch(args=...)`."""
    args = GPU_ARGS if gpu else (args or [])
    try:
        return p.chromium.launch(args=args, **kw)
    except Exception as e:
        if MISSING not in str(e):
            raise
        last = e
        for ch in _channels():
            try:
                return p.chromium.launch(args=args, channel=ch, **kw)
            except Exception as e2:
                last = e2
        raise last
