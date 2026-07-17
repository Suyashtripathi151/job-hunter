"""Typed representation of a saved, one-click search template."""

from __future__ import annotations

from dataclasses import dataclass, field

from models.filters import JobFilters


@dataclass
class SearchTemplate:
    id: int | None = None
    name: str = ""
    keywords: str = ""
    filters: JobFilters = field(default_factory=JobFilters)
    last_run_at: str | None = None

    @classmethod
    def from_row(cls, row: dict) -> "SearchTemplate":
        return cls(
            id=row.get("id"),
            name=row.get("name") or "",
            keywords=row.get("keywords") or "",
            filters=JobFilters.from_row(row.get("filters") or {}),
            last_run_at=row.get("last_run_at"),
        )
