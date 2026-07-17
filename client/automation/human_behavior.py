"""
Human-like interaction helpers layered on top of Playwright's async API.

These exist purely to make automated browsing look and feel like a real
user session (randomized pacing, incremental scrolling, small mouse
movements) - they are NOT intended to defeat bot detection, CAPTCHAs, or
rate limiting. If Naukri challenges the session, the bot must stop and
hand control back to the user (see browser_manager.wait_for_manual_step).
"""

from __future__ import annotations

import asyncio
import random

from playwright.async_api import Page

from utils.logger import get_logger

logger = get_logger(__name__)


async def human_delay(min_seconds: float, max_seconds: float, randomize: bool = True) -> None:
    """Awaits a delay between actions. When `randomize` is False, uses the
    midpoint of the range for a predictable (but still non-zero) pause."""
    if max_seconds < min_seconds:
        min_seconds, max_seconds = max_seconds, min_seconds
    delay = random.uniform(min_seconds, max_seconds) if randomize else (min_seconds + max_seconds) / 2
    await asyncio.sleep(max(delay, 0.2))


async def human_scroll(page: Page, total_steps: int = None) -> None:
    """Scrolls the page down in small, randomized increments rather than
    jumping straight to the bottom, mimicking a person reading a page.

    This is purely cosmetic pacing, not essential to the apply flow, so
    a dropped browser/tab connection mid-scroll (observed live: "Mouse
    .wheel: Connection closed while reading from the driver" when the
    Chrome window was closed during a run) just ends the scroll early
    instead of raising - see apply_human_pacing for why this matters."""
    steps = total_steps or random.randint(4, 9)
    for _ in range(steps):
        distance = random.randint(200, 650)
        try:
            await page.mouse.wheel(0, distance)
        except Exception as exc:
            logger.debug("Stopping human-scroll early due to page/browser error: %s", exc)
            return
        await asyncio.sleep(random.uniform(0.15, 0.6))


async def human_mouse_move(page: Page, moves: int = None) -> None:
    """Performs a handful of small, randomized mouse movements across the
    current viewport."""
    try:
        viewport = page.viewport_size or {"width": 1280, "height": 800}
    except Exception:
        viewport = {"width": 1280, "height": 800}

    count = moves or random.randint(2, 5)
    for _ in range(count):
        x = random.randint(50, max(51, viewport["width"] - 50))
        y = random.randint(50, max(51, viewport["height"] - 50))
        try:
            await page.mouse.move(x, y, steps=random.randint(5, 20))
        except Exception:
            break
        await asyncio.sleep(random.uniform(0.1, 0.35))


async def human_type(page: Page, selector: str, text: str, clear_first: bool = True) -> None:
    """Types text character-by-character with small randomized delays
    instead of filling the field instantly.

    Uses a forced click: Naukri's homepage search bar overlays a search
    icon/button across the keyword and location inputs, which fails
    Playwright's normal "receives pointer events" actionability check
    even though the input underneath is perfectly clickable/typeable.
    """
    locator = page.locator(selector).first
    await locator.click(force=True)
    if clear_first:
        await locator.fill("")
    for char in text:
        await locator.type(char, delay=random.uniform(30, 110))


async def apply_human_pacing(page: Page, scroll_like_human: bool, random_mouse_movement: bool) -> None:
    """Convenience wrapper combining scroll + mouse movement, gated by the
    user's Automation tab toggles. Never raises: this is cosmetic pacing
    only, so a page/browser hiccup here should never fail the job that
    called it (see application_flow.apply_to_job, which relies on that)."""
    try:
        if scroll_like_human:
            await human_scroll(page)
        if random_mouse_movement:
            await human_mouse_move(page)
    except Exception as exc:
        logger.debug("Skipping human pacing for this page due to error: %s", exc)
