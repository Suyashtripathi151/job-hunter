"""
Drives the actual "click Apply -> answer questions -> upload resume ->
submit" flow for a single job, and records the outcome to SQLite.

Design notes:
- Every job is checked against the local `applied_jobs` table *before*
  touching the browser, so duplicates are skipped without even opening
  the listing.
- The Easy Apply chatbot Naukri shows for many jobs is handled as a
  bounded loop (MAX_CHATBOT_TURNS) so a markup change or unexpected
  question flow can never hang the automation forever.
- We never attempt to fill in a CAPTCHA/OTP challenge - if one appears
  mid-flow we abort this job as FAILED and let the caller decide
  whether to pause the whole run for manual intervention.
- External ("Apply on company site") jobs are detected by watching for
  a *new browser tab* opening when Apply is clicked - verified live to
  be the real mechanism Naukri uses, not a guessed warning banner (see
  `_click_apply_and_detect_external`). A job that redirects externally
  is always skipped, regardless of the Easy Apply Only filter setting -
  this bot only ever completes applications on-platform.

Verified live against 4 real job listings (see automation/naukri_selectors.py
for exactly what was confirmed): the Apply button and the chatbot's
question/input/send markup. NOT verified live, to avoid risking a real
submission: the final "Submit Application" control and the post-submit
success banner. If a run gets through every question but can't find a
recognized submit control, it's marked FAILED for manual review rather
than guessing - see `_run_chatbot_loop`.
"""

from __future__ import annotations

import asyncio

from playwright.async_api import Page, TimeoutError as PlaywrightTimeoutError

from automation import naukri_selectors as sel
from automation.browser_manager import BrowserManager
from automation.human_behavior import apply_human_pacing, human_delay
from automation.interaction_engine import InteractionType, submit_answer
from automation.interaction_engine.engines import DetectionEngine, PlaywrightDetectionEngine
from automation.question_handler import ManualAnswerTimeout, QuestionHandler
from config.config_manager import config
from database.db_manager import DatabaseManager
from models.application import ApplicationResult, ApplicationStatus
from models.automation_settings import AutomationSettings
from models.job import JobListing
from models.resume import Resume
from utils.logger import get_logger

logger = get_logger(__name__)

MAX_CHATBOT_TURNS = 15
NEW_TAB_DETECTION_TIMEOUT_MS = 4000
CHATBOT_APPEAR_TIMEOUT_MS = 8000
# Extra headroom added on top of the configured manual-answer timeout so
# that a *known, expected* wait for human input always resolves via its
# own ManualAnswerTimeout first (see below), leaving this watchdog as a
# last-resort backstop for anything else that unexpectedly hangs -
# resume upload, DOM waits, etc. - none of which should legitimately
# take anywhere near this long.
APPLY_DIALOG_WATCHDOG_MARGIN_SECONDS = 90
# Used when the user has explicitly set the manual-answer timeout to 0
# ("wait forever"). Still bounded, generously, so a genuine bug can
# never wedge the run for the rest of the session.
APPLY_DIALOG_WATCHDOG_FALLBACK_SECONDS = 3600

# Phrases Naukri's chatbot shows once the real questions are done, e.g.
# "Thank you for your responses." - observed live to get misread as a
# question and answered "yes", which can interfere with the actual
# submit step. Matched loosely (substring, case-insensitive) rather than
# exactly, since the precise wording isn't confirmed live.
_CHATBOT_CLOSING_PHRASES = (
    "thank you for your response",
    "thanks for your response",
    "we have received your response",
    "we've received your response",
)


def _is_chatbot_closing_message(text: str) -> bool:
    lowered = text.strip().lower()
    return bool(lowered) and any(phrase in lowered for phrase in _CHATBOT_CLOSING_PHRASES)


