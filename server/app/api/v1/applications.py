from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, get_db
from app.db.models import ApplicationLog, User
from app.schemas.runs import ApplicationReport
from app.services import license_service, quota_service

router = APIRouter(tags=["applications"])


@router.post("/applications")
def report_application(
    body: ApplicationReport,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """THE quota enforcement point. Idempotent on client_event_id so the
    client's offline outbox can retry safely. Only status=='applied'
    consumes quota."""
    sub, limits = license_service.require_operational(db, user)

    existing = db.execute(
        select(ApplicationLog).where(ApplicationLog.client_event_id == body.client_event_id)
    ).scalar_one_or_none()
    if existing is not None:
        applied_today = quota_service.applications_today(db, user.id)
        return {
            "recorded": True,
            "duplicate": True,
            "applied_today": applied_today,
            "remaining_today": max(limits["max_applications_per_day"] - applied_today, 0),
        }

    if body.status == "applied":
        allowed, applied_today = quota_service.try_increment_applications(
            db, user.id, limits["max_applications_per_day"]
        )
        if not allowed:
            db.commit()
            raise HTTPException(status_code=429, detail={"error": "daily_cap_reached", "remaining_today": 0})
    else:
        applied_today = quota_service.applications_today(db, user.id)

    reported_at = None
    if body.client_reported_at:
        try:
            reported_at = datetime.fromisoformat(body.client_reported_at)
        except ValueError:
            reported_at = None

    db.add(ApplicationLog(
        user_id=user.id,
        run_id=body.run_id,
        client_event_id=body.client_event_id,
        company=body.company,
        title=body.title,
        location=body.location,
        salary=body.salary,
        job_link=body.job_link,
        status=body.status,
        resume_used=body.resume_used,
        notes=body.notes,
        client_reported_at=reported_at,
    ))
    db.commit()
    return {
        "recorded": True,
        "duplicate": False,
        "applied_today": applied_today,
        "remaining_today": max(limits["max_applications_per_day"] - applied_today, 0),
    }
