"""Applied Jobs tab: history of every application attempt, with CSV export.

Reads from the server (the centralized, multi-device source of truth)
whenever the API is reachable, falling back to the local applied_jobs
cache - which exists only so the automation engine can dedupe/apply
offline - when it isn't."""

from __future__ import annotations

import threading
import webbrowser
from tkinter import messagebox

import customtkinter as ctk

from gui.widgets.table import DataTable
from utils.csv_export import export_rows_to_csv
from utils.logger import get_logger

logger = get_logger(__name__)

COLUMNS = [
    ("company", "Company", 160), ("role", "Role", 220), ("location", "Location", 140),
    ("salary", "Salary", 110), ("status", "Status", 110), ("resume_used", "Resume", 130),
    ("applied_time", "Applied Time", 150), ("job_link", "Job Link", 260),
]


class AppliedJobsTab(ctk.CTkFrame):
    def __init__(self, parent, app):
        super().__init__(parent, fg_color="transparent")
        self.app = app
        self.db = app.db
        self._rows: list[dict] = []
        self._build()
        self.refresh()

    def _build(self) -> None:
        header = ctk.CTkLabel(self, text="Applied Jobs", font=ctk.CTkFont(size=20, weight="bold"))
        header.pack(anchor="w", padx=16, pady=(16, 4))

        button_row = ctk.CTkFrame(self, fg_color="transparent")
        button_row.pack(fill="x", padx=16)
        ctk.CTkButton(button_row, text="Refresh", command=self.refresh).pack(side="left", padx=(0, 8))
        ctk.CTkButton(button_row, text="Open Selected Job Link", command=self._open_link).pack(side="left", padx=8)
        ctk.CTkButton(button_row, text="Export to CSV", command=self._export).pack(side="left", padx=8)

        hint = ctk.CTkLabel(
            self, text="Tip: double-click a row to open its job link directly.", text_color="#a0a0a0"
        )
        hint.pack(anchor="w", padx=16, pady=(4, 0))

        self.table = DataTable(self, columns=COLUMNS)
        self.table.pack(fill="both", expand=True, padx=16, pady=16)
        self.table.bind_double_click(self._open_link_row)

    def refresh(self) -> None:
        api = getattr(self.app, "api", None)
        if api is not None and api.enabled:
            threading.Thread(target=self._refresh_worker, args=(api,), daemon=True).start()
        else:
            self._apply_rows(self.db.get_applied_jobs())

    def _refresh_worker(self, api) -> None:
        try:
            rows = api.list_applications(limit=1000)
        except Exception as exc:
            logger.info("Applied Jobs: could not reach server, using local cache (%s)", exc)
            rows = self.db.get_applied_jobs()
        self.after(0, lambda: self._apply_rows(rows))

    def _apply_rows(self, rows: list[dict]) -> None:
        self._rows = rows
        self.table.set_rows(rows)

    def _open_link(self) -> None:
        selected = self.table.get_selected_values()
        if not selected or not selected.get("job_link"):
            messagebox.showwarning("No Selection", "Select an application row first.")
            return
        self._open_link_row(selected)

    def _open_link_row(self, row: dict) -> None:
        job_link = row.get("job_link")
        if job_link:
            webbrowser.open(job_link)

    def _export(self) -> None:
        rows = self._rows
        if not rows:
            messagebox.showinfo("Nothing to Export", "No applied jobs recorded yet.")
            return
        path = export_rows_to_csv(rows, "applied_jobs", fieldnames=[c[0] for c in COLUMNS])
        messagebox.showinfo("Exported", f"Applied jobs exported to:\n{path}")
