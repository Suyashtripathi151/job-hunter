"""Dashboard tab: at-a-glance stats, run controls, a live activity feed,
and a compact reports panel (top companies / common failure reasons).

Stats and the export are sourced from the server (the centralized,
multi-device source of truth for applied-job history) whenever the API
is reachable, falling back to the local applied_jobs cache - which
exists only so the automation engine can dedupe/apply offline - when
it isn't."""

from __future__ import annotations

import threading
from datetime import datetime, timedelta
from tkinter import messagebox

import customtkinter as ctk

from utils.csv_export import export_rows_to_csv
from utils.logger import get_logger

logger = get_logger(__name__)

STAT_REFRESH_MS = 30_000


class StatCard(ctk.CTkFrame):
    def __init__(self, parent, title: str):
        super().__init__(parent, corner_radius=10, fg_color="#232323")
        self.title_label = ctk.CTkLabel(self, text=title, text_color="#a0a0a0", font=ctk.CTkFont(size=12))
        self.title_label.pack(anchor="w", padx=14, pady=(12, 0))
        self.value_label = ctk.CTkLabel(self, text="--", font=ctk.CTkFont(size=26, weight="bold"))
        self.value_label.pack(anchor="w", padx=14, pady=(0, 12))

    def set_value(self, value) -> None:
        self.value_label.configure(text=str(value))


