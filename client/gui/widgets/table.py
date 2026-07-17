"""
A dark-themed, sortable, scrollable table built on ttk.Treeview.

CustomTkinter has no native table widget, so this wraps ttk.Treeview
with a style that matches the rest of the dark UI and exposes a small
API (`set_rows`, `get_selected`, `clear`) that the Applied Jobs and
Logs tabs use.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

import customtkinter as ctk

ROW_HEIGHT = 26
BG = "#1f1f1f"
FG = "#e6e6e6"
HEADER_BG = "#2b2b2b"
SELECT_BG = "#144870"


class DataTable(ctk.CTkFrame):
    def __init__(self, parent, columns: list[tuple[str, str, int]], **kwargs):
        """`columns` is a list of (key, header_text, width) tuples."""
        super().__init__(parent, **kwargs)
        self.columns = columns
        self._configure_style()

        self.tree = ttk.Treeview(
            self, columns=[c[0] for c in columns], show="headings",
            style="JobHunter.Treeview", selectmode="browse",
        )
        for key, header, width in columns:
            self.tree.heading(key, text=header)
            self.tree.column(key, width=width, anchor="w")

        vsb = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        hsb = ttk.Scrollbar(self, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

    @staticmethod
    def _configure_style() -> None:
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(
            "JobHunter.Treeview", background=BG, foreground=FG, fieldbackground=BG,
            rowheight=ROW_HEIGHT, borderwidth=0,
        )
        style.map("JobHunter.Treeview", background=[("selected", SELECT_BG)])
        style.configure(
            "JobHunter.Treeview.Heading", background=HEADER_BG, foreground=FG,
            borderwidth=1, relief="flat",
        )
        style.map("JobHunter.Treeview.Heading", background=[("active", HEADER_BG)])

    def set_rows(self, rows: list[dict]) -> None:
        self.clear()
        for row in rows:
            values = [row.get(key, "") for key, _, _ in self.columns]
            self.tree.insert("", "end", values=values)

    def append_row(self, row: dict, prepend: bool = False) -> None:
        values = [row.get(key, "") for key, _, _ in self.columns]
        self.tree.insert("", 0 if prepend else "end", values=values)

    def clear(self) -> None:
        for item in self.tree.get_children():
            self.tree.delete(item)

    def get_selected_values(self) -> dict | None:
        selection = self.tree.selection()
        if not selection:
            return None
        values = self.tree.item(selection[0], "values")
        return {self.columns[i][0]: values[i] for i in range(len(self.columns))}

    def bind_double_click(self, callback) -> None:
        """Registers `callback(row_dict)` to fire when a row is
        double-clicked, so the caller can act on it directly (e.g. open
        a link) without requiring a separate select-then-click-a-button
        step."""
        def _on_double_click(_event) -> None:
            row = self.get_selected_values()
            if row:
                callback(row)

        self.tree.bind("<Double-1>", _on_double_click)
