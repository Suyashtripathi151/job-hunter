"""Downloads a resume's actual bytes from the server on first use and
records the local path back into the cache row, so a Resume dataclass
handed to Playwright always resolves to a real file - see
api/profile_sync.py for why resumes are metadata-only in the local
cache until this point."""

from __future__ import annotations

from pathlib import Path

from config.config_manager import config
from database.db_manager import DatabaseManager
from models.resume import Resume
from utils.logger import get_logger

logger = get_logger(__name__)


def ensure_cached(api, db: DatabaseManager, resume: Resume) -> Resume:
    if resume.file_path and Path(resume.file_path).exists():
        return resume
    if not resume.server_id:
        # No server-side counterpart (shouldn't normally happen once
        # resumes only ever come from the server) - nothing to fetch.
        return resume

    resumes_dir: Path = config.resolve_path("app.resumes_dir")
    resumes_dir.mkdir(parents=True, exist_ok=True)
    dest_name = resume.original_filename or f"{resume.label or 'resume'}.pdf"
    dest = resumes_dir / f"{resume.server_id}_{dest_name}"

    api.download_resume(resume.server_id, dest)
    if resume.id is not None:
        db.set_resume_cache_path(resume.id, str(dest))
    logger.info("Downloaded resume '%s' from server (cached at %s)", resume.label, dest)

    resume.file_path = str(dest)
    return resume