class DashboardTab(ctk.CTkFrame):
    def __init__(self, parent, app):
        super().__init__(parent, fg_color="transparent")
        self.app = app
        self.db = app.db
        self._last_export_rows: list[dict] = []

        self._build()
        self.refresh_stats()
        self._schedule_refresh()

    def _build(self) -> None:
        header = ctk.CTkLabel(self, text="Dashboard", font=ctk.CTkFont(size=22, weight="bold"))
        header.grid(row=0, column=0, columnspan=4, sticky="w", padx=16, pady=(16, 8))

        stats_frame = ctk.CTkFrame(self, fg_color="transparent")
        stats_frame.grid(row=1, column=0, columnspan=4, sticky="ew", padx=16)
        for i in range(4):
            stats_frame.grid_columnconfigure(i, weight=1)

        self.card_today = StatCard(stats_frame, "Applications Today")
        self.card_week = StatCard(stats_frame, "This Week")
        self.card_success = StatCard(stats_frame, "Success Rate")
        self.card_total = StatCard(stats_frame, "Total Applied")
        for i, card in enumerate([self.card_today, self.card_week, self.card_success, self.card_total]):
            card.grid(row=0, column=i, sticky="ew", padx=8, pady=8)

        controls = ctk.CTkFrame(self, fg_color="#232323", corner_radius=10)
        controls.grid(row=2, column=0, columnspan=4, sticky="ew", padx=16, pady=12)

        self.status_label = ctk.CTkLabel(controls, text="Idle", font=ctk.CTkFont(size=14, weight="bold"))
        self.status_label.pack(side="left", padx=16, pady=14)

        self.progress_label = ctk.CTkLabel(controls, text="Applied: 0   Skipped: 0   Failed: 0")
        self.progress_label.pack(side="left", padx=16)

        self.start_button = ctk.CTkButton(controls, text="Start Automation", command=self._start)
        self.start_button.pack(side="right", padx=8, pady=10)
        self.stop_button = ctk.CTkButton(controls, text="Stop", fg_color="#8a2b2b", command=self._stop)
        self.stop_button.pack(side="right", padx=8, pady=10)

        # Batch progress: filled during Phase 2 (applying to the fixed
        # job list collected from search) so "job X of N" is visible.
        batch_strip = ctk.CTkFrame(controls, fg_color="transparent")
        batch_strip.pack(side="bottom", fill="x", padx=16, pady=(0, 10))
        self.batch_label = ctk.CTkLabel(batch_strip, text="", anchor="w", text_color="#a0a0a0")
        self.batch_label.pack(side="left")
        self.batch_bar = ctk.CTkProgressBar(batch_strip)
        self.batch_bar.set(0)
        self.batch_bar.pack(side="right", fill="x", expand=True, padx=(12, 0))

        feed_label = ctk.CTkLabel(self, text="Recent Activity", font=ctk.CTkFont(size=15, weight="bold"))
        feed_label.grid(row=3, column=0, columnspan=3, sticky="w", padx=16, pady=(6, 4))

        self.feed = ctk.CTkTextbox(self, height=260)
        self.feed.grid(row=4, column=0, columnspan=3, sticky="nsew", padx=(16, 8), pady=(0, 16))
        self.feed.configure(state="disabled")

        reports_label = ctk.CTkLabel(self, text="Reports", font=ctk.CTkFont(size=15, weight="bold"))
        reports_label.grid(row=3, column=3, sticky="w", padx=(8, 16), pady=(6, 4))

        reports_frame = ctk.CTkFrame(self, fg_color="#232323", corner_radius=10)
        reports_frame.grid(row=4, column=3, sticky="nsew", padx=(8, 16), pady=(0, 16))

        ctk.CTkLabel(reports_frame, text="Top Companies", text_color="#a0a0a0").pack(anchor="w", padx=12, pady=(12, 2))
        self.top_companies_box = ctk.CTkTextbox(reports_frame, height=140)
        self.top_companies_box.pack(fill="x", padx=12)
        self.top_companies_box.configure(state="disabled")

        ctk.CTkLabel(reports_frame, text="Common Failure Reasons", text_color="#a0a0a0").pack(anchor="w", padx=12, pady=(12, 2))
        self.failure_reasons_box = ctk.CTkTextbox(reports_frame, height=140)
        self.failure_reasons_box.pack(fill="x", padx=12)
        self.failure_reasons_box.configure(state="disabled")

        ctk.CTkButton(reports_frame, text="Export Full Report (CSV)", command=self._export_report).pack(
            padx=12, pady=12, fill="x"
        )

        self.grid_rowconfigure(4, weight=1)
        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(3, weight=1)

    def _start(self) -> None:
        if self.app.controller.is_running:
            return
        if not self.db.get_resumes():
            self.status_label.configure(text="Idle - add a resume first")
            return
        started = self.app.controller.start({})
        if started:
            self.start_button.configure(state="disabled")

    def _stop(self) -> None:
        self.app.controller.stop()

    def append_log_line(self, level: str, message: str) -> None:
        self.feed.configure(state="normal")
        stamp = datetime.now().strftime("%H:%M:%S")
        self.feed.insert("1.0", f"[{stamp}] {level:<8} {message}\n")
        self.feed.configure(state="disabled")

    def update_progress(self, event: dict) -> None:
        self.status_label.configure(text="Running")
        self.progress_label.configure(
            text=f"Applied: {event.get('applied', 0)}   "
                 f"Skipped: {event.get('skipped', 0)}   "
                 f"Failed: {event.get('failed', 0)}"
        )

    def set_activity(self, message: str) -> None:
        """Live current-step line so long waits read as progress, not a hang."""
        self.status_label.configure(text=message[:90])

    def set_batch(self, collected: int, total: int) -> None:
        """Announce the fixed batch once Phase 1 (collection) is done."""
        self.batch_label.configure(text=f"Batch: applying to {total} of {collected} jobs found")
        self.batch_bar.set(0)

    def set_batch_progress(self, current: int, total: int) -> None:
        self.batch_label.configure(text=f"Job {current} of {total}")
        self.batch_bar.set(current / total if total else 0)

    def on_finished(self, event: dict) -> None:
        self.status_label.configure(text="Idle")
        self.start_button.configure(state="normal")
        self.batch_bar.set(0)
        self.batch_label.configure(text="")
        self.refresh_stats()

    def refresh_stats(self) -> None:
        api = getattr(self.app, "api", None)
        if api is not None and api.enabled:
            threading.Thread(target=self._refresh_stats_worker, args=(api,), daemon=True).start()
        else:
            self._apply_local_stats()

    def _refresh_stats_worker(self, api) -> None:
        try:
            summary = api.applications_summary()
            jobs = api.list_applications(limit=1000)
        except Exception as exc:
            logger.info("Dashboard: could not reach server, using local cache (%s)", exc)
            self.after(0, self._apply_local_stats)
            return
        self.after(0, lambda: self._apply_server_stats(summary, jobs))

    def _apply_server_stats(self, summary: dict, jobs: list[dict]) -> None:
        self._last_export_rows = jobs
        total = summary.get("total_attempts", 0)
        successful = summary.get("total_applied", 0)
        success_rate = f"{(successful / total * 100):.0f}%" if total else "--"

        self.card_today.set_value(summary.get("applied_today", 0))
        self.card_week.set_value(summary.get("applied_week", 0))
        self.card_success.set_value(success_rate)
        self.card_total.set_value(successful)

        self._fill_textbox(self.top_companies_box, [
            f"{row['company'] or 'Unknown'} - {row['applications']}" for row in summary.get("top_companies", [])
        ] or ["No data yet"])
        self._fill_textbox(self.failure_reasons_box, [
            f"{row['reason']} - {row['count']}" for row in summary.get("common_failure_reasons", [])
        ] or ["No failures recorded"])

    def _apply_local_stats(self) -> None:
        applied_today = self.db.count_applied_today()
        week_start = (datetime.now() - timedelta(days=7)).isoformat()
        applied_week = self.db.count_applied_since(week_start)

        all_jobs = self.db.get_applied_jobs()
        self._last_export_rows = all_jobs
        total = len(all_jobs)
        successful = sum(1 for j in all_jobs if j["status"] == "applied")
        success_rate = f"{(successful / total * 100):.0f}%" if total else "--"

        self.card_today.set_value(applied_today)
        self.card_week.set_value(applied_week)
        self.card_success.set_value(success_rate)
        self.card_total.set_value(successful)

        self._fill_textbox(self.top_companies_box, [
            f"{row['company'] or 'Unknown'} - {row['applications']}" for row in self.db.get_top_companies()
        ] or ["No data yet"])
        self._fill_textbox(self.failure_reasons_box, [
            f"{row['reason']} - {row['count']}" for row in self.db.get_common_failure_reasons()
        ] or ["No failures recorded"])

    @staticmethod
    def _fill_textbox(box: ctk.CTkTextbox, lines: list[str]) -> None:
        box.configure(state="normal")
        box.delete("1.0", "end")
        box.insert("1.0", "\n".join(lines))
        box.configure(state="disabled")

    def _export_report(self) -> None:
        rows = getattr(self, "_last_export_rows", None)
        if rows is None:
            rows = self.db.get_applied_jobs()
        if not rows:
            messagebox.showinfo("Nothing to Export", "No applied jobs recorded yet.")
            return
        path = export_rows_to_csv(
            rows, "full_report",
            fieldnames=["company", "role", "location", "salary", "status", "resume_used", "applied_time", "job_link"],
        )
        messagebox.showinfo("Exported", f"Report exported to:\n{path}")

    def _schedule_refresh(self) -> None:
        self.refresh_stats()
        self.after(STAT_REFRESH_MS, self._schedule_refresh)
