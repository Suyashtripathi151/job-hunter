from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.deps import get_db, require_admin
from app.core.timeutils import as_utc, quota_today, utcnow
from app.db.models import AuthLog, ClientLogEntry, UsageCounter, User

router = APIRouter(prefix="/stats", tags=["admin"])


@router.get("/overview")
def overview(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    today = quota_today()
    total_users = db.execute(select(func.count()).select_from(User)).scalar_one()
    active_users = db.execute(select(func.count()).select_from(User).where(User.is_active == True)).scalar_one()  # noqa: E712

    today_counters = select(UsageCounter).where(UsageCounter.date == today).subquery()
    applications_today = db.execute(
        select(func.coalesce(func.sum(today_counters.c.applications_submitted), 0))
    ).scalar_one()
    ai_requests_today = db.execute(select(func.coalesce(func.sum(today_counters.c.ai_requests), 0))).scalar_one()
    active_today = db.execute(
        select(func.count()).select_from(today_counters)
    ).scalar_one()

    day_ago = utcnow() - timedelta(hours=24)
    errors_24h = db.execute(
        select(func.count()).select_from(ClientLogEntry).where(ClientLogEntry.ts >= day_ago, ClientLogEntry.level == "ERROR")
    ).scalar_one()
    failed_logins_24h = db.execute(
        select(func.count()).select_from(AuthLog).where(AuthLog.ts >= day_ago, AuthLog.success == False)  # noqa: E712
    ).scalar_one()

    top_rows = db.execute(
        select(UsageCounter.user_id, UsageCounter.applications_submitted, UsageCounter.ai_requests)
        .where(UsageCounter.date == today)
        .order_by(UsageCounter.applications_submitted.desc())
        .limit(10)
    ).all()
    user_map = {
        u.id: u.email
        for u in db.execute(select(User).where(User.id.in_([r[0] for r in top_rows]))).scalars()
    } if top_rows else {}

    recent_logins = db.execute(select(AuthLog).order_by(AuthLog.ts.desc()).limit(10)).scalars().all()

    return {
        "total_users": total_users,
        "active_users": active_users,
        "active_today": active_today,
        "applications_today": int(applications_today),
        "ai_requests_today": int(ai_requests_today),
        "errors_24h": errors_24h,
        "failed_logins_24h": failed_logins_24h,
        "top_users_today": [
            {"user_id": uid, "email": user_map.get(uid, ""), "applications": apps, "ai_requests": ai}
            for uid, apps, ai in top_rows
        ],
        "recent_logins": [
            {
                "ts": as_utc(r.ts).isoformat(), "email": r.email_attempted, "success": r.success,
                "reason": r.reason, "ip": r.ip, "device_name": r.device_name,
            }
            for r in recent_logins
        ],
    }
