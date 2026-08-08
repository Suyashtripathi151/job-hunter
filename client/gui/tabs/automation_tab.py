"""
Automation tab: run behavior settings, scheduler configuration, saved
search templates (one-click run), manual run controls, and the
human-in-the-loop prompts for login/CAPTCHA/OTP and unrecognized
screening questions.
"""

from __future__ import annotations

from tkinter import messagebox

import customtkinter as ctk

from gui.widgets.feature_gate import apply_feature_gate, feature_enabled
from gui.widgets.form_helpers import (
    action_button, labeled_checkbox, labeled_combo, labeled_entry, section_label,
)
from gui.widgets.table import DataTable
from models.automation_settings import AutomationSettings
from models.filters import JobFilters
from utils.validators import parse_int

SCHEDULE_LABELS = {"manual": "Manual (only when I click Start)", "daily": "Daily", "hourly": "Hourly", "custom": "Custom Interval"}
SCHEDULE_REVERSE = {v: k for k, v in SCHEDULE_LABELS.items()}


class SearchTemplateDialog(ctk.CTkToplevel):
    def __init__(self, parent, name: str = "", keywords: str = ""):
        super().__init__(parent)
        self.title("Search Template")
        self.geometry("420x220")
        self.grab_set()
        self.resizable(False, False)
        self.result: dict | None = None

        ctk.CTkLabel(self, text="Template Name").pack(anchor="w", padx=16, pady=(16, 2))
        self.name_entry = ctk.CTkEntry(self, width=380)
        self.name_entry.insert(0, name)
        self.name_entry.pack(padx=16)

        ctk.CTkLabel(self, text="Keywords (comma-separated)").pack(anchor="w", padx=16, pady=(12, 2))
        self.keywords_entry = ctk.CTkEntry(self, width=380)
        self.keywords_entry.insert(0, keywords)
        self.keywords_entry.pack(padx=16)

        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(fill="x", padx=16, pady=20)
        ctk.CTkButton(row, text="Cancel", fg_color="#3a3a3a", command=self.destroy).pack(side="right", padx=4)
        ctk.CTkButton(row, text="Save", command=self._save).pack(side="right", padx=4)

    def _save(self) -> None:
        name = self.name_entry.get().strip()
        if not name:
            messagebox.showerror("Missing Name", "Please enter a template name.")
            return
        self.result = {"name": name, "keywords": self.keywords_entry.get().strip()}
        self.destroy()


