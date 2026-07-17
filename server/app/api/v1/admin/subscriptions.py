from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.deps import get_db, require_admin
from app.core.timeutils import as_utc
from app.db.models import SubscriptionPlan, User
from app.schemas.admin import SubscriptionPatch
from app.services import audit_service, license_service

router = APIRouter(prefix="/subscriptions", tags=["admin"])


@router.patch("/{user_id}")
def patch_subscription(
    user_id: int,
    body: SubscriptionPatch,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail={"error": "user_not_found"})
    sub = license_service.get_subscription(db, user_id)
    if sub is None:
        raise HTTPException(status_code=404, detail={"error": "no_subscription"})

    changes: dict = {}
    if body.plan_id is not None:
        if db.get(SubscriptionPlan, body.plan_id) is None:
            raise HTTPException(status_code=422, detail={"error": "plan_not_found"})
        sub.plan_id = body.plan_id
        changes["plan_id"] = body.plan_id
    if body.expires_at is not None:
        if body.expires_at == "":
            sub.expires_at = None
            changes["expires_at"] = None
        else:
            try:
                sub.expires_at = datetime.fromisoformat(body.expires_at)
            except ValueError:
                raise HTTPException(status_code=422, detail={"error": "invalid_expires_at"})
            changes["expires_at"] = body.expires_at
    if body.is_active is not None:
        sub.is_active = body.is_active
        changes["is_active"] = body.is_active
    if body.clear_overrides:
        sub.override_max_apps_per_day = None
        sub.override_max_ai_per_day = None
        sub.override_max_ai_per_month = None
        sub.override_features = None
        changes["clear_overrides"] = True
    else:
        for field in ("override_max_apps_per_day", "override_max_ai_per_day", "override_max_ai_per_month", "override_features"):
            value = getattr(body, field)
            if value is not None:
                setattr(sub, field, value)
                changes[field] = value

    audit_service.record(db, admin.id, "subscription.update", "user", user_id, changes)
    db.commit()
    db.refresh(sub)
    return {
        "user_id": user_id,
        "plan": sub.plan.name,
        "is_active": sub.is_active,
        "expires_at": as_utc(sub.expires_at).isoformat() if sub.expires_at else None,
        "effective_limits": license_service.effective_limits(sub),
        "effective_features": license_service.effective_features(sub),
    }
