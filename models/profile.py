"""Typed representation of the user's Naukri application profile."""

from __future__ import annotations

from dataclasses import dataclass, field

from utils.validators import (
    join_csv_field,
    join_skill_experience_field,
    parse_skill_experience_field,
    split_csv_field,
)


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
    # the asked skill isn't in skill_experience above. 0 means "disabled"
    # (falls through to remembered answers / manual prompt instead), same
    # convention as AutomationSettings.stop_after_x_successful.
    default_skill_experience_years: float = 0.0
    education: str = ""
    portfolio_url: str = ""
    linkedin_url: str = ""
    github_url: str = ""
    resume_headline: str = ""
    cover_letter_template: str = ""
    willing_to_relocate: bool = False
    work_authorization: str = ""

    @classmethod
    def from_row(cls, row: dict) -> "Profile":
        if not row:
            return cls()
        return cls(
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
            willing_to_relocate=bool(row.get("willing_to_relocate")),
            work_authorization=row.get("work_authorization") or "",
        )

    def to_row(self) -> dict:
        return {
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
            "willing_to_relocate": int(self.willing_to_relocate),
            "work_authorization": self.work_authorization,
        }
