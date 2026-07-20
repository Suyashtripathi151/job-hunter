"""My Profile tab: personal, professional, employment, and preference
details used to auto-fill Naukri forms and answer screening questions.

Employment tri-state and preference fields are rendered from the model's
EMPLOYMENT_TRISTATE_FIELDS / PREFERENCE_FIELDS tables, so adding a field
to the profile automatically adds it here (one table entry + one column).
"""

from __future__ import annotations

import threading

import customtkinter as ctk
from tkinter import messagebox

from api import profile_sync
from api.errors import ApiError, ApiUnreachable
from gui.widgets.form_helpers import (
    action_button,
    labeled_checkbox,
    labeled_combo,
    labeled_entry,
    labeled_textbox,
    section_label,
)
from models.profile import (
    EMPLOYMENT_TEXT_FIELDS,
    EMPLOYMENT_TRISTATE_FIELDS,
    PREFERENCE_FIELDS,
    Profile,
    normalize_tristate,
    tristate_display,
)
from utils.validators import (
    is_valid_email,
    join_csv_field,
    join_skill_experience_field,
    parse_skill_experience_field,
    split_csv_field,
)

TRISTATE_CHOICES = ["Not specified", "Yes", "No"]


def _tristate_to_choice(value: str) -> str:
    return {"yes": "Yes", "no": "No"}.get(normalize_tristate(value), "Not specified")


def _choice_to_tristate(choice: str) -> str:
    return {"Yes": "yes", "No": "no"}.get(choice, "")


