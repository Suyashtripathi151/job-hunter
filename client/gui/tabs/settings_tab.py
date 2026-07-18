"""Settings tab: app-level preferences (theme, notifications, browser
options, retry policy), the account/subscription panel, and destructive
maintenance actions like resetting the saved Naukri session."""

from __future__ import annotations

import shutil
import threading
from tkinter import messagebox

import customtkinter as ctk

from config.config_manager import config
from gui.assets import get_logo_image
from gui.widgets.form_helpers import action_button, labeled_checkbox, labeled_combo, labeled_entry, section_label
from models.ai_settings import AISettings, POSITIVITY_LABELS
from utils.validators import parse_int
from utils.version import APP_VERSION

THEME_CHOICES = ["dark", "light", "system"]
COLOR_THEME_CHOICES = ["blue", "green", "dark-blue"]
BROWSER_CHANNEL_CHOICES = ["chrome", "msedge", "chromium"]
POSITIVITY_REVERSE = {v: k for k, v in POSITIVITY_LABELS.items()}


class SettingsTab(ctk.CTkFrame):
    def __init__(self, parent, app):
        super().__init__(parent, fg_color="transparent")
        self.app = app
        self.db = app.db

        self.scroll = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.scroll.pack(fill="both", expand=True)

        self._build()
        self.load()

    def _build(self) -> None:
        s = self.scroll
        row = 0

        section_label(s, "Appearance", row); row += 1
        self.theme_var = ctk.StringVar()
        labeled_combo(s, "Theme", row, THEME_CHOICES, self.theme_var); row += 1
        self.color_theme_var = ctk.StringVar()
        labeled_combo(s, "Color Theme (restart required)", row, COLOR_THEME_CHOICES, self.color_theme_var); row += 1

        section_label(s, "Notifications", row); row += 1
        self.notif_enabled = ctk.BooleanVar()
        labeled_checkbox(s, "Enable Desktop Notifications", row, self.notif_enabled); row += 1
        self.notif_submitted = ctk.BooleanVar()
        labeled_checkbox(s, "Notify on Application Submitted", row, self.notif_submitted); row += 1
        self.notif_finished = ctk.BooleanVar()
        labeled_checkbox(s, "Notify on Automation Finished", row, self.notif_finished); row += 1
        self.notif_error = ctk.BooleanVar()
        labeled_checkbox(s, "Notify on Error", row, self.notif_error); row += 1

        section_label(s, "Browser", row); row += 1
        self.browser_channel_var = ctk.StringVar()
        labeled_combo(s, "Browser Channel", row, BROWSER_CHANNEL_CHOICES, self.browser_channel_var); row += 1
        self.nav_timeout = labeled_entry(s, "Navigation Timeout (ms)", row); row += 1
        self.default_timeout = labeled_entry(s, "Default Action Timeout (ms)", row); row += 1

        section_label(s, "Error Recovery", row); row += 1
        self.max_retries = labeled_entry(s, "Max Retries on Network/Timeout Errors", row); row += 1
        self.retry_backoff = labeled_entry(s, "Retry Backoff (seconds)", row); row += 1

        section_label(s, "Chatbot Q&A History", row); row += 1
        qa_hint = ctk.CTkLabel(
            s,
            text="Keeps a local record of every screening question the chatbot asked and the answer "
                 "given (including whether it came from your profile, memory, AI, or you) - useful "
                 "for reviewing and improving answers later. Export or clear it from the Logs tab.",
            text_color="#a0a0a0", wraplength=700, justify="left",
        )
        qa_hint.grid(row=row, column=0, columnspan=2, sticky="w", padx=10, pady=(0, 10)); row += 1
        self.qa_logging_enabled = ctk.BooleanVar()
        labeled_checkbox(s, "Store Chatbot Questions & Answers", row, self.qa_logging_enabled); row += 1

        action_button(s, "Save Settings", self.save, row); row += 1

        section_label(s, "AI Question Answering", row); row += 1
        ai_hint = ctk.CTkLabel(
            s,
            text="When your profile rules don't cover a screening question, the Job Hunter server's "
                 "AI drafts an answer (grounded in your profile) before falling back to asking you. "
                 "Every answer is remembered after the first time, so the AI is only ever consulted "
                 "once per distinct question. Availability and daily limits depend on your plan.",
            text_color="#a0a0a0", wraplength=700, justify="left",
        )
        ai_hint.grid(row=row, column=0, columnspan=2, sticky="w", padx=10, pady=(0, 10)); row += 1

        positivity_hint = ctk.CTkLabel(
            s,
            text="AI Positivity Level controls how the AI answers PREFERENCE questions your profile "
                 "doesn't cover (relocation, shifts, travel, work-from-office, etc.). It never affects "
                 "factual answers - experience, salary, notice period, degree, skills, and visa status "
                 "are never invented at any level.",
            text_color="#a0a0a0", wraplength=700, justify="left",
        )
        positivity_hint.grid(row=row, column=0, columnspan=2, sticky="w", padx=10, pady=(6, 6)); row += 1
        self.ai_positivity_var = ctk.StringVar()
        labeled_combo(s, "AI Positivity Level", row, list(POSITIVITY_LABELS.values()), self.ai_positivity_var); row += 1

        action_button(s, "Save AI Settings", self.save_ai_settings, row); row += 1

        section_label(s, "Account & Subscription", row); row += 1
        self.account_label = ctk.CTkLabel(s, text="Not signed in.", text_color="#a0a0a0",
                                          anchor="w", justify="left", wraplength=700)
        self.account_label.grid(row=row, column=0, columnspan=2, sticky="w", padx=10, pady=(0, 10)); row += 1
        account_row = ctk.CTkFrame(s, fg_color="transparent")
        account_row.grid(row=row, column=0, columnspan=2, sticky="w", padx=10, pady=(0, 10)); row += 1
        ctk.CTkButton(account_row, text="Refresh Usage", command=self._refresh_account).pack(side="left", padx=4)
        ctk.CTkButton(account_row, text="Log Out", fg_color="#8a2b2b", command=self._logout).pack(side="left", padx=4)

        section_label(s, "Maintenance", row); row += 1
        self.data_dir_label = ctk.CTkLabel(s, text="", text_color="#a0a0a0", anchor="w", justify="left")
        self.data_dir_label.grid(row=row, column=0, columnspan=2, sticky="w", padx=10, pady=(0, 10)); row += 1

        maint_row = ctk.CTkFrame(s, fg_color="transparent")
        maint_row.grid(row=row, column=0, columnspan=2, sticky="w", padx=10, pady=10); row += 1
        ctk.CTkButton(
            maint_row, text="Reset Saved Naukri Session", fg_color="#8a2b2b", command=self._reset_session
        ).pack(side="left", padx=4)

        section_label(s, "About", row); row += 1
        about_row = ctk.CTkFrame(s, fg_color="transparent")
        about_row.grid(row=row, column=0, columnspan=2, sticky="w", padx=10, pady=(0, 10)); row += 1
        logo = get_logo_image("icon_64.png", (32, 32))
        if logo is not None:
            ctk.CTkLabel(about_row, image=logo, text="").pack(side="left", padx=(0, 10))
        about_text = ctk.CTkFrame(about_row, fg_color="transparent")
        about_text.pack(side="left")
        ctk.CTkLabel(
            about_text, text=f"Job-Hunter v{APP_VERSION}", font=ctk.CTkFont(weight="bold"), anchor="w",
        ).pack(anchor="w")
        ctk.CTkLabel(about_text, text="© 2026 JesterClub", text_color="#a0a0a0", anchor="w").pack(anchor="w")

        about_buttons = ctk.CTkFrame(s, fg_color="transparent")
        about_buttons.grid(row=row, column=0, columnspan=2, sticky="w", padx=10, pady=(0, 10)); row += 1
        ctk.CTkButton(about_buttons, text="About", command=self.app.open_about).pack(side="left", padx=4)
        ctk.CTkButton(
            about_buttons, text="☕ Buy Me a Coffee", command=self.app.open_buy_me_a_coffee,
        ).pack(side="left", padx=4)

    def load(self) -> None:
        self.theme_var.set(config.get("app.theme", "dark"))
        self.color_theme_var.set(config.get("app.color_theme", "blue"))
        self.notif_enabled.set(config.get("notifications.enabled", True))
        self.notif_submitted.set(config.get("notifications.on_application_submitted", True))
        self.notif_finished.set(config.get("notifications.on_automation_finished", True))
        self.notif_error.set(config.get("notifications.on_error", True))
        self.browser_channel_var.set(config.get("browser.channel", "chrome"))
        self.nav_timeout.insert(0, str(config.get("browser.navigation_timeout_ms", 45000)))
        self.default_timeout.insert(0, str(config.get("browser.default_timeout_ms", 30000)))
        self.max_retries.insert(0, str(config.get("retry.max_retries", 3)))
        self.retry_backoff.insert(0, str(config.get("retry.retry_backoff_seconds", 5)))

        data_dir = config.resolve_path("app.data_dir")
        db_file = config.resolve_path("app.db_file")
        self.data_dir_label.configure(text=f"Data directory: {data_dir}\nDatabase file: {db_file}")

        self.qa_logging_enabled.set(config.get("qa_logging.enabled", True))

        ai_settings = AISettings.from_row(self.db.get_ai_settings())
        self.ai_positivity_var.set(POSITIVITY_LABELS.get(ai_settings.positivity_level, POSITIVITY_LABELS["balanced"]))
        self._refresh_account()

    def save(self) -> None:
        config.set("app.theme", self.theme_var.get(), persist=False)
        config.set("app.color_theme", self.color_theme_var.get(), persist=False)
        config.set("notifications.enabled", self.notif_enabled.get(), persist=False)
        config.set("notifications.on_application_submitted", self.notif_submitted.get(), persist=False)
        config.set("notifications.on_automation_finished", self.notif_finished.get(), persist=False)
        config.set("notifications.on_error", self.notif_error.get(), persist=False)
        config.set("browser.channel", self.browser_channel_var.get(), persist=False)
        config.set("browser.navigation_timeout_ms", parse_int(self.nav_timeout.get(), 45000), persist=False)
        config.set("browser.default_timeout_ms", parse_int(self.default_timeout.get(), 30000), persist=False)
        config.set("retry.max_retries", parse_int(self.max_retries.get(), 3), persist=False)
        config.set("retry.retry_backoff_seconds", parse_int(self.retry_backoff.get(), 5), persist=False)
        config.set("qa_logging.enabled", self.qa_logging_enabled.get(), persist=False)
        config.save()

        ctk.set_appearance_mode(self.theme_var.get())
        messagebox.showinfo("Saved", "Settings saved. Color theme changes take effect after restarting the app.")

    def save_ai_settings(self) -> None:
        settings = AISettings(
            positivity_level=POSITIVITY_REVERSE.get(self.ai_positivity_var.get(), "balanced"),
        )
        self.db.save_ai_settings(settings.to_row())
        messagebox.showinfo("Saved", "AI settings saved successfully.")

    # ------------------------------------------------------------------ #
    # Account & subscription
    # ------------------------------------------------------------------ #

    def _refresh_account(self) -> None:
        api = getattr(self.app, "api", None)
        if api is None or not api.enabled:
            self.account_label.configure(text="Server mode is disabled (legacy local mode).")
            return
        user = api.session.user
        if not user:
            self.account_label.configure(text="Not signed in.")
            return
        self.account_label.configure(text=f"Signed in as {user.get('email', '?')} - loading usage...")
        threading.Thread(target=self._account_worker, args=(api,), daemon=True).start()

    def _account_worker(self, api) -> None:
        try:
            me = api.get_me()
        except Exception as exc:
            self.after(0, lambda: self.account_label.configure(
                text=f"Signed in as {api.session.user.get('email', '?')} - "
                     f"could not load subscription info ({exc})."))
            return
        lic = me.get("license") or {}
        usage = me.get("usage") or {}
        limits = lic.get("limits") or {}
        status = "Active" if lic.get("active") else f"NOT ACTIVE ({lic.get('status', 'unknown')})"
        expires = lic.get("expires_at") or "never"
        text = (
            f"Signed in as {me['user']['email']}\n"
            f"Plan: {lic.get('plan') or '-'}    Status: {status}    Expires: {expires}\n"
            f"Applications today: {usage.get('applications_today', 0)} / "
            f"{limits.get('max_applications_per_day', '-')}\n"
            f"AI requests today: {usage.get('ai_today', 0)} / {limits.get('max_ai_requests_per_day', '-')}"
            f"    This month: {usage.get('ai_month', 0)} / {limits.get('max_ai_requests_per_month', '-')}"
        )
        self.after(0, lambda: self.account_label.configure(text=text))

    def _logout(self) -> None:
        api = getattr(self.app, "api", None)
        if api is None or not api.enabled:
            return
        if self.app.controller.is_running:
            messagebox.showwarning("Automation Running", "Stop automation before logging out.")
            return
        if not messagebox.askyesno("Log Out", "Log out of your Job Hunter account? "
                                              "The app will close; you'll sign in on the next launch."):
            return
        threading.Thread(target=api.logout, daemon=True).start()
        self.app.after(500, self.app._on_close)

    def _reset_session(self) -> None:
        if self.app.controller.is_running:
            messagebox.showwarning("Automation Running", "Stop automation before resetting the session.")
            return
        if not messagebox.askyesno(
            "Confirm Reset",
            "This deletes the locally saved Naukri browser session. You will need to log in "
            "manually again on the next run. Continue?",
        ):
            return
        profile_dir = config.resolve_path("app.data_dir") / "browser_profile"
        shutil.rmtree(profile_dir, ignore_errors=True)
        messagebox.showinfo("Session Reset", "Saved session cleared. You will be prompted to log in on the next run.")
