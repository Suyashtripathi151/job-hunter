"""Time helpers.

All timestamps are stored as UTC. Quota windows (daily/monthly) are
computed in the configured QUOTA_TZ, because "today's applications"
must reset at the user's local midnight, not UTC midnight.

SQLite returns naive datetimes even for timezone-aware columns, so any
datetime read back from the DB goes through `as_utc()` before being
compared against `utcnow()`.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from app.core.config import settings


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def quota_today() -> date:
    return datetime.now(ZoneInfo(settings.quota_tz)).date()


def quota_month_bounds() -> tuple[date, date]:
    """First day of the current quota month and the first day of the
    next month (half-open range for SQL BETWEEN-style filtering)."""
    today = quota_today()
    start = today.replace(day=1)
    if start.month == 12:
        end = start.replace(year=start.year + 1, month=1)
    else:
        end = start.replace(month=start.month + 1)
    return start, end
