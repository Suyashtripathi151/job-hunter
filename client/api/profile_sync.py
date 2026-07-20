"""Profile + resume synchronization between the local read cache
(profile/resumes tables) and the server-authoritative UserProfile/
UserResume store (see app/db/models/profile.py on the server).

- pull_profile()/pull_resumes(): full pull server -> local cache.
  Profile and resume metadata are small, so unlike answer sync there's
  no delta/watermark endpoint - a full pull at login and run start is
  cheap and always correct.
- push_profile(): writes an edit to the server first, then refreshes
  the local cache from the server's response, so the cache never
  reflects an edit the server rejected.

The client's local cache row shape (CSV strings for lists,
"skill:years, skill:years" for the skill-experience map - see
models/profile.py) differs from the server's JSON shape (real lists/
dicts). All of that boundary conversion lives here so models/profile.py
and models/resume.py stay untouched.
"""

from __future__ import annotations

from api.client import ApiClient
from database.db_manager import DatabaseManager
from utils.logger import get_logger
from utils.validators import (
    join_csv_field,
    join_skill_experience_field,
    parse_skill_experience_field,
    split_csv_field,
)

logger = get_logger(__name__)

_CACHE_ONLY_KEYS = ("id", "updated_at", "willing_to_relocate")


def _wire_to_cache_row(server_row: dict) -> dict:
    row = dict(server_row)
    row["preferred_cities"] = join_csv_field(server_row.get("preferred_cities") or [])
    row["skills"] = join_csv_field(server_row.get("skills") or [])
    row["skill_experience"] = join_skill_experience_field(server_row.get("skill_experience") or {})
    row["has_disability"] = int(bool(server_row.get("has_disability")))
    row.pop("updated_at", None)
    return row


def _cache_row_to_wire(profile_row: dict) -> dict:
    payload = {k: v for k, v in profile_row.items() if k not in _CACHE_ONLY_KEYS}
    payload["preferred_cities"] = split_csv_field(profile_row.get("preferred_cities") or "")
    payload["skills"] = split_csv_field(profile_row.get("skills") or "")
    payload["skill_experience"] = parse_skill_experience_field(profile_row.get("skill_experience") or "")
    payload["has_disability"] = bool(profile_row.get("has_disability"))
    return payload


def pull_profile(api: ApiClient, db: DatabaseManager) -> None:
    server_row = api.get_profile()
    db.save_profile(_wire_to_cache_row(server_row))


def push_profile(api: ApiClient, db: DatabaseManager, profile_row: dict) -> dict:
    """Writes to the server first; only refreshes the cache once the
    server has accepted the edit (raises on failure - caller must not
    treat the edit as saved if this raises)."""
    updated = api.update_profile(_cache_row_to_wire(profile_row))
    db.save_profile(_wire_to_cache_row(updated))
    return updated


def pull_resumes(api: ApiClient, db: DatabaseManager) -> None:
    """Refreshes cached resume METADATA only - never touches an
    already-downloaded local file (see automation/resume_cache.py for
    the download-on-first-use path)."""
    server_resumes = api.list_resumes()
    server_ids = {r["id"] for r in server_resumes}

    for cached in db.get_resumes():
        if cached.get("server_id") and cached["server_id"] not in server_ids:
            db.delete_resume(cached["id"])  # removed server-side; also unlinks any cached file

    for server_row in server_resumes:
        keywords_csv = join_csv_field(server_row.get("keywords") or [])
        existing = db.get_resume_by_server_id(server_row["id"])
        if existing:
            db.update_resume(existing["id"], server_row["label"], keywords_csv, server_row.get("is_default", False))
        else:
            db.add_resume(
                label=server_row["label"], keywords=keywords_csv, server_id=server_row["id"],
                original_filename=server_row.get("original_filename", ""),
                is_default=server_row.get("is_default", False),
            )


def initial_sync(api: ApiClient, db: DatabaseManager) -> None:
    """Best-effort post-login sync; failures are non-fatal (the next
    run-start sync, or the tab's own refresh, will retry)."""
    try:
        pull_profile(api, db)
        pull_resumes(api, db)
    except Exception as exc:
        logger.warning("Post-login profile/resume sync failed (will retry): %s", exc)
