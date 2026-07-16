"""Typed representation of job search filters."""

from __future__ import annotations

from dataclasses import dataclass, field

from utils.validators import join_csv_field, split_csv_field

POSTED_WITHIN_CHOICES = ["any", "today", "3days", "7days"]


@dataclass
class JobFilters:
    keywords: list[str] = field(default_factory=list)
    skills: list[str] = field(default_factory=list)
    experience_min: float = 0
    experience_max: float = 0
    locations: list[str] = field(default_factory=list)
    remote: bool = False
    hybrid: bool = False
    work_from_home: bool = False
    salary_min: float = 0
    salary_max: float = 0
    company_size: str = ""
    industry: str = ""
    posted_within: str = "any"
    easy_apply_only: bool = True
    permanent_only: bool = False
    # When True (default, matches prior behavior), a job must contain at
    # least one of `keywords`/`skills` in its title/company/skill-tags or
    # it's skipped as not matching. Uncheck to apply to every job the
    # search returns regardless of keyword/skill match (negative
    # keywords, location, and experience/salary filters still apply).
    require_skill_match: bool = True
    negative_keywords: list[str] = field(
        default_factory=lambda: ["sales", "bpo", "call center", "voice process", "marketing"]
    )

    @classmethod
    def from_row(cls, row: dict) -> "JobFilters":
        if not row:
            return cls()
        return cls(
            keywords=split_csv_field(row.get("keywords") or ""),
            skills=split_csv_field(row.get("skills") or ""),
            experience_min=float(row.get("experience_min") or 0),
            experience_max=float(row.get("experience_max") or 0),
            locations=split_csv_field(row.get("locations") or ""),
            remote=bool(row.get("remote")),
            hybrid=bool(row.get("hybrid")),
            work_from_home=bool(row.get("work_from_home")),
            salary_min=float(row.get("salary_min") or 0),
            salary_max=float(row.get("salary_max") or 0),
            company_size=row.get("company_size") or "",
            industry=row.get("industry") or "",
            posted_within=row.get("posted_within") or "any",
            easy_apply_only=bool(row.get("easy_apply_only")),
            permanent_only=bool(row.get("permanent_only")),
            require_skill_match=bool(row.get("require_skill_match", 1)),
            negative_keywords=split_csv_field(row.get("negative_keywords") or ""),
        )

    def to_row(self) -> dict:
        return {
            "keywords": join_csv_field(self.keywords),
            "skills": join_csv_field(self.skills),
            "experience_min": self.experience_min,
            "experience_max": self.experience_max,
            "locations": join_csv_field(self.locations),
            "remote": int(self.remote),
            "hybrid": int(self.hybrid),
            "work_from_home": int(self.work_from_home),
            "salary_min": self.salary_min,
            "salary_max": self.salary_max,
            "company_size": self.company_size,
            "industry": self.industry,
            "posted_within": self.posted_within,
            "easy_apply_only": int(self.easy_apply_only),
            "permanent_only": int(self.permanent_only),
            "require_skill_match": int(self.require_skill_match),
            "negative_keywords": join_csv_field(self.negative_keywords),
        }

    def matches_negative_keywords(self, text: str) -> bool:
        """Returns True if any negative keyword appears in the given text
        (job title / description), meaning the job should be skipped."""
        lowered = text.lower()
        return any(neg.lower() in lowered for neg in self.negative_keywords if neg)
