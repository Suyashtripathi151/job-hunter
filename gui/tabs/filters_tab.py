"""Job Filters tab: search criteria (positive) and negative keywords used
both as Naukri filter chips (best-effort) and as a Python-side safety
net (see automation/job_search.py:matches_filters)."""

from __future__ import annotations

import customtkinter as ctk
from tkinter import messagebox

from gui.widgets.form_helpers import (
    action_button, labeled_checkbox, labeled_combo, labeled_entry, section_label,
)
from models.filters import POSTED_WITHIN_CHOICES, JobFilters
from utils.validators import join_csv_field, parse_float, split_csv_field

POSTED_WITHIN_LABELS = {
    "any": "Any time", "today": "Posted Today", "3days": "Last 3 Days", "7days": "Last 7 Days",
}
POSTED_WITHIN_REVERSE = {v: k for k, v in POSTED_WITHIN_LABELS.items()}


class FiltersTab(ctk.CTkFrame):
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
        section_label(s, "Search Criteria", row); row += 1
        self.keywords = labeled_entry(s, "Keywords (comma-separated)", row); row += 1
        self.skills = labeled_entry(s, "Required Skills (comma-separated)", row); row += 1
        self.require_skill_match = ctk.BooleanVar(value=True)
        labeled_checkbox(
            s, "Require Keyword/Skill Match to Apply (uncheck to apply to all matching jobs)",
            row, self.require_skill_match,
        ); row += 1
        self.locations = labeled_entry(s, "Locations (comma-separated)", row); row += 1
        self.experience_min = labeled_entry(s, "Experience Min (years)", row); row += 1
        self.experience_max = labeled_entry(s, "Experience Max (years)", row); row += 1
        self.salary_min = labeled_entry(s, "Salary Min (LPA)", row); row += 1
        self.salary_max = labeled_entry(s, "Salary Max (LPA)", row); row += 1
        self.company_size = labeled_entry(s, "Company Size", row); row += 1
        self.industry = labeled_entry(s, "Industry", row); row += 1

        self.posted_within_var = ctk.StringVar(value=POSTED_WITHIN_LABELS["any"])
        labeled_combo(s, "Posted Within", row, list(POSTED_WITHIN_LABELS.values()), self.posted_within_var); row += 1

        section_label(s, "Work Mode", row); row += 1
        self.remote = ctk.BooleanVar(); labeled_checkbox(s, "Remote", row, self.remote); row += 1
        self.hybrid = ctk.BooleanVar(); labeled_checkbox(s, "Hybrid", row, self.hybrid); row += 1
        self.wfh = ctk.BooleanVar(); labeled_checkbox(s, "Work From Home", row, self.wfh); row += 1

        section_label(s, "Application Type", row); row += 1
        self.easy_apply_only = ctk.BooleanVar(value=True)
        labeled_checkbox(s, "Easy Apply Only", row, self.easy_apply_only); row += 1
        self.permanent_only = ctk.BooleanVar()
        labeled_checkbox(s, "Permanent Jobs Only", row, self.permanent_only); row += 1

        section_label(s, "Negative Keywords (jobs mentioning these are always skipped)", row); row += 1
        self.negative_keywords = labeled_entry(
            s, "Negative Keywords (comma-separated)", row,
            placeholder="sales, bpo, call center, voice process, marketing",
        ); row += 1

        action_button(s, "Save Filters", self.save, row); row += 1

    def load(self) -> None:
        filters = JobFilters.from_row(self.db.get_filters())
        self.keywords.insert(0, join_csv_field(filters.keywords))
        self.skills.insert(0, join_csv_field(filters.skills))
        self.require_skill_match.set(filters.require_skill_match)
        self.locations.insert(0, join_csv_field(filters.locations))
        self.experience_min.insert(0, str(filters.experience_min or ""))
        self.experience_max.insert(0, str(filters.experience_max or ""))
        self.salary_min.insert(0, str(filters.salary_min or ""))
        self.salary_max.insert(0, str(filters.salary_max or ""))
        self.company_size.insert(0, filters.company_size)
        self.industry.insert(0, filters.industry)
        self.posted_within_var.set(POSTED_WITHIN_LABELS.get(filters.posted_within, "Any time"))
        self.remote.set(filters.remote)
        self.hybrid.set(filters.hybrid)
        self.wfh.set(filters.work_from_home)
        self.easy_apply_only.set(filters.easy_apply_only)
        self.permanent_only.set(filters.permanent_only)
        self.negative_keywords.insert(0, join_csv_field(filters.negative_keywords))

    def save(self) -> None:
        filters = JobFilters(
            keywords=split_csv_field(self.keywords.get()),
            skills=split_csv_field(self.skills.get()),
            require_skill_match=self.require_skill_match.get(),
            experience_min=parse_float(self.experience_min.get()),
            experience_max=parse_float(self.experience_max.get()),
            locations=split_csv_field(self.locations.get()),
            remote=self.remote.get(),
            hybrid=self.hybrid.get(),
            work_from_home=self.wfh.get(),
            salary_min=parse_float(self.salary_min.get()),
            salary_max=parse_float(self.salary_max.get()),
            company_size=self.company_size.get().strip(),
            industry=self.industry.get().strip(),
            posted_within=POSTED_WITHIN_REVERSE.get(self.posted_within_var.get(), "any"),
            easy_apply_only=self.easy_apply_only.get(),
            permanent_only=self.permanent_only.get(),
            negative_keywords=split_csv_field(self.negative_keywords.get()),
        )
        if filters.experience_max and filters.experience_min > filters.experience_max:
            messagebox.showerror("Invalid Range", "Experience Min cannot exceed Experience Max.")
            return
        self.db.save_filters(filters.to_row())
        messagebox.showinfo("Saved", "Job filters saved successfully.")
