"""
Owns the Playwright browser lifecycle for a single automation run.

Session persistence:
    We launch a *persistent* browser context whose profile directory
    lives under `data/browser_profile/`. Chromium stores cookies, local
    storage, and session tokens there exactly as it would for a normal
    installed browser. Because the directory lives inside the app's own
    `data/` folder (excluded from version control, never uploaded
    anywhere), this satisfies "store cookies securely / never ask for
    password again unless the session expires" without us having to
    hand-roll cookie encryption. If the session expires, Naukri will
    simply show its normal login page again on the next run and
    `ensure_logged_in` will pause for manual login.

No CAPTCHA/OTP/security-challenge bypass is implemented anywhere in this
module by design - see `is_challenge_present`.
"""

from __future__ import annotations

import asyncio
import socket
from pathlib import Path

from playwright.async_api import BrowserContext, Page, async_playwright

from automation import naukri_selectors as sel
from config.config_manager import config
from utils.logger import get_logger

logger = get_logger(__name__)


class BrowserManager:
    def __init__(self, headless: bool = False):
        self.headless = headless
        self.channel = config.get("browser.channel", "chrome")
        self.default_timeout_ms = config.get("browser.default_timeout_ms", 30000)
        self.navigation_timeout_ms = config.get("browser.navigation_timeout_ms", 45000)
        self.slow_mo_ms = config.get("browser.slow_mo_ms", 0)
        self.user_data_dir: Path = config.resolve_path("app.data_dir") / "browser_profile"
        self.user_data_dir.mkdir(parents=True, exist_ok=True)

        self._playwright = None
        self.context: BrowserContext | None = None
        self._blank_page_claimed = False
        self.cdp_endpoint: str | None = None

    @staticmethod
    def _find_free_port() -> int:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            return s.getsockname()[1]

    async def start(self, enable_cdp: bool = False) -> BrowserContext:
        """`enable_cdp` is only ever True when the Stagehand engine is
        selected (see naukri_bot.py's composition root) - it opens a
        remote-debugging port so the Node sidecar can attach to this
        SAME Chromium instance via CDP (see stagehand_client.py /
        stagehand_sidecar/), rather than launching a second browser.
        Default (False) path is unchanged from before this feature."""
        self._playwright = await async_playwright().start()
        args = ["--disable-blink-features=AutomationControlled"]
        if enable_cdp:
            port = self._find_free_port()
            args.append(f"--remote-debugging-port={port}")
            self.cdp_endpoint = f"http://127.0.0.1:{port}"
        launch_kwargs = dict(
            user_data_dir=str(self.user_data_dir),
            headless=self.headless,
            slow_mo=self.slow_mo_ms,
            viewport={"width": 1366, "height": 768},
            args=args,
        )
        try:
            self.context = await self._playwright.chromium.launch_persistent_context(
                channel=self.channel, **launch_kwargs
            )
        except Exception as exc:
            logger.warning(
                "Could not launch Chrome channel '%s' (%s); falling back to bundled Chromium.",
                self.channel, exc,
            )
            self.context = await self._playwright.chromium.launch_persistent_context(**launch_kwargs)

        self.context.set_default_timeout(self.default_timeout_ms)
        self.context.set_default_navigation_timeout(self.navigation_timeout_ms)
        logger.info("Browser context started (headless=%s)", self.headless)
        return self.context

    async def new_page(self) -> Page:
        """Reuses the persistent context's initial blank tab exactly
        once (tracked with a flag, not by checking url == "about:blank"
        - two calls in quick succession before the first page has
        navigated anywhere would otherwise both see "about:blank" and
        incorrectly hand back the *same* page instead of two distinct
        ones, e.g. naukri_bot.py needs one dedicated tab for search
        results and a separate one for the apply flow)."""
        if not self.context:
            raise RuntimeError("BrowserManager.start() must be called before new_page()")
        if not self._blank_page_claimed:
            pages = self.context.pages
            if pages and pages[0].url == "about:blank":
                self._blank_page_claimed = True
                return pages[0]
        return await self.context.new_page()

    async def stop(self) -> None:
        """Never raises: if the browser/tab connection already dropped
        (e.g. the user closed the Chrome window mid-run - observed live
        to otherwise cascade into a second crash here, right after the
        first one that killed the run), closing an already-dead
        connection raises too. Cleanup should never compound the
        original failure, so each step is independently best-effort."""
        if self.context:
            try:
                await self.context.close()
            except Exception as exc:
                logger.debug("Browser context close failed (likely already closed): %s", exc)
        if self._playwright:
            try:
                await self._playwright.stop()
            except Exception as exc:
                logger.debug("Playwright driver stop failed (likely already disconnected): %s", exc)
        logger.info("Browser context stopped")

    # ------------------------------------------------------------------ #
    # Session / challenge detection
    # ------------------------------------------------------------------ #

    @staticmethod
    async def first_visible(page: Page, selectors: list[str], timeout_ms: int = 3000) -> str | None:
        """Returns the first selector (from a candidate list) that is
        currently visible on the page, or None if none match in time.

        `timeout_ms` is the TOTAL budget across all candidates: every
        selector is polled in a round-robin loop until the deadline.
        (The previous implementation waited the full timeout on each
        selector sequentially, so a miss on an N-selector list cost
        N x timeout - measured as the single largest source of dead
        time per job.)"""
        deadline = asyncio.get_event_loop().time() + (timeout_ms / 1000)
        while True:
            for selector in selectors:
                try:
                    if await page.locator(selector).first.is_visible():
                        return selector
                except Exception:
                    continue
            if asyncio.get_event_loop().time() >= deadline:
                return None
            await asyncio.sleep(0.2)

    async def is_logged_in(self, page: Page) -> bool:
        """Resilient login detection. Positive markers (avatar/profile
        link) are the primary signal. If none match - which has happened
        purely because Naukri changed a tag name, not because the user
        was logged out - fall back to the *absence* of any login control:
        if there's no "Login" link/button on the page, the session is
        authenticated. Only when a login control IS visible do we treat
        it as genuinely logged out."""
        if await self.first_visible(page, sel.LOGGED_IN_MARKERS, timeout_ms=4000):
            return True
        login_control = await self.first_visible(page, sel.LOGGED_OUT_MARKERS, timeout_ms=1500)
        return login_control is None

    async def is_challenge_present(self, page: Page) -> bool:
        match = await self.first_visible(page, sel.CHALLENGE_MARKERS, timeout_ms=1500)
        return match is not None
