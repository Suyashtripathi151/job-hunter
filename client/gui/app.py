"""
Root application window: builds the CTkTabview with all eight tabs and
owns the event-polling loop that bridges the background automation
thread (see automation/controller.py) back into the Tkinter mainloop.
"""

from __future__ import annotations

import threading

import customtkinter as ctk

from automation.controller import AutomationController
from automation.scheduler import AutomationScheduler
from config.config_manager import config
from database.db_manager import DatabaseManager
from gui.assets import set_window_icon
from gui.pages.about_developer_window import AboutDeveloperWindow
from gui.pages.about_window import AboutWindow
from gui.pages.buy_me_a_coffee_window import BuyMeACoffeeWindow
from gui.pages.contact_window import ContactWindow
from gui.pages.privacy_window import PrivacyWindow
from gui.pages.terms_window import TermsWindow
from gui.tabs.applied_jobs_tab import AppliedJobsTab
from gui.tabs.automation_tab import AutomationTab
from gui.tabs.dashboard_tab import DashboardTab
from gui.tabs.filters_tab import FiltersTab
from gui.tabs.logs_tab import LogsTab
from gui.tabs.plan_tab import PlanTab
from gui.tabs.profile_tab import ProfileTab
from gui.tabs.resume_tab import ResumeTab
from gui.tabs.settings_tab import SettingsTab
from gui.widgets.header_bar import HeaderBar
from utils.logger import get_logger

logger = get_logger(__name__)

EVENT_POLL_MS = 400
TAB_NAMES = [
    "Dashboard", "My Profile", "Job Filters", "Resume", "Automation", "Applied Jobs", "Plan", "Logs", "Settings",
]


