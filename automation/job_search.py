"""
Builds Naukri search-result URLs directly (verified live: typing into
the homepage search bar and submitting lands on
`https://www.naukri.com/<keywords-slug>-jobs-in-<location-slug>?k=<keywords>&l=<locations>&experience=<n>`,
so we can construct that URL ourselves and skip the search bar entirely
- fewer moving parts than driving the homepage's suggestor inputs, which
also sidesteps a Naukri UI quirk where a search-icon button visually
overlaps the keyword input and intercepts normal clicks) and scrapes job
cards from the results pages.

Site-side sidebar filters (work mode, posted-within) are applied on a
best-effort basis after landing on the results page - if Naukri changes
those selectors, filtering still happens reliably in Python via
`matches_filters` below, so a broken filter control never causes wrong
jobs to slip through.
"""

from __future__ import annotations

import re
from typing import AsyncGenerator
from urllib.parse import urlencode, urljoin

from playwright.async_api import Page

from automation import naukri_selectors as sel
from automation.browser_manager import BrowserManager
from automation.human_behavior import human_delay
from models.filters import JobFilters
from models.job import JobListing
from utils.logger import get_logger

logger = get_logger(__name__)

NAUKRI_HOME = "https://www.naukri.com/"


class JobSearchEngine:
    def __init__(self, page: Page, keywords: str, filters: JobFilters):
        self.page = page
        self.keywords = keywords
        self.filters = filters

    def _build_search_url(self) -> str:
        keyword_slug = re.sub(r"[^a-z0-9]+", "-", self.keywords.lower()).strip("-") or "jobs"
        params = {"k": self.keywords}

        if self.filters.locations:
            location_slug = re.sub(r"[^a-z0-9]+", "-", self.filters.locations[0].lower()).strip("-")
            path = f"{keyword_slug}-jobs-in-{location_slug}"
            params["l"] = ", ".join(self.filters.locations)
        else:
            path = f"{keyword_slug}-jobs"

        if self.filters.experience_min:
            params["experience"] = str(int(self.filters.experience_min))

        return f"{NAUKRI_HOME}{path}?{urlencode(params)}"

    async def run_search(self) -> None:
        url = self._build_search_url()
        await self.page.goto(url, wait_until="domcontentloaded")
        await human_delay(1.5, 3)
        await self._apply_result_page_chips()

    async def _apply_result_page_chips(self) -> None:
        """Best-effort click of the results-page sidebar filters (work
        mode, posted-within). Naukri has no "Easy Apply" filter of any
        kind - whether a job applies directly on Naukri or redirects to
        an external company site can only be determined by opening the
        job and clicking Apply (see application_flow._external_apply_detected),
        which happens unconditionally for every job regardless of this
        filter panel. Failures here are logged and swallowed; Python-side
        filtering in `matches_filters` is the real safety net."""
        if self.filters.remote:
            await self._click_work_mode_checkbox("remote")
        if self.filters.hybrid:
            await self._click_work_mode_checkbox("hybrid")
        if self.filters.work_from_home:
            await self._click_work_mode_checkbox("remote")

        if self.filters.posted_within in sel.FRESHNESS_OPTION_DATA_ID:
            await self._select_freshness(self.filters.posted_within)

    async def _click_work_mode_checkbox(self, mode: str) -> None:
        checkbox_id = sel.WORK_MODE_CHECKBOX_IDS.get(mode)
        if not checkbox_id:
            return
        try:
            checkbox = self.page.locator(f'[id="{checkbox_id}"]')
            if await checkbox.is_checked():
                return
            # Naukri's click handler is bound to the <label for="...">,
            # not the (visually hidden) <input> itself - clicking the
            # input directly leaves the checkbox unchecked.
            await self.page.locator(f'label[for="{checkbox_id}"]').click(timeout=3000)
            await human_delay(0.8, 1.5)
        except Exception:
            logger.debug("Could not click the '%s' work-mode filter; relying on Python-side filtering", mode)

    async def _select_freshness(self, posted_within: str) -> None:
        data_id = sel.FRESHNESS_OPTION_DATA_ID[posted_within]
        try:
            await self.page.locator(sel.FRESHNESS_DROPDOWN_BUTTON).click(timeout=3000)
            await human_delay(0.4, 0.8)
            await self.page.locator(f'a[data-id="{data_id}"]').click(timeout=3000)
            await human_delay(0.8, 1.5)
        except Exception:
            logger.debug("Could not select the '%s' freshness filter; relying on Python-side filtering", posted_within)

    async def scrape_current_page(self) -> list[JobListing]:
        card_selector = await BrowserManager.first_visible(self.page, sel.JOB_CARD, timeout_ms=8000)
        if not card_selector:
            logger.warning("No job cards found on the results page")
            return []

        cards = self.page.locator(card_selector)
        count = await cards.count()
        listings: list[JobListing] = []

        for i in range(count):
            card = cards.nth(i)
            try:
                listing = await self._extract_card(card)
                if listing:
                    listings.append(listing)
            except Exception as exc:
                logger.debug("Skipping unparsable job card #%d: %s", i, exc)

        logger.info("Scraped %d job(s) from current results page", len(listings))
        return listings

    async def _extract_card(self, card) -> JobListing | None:
        title, job_link = await self._text_and_href(card, sel.JOB_TITLE)
        if not title or not job_link:
            return None
        company = await self._first_text(card, sel.JOB_COMPANY)
        location = await self._first_text(card, sel.JOB_LOCATION)
        experience = await self._first_text(card, sel.JOB_EXPERIENCE)
        salary = await self._first_text(card, sel.JOB_SALARY)
        posted_text = await self._first_text(card, sel.JOB_POSTED_TEXT)
        skills = await self._all_texts(card, sel.JOB_SKILLS_TAGS)

        return JobListing(
            title=title.strip(),
            company=(company or "").strip(),
            location=(location or "").strip(),
            experience=(experience or "").strip(),
            salary=(salary or "").strip(),
            job_link=job_link,
            posted_text=(posted_text or "").strip(),
            skills=skills,
        )

    @staticmethod
    async def _first_text(card, selectors: list[str]) -> str | None:
        for selector in selectors:
            try:
                locator = card.locator(selector).first
                if await locator.count():
                    return await locator.inner_text()
            except Exception:
                continue
        return None

    @staticmethod
    async def _text_and_href(card, selectors: list[str]) -> tuple[str | None, str | None]:
        for selector in selectors:
            try:
                locator = card.locator(selector).first
                if await locator.count():
                    text = await locator.inner_text()
                    href = await locator.get_attribute("href")
                    return text, href
            except Exception:
                continue
        return None, None

    @staticmethod
    async def _all_texts(card, selectors: list[str]) -> list[str]:
        for selector in selectors:
            try:
                locator = card.locator(selector)
                n = await locator.count()
                if n:
                    return [await locator.nth(i).inner_text() for i in range(n)]
            except Exception:
                continue
        return []

    async def go_to_next_page(self) -> bool:
        """Navigates directly to the next page's URL (read from the Next
        link's href) rather than clicking it - consistent with how
        search itself works (see _build_search_url): direct navigation
        is simpler and doesn't depend on the click landing correctly."""
        next_selector = await BrowserManager.first_visible(self.page, sel.NEXT_PAGE_BUTTON, timeout_ms=3000)
        if not next_selector:
            return False
        try:
            href = await self.page.locator(next_selector).first.get_attribute("href")
            if not href:
                return False
            next_url = urljoin(self.page.url, href)
            await self.page.goto(next_url, wait_until="domcontentloaded")
            await human_delay(1.5, 3)
            return True
        except Exception:
            return False

    async def search_all_pages(self, max_pages: int = 10) -> AsyncGenerator[JobListing, None]:
        page_num = 1
        while page_num <= max_pages:
            for listing in await self.scrape_current_page():
                yield listing
            if not await self.go_to_next_page():
                break
            page_num += 1

    async def collect_all_jobs(self, max_pages: int = 10, on_progress=None) -> list[JobListing]:
        """Phase 1 of the two-phase run: walk every results page and
        return the complete, de-duplicated job list BEFORE any applying
        starts. Decoupling collection from applying (the old design
        interleaved the two via an async generator) means the batch is
        fixed at collection time - applying can never pull in extra jobs,
        pagination isn't suspended for minutes mid-apply, and the caller
        knows the exact total up front for accurate "X of N" progress.

        Only real search-result cards are scraped (sel.JOB_CARD is the
        `srp-jobtuple-wrapper` search-results tuple), so recommendation /
        "jobs you might be interested in" cards never enter the pool.
        `on_progress(page_num, total_found)` is an optional UI callback."""
        collected: list[JobListing] = []
        seen_links: set[str] = set()
        page_num = 1
        while page_num <= max_pages:
            for listing in await self.scrape_current_page():
                if listing.job_link and listing.job_link not in seen_links:
                    seen_links.add(listing.job_link)
                    collected.append(listing)
            if on_progress:
                on_progress(page_num, len(collected))
            if not await self.go_to_next_page():
                break
            page_num += 1
        return collected


def matches_filters(job: JobListing, filters: JobFilters) -> tuple[bool, str]:
    """Python-side safety net applied to every scraped job regardless of
    whether Naukri's own filter chips took effect. Returns (matches, reason).

    Note: Naukri has no "Easy Apply" indicator on search-result cards, so
    `filters.easy_apply_only` cannot be checked here. It's enforced later,
    unconditionally, in application_flow.py once the job is actually
    opened - see `_external_apply_detected`."""
    if filters.matches_negative_keywords(job.search_text):
        return False, "matched a negative keyword"

    if filters.require_skill_match:
        required_terms = [*filters.keywords, *filters.skills]
        if required_terms:
            haystack = job.search_text.lower()
            if not any(term.lower() in haystack for term in required_terms):
                return False, "did not match any required keyword/skill"

    if filters.locations:
        loc = job.location.lower()
        if not any(city.lower() in loc for city in filters.locations):
            if not (filters.remote or filters.work_from_home):
                return False, "location did not match preferred cities"

    if filters.experience_max and job.experience:
        numbers = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", job.experience)]
        if numbers and min(numbers) > filters.experience_max:
            return False, "requires more experience than configured maximum"

    return True, "ok"
