"""
Chooses which resume file to attach for a given job, based on
user-defined keyword -> resume mappings (Resume tab), falling back to
the resume marked as default, and finally to the first uploaded resume.
"""

from __future__ import annotations

from models.job import JobListing
from models.resume import Resume
from utils.logger import get_logger

logger = get_logger(__name__)


class ResumeSelector:
    def __init__(self, resumes: list[Resume]):
        self.resumes = resumes

    def select_for(self, job: JobListing) -> Resume | None:
        if not self.resumes:
            return None

        haystack = job.search_text.lower()
        best_match: Resume | None = None
        best_score = 0

        for resume in self.resumes:
            score = sum(1 for kw in resume.keywords if kw and kw.lower() in haystack)
            if score > best_score:
                best_score = score
                best_match = resume

        if best_match:
            logger.info("Selected resume '%s' for job '%s' (%d keyword match(es))",
                        best_match.label, job.title, best_score)
            return best_match

        default = next((r for r in self.resumes if r.is_default), None)
        chosen = default or self.resumes[0]
        logger.info("No keyword match for job '%s'; using default resume '%s'", job.title, chosen.label)
        return chosen
