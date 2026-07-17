"""Offline evaluation of the cached license payload.

The cached copy is a courtesy for offline grace only - the server
re-validates the license on every run start, application report, and AI
request, so a tampered cache gains nothing.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from api.session_store import SessionStore

OK = "ok"
NOT_LOGGED_IN = "not_logged_in"
STALE = "stale"          # cached license older than the grace window
EXPIRED = "expired"      # subscription expiry date has passed
INACTIVE = "inactive"    # server said the license was not active


def _parse(iso: str) -> datetime | None:
    try:
        dt = datetime.fromisoformat(iso)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except (ValueError, TypeError):
        return None


def evaluate_cached_license(store: SessionStore, grace_hours: float) -> str:
    """Used ONLY when the server is unreachable at startup: may the app
    open with the license we saw last time?"""
    if not store.refresh_token:
        return NOT_LOGGED_IN
    license_payload = store.license
    fetched_at = _parse(store.license_fetched_at)
    if not license_payload or fetched_at is None:
        return NOT_LOGGED_IN
    if not license_payload.get("active"):
        return INACTIVE
    now = datetime.now(timezone.utc)
    if fetched_at + timedelta(hours=grace_hours) < now:
        return STALE
    expires_at = _parse(license_payload.get("expires_at") or "")
    if expires_at is not None and expires_at <= now:
        return EXPIRED
    return OK
