"""In-memory representation of a job listing scraped from a search results page."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class JobListing:
    title: str = ""
    company: str = ""
    location: str = ""
    experience: str = ""
    salary: str = ""
    job_link: str = ""
    posted_text: str = ""
    skills: list[str] | None = None
    description_snippet: str = ""

    @property
    def search_text(self) -> str:
        """Concatenated text used for keyword / negative-keyword matching."""
        parts = [self.title, self.company, self.description_snippet]
        if self.skills:
            parts.extend(self.skills)
        return " ".join(p for p in parts if p)
