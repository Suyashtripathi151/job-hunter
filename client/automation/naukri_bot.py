"""
Top-level orchestrator: search -> filter -> apply -> record, respecting
every Automation-tab setting (daily cap, delays, batch pauses, stop
targets) and pausing cleanly whenever the human needs to step in
(login, CAPTCHA/OTP, or an unrecognized screening question).

This class is deliberately decoupled from the GUI: it only talks to the
outside world through the `emit(event: dict)` callback and a handful of
asyncio primitives (`stop_event`, `pause_event`, `manual_step_event`)
supplied by `automation/controller.py`. That keeps it unit-testable and
keeps Playwright/CustomTkinter concerns from leaking into each other.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone

from api.errors import ApiAuthError, ApiError, ApiLicenseError, ApiQuotaError, ApiUnreachable
from api.outbox import Outbox
from automation import naukri_selectors as sel
from automation.application_flow import ApplicationFlow
from automation.backend_ai import BackendAnswerService
from automation.browser_manager import BrowserManager
from automation.human_behavior import human_delay
from automation.interaction_engine.engines import create_detection_engine
from automation.job_search import JobSearchEngine, matches_filters
from automation.question_handler import ManualAnswerTimeout, ManualQuestion, QuestionHandler
from automation import resume_cache
from automation.resume_selector import ResumeSelector
from config.config_manager import config
from database.db_manager import DatabaseManager
from models.ai_settings import AISettings
from models.application import ApplicationStatus
from models.automation_settings import AutomationSettings
from models.filters import JobFilters
from models.profile import Profile
from models.resume import Resume
from utils.logger import get_logger
from utils.notifications import (
    notify_application_submitted,
    notify_automation_finished,
    notify_error,
    notify_manual_action_required,
)
from utils.ollama_check import check_ollama_reachable_async

logger = get_logger(__name__)


class NaukriBot:
    def __init__(
        self,
        run_config: dict,
        emit,
        stop_event: asyncio.Event,
        pause_event: asyncio.Event,
        manual_step_event: asyncio.Event,
        loop: asyncio.AbstractEventLoop,
        api=None,
    ):
        self.run_config = run_config
        self.emit = emit
        self.stop_event = stop_event
        self.pause_event = pause_event
        self.manual_step_event = manual_step_event
        self.loop = loop
        self.db = DatabaseManager()
        self._pending_manual_answers: dict[str, asyncio.Future] = {}
        self._manual_answer_counter = 0
        self.automation_settings: AutomationSettings = AutomationSettings()
        # Backend session (licensing / quota / AI proxy / resume
        # storage). Always set in production; may be None in tests.
        self.api = api
        self._server_enabled = bool(api is not None and api.enabled)
        self._outbox = Outbox(api) if self._server_enabled else None
        self._run_id: str | None = None
        self._server_remaining: int | None = None
        self._unreported_applied = 0

    async def run(self) -> None:
        self.emit({"type": "log", "level": "INFO", "message": "Starting automation run"})

        profile = Profile.from_row(self.db.get_profile())
        automation_settings = AutomationSettings.from_row(self.db.get_automation_settings())
        self.automation_settings = automation_settings
        resumes = [Resume.from_row(r) for r in self.db.get_resumes()]
        filters = JobFilters.from_row(self.run_config.get("filters") or self.db.get_filters())
        keywords = self.run_config.get("keywords") or ", ".join(filters.keywords) or profile.resume_headline

        if not keywords:
            self.emit({"type": "error", "message": "No search keywords configured (Job Filters or search template)"})
            return

        applied_today = self.db.count_applied_today()
        remaining_today = max(automation_settings.max_applications_per_day - applied_today, 0)
        if remaining_today <= 0:
            self.emit({"type": "log", "level": "WARNING", "message": "Daily application cap already reached"})
            self.emit({"type": "finished", "applied": 0, "skipped": 0, "failed": 0})
            return

        # Server authorization: may this account run, and for how many
        # applications? The server's remaining count is authoritative -
        # the local setting can only lower it, never raise it.
        server_session = None
        if self._server_enabled:
            server_session = await self._authorize_run(keywords, automation_settings)
            if server_session is None:
                self.emit({"type": "finished", "applied": 0, "skipped": 0, "failed": 0})
                return
            self._run_id = server_session["run_id"]
            self._server_remaining = server_session["remaining_applications_today"]
            remaining_today = min(remaining_today, self._server_remaining)

        engine_name = config.get("automation_engine.engine", "playwright")
        browser_manager = BrowserManager(headless=automation_settings.headless)
        applied = skipped = failed = 0
        detection_engine = None
        try:
            if engine_name == "stagehand":
                stagehand_cfg = config.get("automation_engine.stagehand", {}) or {}
                if stagehand_cfg.get("provider") == "ollama":
                    # "Before enabling Stagehand, verify that the Ollama
                    # server is reachable" - fail loudly here rather than
                    # discovering it mid-run on the first observe() call.
                    reachable, detail = await check_ollama_reachable_async(
                        stagehand_cfg.get("ollama_host", "http://localhost:11434")
                    )
                    if not reachable:
                        self.emit({"type": "error", "message": f"Stagehand engine: Ollama unreachable - {detail}"})
                        self.emit({"type": "finished", "applied": 0, "skipped": 0, "failed": 0})
                        return

            await browser_manager.start(enable_cdp=(engine_name == "stagehand"))
            page = await browser_manager.new_page()

            await self._ensure_logged_in(browser_manager, page)
            if self.stop_event.is_set():
                self.emit({"type": "finished", "applied": 0, "skipped": 0, "failed": 0})
                return

            # AI answering is proxied through the backend (the client
            # holds no provider keys). Enabled only when the plan's
            # features include AI.
            ai_settings = AISettings.from_row(self.db.get_ai_settings())
            answer_service = None
            if self._server_enabled and server_session is not None:
                features = (server_session.get("license") or {}).get("features") or {}
                if features.get("ai", True):
                    answer_service = BackendAnswerService(
                        self.api, run_id=self._run_id, on_activity=self._emit_activity,
                    )
                    self.emit({"type": "log", "level": "INFO",
                               "message": "AI question answering enabled (via server)"})
                else:
                    self.emit({"type": "log", "level": "INFO",
                               "message": "AI question answering is not included in your plan"})

            question_handler = QuestionHandler(
                profile, self._request_manual_answer, answer_service,
                on_activity=self._emit_activity, positivity=ai_settings.positivity_level,
            )
            resume_selector = ResumeSelector(resumes)

            # Deliberately separate tabs: applying to a job navigates
            # its tab away to the job detail page, then through the
            # apply/chatbot flow. If that shared the same tab as the
            # search results listing, pagination would silently break
            # after page 1 - go_to_next_page() would be clicking
            # "Next" on whatever job detail page was last visited
            # instead of the actual results listing, ending the run
            # early with jobs left unprocessed.
            apply_page = await browser_manager.new_page()

            detection_engine = create_detection_engine(apply_page, cdp_endpoint=browser_manager.cdp_endpoint)
            try:
                await detection_engine.initialize()
            except Exception as exc:
                # "Do not silently fail" - a Stagehand init failure (Node
                # missing, sidecar crash, bad provider config) aborts the
                # run with a clear message instead of quietly falling
                # back to Playwright, so the user notices and fixes
                # Settings > Automation Engine rather than getting
                # degraded detection without knowing it.
                logger.exception("Failed to initialize automation engine '%s'", engine_name)
                self.emit({"type": "error", "message": f"Could not start '{engine_name}' automation engine: {exc}"})
                self.emit({"type": "finished", "applied": 0, "skipped": 0, "failed": 0})
                return

            application_flow = ApplicationFlow(
                apply_page, question_handler, automation_settings,
                on_activity=self._emit_activity,
                page_factory=browser_manager.new_page,
                detection_engine=detection_engine,
            )

            # ---------- PHASE 1: collect the full job list from search ----------
            self._emit_activity(f"Searching Naukri for '{keywords}'...")
            self.emit({"type": "log", "level": "INFO", "message": f"Searching for '{keywords}'"})
            search_engine = JobSearchEngine(page, keywords, filters)
            await search_engine.run_search()

            def _collection_progress(page_num: int, total_found: int) -> None:
                self._emit_activity(f"Collecting jobs from search: page {page_num}, {total_found} found so far")

            all_jobs = await search_engine.collect_all_jobs(on_progress=_collection_progress)

            # Apply the Python-side filters ONCE, up front, so the batch
            # is exactly the jobs we intend to apply to - and every one is
            # a genuine search result (recommendation cards on job detail
            # pages can never enter this list).
            to_apply = []
            for job in all_jobs:
                ok, reason = matches_filters(job, filters)
                if ok:
                    to_apply.append(job)
                else:
                    skipped += 1
                    self.emit({"type": "log", "level": "INFO",
                                "message": f"Filtered out '{job.title}' at {job.company}: {reason}"})

            batch_total = len(to_apply)
            self.emit({"type": "log", "level": "INFO",
                        "message": f"Found {len(all_jobs)} jobs from search, {batch_total} match your filters"})
            self.emit({"type": "batch", "total": batch_total, "collected": len(all_jobs)})
            self._emit_progress(applied, skipped, failed)

            # ---------- PHASE 2: apply to the fixed batch, in order ----------
            consecutive_since_pause = 0

            for index, job in enumerate(to_apply, start=1):
                if self.stop_event.is_set():
                    break
                await self._wait_if_paused()
                if self.stop_event.is_set():
                    break

                self.emit({"type": "batch_progress", "current": index, "total": batch_total})
                self._emit_activity(f"Applying {index} of {batch_total}: {job.title} at {job.company}")
                resume = resume_selector.select_for(job)
                if resume is not None and self.api is not None:
                    try:
                        resume = resume_cache.ensure_cached(self.api, self.db, resume)
                    except Exception as exc:
                        logger.warning("Could not download resume '%s' from server: %s", resume.label, exc)
                result = await application_flow.apply_to_job(job, resume)

                if result.status == ApplicationStatus.APPLIED:
                    applied += 1
                    notify_application_submitted(job.title, job.company)
                    self.emit({"type": "log", "level": "INFO",
                                "message": f"Applied successfully: {job.title} at {job.company}"})
                elif result.status == ApplicationStatus.ALREADY_APPLIED:
                    skipped += 1
                    self.emit({"type": "log", "level": "INFO",
                                "message": f"Already applied, skipping: {job.title} at {job.company}"})
                elif result.status == ApplicationStatus.SKIPPED:
                    skipped += 1
                    self.emit({"type": "log", "level": "INFO", "message": f"Skipped: {job.title} - {result.notes}"})
                else:
                    failed += 1
                    self.emit({"type": "log", "level": "ERROR",
                                "message": f"Failed to apply: {job.title} - {result.notes}"})

                self._emit_progress(applied, skipped, failed)

                # Report the outcome to the server (quota accounting +
                # admin visibility). Returns False when the run must
                # stop: server cap reached, license revoked mid-run, or
                # too many unreported submissions while offline.
                if self._server_enabled:
                    if not await self._report_application(job, result, resume):
                        break

                if automation_settings.stop_after_x_successful and applied >= automation_settings.stop_after_x_successful:
                    self.emit({"type": "log", "level": "INFO",
                                "message": "Reached configured successful-application target; stopping"})
                    break
                if applied >= remaining_today:
                    self.emit({"type": "log", "level": "INFO", "message": "Reached daily application cap; stopping"})
                    break

                consecutive_since_pause += 1
                if (automation_settings.pause_after_x_applications
                        and consecutive_since_pause >= automation_settings.pause_after_x_applications):
                    consecutive_since_pause = 0
                    self.emit({"type": "log", "level": "INFO",
                                "message": f"Pausing {automation_settings.pause_duration_seconds}s after this batch"})
                    await self._interruptible_sleep(automation_settings.pause_duration_seconds)

                if index < batch_total:  # no need to pace after the final job
                    self._emit_activity(
                        f"Pausing ~{automation_settings.delay_min_seconds}-{automation_settings.delay_max_seconds}s "
                        "before the next job (human pacing - adjustable in the Automation tab)"
                    )
                    await human_delay(
                        automation_settings.delay_min_seconds,
                        automation_settings.delay_max_seconds,
                        automation_settings.random_delay,
                    )

            notify_automation_finished(applied, skipped, failed)
            self.emit({"type": "finished", "applied": applied, "skipped": skipped, "failed": failed})

        except Exception as exc:
            logger.exception("Automation run failed")
            notify_error(str(exc))
            self.emit({"type": "error", "message": str(exc)})
        finally:
            await self._finish_server_run(applied, skipped, failed)
            if detection_engine is not None:
                await detection_engine.shutdown()
            await browser_manager.stop()

    def _emit_activity(self, message: str) -> None:
        """Live 'what am I doing right now' line for the GUI status
        labels - separate from log events so it can update frequently
        without flooding the log history."""
        self.emit({"type": "activity", "message": message})

    # ------------------------------------------------------------------ #
    # Backend session: run authorization, quota reporting, offline policy
    # ------------------------------------------------------------------ #

    async def _authorize_run(self, keywords: str, automation_settings: AutomationSettings) -> dict | None:
        """POST /runs/start. None = the run may not happen (the reason
        has been emitted). Fail-closed: starting a run requires the
        server (offline grace covers opening the app, not consuming
        quota)."""
        try:
            session = await asyncio.to_thread(
                self.api.run_start, keywords, automation_settings.max_applications_per_day,
            )
        except ApiLicenseError as exc:
            self.emit({"type": "error", "message": str(exc)})
            return None
        except ApiQuotaError:
            self.emit({"type": "log", "level": "WARNING",
                       "message": "Daily application cap already reached (server)"})
            return None
        except ApiAuthError:
            self.emit({"type": "error",
                       "message": "Your session has expired - please restart the app and sign in again."})
            return None
        except ApiUnreachable:
            self.emit({"type": "error",
                       "message": "Cannot reach the Job Hunter server. An active connection is "
                                  "required to start a run."})
            return None
        except ApiError as exc:
            self.emit({"type": "error", "message": f"Server refused to start the run: {exc}"})
            return None

        # Freshen the local answer cache + flush anything left in the
        # outbox from a previous offline period (both best-effort).
        try:
            from api.sync import pull_answers
            await asyncio.to_thread(pull_answers, self.api, self.db)
        except Exception as exc:
            logger.debug("Answer-cache pull failed (non-fatal): %s", exc)
        if self._outbox is not None and self._outbox.pending_count():
            await asyncio.to_thread(self._outbox.flush)

        remaining = session.get("remaining_applications_today", 0)
        self.emit({"type": "log", "level": "INFO",
                   "message": f"Server authorized this run: {remaining} application(s) remaining today"})
        return session

    async def _report_application(self, job, result, resume) -> bool:
        """POST /applications (outbox-buffered when offline). Returns
        False when the run must stop."""
        payload = {
            "client_event_id": str(uuid.uuid4()),
            "run_id": self._run_id,
            "company": job.company,
            "title": job.title,
            "location": job.location,
            "salary": job.salary,
            "job_link": job.job_link,
            "status": result.status.value,
            "resume_used": resume.label if resume else "",
            "notes": result.notes,
            "client_reported_at": datetime.now(timezone.utc).isoformat(),
        }
        is_applied = result.status == ApplicationStatus.APPLIED
        try:
            response = await asyncio.to_thread(self.api.report_application, payload)
        except ApiUnreachable:
            self._outbox.enqueue("POST", "/applications", payload)
            if is_applied:
                self._unreported_applied += 1
            max_unreported = int(self.api.client_flag(
                "max_unreported_applications", config.get("server.max_unreported_applications", 3)))
            if self._unreported_applied >= max_unreported:
                return await self._pause_until_synced()
            return True
        except ApiQuotaError:
            self.emit({"type": "log", "level": "WARNING",
                       "message": "Server daily application cap reached; stopping"})
            return False
        except (ApiLicenseError, ApiAuthError) as exc:
            self.emit({"type": "error", "message": f"Run stopped by the server: {exc}"})
            return False
        except ApiError as exc:
            logger.warning("Application report failed (continuing): %s", exc)
            return True

        self._unreported_applied = 0
        if self._outbox.pending_count():
            await asyncio.to_thread(self._outbox.flush)
        if is_applied:
            self._server_remaining = response.get("remaining_today", self._server_remaining)
            if self._server_remaining is not None and self._server_remaining <= 0:
                self.emit({"type": "log", "level": "INFO",
                           "message": "Daily application cap reached (server); stopping"})
                return False
        return True

    async def _pause_until_synced(self) -> bool:
        """Too many submissions are unreported (server unreachable):
        pause and retry the outbox with backoff. Resumes (True) once the
        queue flushes; gives up (False) after the configured window."""
        give_up_minutes = float(self.api.client_flag(
            "outbox_give_up_minutes", config.get("server.outbox_give_up_minutes", 10)))
        deadline = self.loop.time() + give_up_minutes * 60
        backoff = 10.0
        while not self.stop_event.is_set() and self.loop.time() < deadline:
            self._emit_activity(
                f"Server unreachable - pausing ({self._unreported_applied} unreported applications), "
                f"retrying in {int(backoff)}s"
            )
            await self._interruptible_sleep(backoff)
            if self.stop_event.is_set():
                break
            _sent, still_pending = await asyncio.to_thread(self._outbox.flush)
            if still_pending == 0:
                self._unreported_applied = 0
                self.emit({"type": "log", "level": "INFO",
                           "message": "Server reachable again; queued reports delivered - resuming"})
                return True
            backoff = min(backoff * 2, 120.0)
        self.emit({"type": "error",
                   "message": "Server unreachable for too long with unreported applications; "
                              "stopping the run. Queued reports will be delivered on the next run."})
        return False

    async def _finish_server_run(self, applied: int, skipped: int, failed: int) -> None:
        if not (self._server_enabled and self._run_id):
            return
        try:
            await asyncio.to_thread(self.api.run_finish, self._run_id, applied, skipped, failed)
        except Exception as exc:
            logger.debug("Run-finish report failed (non-fatal): %s", exc)

    async def _ensure_logged_in(self, browser_manager: BrowserManager, page) -> None:
        await page.goto("https://www.naukri.com/", wait_until="domcontentloaded")
        if await browser_manager.is_logged_in(page):
            self.emit({"type": "log", "level": "INFO", "message": "Existing Naukri session detected; skipping login"})
            return

        self.emit({
            "type": "log", "level": "WARNING",
            "message": "Not logged in. Please log in manually in the browser window that opened "
                       "(complete any CAPTCHA/OTP yourself), then click 'I've Logged In' in the app.",
        })
        self.emit({"type": "manual_login_required"})
        notify_manual_action_required("Please log in to Naukri in the automation browser window")
        await page.goto(sel.LOGIN_URL, wait_until="domcontentloaded")

        self.manual_step_event.clear()
        await self.manual_step_event.wait()

        if not await browser_manager.is_logged_in(page):
            self.emit({"type": "log", "level": "ERROR", "message": "Still not logged in; stopping run"})
            self.stop_event.set()
        else:
            self.emit({"type": "log", "level": "INFO", "message": "Login confirmed; resuming automation"})

    async def _wait_if_paused(self) -> None:
        if not self.pause_event.is_set():
            self.emit({"type": "log", "level": "INFO", "message": "Automation paused"})
        await self.pause_event.wait()

    async def _interruptible_sleep(self, seconds: float) -> None:
        try:
            await asyncio.wait_for(self.stop_event.wait(), timeout=seconds)
        except asyncio.TimeoutError:
            pass

    def _emit_progress(self, applied: int, skipped: int, failed: int) -> None:
        self.emit({"type": "progress", "applied": applied, "skipped": skipped, "failed": failed})

    async def _request_manual_answer(self, mq: ManualQuestion) -> str:
        self._manual_answer_counter += 1
        request_id = f"q{self._manual_answer_counter}"
        future: asyncio.Future = self.loop.create_future()
        self._pending_manual_answers[request_id] = future

        # Rich payload so the GUI dialog can show the detected input type,
        # the options, and the AI's suggestion/confidence/reasoning.
        self.emit({
            "type": "manual_question_required",
            "request_id": request_id,
            "question": mq.question,
            "input_type": mq.input_type,
            "options": mq.options,
            "ai_suggestion": mq.ai_suggestion,
            "ai_confidence": mq.ai_confidence,
            "ai_reasoning": mq.ai_reasoning,
        })
        notify_manual_action_required(f"A screening question needs your answer: {mq.question}")

        timeout_minutes = self.automation_settings.manual_answer_timeout_minutes
        try:
            if timeout_minutes:
                try:
                    answer = await asyncio.wait_for(future, timeout=timeout_minutes * 60)
                except asyncio.TimeoutError:
                    self.emit({"type": "manual_question_timeout", "request_id": request_id})
                    self.emit({
                        "type": "log", "level": "WARNING",
                        "message": f"No manual answer received within {timeout_minutes} min; "
                                   f"skipping this job: {mq.question}",
                    })
                    raise ManualAnswerTimeout(
                        f"no manual answer received within {timeout_minutes} minutes for: {mq.question}"
                    )
            else:
                answer = await future
        finally:
            self._pending_manual_answers.pop(request_id, None)
        return answer

    def provide_manual_answer(self, request_id: str, answer: str) -> None:
        future = self._pending_manual_answers.get(request_id)
        if future and not future.done():
            self.loop.call_soon_threadsafe(future.set_result, answer)
