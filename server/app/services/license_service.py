"""Builds license payloads and enforces subscription state.

The license payload is what the client caches locally (with an offline
grace window) and what gates its UI. But the client's copy is only a
courtesy - every server endpoint that costs anything re-checks through
require_operational().
"""

from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.timeutils import as_utc, utcnow
from app.db.models import Subscription, User


def get_subscription(db: Session, user_id: int) -> Subscription | None:
    return db.execute(select(Subscription).where(Subscription.user_id == user_id)).scalar_one_or_none()


def license_status(user: User, sub: Subscription | None) -> str:
    """'ok' or the reason code the client shows to the user."""
    if not user.is_active:
        return "account_disabled"
    if sub is None:
        return "no_subscription"
    if not sub.is_active:
        return "license_inactive"
    expires = as_utc(sub.expires_at)
    if expires is not None and expires <= utcnow():
        return "license_expired"
    return "ok"


def effective_limits(sub: Subscription) -> dict:
    plan = sub.plan
    return {
        "max_applications_per_day": (
            sub.override_max_apps_per_day
            if sub.override_max_apps_per_day is not None
            else plan.max_applications_per_day
        ),
        "max_ai_requests_per_day": (
            sub.override_max_ai_per_day if sub.override_max_ai_per_day is not None else plan.max_ai_requests_per_day
        ),
        "max_ai_requests_per_month": (
            sub.override_max_ai_per_month
            if sub.override_max_ai_per_month is not None
            else plan.max_ai_requests_per_month
        ),
    }


def effective_features(sub: Subscription) -> dict:
    features = dict(sub.plan.features or {})
    features.update(sub.override_features or {})
    return features


def build_license(db: Session, user: User) -> dict:
    sub = get_subscription(db, user.id)
    status = license_status(user, sub)
    now = utcnow()
    payload = {
        "plan": sub.plan.name if sub else None,
        "active": status == "ok",
        "status": status,
        "expires_at": as_utc(sub.expires_at).isoformat() if sub and sub.expires_at else None,
        "limits": effective_limits(sub) if sub else None,
        "features": effective_features(sub) if sub else {},
        "server_time": now.isoformat(),
        "issued_at": now.isoformat(),
    }
    return payload


def require_operational(db: Session, user: User) -> tuple[Subscription, dict]:
    """Gate for every operation that consumes quota or requires a valid
    subscription. Raises 403 with a machine-readable error code the
    client maps to 'stop the run and show why'."""
    sub = get_subscription(db, user.id)
    status = license_status(user, sub)
    if status != "ok":
        raise HTTPException(status_code=403, detail={"error": status})
    return sub, effective_limits(sub)
