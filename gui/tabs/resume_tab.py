"""
Resume tab: upload multiple resumes (e.g. Software.pdf, AI.pdf,
Backend.pdf) and define keyword -> resume mappings. At apply time,
automation/resume_selector.py picks whichever resume has the most
keyword hits against the job title/description/skills, falling back to
the resume marked Default.
"""

from __future__ import annotations

import shutil
import uuid
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk

from config.config_manager import config
from gui.widgets.table import DataTable
from utils.validators import join_csv_field, split_csv_field

RESUME_FILETYPES = [("Resume files", "*.pdf *.doc *.docx"), ("All files", "*.*")]


class ResumeDialog(ctk.CTkToplevel):
    def __init__(self, parent, title: str, label: str = "", keywords: str = "", is_default: bool = False,
                 require_file: bool = True):
        super().__init__(parent)
        self.title(title)
        self.geometry("460x300")
        self.grab_set()
        self.resizable(False, False)

        self.result: dict | None = None
        self.selected_file: str | None = None

        ctk.CTkLabel(self, text="Resume Label").pack(anchor="w", padx=16, pady=(16, 2))
        self.label_entry = ctk.CTkEntry(self, width=420)
        self.label_entry.insert(0, label)
        self.label_entry.pack(padx=16)

        if require_file:
            ctk.CTkLabel(self, text="Resume File (PDF/DOC/DOCX)").pack(anchor="w", padx=16, pady=(12, 2))
            file_row = ctk.CTkFrame(self, fg_color="transparent")
            file_row.pack(fill="x", padx=16)
            self.file_label = ctk.CTkLabel(file_row, text="No file chosen", text_color="#a0a0a0")
            self.file_label.pack(side="left")
            ctk.CTkButton(file_row, text="Browse...", width=90, command=self._browse).pack(side="right")

        ctk.CTkLabel(self, text="Match Keywords (comma-separated)").pack(anchor="w", padx=16, pady=(12, 2))
        self.keywords_entry = ctk.CTkEntry(self, width=420)
        self.keywords_entry.insert(0, keywords)
        self.keywords_entry.pack(padx=16)

        self.is_default_var = ctk.BooleanVar(value=is_default)
        ctk.CTkCheckBox(self, text="Use as default resume", variable=self.is_default_var).pack(
            anchor="w", padx=16, pady=12
        )

        button_row = ctk.CTkFrame(self, fg_color="transparent")
        button_row.pack(fill="x", padx=16, pady=(6, 16))
        ctk.CTkButton(button_row, text="Cancel", fg_color="#3a3a3a", command=self.destroy).pack(side="right", padx=4)
        ctk.CTkButton(button_row, text="Save", command=lambda: self._save(require_file)).pack(side="right", padx=4)

    def _browse(self) -> None:
        path = filedialog.askopenfilename(title="Select resume file", filetypes=RESUME_FILETYPES)
        if path:
            self.selected_file = path
            self.file_label.configure(text=Path(path).name)

    def _save(self, require_file: bool) -> None:
        label = self.label_entry.get().strip()
        if not label:
            messagebox.showerror("Missing Label", "Please enter a resume label.")
            return
        if require_file and not self.selected_file:
            messagebox.showerror("Missing File", "Please choose a resume file.")
            return
        self.result = {
            "label": label,
            "file_path": self.selected_file,
            "keywords": self.keywords_entry.get().strip(),
            "is_default": self.is_default_var.get(),
        }
        self.destroy()


class ResumeTab(ctk.CTkFrame):
    def __init__(self, parent, app):
        super().__init__(parent, fg_color="transparent")
        self.app = app
        self.db = app.db
        self.resumes_dir: Path = config.resolve_path("app.resumes_dir")

        self._build()
        self.refresh()

    def _build(self) -> None:
        header = ctk.CTkLabel(self, text="Resumes", font=ctk.CTkFont(size=20, weight="bold"))
        header.pack(anchor="w", padx=16, pady=(16, 4))

        hint = ctk.CTkLabel(
            self,
            text="Upload multiple resumes and tag each with keywords. The bot auto-selects the "
                 "best-matching resume for every job based on the title, skills, and description.",
            text_color="#a0a0a0", wraplength=900, justify="left",
        )
        hint.pack(anchor="w", padx=16, pady=(0, 10))

        button_row = ctk.CTkFrame(self, fg_color="transparent")
        button_row.pack(fill="x", padx=16)
        ctk.CTkButton(button_row, text="Add Resume", command=self._add).pack(side="left", padx=(0, 8))
        ctk.CTkButton(button_row, text="Edit Selected", command=self._edit).pack(side="left", padx=8)
        ctk.CTkButton(button_row, text="Delete Selected", fg_color="#8a2b2b", command=self._delete).pack(
            side="left", padx=8
        )

        self.table = DataTable(
            self,
            columns=[
                ("label", "Label", 160), ("file_path", "File", 260),
                ("keywords", "Keywords", 260), ("is_default", "Default", 80),
            ],
        )
        self.table.pack(fill="both", expand=True, padx=16, pady=16)

        self._id_by_row: dict[int, int] = {}

    def refresh(self) -> None:
        resumes = self.db.get_resumes()
        self._rows_cache = resumes
        display_rows = [
            {
                "label": r["label"], "file_path": r["file_path"], "keywords": r["keywords"],
                "is_default": "Yes" if r["is_default"] else "",
            }
            for r in resumes
        ]
        self.table.set_rows(display_rows)

    def _selected_resume(self) -> dict | None:
        selected = self.table.get_selected_values()
        if not selected:
            return None
        for r in self._rows_cache:
            if r["label"] == selected["label"] and r["file_path"] == selected["file_path"]:
                return r
        return None

    def _add(self) -> None:
        dialog = ResumeDialog(self, "Add Resume")
        self.wait_window(dialog)
        if not dialog.result:
            return

        source = Path(dialog.result["file_path"])
        dest_name = f"{uuid.uuid4().hex[:8]}_{source.name}"
        dest_path = self.resumes_dir / dest_name
        self.resumes_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, dest_path)

        self.db.add_resume(
            label=dialog.result["label"], file_path=str(dest_path),
            keywords=dialog.result["keywords"], is_default=dialog.result["is_default"],
        )
        self.refresh()

    def _edit(self) -> None:
        resume = self._selected_resume()
        if not resume:
            messagebox.showwarning("No Selection", "Select a resume to edit.")
            return
        dialog = ResumeDialog(
            self, "Edit Resume", label=resume["label"], keywords=resume["keywords"],
            is_default=bool(resume["is_default"]), require_file=False,
        )
        self.wait_window(dialog)
        if not dialog.result:
            return
        self.db.update_resume(
            resume["id"], dialog.result["label"], dialog.result["keywords"], dialog.result["is_default"]
        )
        self.refresh()

    def _delete(self) -> None:
        resume = self._selected_resume()
        if not resume:
            messagebox.showwarning("No Selection", "Select a resume to delete.")
            return
        if not messagebox.askyesno("Confirm Delete", f"Delete resume '{resume['label']}'?"):
            return
        self.db.delete_resume(resume["id"])
        try:
            Path(resume["file_path"]).unlink(missing_ok=True)
        except Exception:
            pass
        self.refresh()