class ProfileTab(ctk.CTkFrame):
    def __init__(self, parent, app):
        super().__init__(parent, fg_color="transparent")
        self.app = app
        self.db = app.db

        self.scroll = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.scroll.pack(fill="both", expand=True)
        for col in (0, 1):
            self.scroll.grid_columnconfigure(col, weight=0)

        # attr -> StringVar for every tri-state combo (employment + prefs).
        self._tristate_vars: dict[str, ctk.StringVar] = {}
        self._build()
        self.load()

    def _add_tristate(self, s, attr: str, label: str, row: int) -> None:
        var = ctk.StringVar(value="Not specified")
        labeled_combo(s, label, row, TRISTATE_CHOICES, var)
        self._tristate_vars[attr] = var

    def _build(self) -> None:
        s = self.scroll
        row = 0
        section_label(s, "Personal Details", row); row += 1
        self.full_name = labeled_entry(s, "Full Name", row); row += 1
        self.email = labeled_entry(s, "Email", row); row += 1
        self.phone = labeled_entry(s, "Phone", row); row += 1
        self.current_city = labeled_entry(s, "Current City", row); row += 1
        self.preferred_cities = labeled_entry(s, "Preferred Cities (comma-separated)", row); row += 1
        self.age = labeled_entry(s, "Age", row); row += 1
        self.gender = labeled_entry(s, "Gender", row); row += 1
        self.has_disability_var = ctk.BooleanVar(value=False)
        labeled_checkbox(s, "I have a disability", row, self.has_disability_var); row += 1
        self.disability_details = labeled_entry(
            s, "Disability Details (optional)", row, placeholder="e.g. type of disability, accommodations needed",
        ); row += 1

        section_label(s, "Professional Details", row); row += 1
        self.experience_years = labeled_entry(s, "Total Experience (years)", row); row += 1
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

        section_label(s, "Employment", row); row += 1
        self.current_company = labeled_entry(s, "Current Company", row); row += 1
        self.current_role = labeled_entry(s, "Current Role", row); row += 1
        self.relevant_experience = labeled_entry(s, "Relevant Experience (years)", row); row += 1
        self.last_working_day = labeled_entry(s, "Last Working Day", row, placeholder="e.g. 2026-08-31"); row += 1
        self.earliest_joining_date = labeled_entry(s, "Earliest Joining Date", row, placeholder="e.g. 2026-09-15"); row += 1
        for attr, label in EMPLOYMENT_TRISTATE_FIELDS:
            self._add_tristate(s, attr, label, row); row += 1

        section_label(s, "Preferences  (unset = let AI decide by your Positivity Level)", row); row += 1
        for attr, label in PREFERENCE_FIELDS:
            self._add_tristate(s, attr, label, row); row += 1

        section_label(s, "Links", row); row += 1
        self.portfolio_url = labeled_entry(s, "Portfolio URL", row); row += 1
        self.linkedin_url = labeled_entry(s, "LinkedIn URL", row); row += 1
        self.github_url = labeled_entry(s, "GitHub URL", row); row += 1

        section_label(s, "Resume Headline & Cover Letter", row); row += 1
        self.resume_headline = labeled_entry(s, "Resume Headline", row); row += 1
        self.cover_letter_template = labeled_textbox(s, "Cover Letter Template", row, height=140); row += 1

        self.save_button = action_button(s, "Save Profile", self.save, row); row += 1

    def load(self) -> None:
        profile = Profile.from_row(self.db.get_profile())
        self.full_name.insert(0, profile.full_name)
        self.email.insert(0, profile.email)
        self.phone.insert(0, profile.phone)
        self.current_city.insert(0, profile.current_city)
        self.preferred_cities.insert(0, join_csv_field(profile.preferred_cities))
        self.age.insert(0, str(profile.age) if profile.age is not None else "")
        self.gender.insert(0, profile.gender)
        self.has_disability_var.set(profile.has_disability)
        self.disability_details.insert(0, profile.disability_details)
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
        self.current_company.insert(0, profile.current_company)
        self.current_role.insert(0, profile.current_role)
        self.relevant_experience.insert(0, profile.relevant_experience)
        self.last_working_day.insert(0, profile.last_working_day)
        self.earliest_joining_date.insert(0, profile.earliest_joining_date)
        for attr, var in self._tristate_vars.items():
            var.set(_tristate_to_choice(getattr(profile, attr, "")))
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
            messagebox.showerror("Invalid Experience", "Total Experience must be a number.")
            return
        try:
            default_skill_years = float(self.default_skill_experience_years.get().strip() or 0)
        except ValueError:
            messagebox.showerror("Invalid Default Years", "Default Years (unlisted skills) must be a number.")
            return
        age_text = self.age.get().strip()
        age = None
        if age_text:
            try:
                age = int(age_text)
            except ValueError:
                messagebox.showerror("Invalid Age", "Age must be a whole number.")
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
            work_authorization=self.work_authorization.get().strip(),
            portfolio_url=self.portfolio_url.get().strip(),
            linkedin_url=self.linkedin_url.get().strip(),
            github_url=self.github_url.get().strip(),
            resume_headline=self.resume_headline.get().strip(),
            cover_letter_template=self.cover_letter_template.get("1.0", "end").strip(),
            current_company=self.current_company.get().strip(),
            current_role=self.current_role.get().strip(),
            relevant_experience=self.relevant_experience.get().strip(),
            last_working_day=self.last_working_day.get().strip(),
            earliest_joining_date=self.earliest_joining_date.get().strip(),
            age=age,
            gender=self.gender.get().strip(),
            has_disability=self.has_disability_var.get(),
            disability_details=self.disability_details.get().strip(),
        )
        for attr, var in self._tristate_vars.items():
            setattr(profile, attr, _choice_to_tristate(var.get()))

        self.save_button.configure(state="disabled", text="Saving...")
        threading.Thread(target=self._save_worker, args=(profile.to_row(),), daemon=True).start()

    def _save_worker(self, profile_row: dict) -> None:
        api = getattr(self.app, "api", None)
        try:
            profile_sync.push_profile(api, self.db, profile_row)
        except ApiUnreachable:
            self.after(0, self._save_failed, "Cannot reach the server - your changes were NOT saved. Try again once you're back online.")
        except ApiError as exc:
            self.after(0, self._save_failed, f"Could not save your profile: {exc}")
        except Exception as exc:
            self.after(0, self._save_failed, f"Unexpected error saving profile: {exc}")
        else:
            self.after(0, self._save_succeeded)

    def _save_failed(self, message: str) -> None:
        self.save_button.configure(state="normal", text="Save Profile")
        messagebox.showerror("Save Failed", message)

    def _save_succeeded(self) -> None:
        self.save_button.configure(state="normal", text="Save Profile")
        messagebox.showinfo("Saved", "Profile saved successfully.")
