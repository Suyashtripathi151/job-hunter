from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import get_current_user, get_db
from app.db.models import User
from app.services import license_service, quota_service

router = APIRouter(tags=["usage"])


@router.get("/usage")
def usage(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    sub = license_service.get_subscription(db, user.id)
    limits = license_service.effective_limits(sub) if sub else None
    return {
        "applications": {
            "today": quota_service.applications_today(db, user.id),
            "limit": limits["max_applications_per_day"] if limits else None,
        },
        "ai": {
            "today": quota_service.ai_today(db, user.id),
            "day_limit": limits["max_ai_requests_per_day"] if limits else None,
            "month": quota_service.ai_month(db, user.id),
            "month_limit": limits["max_ai_requests_per_month"] if limits else None,
        },
        "period_reset_tz": settings.quota_tz,
    }
