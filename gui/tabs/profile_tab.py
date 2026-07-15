"""My Profile tab: the personal/professional details used to auto-fill
Naukri application forms and screening questions."""

from __future__ import annotations

import customtkinter as ctk
from tkinter import messagebox

from gui.widgets.form_helpers import action_button, labeled_checkbox, labeled_entry, labeled_textbox, section_label
from models.profile import Profile
from utils.validators import (
    is_valid_email,
    join_csv_field,
    join_skill_experience_field,
    parse_skill_experience_field,
    split_csv_field,
)


class ProfileTab(ctk.CTkFrame):
    def __init__(self, parent, app):
        super().__init__(parent, fg_color="transparent")
        self.app = app
        self.db = app.db

        self.scroll = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.scroll.pack(fill="both", expand=True)
        for col in (0, 1):
            self.scroll.grid_columnconfigure(col, weight=0)

        self._build()
        self.load()

    def _build(self) -> None:
        s = self.scroll
        row = 0
        section_label(s, "Personal Details", row); row += 1
        self.full_name = labeled_entry(s, "Full Name", row); row += 1
        self.email = labeled_entry(s, "Email", row); row += 1
        self.phone = labeled_entry(s, "Phone", row); row += 1
        self.current_city = labeled_entry(s, "Current City", row); row += 1
        self.preferred_cities = labeled_entry(s, "Preferred Cities (comma-separated)", row); row += 1

        section_label(s, "Professional Details", row); row += 1
        self.experience_years = labeled_entry(s, "Experience (years)", row); row += 1
        self.current_ctc = labeled_entry(s, "Current CTC", row); row += 1
        self.expected_ctc = labeled_entry(s, "Expected CTC", row); row += 1
        self.notice_period = labeled_entry(s, "Notice Period", row); row += 1
        self.skills = labeled_entry(s, "Skills (comma-separated)", row); row += 1
        self.skill_experience = labeled_entry(
            s, "Years per Skill (e.g. python:5, django:3)", row,
            placeholder="python:5, django:3, langchain:1",
        ); row += 1
        self.default_skill_experience_years = labeled_entry(
            s, "Default Years (for skills not listed above)", row,
            placeholder="e.g. 1 - leave blank to ask you instead",
        ); row += 1
        self.education = labeled_entry(s, "Highest Education", row); row += 1
        self.work_authorization = labeled_entry(s, "Work Authorization", row); row += 1
        self.willing_to_relocate = ctk.BooleanVar(value=False)
        labeled_checkbox(s, "Willing to Relocate", row, self.willing_to_relocate); row += 1

        section_label(s, "Links", row); row += 1
        self.portfolio_url = labeled_entry(s, "Portfolio URL", row); row += 1
        self.linkedin_url = labeled_entry(s, "LinkedIn URL", row); row += 1
        self.github_url = labeled_entry(s, "GitHub URL", row); row += 1

        section_label(s, "Resume Headline & Cover Letter", row); row += 1
        self.resume_headline = labeled_entry(s, "Resume Headline", row); row += 1
        self.cover_letter_template = labeled_textbox(s, "Cover Letter Template", row, height=140); row += 1

        action_button(s, "Save Profile", self.save, row); row += 1

    def load(self) -> None:
        profile = Profile.from_row(self.db.get_profile())
        self.full_name.insert(0, profile.full_name)
        self.email.insert(0, profile.email)
        self.phone.insert(0, profile.phone)
        self.current_city.insert(0, profile.current_city)
        self.preferred_cities.insert(0, join_csv_field(profile.preferred_cities))
        self.experience_years.insert(0, str(profile.experience_years) if profile.experience_years else "")
        self.current_ctc.insert(0, profile.current_ctc)
        self.expected_ctc.insert(0, profile.expected_ctc)
        self.notice_period.insert(0, profile.notice_period)
        self.skills.insert(0, join_csv_field(profile.skills))
        self.skill_experience.insert(0, join_skill_experience_field(profile.skill_experience))
        self.default_skill_experience_years.insert(
            0, str(profile.default_skill_experience_years) if profile.default_skill_experience_years else ""
        )
        self.education.insert(0, profile.education)
        self.work_authorization.insert(0, profile.work_authorization)
        self.willing_to_relocate.set(profile.willing_to_relocate)
        self.portfolio_url.insert(0, profile.portfolio_url)
        self.linkedin_url.insert(0, profile.linkedin_url)
        self.github_url.insert(0, profile.github_url)
        self.resume_headline.insert(0, profile.resume_headline)
        self.cover_letter_template.insert("1.0", profile.cover_letter_template)

    def save(self) -> None:
        email = self.email.get().strip()
        if email and not is_valid_email(email):
            messagebox.showerror("Invalid Email", "Please enter a valid email address.")
            return
        try:
            experience = float(self.experience_years.get().strip() or 0)
        except ValueError:
            messagebox.showerror("Invalid Experience", "Experience must be a number.")
            return
        try:
            default_skill_years = float(self.default_skill_experience_years.get().strip() or 0)
        except ValueError:
            messagebox.showerror("Invalid Default Years", "Default Years (unlisted skills) must be a number.")
            return

        profile = Profile(
            full_name=self.full_name.get().strip(),
            email=email,
            phone=self.phone.get().strip(),
            current_city=self.current_city.get().strip(),
            preferred_cities=split_csv_field(self.preferred_cities.get()),
            experience_years=experience,
            current_ctc=self.current_ctc.get().strip(),
            expected_ctc=self.expected_ctc.get().strip(),
            notice_period=self.notice_period.get().strip(),
            skills=split_csv_field(self.skills.get()),
            skill_experience=parse_skill_experience_field(self.skill_experience.get()),
            default_skill_experience_years=default_skill_years,
            education=self.education.get().strip(),
            portfolio_url=self.portfolio_url.get().strip(),
            linkedin_url=self.linkedin_url.get().strip(),
            github_url=self.github_url.get().strip(),
            resume_headline=self.resume_headline.get().strip(),
            cover_letter_template=self.cover_letter_template.get("1.0", "end").strip(),
            willing_to_relocate=self.willing_to_relocate.get(),
            work_authorization=self.work_authorization.get().strip(),
        )
        self.db.save_profile(profile.to_row())
        messagebox.showinfo("Saved", "Profile saved successfully.")
