"""
Ensures Playwright's Chromium browser is available before automation
starts.

The client's installers do NOT bundle Chromium (kept small, ~150 MB
saved per OS); it downloads once, on first use, into Playwright's own
per-user cache directory - already OS-appropriate and separate from our
own app data dir (~/.cache/ms-playwright on Linux, ~/Library/Caches/
ms-playwright on macOS, %LOCALAPPDATA%\\ms-playwright on Windows -
handled entirely by Playwright itself; nothing to configure here).

Frozen-app subtlety: in a PyInstaller build, `sys.executable` IS the
packaged app, not a real Python interpreter, so shelling out to
`sys.executable -m playwright install chromium` would just relaunch our
own GUI with unrecognized argv instead of running Playwright's CLI. The
correct approach (and the one Playwright's own docs point to for
packaged apps) is calling `playwright.__main__.main()` directly in
this process: it doesn't spawn a new *Python* process - it shells out to
the small OS-native driver executable bundled inside the `playwright`
package itself (installed by `pip install playwright`, and picked up by
collect_data_files("playwright") in job_hunter.spec), which is a real,
independent binary capable of downloading and unpacking Chromium
regardless of whether our own process is frozen.
"""

from __future__ import annotations

import sys

from utils.logger import get_logger

logger = get_logger(__name__)


def is_chromium_installed() -> bool:
    """Best-effort check without launching a browser: ask Playwright's
    driver where it would launch Chromium from, and see if that file
    already exists on disk."""
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            path = p.chromium.executable_path
            from pathlib import Path

            return bool(path) and Path(path).exists()
    except Exception as exc:
        logger.debug("Chromium install check failed (assuming not installed): %s", exc)
        return False


def install_chromium(on_progress=None) -> tuple[bool, str]:
    """Blocking - call from a background thread, not the GUI thread.
    Returns (success, message). Never raises: any failure is reported
    back as a message so the caller can show it and offer a retry."""
    if on_progress:
        on_progress("Downloading browser components (one-time, ~150 MB)...")

    old_argv = sys.argv
    try:
        sys.argv = ["playwright", "install", "chromium"]
        from playwright.__main__ import main as playwright_cli_main

        playwright_cli_main()
    except SystemExit as exc:
        code = exc.code
        if code not in (0, None):
            logger.error("playwright install chromium exited with code %s", code)
            return False, "Browser download failed. Check your internet connection and try again."
    except Exception as exc:
        logger.exception("Chromium download failed")
        return False, f"Browser download failed: {exc}"
    finally:
        sys.argv = old_argv

    logger.info("Chromium installed successfully")
    return True, "Browser components are ready."
