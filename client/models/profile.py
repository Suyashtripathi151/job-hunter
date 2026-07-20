"""Typed representation of the user's Naukri application profile,
including the recruiter-facing candidate configuration used to answer
screening questions.

The employment/preference fields below are *data-driven*: the
EMPLOYMENT_FIELDS and PREFERENCE_FIELDS tables are the single source of
truth consumed by the Profile-tab UI, the AI profile summary, and the
dynamically-generated AI prompt. Adding a new field is a one-line table
entry plus a DB column - no changes to the prompt, context, or handler
code. This keeps AI behavior configurable through data, not code.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from utils.validators import (
    join_csv_field,
    join_skill_experience_field,
    parse_skill_experience_field,
    split_csv_field,
)

# Tri-state preference/notice values. Empty string = "not specified",
# which is what lets the AI apply its positivity policy; "yes"/"no" are
# explicit answers that always win over any AI guess.
TRISTATE_UNSET = ""
TRISTATE_YES = "yes"
TRISTATE_NO = "no"


def normalize_tristate(value) -> str:
    v = str(value or "").strip().lower()
    if v in ("yes", "y", "true", "1"):
        return TRISTATE_YES
    if v in ("no", "n", "false", "0"):
        return TRISTATE_NO
    return TRISTATE_UNSET


def tristate_display(value: str) -> str | None:
    """Human 'Yes'/'No' for a set value, or None when unspecified."""
    v = normalize_tristate(value)
    return {"yes": "Yes", "no": "No"}.get(v)


# (attribute, human label). Factual free-text/number employment fields.
EMPLOYMENT_TEXT_FIELDS = [
    ("current_company", "Current Company"),
    ("current_role", "Current Role"),
    ("relevant_experience", "Relevant Experience (years)"),
    ("last_working_day", "Last Working Day"),
    ("earliest_joining_date", "Earliest Joining Date"),
]

# (attribute, human label). Tri-state employment fields.
EMPLOYMENT_TRISTATE_FIELDS = [
    ("currently_serving_notice", "Currently Serving Notice"),
    ("can_buyout_notice", "Can Buy Out Notice Period"),
]

# (attribute, human label). Tri-state preference fields - the ones the
# AI positivity policy is allowed to answer optimistically when unset.
PREFERENCE_FIELDS = [
    ("pref_relocate", "Willing to Relocate"),
    ("pref_anywhere_india", "Open to Anywhere in India"),
    ("pref_international", "Open to International Relocation"),
    ("pref_travel", "Willing to Travel"),
    ("pref_wfo", "Comfortable with Work From Office"),
    ("pref_hybrid", "Comfortable with Hybrid"),
    ("pref_remote", "Comfortable with Remote"),
    ("pref_rotational_shifts", "Comfortable with Rotational Shifts"),
    ("pref_night_shifts", "Comfortable with Night Shifts"),
    ("pref_weekends", "Comfortable with Weekends"),
    ("pref_overtime", "Comfortable with Overtime"),
    ("pref_f2f_interviews", "Comfortable with Face-to-Face Interviews"),
]

ALL_TRISTATE_FIELDS = [f[0] for f in EMPLOYMENT_TRISTATE_FIELDS + PREFERENCE_FIELDS]


@dataclass
class Profile:
    full_name: str = ""
    email: str = ""
    phone: str = ""
    current_city: str = ""
    preferred_cities: list[str] = field(default_factory=list)
    experience_years: float = 0.0
    current_ctc: str = ""
    expected_ctc: str = ""
    notice_period: str = ""
    skills: list[str] = field(default_factory=list)
    # Per-skill years of experience (lowercase skill -> years), e.g.
    # {"python": 5, "langchain": 1}. Used to answer chatbot questions
    # like "How many years of experience do you have in <Skill>?"
    # accurately instead of falling back to total experience_years.
    skill_experience: dict[str, float] = field(default_factory=dict)
    # Fallback years used for a skill-specific experience question when
    # the asked skill isn't in skill_experience above. 0 means "disabled".
    default_skill_experience_years: float = 0.0
    education: str = ""
    portfolio_url: str = ""
    linkedin_url: str = ""
    github_url: str = ""
    resume_headline: str = ""
    cover_letter_template: str = ""
    work_authorization: str = ""

    # --- Employment (factual) ---
    current_company: str = ""
    current_role: str = ""
    relevant_experience: str = ""
    last_working_day: str = ""
    earliest_joining_date: str = ""
    currently_serving_notice: str = TRISTATE_UNSET
    can_buyout_notice: str = TRISTATE_UNSET

    # --- Preferences (tri-state; unset -> AI positivity applies) ---
    pref_relocate: str = TRISTATE_UNSET
    pref_anywhere_india: str = TRISTATE_UNSET
    pref_international: str = TRISTATE_UNSET
    pref_travel: str = TRISTATE_UNSET
    pref_wfo: str = TRISTATE_UNSET
    pref_hybrid: str = TRISTATE_UNSET
    pref_remote: str = TRISTATE_UNSET
    pref_rotational_shifts: str = TRISTATE_UNSET
    pref_night_shifts: str = TRISTATE_UNSET
    pref_weekends: str = TRISTATE_UNSET
    pref_overtime: str = TRISTATE_UNSET
    pref_f2f_interviews: str = TRISTATE_UNSET

    # --- Personal details ---
    age: int | None = None
    gender: str = ""
    has_disability: bool = False
    disability_details: str = ""

    @property
    def willing_to_relocate(self) -> bool:
        """Back-compat accessor for the relocation preference (used by
        job filters / older code paths that expect a bool)."""
        return self.pref_relocate == TRISTATE_YES

    @classmethod
    def from_row(cls, row: dict) -> "Profile":
        if not row:
            return cls()
        p = cls(
            full_name=row.get("full_name") or "",
            email=row.get("email") or "",
            phone=row.get("phone") or "",
            current_city=row.get("current_city") or "",
            preferred_cities=split_csv_field(row.get("preferred_cities") or ""),
            experience_years=float(row.get("experience_years") or 0),
            current_ctc=row.get("current_ctc") or "",
            expected_ctc=row.get("expected_ctc") or "",
            notice_period=row.get("notice_period") or "",
            skills=split_csv_field(row.get("skills") or ""),
            skill_experience=parse_skill_experience_field(row.get("skill_experience") or ""),
            default_skill_experience_years=float(row.get("default_skill_experience_years") or 0),
            education=row.get("education") or "",
            portfolio_url=row.get("portfolio_url") or "",
            linkedin_url=row.get("linkedin_url") or "",
            github_url=row.get("github_url") or "",
            resume_headline=row.get("resume_headline") or "",
            cover_letter_template=row.get("cover_letter_template") or "",
            work_authorization=row.get("work_authorization") or "",
            current_company=row.get("current_company") or "",
            current_role=row.get("current_role") or "",
            relevant_experience=row.get("relevant_experience") or "",
            last_working_day=row.get("last_working_day") or "",
            earliest_joining_date=row.get("earliest_joining_date") or "",
            age=row.get("age") if row.get("age") not in (None, "") else None,
            gender=row.get("gender") or "",
            has_disability=bool(row.get("has_disability")),
            disability_details=row.get("disability_details") or "",
        )
        for attr in ALL_TRISTATE_FIELDS:
            setattr(p, attr, normalize_tristate(row.get(attr)))
        # Migrate the legacy boolean relocate column into pref_relocate
        # when the new tri-state hasn't been set yet. Idempotent in
        # practice: to_row() keeps the legacy int in sync with
        # pref_relocate, so once the profile is saved they never diverge.
        if p.pref_relocate == TRISTATE_UNSET and row.get("willing_to_relocate"):
            p.pref_relocate = TRISTATE_YES
        return p

    def to_row(self) -> dict:
        row = {
            "full_name": self.full_name,
            "email": self.email,
            "phone": self.phone,
            "current_city": self.current_city,
            "preferred_cities": join_csv_field(self.preferred_cities),
            "experience_years": self.experience_years,
            "current_ctc": self.current_ctc,
            "expected_ctc": self.expected_ctc,
            "notice_period": self.notice_period,
            "skills": join_csv_field(self.skills),
            "skill_experience": join_skill_experience_field(self.skill_experience),
            "default_skill_experience_years": self.default_skill_experience_years,
            "education": self.education,
            "portfolio_url": self.portfolio_url,
            "linkedin_url": self.linkedin_url,
            "github_url": self.github_url,
            "resume_headline": self.resume_headline,
            "cover_letter_template": self.cover_letter_template,
            "work_authorization": self.work_authorization,
            "current_company": self.current_company,
            "current_role": self.current_role,
            "relevant_experience": self.relevant_experience,
            "last_working_day": self.last_working_day,
            "earliest_joining_date": self.earliest_joining_date,
            # Keep the legacy int column in sync for any old reader.
            "willing_to_relocate": int(self.pref_relocate == TRISTATE_YES),
            "age": self.age,
            "gender": self.gender,
            "has_disability": int(self.has_disability),
            "disability_details": self.disability_details,
        }
        for attr in ALL_TRISTATE_FIELDS:
            row[attr] = normalize_tristate(getattr(self, attr))
        return row
