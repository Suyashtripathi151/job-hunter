"""Logs tab: live + historical log viewer with level filtering and CSV export."""

from __future__ import annotations

from tkinter import messagebox

import customtkinter as ctk

from gui.widgets.table import DataTable
from utils.csv_export import export_rows_to_csv

COLUMNS = [("timestamp", "Timestamp", 160), ("level", "Level", 90), ("logger_name", "Source", 200), ("message", "Message", 520)]
LEVELS = ["ALL", "INFO", "WARNING", "ERROR", "DEBUG"]


class LogsTab(ctk.CTkFrame):
    def __init__(self, parent, app):
        super().__init__(parent, fg_color="transparent")
        self.app = app
        self.db = app.db
        self._rows: list[dict] = []

        self._build()
        self.refresh()

    def _build(self) -> None:
        header = ctk.CTkLabel(self, text="Logs", font=ctk.CTkFont(size=20, weight="bold"))
        header.pack(anchor="w", padx=16, pady=(16, 4))

        button_row = ctk.CTkFrame(self, fg_color="transparent")
        button_row.pack(fill="x", padx=16)
        ctk.CTkButton(button_row, text="Refresh", command=self.refresh).pack(side="left", padx=(0, 8))

        self.level_var = ctk.StringVar(value="ALL")
        level_menu = ctk.CTkOptionMenu(button_row, values=LEVELS, variable=self.level_var, command=lambda _=None: self._apply_filter())
        level_menu.pack(side="left", padx=8)

        ctk.CTkButton(button_row, text="Export to CSV", command=self._export).pack(side="left", padx=8)
        ctk.CTkButton(button_row, text="Clear Logs", fg_color="#8a2b2b", command=self._clear).pack(side="left", padx=8)
        ctk.CTkButton(button_row, text="Export Q&A History", command=self._export_qa_history).pack(side="left", padx=8)
        ctk.CTkButton(button_row, text="Clear Q&A History", fg_color="#8a2b2b", command=self._clear_qa_history).pack(
            side="left", padx=8
        )

        self.table = DataTable(self, columns=COLUMNS)
        self.table.pack(fill="both", expand=True, padx=16, pady=16)

    def refresh(self) -> None:
        self._rows = self.db.get_logs(limit=1000)
        self._apply_filter()

    def _apply_filter(self) -> None:
        level = self.level_var.get()
        rows = self._rows if level == "ALL" else [r for r in self._rows if r["level"] == level]
        self.table.set_rows(rows)

    def append_log(self, event: dict) -> None:
        """Called from the GUI's event poll loop for each live log line."""
        row = {"timestamp": "", "level": event.get("level", "INFO"), "logger_name": "automation",
               "message": event.get("message", "")}
        self._rows.insert(0, row)
        if self.level_var.get() in ("ALL", row["level"]):
            self.table.append_row(row, prepend=True)

    def _export(self) -> None:
        if not self._rows:
            messagebox.showinfo("Nothing to Export", "No logs recorded yet.")
            return
        path = export_rows_to_csv(self._rows, "logs", fieldnames=[c[0] for c in COLUMNS])
        messagebox.showinfo("Exported", f"Logs exported to:\n{path}")

    def _clear(self) -> None:
        if not messagebox.askyesno("Confirm Clear", "Clear all stored logs? This cannot be undone."):
            return
        self.db.clear_logs()
        self._rows = []
        self.table.clear()

    def _export_qa_history(self) -> None:
        rows = self.db.get_qa_log()
        if not rows:
            messagebox.showinfo("Nothing to Export", "No chatbot Q&A history recorded yet.")
            return
        path = export_rows_to_csv(
            rows, "qa_history",
            fieldnames=["timestamp", "company", "job_title", "question", "answer",
                        "answer_source", "interaction_type", "options", "submitted", "job_link"],
        )
        messagebox.showinfo("Exported", f"Chatbot Q&A history exported to:\n{path}")

    def _clear_qa_history(self) -> None:
        if not messagebox.askyesno("Confirm Clear", "Clear all stored chatbot Q&A history? This cannot be undone."):
            return
        self.db.clear_qa_log()
        messagebox.showinfo("Cleared", "Chatbot Q&A history cleared.")