class ApplicationFlow:
    def __init__(
        self,
        page: Page,
        question_handler: QuestionHandler,
        automation_settings: AutomationSettings,
        on_activity=None,
        page_factory=None,
        detection_engine: DetectionEngine | None = None,
    ):
        self.page = page
        self.question_handler = question_handler
        self.settings = automation_settings
        self.db = DatabaseManager()
        # Defaults to the unmodified Playwright semantic-DOM detector -
        # every existing call site (including tests/test_chatbot_flow.py,
        # which constructs ApplicationFlow with no engine argument) keeps
        # behaving exactly as before. naukri_bot.py injects a Stagehand
        # engine here instead when that's the configured engine - see
        # interaction_engine/engines.py.
        self._engine: DetectionEngine = detection_engine or PlaywrightDetectionEngine(page)
        # Optional callback(str) for live step-by-step status shown in
        # the GUI - so long waits (page loads, chatbot renders, AI
        # thinking) read as progress instead of a hang.
        self._on_activity = on_activity
        # Optional async factory returning a fresh Page. The apply tab
        # can die mid-run (a job that closes its own tab, a renderer
        # crash, an external-redirect popup that takes the opener with
        # it) - observed live as "Target page closed" cascading through
        # every remaining job. When that happens we recreate the tab so
        # one dead page doesn't fail the entire rest of the batch.
        self._page_factory = page_factory

    def _activity(self, message: str) -> None:
        if self._on_activity:
            try:
                self._on_activity(message)
            except Exception:
                pass

    async def _ensure_live_page(self) -> bool:
        """Recreates the apply tab if it has been closed. Returns True if
        a usable page is available afterward, False if it couldn't be
        restored (in which case the caller fails just this one job)."""
        if not self.page.is_closed():
            return True
        if not self._page_factory:
            return False
        try:
            self.page = await self._page_factory()
            await self._engine.rebind(self.page)
            logger.info("Apply tab was closed; recreated a fresh one")
            return True
        except Exception as exc:
            logger.warning("Could not recreate the closed apply tab: %s", exc)
            return False

    async def apply_to_job(self, job: JobListing, resume: Resume | None) -> ApplicationResult:
        """Public entry point - guaranteed to never raise, and guaranteed
        to persist exactly one outcome to the database for every call
        that actually touches the browser. Both guarantees matter: a job
        that throws an unrecorded exception looks identical to a job
        never attempted, so the next run picks it up again, hits the
        same failure, and repeats forever - observed live (a chatbot
        question stuck looping) before persistence was centralized here.
        Every inner code path below just returns a result; only this
        wrapper decides whether/how to write it."""
        prior_status = self.db.get_prior_status(job.job_link)
        if prior_status in ("applied", "already_applied"):
            logger.info("Skipping already-applied job: %s at %s", job.title, job.company)
            return ApplicationResult(job, ApplicationStatus.ALREADY_APPLIED, notes="already applied (local history)")
        if prior_status == "skipped":
            # Only external-redirect ("apply on company site") jobs are
            # recorded as skipped, and that's a permanent property of the
            # job - re-opening it every run just to re-detect the
            # redirect is wasted time, so short-circuit here. (A prior
            # `failed` deliberately falls through and retries.)
            logger.info("Skipping previously-skipped job (external site): %s at %s", job.title, job.company)
            return ApplicationResult(job, ApplicationStatus.SKIPPED, notes="previously skipped (external company site)")

        try:
            result = await self._apply_to_job_inner(job, resume)
        except Exception as exc:
            logger.exception("Unhandled error applying to %s at %s", job.title, job.company)
            result = ApplicationResult(job, ApplicationStatus.FAILED, notes=f"unexpected error: {exc}")

        self.db.record_applied_job(
            job.company, job.title, job.location, job.salary, job.job_link,
            result.status.value, resume.label if resume else "", notes=result.notes,
        )
        return result

    async def _apply_to_job_inner(self, job: JobListing, resume: Resume | None) -> ApplicationResult:
        self._activity(f"Opening job page: {job.title}")
        # Recover a dead apply tab before navigating, so one closed page
        # doesn't cascade into "Target page closed" on every later job.
        if not await self._ensure_live_page():
            return ApplicationResult(job, ApplicationStatus.FAILED, notes="apply tab closed and could not be recreated")
        try:
            await self.page.goto(job.job_link, wait_until="domcontentloaded")
        except Exception as exc:
            # A "target closed" here means the tab died during this very
            # navigation - recreate it and retry once before giving up on
            # the job (and, crucially, leaving a live tab for the next).
            if "closed" in str(exc).lower() and await self._ensure_live_page():
                try:
                    await self.page.goto(job.job_link, wait_until="domcontentloaded")
                except Exception as exc2:
                    return ApplicationResult(job, ApplicationStatus.FAILED, notes=f"navigation failed: {exc2}")
            else:
                return ApplicationResult(job, ApplicationStatus.FAILED, notes=f"navigation failed: {exc}")

        await apply_human_pacing(
            self.page, self.settings.scroll_like_human, self.settings.random_mouse_movement
        )

        if await BrowserManager.first_visible(self.page, sel.ALREADY_APPLIED_BANNER, timeout_ms=2500):
            return ApplicationResult(job, ApplicationStatus.ALREADY_APPLIED, notes="already applied on Naukri")

        apply_selector = await BrowserManager.first_visible(self.page, sel.APPLY_BUTTON, timeout_ms=6000)
        if not apply_selector:
            return ApplicationResult(job, ApplicationStatus.FAILED, notes="apply button not found")

        self._activity(f"Clicking Apply: {job.title}")
        try:
            external_tab = await self._click_apply_and_detect_external(apply_selector)
        except Exception as exc:
            return ApplicationResult(job, ApplicationStatus.FAILED, notes=f"could not click apply: {exc}")

        if external_tab:
            await external_tab.close()
            return ApplicationResult(job, ApplicationStatus.SKIPPED, notes="redirects to an external company site")

        await human_delay(1.0, 2.0, self.settings.random_delay)

        if await self._external_apply_detected():
            return ApplicationResult(job, ApplicationStatus.SKIPPED, notes="redirects to company site, not Easy Apply")

        watchdog_seconds = self._compute_apply_watchdog_seconds()
        try:
            result = await asyncio.wait_for(
                self._complete_apply_dialog(job, resume, apply_selector),
                timeout=watchdog_seconds,
            )
        except ManualAnswerTimeout as exc:
            result = ApplicationResult(job, ApplicationStatus.FAILED, notes=str(exc))
        except asyncio.TimeoutError:
            logger.error(
                "Apply flow for %s at %s did not resolve within %ds; marking failed and moving on",
                job.title, job.company, watchdog_seconds,
            )
            result = ApplicationResult(
                job, ApplicationStatus.FAILED,
                notes=f"timed out after {watchdog_seconds}s completing application; needs manual review",
            )
        except Exception as exc:
            logger.exception("Unhandled error while applying to %s", job.title)
            return ApplicationResult(job, ApplicationStatus.FAILED, notes=f"unexpected error: {exc}")

        return result

    def _compute_apply_watchdog_seconds(self) -> float:
        manual_timeout_minutes = self.settings.manual_answer_timeout_minutes
        if manual_timeout_minutes <= 0:
            return APPLY_DIALOG_WATCHDOG_FALLBACK_SECONDS
        return manual_timeout_minutes * 60 + APPLY_DIALOG_WATCHDOG_MARGIN_SECONDS

    async def _click_apply_and_detect_external(self, apply_selector: str) -> Page | None:
        """Clicks Apply while watching for a new browser tab - Naukri's
        real mechanism for "Apply on company site" jobs. Returns the new
        tab (still open, caller closes it) if one appeared, else None.

        Also guards against a native browser confirm()/alert() dialog
        (e.g. a "you're leaving Naukri" warning): Playwright silently
        auto-dismisses unhandled dialogs, which would otherwise look
        like the Apply click did nothing. We dismiss explicitly and log
        it so that behavior is visible instead of silent."""
        async def _dismiss_dialog(dialog):
            logger.info("Dismissing unexpected dialog on Apply click: %s", dialog.message)
            await dialog.dismiss()

        self.page.on("dialog", _dismiss_dialog)
        try:
            context = self.page.context
            try:
                async with context.expect_page(timeout=NEW_TAB_DETECTION_TIMEOUT_MS) as new_page_info:
                    await self.page.locator(apply_selector).first.click()
                return await new_page_info.value
            except PlaywrightTimeoutError:
                return None
        finally:
            self.page.remove_listener("dialog", _dismiss_dialog)

    async def _external_apply_detected(self) -> bool:
        # Unverified text fallback only (the real external-redirect signal
        # is the new-tab watch around the Apply click) - keep it cheap.
        return bool(await BrowserManager.first_visible(self.page, sel.COMPANY_SITE_APPLY_WARNING, timeout_ms=800))

    async def _complete_apply_dialog(
        self, job: JobListing, resume: Resume | None, apply_selector: str
    ) -> ApplicationResult:
        if await BrowserManager.first_visible(self.page, sel.CHALLENGE_MARKERS, timeout_ms=1500):
            return ApplicationResult(job, ApplicationStatus.FAILED, notes="security challenge shown; needs manual review")

        upload_selector = await BrowserManager.first_visible(self.page, sel.RESUME_UPLOAD_INPUT, timeout_ms=3000)
        if upload_selector and resume:
            try:
                await self.page.locator(upload_selector).first.set_input_files(resume.file_path)
                await BrowserManager.first_visible(self.page, sel.RESUME_UPLOAD_SUCCESS, timeout_ms=8000)
                logger.info("Uploaded resume '%s' for %s", resume.label, job.title)
            except Exception as exc:
                logger.warning("Resume upload failed for %s: %s", job.title, exc)

        # Different jobs branch differently after Apply is clicked -
        # verified live: some open a chatbot with screening questions,
        # others (jobs with no screening questions at all) complete the
        # application immediately with no chatbot ever appearing. Race
        # both signals instead of checking them one after another, so an
        # instant-apply job isn't stuck waiting out the full
        # chatbot-appearance timeout before we notice it already
        # succeeded.
        self._activity("Waiting for Naukri's response (instant apply or questions)...")
        branch = await self._wait_for_chatbot_or_instant_success(CHATBOT_APPEAR_TIMEOUT_MS)

        if branch == "success":
            logger.info(
                "Application submitted immediately (no screening questions): %s at %s", job.title, job.company
            )
            return ApplicationResult(job, ApplicationStatus.APPLIED, notes="submitted (no screening questions)")

        if branch == "chatbot":
            outcome = await self._run_chatbot_loop(job)
            if outcome is not None:
                return outcome
            if await BrowserManager.first_visible(self.page, sel.APPLY_SUCCESS_MARKERS, timeout_ms=8000):
                logger.info("Application submitted successfully: %s at %s", job.title, job.company)
                return ApplicationResult(job, ApplicationStatus.APPLIED, notes="submitted")

        if await BrowserManager.first_visible(self.page, sel.MANDATORY_FIELD_ERROR, timeout_ms=1500):
            return ApplicationResult(job, ApplicationStatus.FAILED, notes="mandatory field error on form")

        # Last resort: Naukri's "already-applied"/success marker (verified
        # live) may not render identically on every job template. Rather
        # than guess more selectors, check the one element we know for
        # certain is relevant - the specific Apply button we clicked. If
        # it's gone or no longer reads "Apply", the application almost
        # certainly went through even though we couldn't positively
        # confirm it via a marker.
        if await self._apply_button_changed(apply_selector):
            logger.info(
                "Apply button state changed after click (treating as submitted): %s at %s", job.title, job.company
            )
            return ApplicationResult(job, ApplicationStatus.APPLIED, notes="submitted (inferred from button state change)")

        return ApplicationResult(job, ApplicationStatus.FAILED, notes="could not confirm submission")

    async def _apply_button_changed(self, apply_selector: str) -> bool:
        try:
            locator = self.page.locator(apply_selector).first
            if await locator.count() == 0:
                return True
            text = (await locator.inner_text()).strip().lower()
            return text != "apply"
        except Exception:
            return False

    async def _wait_for_chatbot_or_instant_success(self, timeout_ms: int) -> str:
        """Polls for the chatbot and for an immediate success marker,
        returning the moment EITHER appears (see the branch comment
        above `_complete_apply_dialog`), or "neither" at the deadline.
        (An earlier version gathered two independent waits and blocked
        until both resolved - an instant-apply job then sat out the full
        chatbot-miss timeout even though success was already visible.)"""
        deadline = asyncio.get_event_loop().time() + (timeout_ms / 1000)
        while True:
            if await BrowserManager.first_visible(self.page, sel.APPLY_SUCCESS_MARKERS, timeout_ms=1):
                return "success"
            if await BrowserManager.first_visible(self.page, sel.CHATBOT_CONTAINER, timeout_ms=1):
                return "chatbot"
            if asyncio.get_event_loop().time() >= deadline:
                return "neither"
            await asyncio.sleep(0.25)

    async def _run_chatbot_loop(self, job: JobListing) -> ApplicationResult | None:
        last_question_text: str | None = None

        for turn in range(MAX_CHATBOT_TURNS):
            if await BrowserManager.first_visible(self.page, sel.CHATBOT_SUBMIT_APPLICATION, timeout_ms=2000):
                try:
                    await self.page.locator(sel.CHATBOT_SUBMIT_APPLICATION[0]).first.click(timeout=3000)
                except Exception:
                    pass
                await human_delay(1.0, 2.0, self.settings.random_delay)
                if await BrowserManager.first_visible(self.page, sel.APPLY_SUCCESS_MARKERS, timeout_ms=8000):
                    return ApplicationResult(job, ApplicationStatus.APPLIED, notes="submitted via chatbot")
                return ApplicationResult(job, ApplicationStatus.FAILED, notes="chatbot submit did not confirm success")

            question_selector = await BrowserManager.first_visible(self.page, sel.CHATBOT_QUESTION_TEXT, timeout_ms=3000)
            if not question_selector:
                if await BrowserManager.first_visible(self.page, sel.APPLY_SUCCESS_MARKERS, timeout_ms=3000):
                    return ApplicationResult(job, ApplicationStatus.APPLIED, notes="submitted via chatbot")
                break

            # Wait for a genuinely NEW message rather than immediately
            # re-reading whatever is currently last - observed live to
            # otherwise occasionally answer a *stale* question (the
            # previous one, not yet replaced by the next) with the
            # answer meant for the new one. Naukri's chatbot needs a
            # moment to render the next question after our last answer.
            question_text = await self._wait_for_new_chatbot_message(question_selector, last_question_text)
            if question_text is None:
                if await BrowserManager.first_visible(self.page, sel.APPLY_SUCCESS_MARKERS, timeout_ms=3000):
                    return ApplicationResult(job, ApplicationStatus.APPLIED, notes="submitted via chatbot")
                break

            if not question_text.strip():
                # Something went wrong reading the DOM (stale/empty
                # element) - never guess an answer for a blank
                # "question" (observed live: got auto-answered "2").
                logger.debug("Empty chatbot message read for %s; stopping instead of guessing an answer", job.title)
                break

            if _is_chatbot_closing_message(question_text):
                # E.g. "Thank you for your responses." - not a question,
                # signals the Q&A portion is done. Answering it (observed
                # live: got typed "yes") can interfere with the real
                # submit step. Fall through to the submit-button check on
                # the next loop turn / the caller's success checks.
                logger.info("Chatbot shows a closing message for %s ('%s'); not answering it", job.title, question_text.strip())
                last_question_text = question_text
                await human_delay(0.8, 1.5, self.settings.random_delay)
                continue

            if await BrowserManager.first_visible(self.page, sel.CHALLENGE_MARKERS, timeout_ms=800):
                return ApplicationResult(job, ApplicationStatus.FAILED, notes="security challenge inside chatbot; needs manual review")

            # Generic interaction engine: detect what kind of control this
            # question uses (radio/checkbox/text/dropdown/...) from
            # semantic DOM information, get an answer constrained to the
            # real on-screen options where applicable, and submit it -
            # see automation/interaction_engine/.
            chatbot_scope = self.page.locator(sel.CHATBOT_CONTAINER[0]).first
            interaction = await self._engine.detect(chatbot_scope, question=question_text)

            if interaction.type == InteractionType.UNKNOWN:
                logger.warning(
                    "Unrecognized chatbot widget for %s (question: %r); marking failed for manual review. debug_html: %s",
                    job.title, question_text, (interaction.debug_html or "")[:6000],
                )
                return ApplicationResult(
                    job, ApplicationStatus.FAILED,
                    notes=f"unrecognized chatbot widget for question: {question_text[:120]}",
                )

            short_q = question_text.strip()[:70]
            self._activity(f"Answering question: \"{short_q}\"")
            answer = await self.question_handler.answer(
                question_text, options=interaction.option_labels or None, input_type=interaction.type,
            )
            answer_source = self.question_handler.last_answer_source
            self._activity(f"Submitting answer \"{str(answer)[:40]}\" ({answer_source})")
            submit_result = await submit_answer(interaction, answer)

            if not submit_result.success and interaction.option_labels:
                # Answer didn't match any real option - fall back to the
                # question's own "skip" choice rather than failing the
                # whole job. Match it by substring (any option containing
                # "skip") instead of an exact string, since the wording
                # varies ("Skip this question", "Skip", "Skip for now").
                skip_label = next(
                    (lbl for lbl in interaction.option_labels if "skip" in lbl.strip().lower()), None
                )
                if skip_label:
                    logger.info(
                        "Answer %r didn't match any option for %r; choosing '%s'",
                        answer, question_text, skip_label,
                    )
                    answer = skip_label
                    answer_source += "->skipped"
                    submit_result = await submit_answer(interaction, answer)

            self._record_qa(job, question_text, answer, answer_source, interaction, submit_result.success)
            self._log_automation_action(interaction, submit_result, answer)

            if not submit_result.success:
                logger.warning(
                    "Could not submit answer for %s (question %r, type %s): %s",
                    job.title, question_text, submit_result.interaction_type, submit_result.message,
                )
                return ApplicationResult(
                    job, ApplicationStatus.FAILED,
                    notes=f"could not submit answer ({submit_result.interaction_type}): {submit_result.message}",
                )

            if not submit_result.confirmed:
                # The engine found no confirm/Save control near the answer
                # widget - fall back to the known chatbot send button.
                await self._click_chatbot_send()

            last_question_text = question_text
            await human_delay(0.8, 1.8, self.settings.random_delay)

        return None

    def _record_qa(
        self, job: JobListing, question: str, answer: str, answer_source: str,
        interaction, submitted: bool,
    ) -> None:
        """Appends this exchange to the qa_log audit table (question,
        answer, which tier produced it, widget type, on-screen options)
        so answers can be reviewed and improved later. Disabled via the
        Settings-tab toggle (config: qa_logging.enabled). Never raises -
        an audit write must not fail a live application."""
        if not config.get("qa_logging.enabled", True):
            return
        try:
            self.db.insert_qa_log(
                job_title=job.title,
                company=job.company,
                job_link=job.job_link,
                question=question,
                answer=answer,
                answer_source=answer_source,
                interaction_type=interaction.type,
                options=", ".join(interaction.option_labels),
                submitted=submitted,
            )
        except Exception:
            logger.exception("Failed to record chatbot Q&A history entry")

    def _log_automation_action(self, interaction, submit_result, answer) -> None:
        """One structured line per browser-automation action, covering
        every field the Stagehand integration needs for debugging
        (engine/model/provider/confidence/retries/timing/reasoning),
        reusing the existing logging pipeline (utils/logger.py) rather
        than a new subsystem - Playwright-engine interactions log the
        same shape with empty AI-specific fields."""
        meta = interaction.metadata or {}
        try:
            logger.info(
                "automation_action engine=%s model=%s provider=%s tier=%s action=%s target=%s "
                "confidence=%s retries=%s execution_time_ms=%s url=%s reasoning=%s",
                meta.get("engine", "playwright"), meta.get("model", ""), meta.get("provider", ""),
                meta.get("detection_tier", ""),
                submit_result.interaction_type or interaction.type, submit_result.matched_option or str(answer)[:60],
                meta.get("confidence", ""), meta.get("retries", ""), meta.get("execution_time_ms", ""),
                self.page.url, (meta.get("reasoning") or "")[:300],
            )
        except Exception:
            logger.debug("Failed to log automation action", exc_info=True)

    async def _wait_for_new_chatbot_message(
        self, question_selector: str, previous_text: str | None, timeout_ms: int = 4000
    ) -> str | None:
        """Polls the chat's last message until it differs from
        `previous_text` (or returns immediately on the first turn, when
        there's nothing to compare against). Returns None if it's still
        showing the same message after timeout_ms - treated by the
        caller as "no new question appeared"."""
        deadline = asyncio.get_event_loop().time() + (timeout_ms / 1000)
        while True:
            try:
                text = await self.page.locator(question_selector).last.inner_text()
            except Exception:
                return None
            if previous_text is None or text != previous_text:
                return text
            if asyncio.get_event_loop().time() >= deadline:
                return None
            await asyncio.sleep(0.3)

    async def _click_chatbot_send(self) -> None:
        send_selector = await BrowserManager.first_visible(self.page, sel.CHATBOT_SEND_BUTTON, timeout_ms=2000)
        if send_selector:
            await self.page.locator(send_selector).first.click()
        else:
            await self.page.keyboard.press("Enter")