class AutomationTab(ctk.CTkFrame):
    def __init__(self, parent, app):
        super().__init__(parent, fg_color="transparent")
        self.app = app
        self.db = app.db

        self.scroll = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.scroll.pack(fill="both", expand=True)

        self._build()
        self.load()
        self.refresh_templates()

    # ------------------------------------------------------------------ #
    # Build
    # ------------------------------------------------------------------ #

    def _build(self) -> None:
        s = self.scroll

        self.manual_frame = ctk.CTkFrame(s, fg_color="#5c3d00", corner_radius=10)
        ctk.CTkLabel(
            self.manual_frame,
            text="Manual action required: please log in to Naukri in the browser window "
                 "(complete any CAPTCHA/OTP yourself), then click Continue.",
            wraplength=760, justify="left",
        ).pack(side="left", padx=14, pady=12)
        ctk.CTkButton(self.manual_frame, text="I've Logged In - Continue", command=self._confirm_manual_step).pack(
            side="right", padx=14, pady=12
        )

        self.question_frame = ctk.CTkFrame(s, fg_color="#003d5c", corner_radius=10)
        self.question_label = ctk.CTkLabel(
            self.question_frame, text="", wraplength=760, justify="left", font=ctk.CTkFont(size=14, weight="bold"),
        )
        self.question_label.pack(anchor="w", padx=14, pady=(12, 2))
        self.question_meta_label = ctk.CTkLabel(
            self.question_frame, text="", wraplength=760, justify="left", text_color="#9fc3d6",
        )
        self.question_meta_label.pack(anchor="w", padx=14)
        self.ai_suggestion_label = ctk.CTkLabel(
            self.question_frame, text="", wraplength=760, justify="left", text_color="#9fe0a0",
        )
        self.ai_suggestion_label.pack(anchor="w", padx=14, pady=(6, 2))
        q_row = ctk.CTkFrame(self.question_frame, fg_color="transparent")
        q_row.pack(fill="x", padx=14, pady=(4, 12))
        self.question_answer_entry = ctk.CTkEntry(q_row, width=360, placeholder_text="Your answer")
        self.question_answer_entry.pack(side="left")
        self.accept_ai_btn = ctk.CTkButton(q_row, text="Accept AI Answer", fg_color="#2e7d32", command=self._accept_ai)
        self.accept_ai_btn.pack(side="left", padx=6)
        ctk.CTkButton(q_row, text="Submit", command=self._submit_manual_answer).pack(side="left", padx=6)
        ctk.CTkButton(q_row, text="Skip", fg_color="#6b6b6b", command=self._skip_manual_answer).pack(side="left", padx=6)
        self._pending_request_id: str | None = None
        self._pending_options: list[str] = []
        self._pending_ai_suggestion: str | None = None

        row = 0
        section_label(s, "Run Controls", row); row += 1
        control_row = ctk.CTkFrame(s, fg_color="transparent")
        control_row.grid(row=row, column=0, columnspan=2, sticky="w", padx=10, pady=6)
        row += 1
        self.start_btn = ctk.CTkButton(control_row, text="Start Automation", command=self._start)
        self.start_btn.pack(side="left", padx=4)
        self.pause_btn = ctk.CTkButton(control_row, text="Pause", command=self._pause)
        self.pause_btn.pack(side="left", padx=4)
        self.resume_btn = ctk.CTkButton(control_row, text="Resume", command=self._resume)
        self.resume_btn.pack(side="left", padx=4)
        self.stop_btn = ctk.CTkButton(control_row, text="Stop", fg_color="#8a2b2b", command=self._stop)
        self.stop_btn.pack(side="left", padx=4)
        self.run_status_label = ctk.CTkLabel(control_row, text="Status: Idle")
        self.run_status_label.pack(side="left", padx=16)

        # Batch progress bar (Phase 2: applying to the collected job list)
        batch_row = ctk.CTkFrame(s, fg_color="transparent")
        batch_row.grid(row=row, column=0, columnspan=2, sticky="ew", padx=10, pady=(0, 6))
        batch_row.grid_columnconfigure(1, weight=1)
        row += 1
        self.batch_label = ctk.CTkLabel(batch_row, text="", text_color="#a0a0a0", width=160, anchor="w")
        self.batch_label.grid(row=0, column=0, sticky="w")
        self.batch_bar = ctk.CTkProgressBar(batch_row)
        self.batch_bar.set(0)
        self.batch_bar.grid(row=0, column=1, sticky="ew", padx=(8, 0))

        section_label(s, "Behavior Settings", row); row += 1
        self.apply_automatically = ctk.BooleanVar()
        labeled_checkbox(s, "Apply Automatically (uncheck to only search & preview)", row, self.apply_automatically); row += 1
        self.max_per_day = labeled_entry(s, "Maximum Applications per Day", row); row += 1
        self.delay_min = labeled_entry(s, "Delay Between Applications - Min (seconds)", row); row += 1
        self.delay_max = labeled_entry(s, "Delay Between Applications - Max (seconds)", row); row += 1
        self.random_delay = ctk.BooleanVar()
        labeled_checkbox(s, "Randomize Delay", row, self.random_delay); row += 1
        self.scroll_like_human = ctk.BooleanVar()
        labeled_checkbox(s, "Scroll Like Human", row, self.scroll_like_human); row += 1
        self.random_mouse_movement = ctk.BooleanVar()
        labeled_checkbox(s, "Random Mouse Movement", row, self.random_mouse_movement); row += 1
        self.pause_after_x = labeled_entry(s, "Pause After Every X Applications", row); row += 1
        self.pause_duration = labeled_entry(s, "Pause Duration (seconds)", row); row += 1
        self.stop_after_x = labeled_entry(s, "Stop After X Successful Applications (0 = no limit)", row); row += 1
        self.headless = ctk.BooleanVar()
        labeled_checkbox(s, "Run Browser Headless (no visible window, after first login)", row, self.headless); row += 1
        self.manual_answer_timeout = labeled_entry(
            s, "Manual Answer Timeout - minutes (0 = wait forever)", row
        ); row += 1

        section_label(s, "Scheduler", row); row += 1
        self.schedule_mode_var = ctk.StringVar(value=SCHEDULE_LABELS["manual"])
        self.schedule_mode_combo = labeled_combo(s, "Schedule Mode", row, list(SCHEDULE_LABELS.values()), self.schedule_mode_var); row += 1
        self.schedule_time = labeled_entry(s, "Daily Run Time (HH:MM, 24h)", row); row += 1
        self.schedule_interval = labeled_entry(s, "Custom Interval (minutes)", row); row += 1

        self.scheduler_gate_row = ctk.CTkFrame(s, fg_color="transparent")
        self.scheduler_gate_row.grid(row=row, column=0, columnspan=2, sticky="w", padx=10, pady=(0, 6))
        row += 1
        self.scheduler_banner = ctk.CTkLabel(self.scheduler_gate_row, text="", text_color="#e0a000", wraplength=560, justify="left")
        self.scheduler_banner.pack(side="left")
        self.scheduler_upgrade_btn = ctk.CTkButton(
            self.scheduler_gate_row, text="Upgrade Plan", width=120, command=lambda: self.app.tabview.set("Plan"),
        )
        self.scheduler_upgrade_btn.pack(side="left", padx=(10, 0))
        self.scheduler_gate_row.grid_remove()

        action_button(s, "Save Automation Settings", self.save, row); row += 1

        section_label(s, "Search Templates", row); row += 1
        template_btn_row = ctk.CTkFrame(s, fg_color="transparent")
        template_btn_row.grid(row=row, column=0, columnspan=2, sticky="w", padx=10, pady=6)
        row += 1
        ctk.CTkButton(template_btn_row, text="New Template", command=self._add_template).pack(side="left", padx=4)
        ctk.CTkButton(template_btn_row, text="Run Selected", command=self._run_template).pack(side="left", padx=4)
        ctk.CTkButton(template_btn_row, text="Delete Selected", fg_color="#8a2b2b", command=self._delete_template).pack(
            side="left", padx=4
        )

        self.template_table = DataTable(
            s, columns=[("name", "Name", 200), ("keywords", "Keywords", 320), ("last_run_at", "Last Run", 180)],
        )
        self.template_table.grid(row=row, column=0, columnspan=2, sticky="nsew", padx=10, pady=(0, 20))
        row += 1

    # ------------------------------------------------------------------ #
    # Settings load/save
    # ------------------------------------------------------------------ #

    def load(self) -> None:
        settings = AutomationSettings.from_row(self.db.get_automation_settings())
        self.apply_automatically.set(settings.apply_automatically)
        self.max_per_day.insert(0, str(settings.max_applications_per_day))
        self.delay_min.insert(0, str(settings.delay_min_seconds))
        self.delay_max.insert(0, str(settings.delay_max_seconds))
        self.random_delay.set(settings.random_delay)
        self.scroll_like_human.set(settings.scroll_like_human)
        self.random_mouse_movement.set(settings.random_mouse_movement)
        self.pause_after_x.insert(0, str(settings.pause_after_x_applications))
        self.pause_duration.insert(0, str(settings.pause_duration_seconds))
        self.stop_after_x.insert(0, str(settings.stop_after_x_successful))
        self.headless.set(settings.headless)
        self.manual_answer_timeout.insert(0, str(settings.manual_answer_timeout_minutes))
        self.schedule_mode_var.set(SCHEDULE_LABELS.get(settings.schedule_mode, "Manual (only when I click Start)"))
        self.schedule_time.insert(0, settings.schedule_time)
        self.schedule_interval.insert(0, str(settings.schedule_interval_minutes))
        apply_feature_gate(
            self.app, "scheduler",
            [self.schedule_mode_combo, self.schedule_time, self.schedule_interval],
            self.scheduler_gate_row, self.scheduler_banner,
        )

    def save(self) -> None:
        schedule_mode = SCHEDULE_REVERSE.get(self.schedule_mode_var.get(), "manual")
        if not feature_enabled(self.app, "scheduler"):
            # Downgraded plan: don't let a schedule set before the
            # downgrade keep running unattended just because the combo's
            # last-loaded value was never "manual".
            schedule_mode = "manual"
        settings = AutomationSettings(
            apply_automatically=self.apply_automatically.get(),
            max_applications_per_day=parse_int(self.max_per_day.get(), 20),
            delay_min_seconds=parse_int(self.delay_min.get(), 8),
            delay_max_seconds=parse_int(self.delay_max.get(), 25),
            random_delay=self.random_delay.get(),
            scroll_like_human=self.scroll_like_human.get(),
            random_mouse_movement=self.random_mouse_movement.get(),
            pause_after_x_applications=parse_int(self.pause_after_x.get(), 10),
            pause_duration_seconds=parse_int(self.pause_duration.get(), 120),
            stop_after_x_successful=parse_int(self.stop_after_x.get(), 0),
            schedule_mode=schedule_mode,
            schedule_time=self.schedule_time.get().strip() or "09:00",
            schedule_interval_minutes=parse_int(self.schedule_interval.get(), 60),
            headless=self.headless.get(),
            manual_answer_timeout_minutes=parse_int(self.manual_answer_timeout.get(), 10),
        )
        self.db.save_automation_settings(settings.to_row())
        messagebox.showinfo("Saved", "Automation settings saved successfully.")

    # ------------------------------------------------------------------ #
    # Run controls
    # ------------------------------------------------------------------ #

    def _start(self) -> None:
        if self.app.controller.is_running:
            return
        if not self.db.get_resumes():
            messagebox.showwarning("No Resumes", "Please upload at least one resume in the Resume tab first.")
            return
        started = self.app.controller.start({})
        if started:
            self.run_status_label.configure(text="Status: Running")
            self.start_btn.configure(state="disabled")

    def _pause(self) -> None:
        self.app.controller.pause()
        self.run_status_label.configure(text="Status: Paused")

    def _resume(self) -> None:
        self.app.controller.resume()
        self.run_status_label.configure(text="Status: Running")

    def _stop(self) -> None:
        self.app.controller.stop()
        self.run_status_label.configure(text="Status: Stopping...")

    def update_progress(self, event: dict) -> None:
        self.run_status_label.configure(
            text=f"Status: Running (Applied {event.get('applied', 0)}, "
                 f"Skipped {event.get('skipped', 0)}, Failed {event.get('failed', 0)})"
        )

    def set_activity(self, message: str) -> None:
        """Live current-step line so long waits read as progress, not a hang."""
        self.run_status_label.configure(text=f"Now: {message[:80]}")

    def set_batch(self, collected: int, total: int) -> None:
        self.batch_label.configure(text=f"Batch: {total} of {collected} found")
        self.batch_bar.set(0)

    def set_batch_progress(self, current: int, total: int) -> None:
        self.batch_label.configure(text=f"Job {current} of {total}")
        self.batch_bar.set(current / total if total else 0)

    def on_finished(self, event: dict) -> None:
        self.run_status_label.configure(text="Status: Idle")
        self.start_btn.configure(state="normal")
        self.batch_bar.set(0)
        self.batch_label.configure(text="")
        self.manual_frame.grid_forget()
        self.question_frame.grid_forget()
        self.refresh_templates()

    def show_error(self, message: str) -> None:
        messagebox.showerror("Automation Error", message)
        self.run_status_label.configure(text="Status: Idle")
        self.start_btn.configure(state="normal")

    # ------------------------------------------------------------------ #
    # Manual intervention prompts
    # ------------------------------------------------------------------ #

    def show_manual_login_prompt(self) -> None:
        self.manual_frame.grid(row=0, column=0, columnspan=2, sticky="ew", padx=10, pady=10)

    def _confirm_manual_step(self) -> None:
        self.manual_frame.grid_forget()
        self.app.controller.confirm_manual_step()

    def show_manual_question_prompt(self, event: dict) -> None:
        """Rich manual dialog: question, detected input type, available
        options, and the AI's suggestion/confidence/reasoning, so the
        user can Accept the AI answer, type their own, or Skip."""
        self._pending_request_id = event.get("request_id")
        self._pending_options = list(event.get("options") or [])
        self._pending_ai_suggestion = event.get("ai_suggestion")

        self.question_label.configure(text=f"Answer needed: \"{event.get('question', '')}\"")

        meta = f"Input type: {event.get('input_type', 'text')}"
        if self._pending_options:
            meta += "     Options: " + ", ".join(self._pending_options)
        self.question_meta_label.configure(text=meta)

        if self._pending_ai_suggestion:
            conf = event.get("ai_confidence", 0.0) or 0.0
            reasoning = event.get("ai_reasoning") or ""
            txt = f"AI suggests: \"{self._pending_ai_suggestion}\"   (confidence {conf:.0%})"
            if reasoning:
                txt += f"\nReasoning: {reasoning}"
            self.ai_suggestion_label.configure(text=txt)
            self.accept_ai_btn.configure(state="normal")
        else:
            self.ai_suggestion_label.configure(text="AI had no confident suggestion — please answer below.")
            self.accept_ai_btn.configure(state="disabled")

        self.question_answer_entry.delete(0, "end")
        if self._pending_ai_suggestion:
            self.question_answer_entry.insert(0, self._pending_ai_suggestion)
        self.question_frame.grid(row=1, column=0, columnspan=2, sticky="ew", padx=10, pady=10)

    def _resolve_manual(self, answer: str) -> None:
        if not self._pending_request_id:
            return
        self.app.controller.provide_manual_answer(self._pending_request_id, answer)
        self._pending_request_id = None
        self.question_frame.grid_forget()

    def _submit_manual_answer(self) -> None:
        if not self._pending_request_id:
            return
        answer = self.question_answer_entry.get().strip()
        if not answer:
            messagebox.showwarning("Empty Answer", "Please enter an answer, click Accept AI Answer, or Skip.")
            return
        self._resolve_manual(answer)

    def _accept_ai(self) -> None:
        if self._pending_ai_suggestion:
            self._resolve_manual(self._pending_ai_suggestion)

    def _skip_manual_answer(self) -> None:
        # Prefer a real "skip" option when the widget offers one; else
        # submit empty (the apply flow marks that job failed and moves on).
        skip = next((o for o in self._pending_options if "skip" in o.lower()), "")
        self._resolve_manual(skip)

    def hide_manual_question_prompt(self, request_id: str | None) -> None:
        """Called when the bot gives up waiting for an answer (see
        AutomationSettings.manual_answer_timeout_minutes) so a stale
        prompt doesn't linger on screen for a question that's already
        moved on to the next job."""
        if request_id is not None and request_id != self._pending_request_id:
            return
        self._pending_request_id = None
        self.question_frame.grid_forget()

    # ------------------------------------------------------------------ #
    # Search templates
    # ------------------------------------------------------------------ #

    def refresh_templates(self) -> None:
        self._templates_cache = self.db.get_search_templates()
        rows = [
            {"name": t["name"], "keywords": t["keywords"], "last_run_at": t["last_run_at"] or "Never"}
            for t in self._templates_cache
        ]
        self.template_table.set_rows(rows)

    def _selected_template(self) -> dict | None:
        selected = self.template_table.get_selected_values()
        if not selected:
            return None
        for t in self._templates_cache:
            if t["name"] == selected["name"]:
                return t
        return None

    def _add_template(self) -> None:
        dialog = SearchTemplateDialog(self)
        self.wait_window(dialog)
        if not dialog.result:
            return
        current_filters = JobFilters.from_row(self.db.get_filters())
        self.db.save_search_template(dialog.result["name"], dialog.result["keywords"], current_filters.to_row())
        self.refresh_templates()

    def _run_template(self) -> None:
        template = self._selected_template()
        if not template:
            messagebox.showwarning("No Selection", "Select a search template to run.")
            return
        if not self.db.get_resumes():
            messagebox.showwarning("No Resumes", "Please upload at least one resume in the Resume tab first.")
            return
        started = self.app.controller.start({"keywords": template["keywords"], "filters": template["filters"]})
        if started:
            self.db.touch_search_template(template["id"])
            self.run_status_label.configure(text=f"Status: Running template '{template['name']}'")
            self.refresh_templates()

    def _delete_template(self) -> None:
        template = self._selected_template()
        if not template:
            messagebox.showwarning("No Selection", "Select a search template to delete.")
            return
        if not messagebox.askyesno("Confirm Delete", f"Delete search template '{template['name']}'?"):
            return
        self.db.delete_search_template(template["id"])
        self.refresh_templates()
