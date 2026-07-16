"""In-memory representation of a submitted (or attempted) application, plus
the outcome enum used across the automation engine and GUI."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from models.job import JobListing


class ApplicationStatus(str, Enum):
    APPLIED = "applied"
    FAILED = "failed"
    SKIPPED = "skipped"
    ALREADY_APPLIED = "already_applied"


@dataclass
class ApplicationResult:
    job: JobListing
    status: ApplicationStatus
    resume_used: str = ""
    notes: str = ""