class JobHunterApp(ctk.CTk):
    def __init__(self, api=None):
        super().__init__()

        ctk.set_appearance_mode(config.get("app.theme", "dark"))
        ctk.set_default_color_theme(config.get("app.color_theme", "blue"))

        self.title("Job-Hunter — Naukri Automation")
        self.geometry(f"{config.get('app.window_width', 1280)}x{config.get('app.window_height', 800)}")
        self.minsize(1100, 700)
        set_window_icon(self)

        self._page_windows: dict[str, ctk.CTkToplevel] = {}
        # Set on request_logout()/_on_close() to tell main.py's mainloop
        # whether to restart into a fresh login (logout) or exit (closed).
        self.exit_reason = "closed"

        self.db = DatabaseManager()
        self.api = api
        self.controller = AutomationController(api=api)
        self.scheduler = AutomationScheduler(self.controller)

        self._build_layout()
        self.scheduler.start()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._poll_events()

    # ------------------------------------------------------------------ #
    # Layout
    # ------------------------------------------------------------------ #

    def _build_layout(self) -> None:
        header = HeaderBar(self, callbacks={
            "about": self.open_about,
            "about_developer": self.open_about_developer,
            "contact": self.open_contact,
            "terms": self.open_terms,
            "privacy": self.open_privacy,
            "buy_me_a_coffee": self.open_buy_me_a_coffee,
        }, user=self.api.session.user if self.api else None)
        header.pack(fill="x", side="top")

        self.tabview = ctk.CTkTabview(self, corner_radius=12)
        self.tabview.pack(fill="both", expand=True, padx=10, pady=(0, 10))

        for name in TAB_NAMES:
            self.tabview.add(name)

        self.dashboard_tab = DashboardTab(self.tabview.tab("Dashboard"), self)
        self.dashboard_tab.pack(fill="both", expand=True)

        self.profile_tab = ProfileTab(self.tabview.tab("My Profile"), self)
        self.profile_tab.pack(fill="both", expand=True)

        self.filters_tab = FiltersTab(self.tabview.tab("Job Filters"), self)
        self.filters_tab.pack(fill="both", expand=True)

        self.resume_tab = ResumeTab(self.tabview.tab("Resume"), self)
        self.resume_tab.pack(fill="both", expand=True)

        self.automation_tab = AutomationTab(self.tabview.tab("Automation"), self)
        self.automation_tab.pack(fill="both", expand=True)

        self.applied_jobs_tab = AppliedJobsTab(self.tabview.tab("Applied Jobs"), self)
        self.applied_jobs_tab.pack(fill="both", expand=True)

        self.plan_tab = PlanTab(self.tabview.tab("Plan"), self)
        self.plan_tab.pack(fill="both", expand=True)

        self.logs_tab = LogsTab(self.tabview.tab("Logs"), self)
        self.logs_tab.pack(fill="both", expand=True)

        self.settings_tab = SettingsTab(self.tabview.tab("Settings"), self)
        self.settings_tab.pack(fill="both", expand=True)

    # ------------------------------------------------------------------ #
    # Automation event bridge
    # ------------------------------------------------------------------ #

    def _poll_events(self) -> None:
        for event in self.controller.poll_events():
            self._handle_event(event)
        self.after(EVENT_POLL_MS, self._poll_events)

    def _handle_event(self, event: dict) -> None:
        etype = event.get("type")

        if etype == "log":
            level = event.get("level", "INFO")
            message = event.get("message", "")
            self.dashboard_tab.append_log_line(level, message)
            self.logs_tab.append_log(event)

        elif etype == "progress":
            self.dashboard_tab.update_progress(event)
            self.automation_tab.update_progress(event)

        elif etype == "activity":
            message = event.get("message", "")
            self.dashboard_tab.set_activity(message)
            self.automation_tab.set_activity(message)

        elif etype == "batch":
            self.dashboard_tab.set_batch(event.get("collected", 0), event.get("total", 0))
            self.automation_tab.set_batch(event.get("collected", 0), event.get("total", 0))

        elif etype == "batch_progress":
            self.dashboard_tab.set_batch_progress(event.get("current", 0), event.get("total", 0))
            self.automation_tab.set_batch_progress(event.get("current", 0), event.get("total", 0))

        elif etype == "manual_login_required":
            self.tabview.set("Automation")
            self.automation_tab.show_manual_login_prompt()

        elif etype == "manual_question_required":
            self.tabview.set("Automation")
            self.automation_tab.show_manual_question_prompt(event)

        elif etype == "manual_question_timeout":
            self.automation_tab.hide_manual_question_prompt(event.get("request_id"))

        elif etype == "finished":
            self.dashboard_tab.on_finished(event)
            self.automation_tab.on_finished(event)
            self.applied_jobs_tab.refresh()

        elif etype == "error":
            self.dashboard_tab.append_log_line("ERROR", event.get("message", "Unknown error"))
            self.dashboard_tab.on_finished(event)
            self.automation_tab.show_error(event.get("message", "Unknown error"))

    # ------------------------------------------------------------------ #
    # Branding / informational pages
    # ------------------------------------------------------------------ #

    def _open_singleton(self, key: str, factory) -> None:
        window = self._page_windows.get(key)
        if window is not None and window.winfo_exists():
            window.lift()
            window.focus_force()
            return
        self._page_windows[key] = factory(self)

    def open_about(self) -> None:
        self._open_singleton("about", AboutWindow)

    def open_about_developer(self) -> None:
        self._open_singleton("about_developer", AboutDeveloperWindow)

    def open_contact(self) -> None:
        self._open_singleton("contact", ContactWindow)

    def open_terms(self) -> None:
        self._open_singleton("terms", TermsWindow)

    def open_privacy(self) -> None:
        self._open_singleton("privacy", PrivacyWindow)

    def open_buy_me_a_coffee(self) -> None:
        self._open_singleton("buy_me_a_coffee", BuyMeACoffeeWindow)

    # ------------------------------------------------------------------ #
    # Shutdown
    # ------------------------------------------------------------------ #

    SHUTDOWN_JOIN_TIMEOUT_SECONDS = 15

    def _stop_background_work(self) -> None:
        self.scheduler.stop()
        if self.controller.is_running:
            self.controller.stop()
            # Wait for the background thread to actually finish closing
            # the browser before tearing down the window - otherwise the
            # interpreter can start exiting mid-async-cleanup, which
            # corrupts Playwright's connection state and prints a
            # spurious crash traceback on the way out.
            self.controller.join(timeout=self.SHUTDOWN_JOIN_TIMEOUT_SECONDS)

    def _on_close(self) -> None:
        logger.info("Shutting down Job Hunter")
        self._stop_background_work()
        self.exit_reason = "closed"
        self.destroy()

    def request_logout(self) -> None:
        """Ends the current session and tells main.py's mainloop to
        restart into a fresh login instead of exiting the process (see
        gui/tabs/settings_tab.py's Log Out button)."""
        logger.info("Logging out")
        self._stop_background_work()
        if self.api is not None:
            # Capture then clear SYNCHRONOUSLY: main.py's loop resumes
            # right after this method returns (destroy() ends
            # mainloop()) and must never see a stale, still-valid
            # session. The network revoke is best-effort and can safely
            # run on a background thread using the captured token.
            refresh_token = self.api.session.refresh_token
            self.api.session.clear()
            threading.Thread(target=self.api.revoke_session, args=(refresh_token,), daemon=True).start()
        self.db.clear_profile_cache()
        self.db.clear_resume_cache()
        self.db.clear_question_answers_cache()
        self.db.reset_sync_watermarks()
        self.exit_reason = "logout"
        self.destroy()
