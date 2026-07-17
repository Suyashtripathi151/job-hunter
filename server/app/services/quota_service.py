"""Atomic, server-authoritative usage counters.

Increments use a single conditional UPDATE
(`SET x = x + 1 WHERE ... AND x < limit` with RETURNING) executed in
its own short write transaction. The cap check happens *inside* the
UPDATE statement, so it is atomic on both PostgreSQL (row lock) and
SQLite (single-writer lock) - a plain ORM read-modify-write would lose
updates under concurrency because reads don't lock.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.core.timeutils import quota_month_bounds, quota_today
from app.db.models import UsageCounter

_COUNTER = UsageCounter.__table__


def _ensure_row(conn, user_id: int, day: date) -> None:
    """INSERT ... ON CONFLICT DO NOTHING so first activity of the day
    creates the counter row without racing a parallel request."""
    insert_fn = pg_insert if conn.dialect.name == "postgresql" else sqlite_insert
    conn.execute(
        insert_fn(_COUNTER)
        .values(user_id=user_id, date=day, applications_submitted=0, ai_requests=0)
        .on_conflict_do_nothing(index_elements=["user_id", "date"])
    )


def _conditional_increment(db: Session, user_id: int, column, limit: int) -> int | None:
    """Atomically increment `column` for today's row iff it stays within
    `limit`. Returns the new value, or None when the cap was hit.
    Runs in a dedicated transaction so it commits immediately and never
    interacts with the caller's ORM transaction state."""
    day = quota_today()
    engine = db.get_bind()
    with engine.begin() as conn:
        _ensure_row(conn, user_id, day)
        return conn.execute(
            update(_COUNTER)
            .where(
                _COUNTER.c.user_id == user_id,
                _COUNTER.c.date == day,
                column < limit,
            )
            .values({column.name: column + 1})
            .returning(column)
        ).scalar_one_or_none()


def _read_today(db: Session, user_id: int, column) -> int:
    row = db.execute(
        select(column).where(_COUNTER.c.user_id == user_id, _COUNTER.c.date == quota_today())
    ).scalar_one_or_none()
    return row or 0


def applications_today(db: Session, user_id: int) -> int:
    return _read_today(db, user_id, _COUNTER.c.applications_submitted)


def ai_today(db: Session, user_id: int) -> int:
    return _read_today(db, user_id, _COUNTER.c.ai_requests)


def ai_month(db: Session, user_id: int) -> int:
    start, end = quota_month_bounds()
    total = db.execute(
        select(func.coalesce(func.sum(UsageCounter.ai_requests), 0)).where(
            UsageCounter.user_id == user_id, UsageCounter.date >= start, UsageCounter.date < end
        )
    ).scalar_one()
    return int(total)


def try_increment_applications(db: Session, user_id: int, limit: int) -> tuple[bool, int]:
    """Returns (allowed, applications_today_after). When the increment
    would exceed the cap, nothing is written and the current count is
    returned."""
    new_value = _conditional_increment(db, user_id, _COUNTER.c.applications_submitted, limit)
    if new_value is not None:
        return True, new_value
    return False, applications_today(db, user_id)


def try_increment_ai(db: Session, user_id: int, day_limit: int, month_limit: int) -> tuple[bool, str | None]:
    """Returns (allowed, exceeded_scope). Meters the *attempt* before
    the provider call so parallel requests can't sail past the day cap.
    The month check is a read-then-increment (the day cap bounds how far
    a race could overshoot it - by at most one day's limit)."""
    if ai_month(db, user_id) + 1 > month_limit:
        return False, "month"
    new_value = _conditional_increment(db, user_id, _COUNTER.c.ai_requests, day_limit)
    if new_value is None:
        return False, "day"
    return True, None


def refund_ai(db: Session, user_id: int) -> None:
    """Best-effort decrement when a metered provider call raised (the
    user got nothing; don't charge them)."""
    day = quota_today()
    engine = db.get_bind()
    with engine.begin() as conn:
        conn.execute(
            update(_COUNTER)
            .where(_COUNTER.c.user_id == user_id, _COUNTER.c.date == day, _COUNTER.c.ai_requests > 0)
            .values(ai_requests=_COUNTER.c.ai_requests - 1)
        )
