"""
Lightweight polling scheduler for the Automation tab's "Daily / Hourly /
Custom" run modes. Runs in its own daemon thread, checks the configured
schedule against the automation_settings row every 30 seconds, and
triggers `AutomationController.start()` with the main Job Filters
configuration when due. Manual ("one click") runs of individual search
templates are triggered directly from the GUI and don't go through
this class.
"""

from __future__ import annotations

import threading
from datetime import datetime, timedelta

from automation.controller import AutomationController
from database.db_manager import DatabaseManager
from utils.logger import get_logger

logger = get_logger(__name__)

POLL_INTERVAL_SECONDS = 30


class AutomationScheduler:
    def __init__(self, controller: AutomationController):
        self.controller = controller
        self.db = DatabaseManager()
        self._thread: threading.Thread | None = None
        self._stop_flag = threading.Event()
        self._last_triggered_date: str | None = None
        self._next_interval_run: datetime | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_flag.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        logger.info("Automation scheduler started")

    def stop(self) -> None:
        self._stop_flag.set()
        logger.info("Automation scheduler stopped")

    def _loop(self) -> None:
        while not self._stop_flag.wait(POLL_INTERVAL_SECONDS):
            try:
                self._tick()
            except Exception:
                logger.exception("Scheduler tick failed")

    def _tick(self) -> None:
        settings = self.db.get_automation_settings()
        mode = settings.get("schedule_mode", "manual")

        if mode == "manual" or self.controller.is_running:
            return

        now = datetime.now()

        if mode == "daily":
            target_time = settings.get("schedule_time", "09:00")
            try:
                target_hour, target_minute = (int(x) for x in target_time.split(":"))
            except ValueError:
                return
            today_key = now.strftime("%Y-%m-%d")
            if (now.hour, now.minute) >= (target_hour, target_minute) and self._last_triggered_date != today_key:
                self._last_triggered_date = today_key
                self._trigger()

        elif mode in ("hourly", "custom"):
            interval_minutes = settings.get("schedule_interval_minutes", 60) if mode == "custom" else 60
            if self._next_interval_run is None or now >= self._next_interval_run:
                self._next_interval_run = now + timedelta(minutes=interval_minutes)
                self._trigger()

    def _trigger(self) -> None:
        logger.info("Scheduler triggering an automation run")
        self.controller.start({})
