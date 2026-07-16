"""Settings tab: app-level preferences (theme, notifications, browser
options, retry policy) plus destructive maintenance actions like
resetting the saved Naukri session."""

from __future__ import annotations

import shutil
from tkinter import messagebox

import customtkinter as ctk

from config.config_manager import config
from gui.widgets.form_helpers import action_button, labeled_checkbox, labeled_combo, labeled_entry, section_label
from models.ai_settings import AISettings, POSITIVITY_LABELS, PROVIDER_LABELS
from utils.validators import parse_int

THEME_CHOICES = ["dark", "light", "system"]
COLOR_THEME_CHOICES = ["blue", "green", "dark-blue"]
BROWSER_CHANNEL_CHOICES = ["chrome", "msedge", "chromium"]
PROVIDER_REVERSE = {v: k for k, v in PROVIDER_LABELS.items()}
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
            text="Optional: when your profile rules don't cover a screening question, let an AI model "
                 "draft an answer (grounded in your profile) before falling back to asking you. Every "
                 "answer is remembered locally after the first time, so the AI is only ever consulted "
                 "once per distinct question. 'No AI' keeps the original rule-based-only behavior.",
            text_color="#a0a0a0", wraplength=700, justify="left",
        )
        ai_hint.grid(row=row, column=0, columnspan=2, sticky="w", padx=10, pady=(0, 10)); row += 1

        self.ai_provider_var = ctk.StringVar()
        self.ai_provider_combo = labeled_combo(s, "AI Mode", row, list(PROVIDER_LABELS.values()), self.ai_provider_var)
        self.ai_provider_combo.configure(command=self._on_ai_provider_changed)
        row += 1
        self.ai_api_key = labeled_entry(s, "API Key (OpenAI / Claude only)", row, show="*"); row += 1
        self.ai_ollama_base_url = labeled_entry(s, "Ollama Base URL", row, placeholder="http://localhost:11434"); row += 1
        self.ai_ollama_model = labeled_entry(s, "Ollama Model", row, placeholder="llama3"); row += 1
        self.ai_openai_model = labeled_entry(s, "OpenAI Model", row, placeholder="gpt-4o-mini"); row += 1
        self.ai_claude_model = labeled_entry(s, "Claude Model", row, placeholder="claude-sonnet-5"); row += 1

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

        section_label(s, "Maintenance", row); row += 1
        self.data_dir_label = ctk.CTkLabel(s, text="", text_color="#a0a0a0", anchor="w", justify="left")
        self.data_dir_label.grid(row=row, column=0, columnspan=2, sticky="w", padx=10, pady=(0, 10)); row += 1

        maint_row = ctk.CTkFrame(s, fg_color="transparent")
        maint_row.grid(row=row, column=0, columnspan=2, sticky="w", padx=10, pady=10); row += 1
        ctk.CTkButton(
            maint_row, text="Reset Saved Naukri Session", fg_color="#8a2b2b", command=self._reset_session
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
        self.ai_provider_var.set(PROVIDER_LABELS.get(ai_settings.provider, PROVIDER_LABELS["none"]))
        self.ai_api_key.insert(0, ai_settings.api_key)
        self.ai_ollama_base_url.insert(0, ai_settings.ollama_base_url)
        self.ai_ollama_model.insert(0, ai_settings.ollama_model)
        self.ai_openai_model.insert(0, ai_settings.openai_model)
        self.ai_claude_model.insert(0, ai_settings.claude_model)
        self.ai_positivity_var.set(POSITIVITY_LABELS.get(ai_settings.positivity_level, POSITIVITY_LABELS["balanced"]))
        self._on_ai_provider_changed()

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

    def _on_ai_provider_changed(self, _value: str | None = None) -> None:
        provider = PROVIDER_REVERSE.get(self.ai_provider_var.get(), "none")
        self.ai_api_key.configure(state="normal" if provider in ("openai", "claude") else "disabled")
        self.ai_ollama_base_url.configure(state="normal" if provider == "ollama" else "disabled")
        self.ai_ollama_model.configure(state="normal" if provider == "ollama" else "disabled")
        self.ai_openai_model.configure(state="normal" if provider == "openai" else "disabled")
        self.ai_claude_model.configure(state="normal" if provider == "claude" else "disabled")

    def save_ai_settings(self) -> None:
        provider = PROVIDER_REVERSE.get(self.ai_provider_var.get(), "none")
        if provider in ("openai", "claude") and not self.ai_api_key.get().strip():
            messagebox.showerror("Missing API Key", f"Please enter an API key for {self.ai_provider_var.get()}.")
            return

        settings = AISettings(
            provider=provider,
            api_key=self.ai_api_key.get().strip(),
            ollama_base_url=self.ai_ollama_base_url.get().strip() or "http://localhost:11434",
            ollama_model=self.ai_ollama_model.get().strip() or "llama3",
            openai_model=self.ai_openai_model.get().strip() or "gpt-4o-mini",
            claude_model=self.ai_claude_model.get().strip() or "claude-sonnet-5",
            positivity_level=POSITIVITY_REVERSE.get(self.ai_positivity_var.get(), "balanced"),
        )
        self.db.save_ai_settings(settings.to_row())
        messagebox.showinfo("Saved", "AI settings saved successfully.")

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
