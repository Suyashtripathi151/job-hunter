from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.deps import get_db, require_admin
from app.core.security import generate_temp_password, hash_password
from app.core.timeutils import as_utc, utcnow
from app.db.models import (
    AIRequestLog,
    ApplicationLog,
    AuthLog,
    DeviceSession,
    Subscription,
    SubscriptionPlan,
    UsageCounter,
    User,
    UserAnswer,
)
from app.schemas.admin import AdminUserCreate, AdminUserPatch
from app.services import audit_service, license_service, quota_service

router = APIRouter(prefix="/users", tags=["admin"])


def _user_row(db: Session, user: User) -> dict:
    sub = license_service.get_subscription(db, user.id)
    return {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "role": user.role,
        "is_active": user.is_active,
        "notes": user.notes,
        "created_at": as_utc(user.created_at).isoformat() if user.created_at else None,
        "last_login_at": as_utc(user.last_login_at).isoformat() if user.last_login_at else None,
        "plan": sub.plan.name if sub else None,
        "plan_id": sub.plan_id if sub else None,
        "subscription": {
            "is_active": sub.is_active,
            "starts_at": as_utc(sub.starts_at).isoformat() if sub.starts_at else None,
            "expires_at": as_utc(sub.expires_at).isoformat() if sub.expires_at else None,
            "override_max_apps_per_day": sub.override_max_apps_per_day,
            "override_max_ai_per_day": sub.override_max_ai_per_day,
            "override_max_ai_per_month": sub.override_max_ai_per_month,
            "override_features": sub.override_features,
            "effective_limits": license_service.effective_limits(sub),
            "effective_features": license_service.effective_features(sub),
        } if sub else None,
        "license_status": license_service.license_status(user, sub),
        "applications_today": quota_service.applications_today(db, user.id),
        "ai_today": quota_service.ai_today(db, user.id),
    }


@router.get("")
def list_users(
    q: str = Query(default="", description="search email/name"),
    active: bool | None = None,
    limit: int = Query(default=50, le=200),
    offset: int = 0,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    stmt = select(User)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(func.lower(User.email).like(like) | func.lower(User.full_name).like(like))
    if active is not None:
        stmt = stmt.where(User.is_active == active)
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    users = db.execute(stmt.order_by(User.id).limit(limit).offset(offset)).scalars().all()
    return {"total": total, "users": [_user_row(db, u) for u in users]}


@router.post("", status_code=201)
def create_user(body: AdminUserCreate, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    if db.execute(select(User).where(User.email == email)).scalar_one_or_none() is not None:
        raise HTTPException(status_code=409, detail={"error": "email_exists"})
    if body.role not in ("user", "admin"):
        raise HTTPException(status_code=422, detail={"error": "invalid_role"})
    user = User(email=email, password_hash=hash_password(body.password), full_name=body.full_name, role=body.role)
    db.add(user)
    db.flush()

    plan = None
    if body.plan_id is not None:
        plan = db.get(SubscriptionPlan, body.plan_id)
    if plan is None:
        plan = db.execute(select(SubscriptionPlan).order_by(SubscriptionPlan.id)).scalars().first()
    if plan is not None:
        expires_at = None
        if body.expires_at:
            expires_at = datetime.fromisoformat(body.expires_at)
        db.add(Subscription(user_id=user.id, plan_id=plan.id, expires_at=expires_at))

    audit_service.record(db, admin.id, "user.create", "user", user.id, {"email": email, "plan": plan.name if plan else None})
    db.commit()
    return _user_row(db, user)


@router.get("/{user_id}")
def get_user(user_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail={"error": "user_not_found"})
    return _user_row(db, user)


@router.patch("/{user_id}")
def patch_user(user_id: int, body: AdminUserPatch, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail={"error": "user_not_found"})
    changes = {}
    if body.full_name is not None:
        user.full_name = body.full_name
        changes["full_name"] = body.full_name
    if body.role is not None:
        if body.role not in ("user", "admin"):
            raise HTTPException(status_code=422, detail={"error": "invalid_role"})
        user.role = body.role
        changes["role"] = body.role
    if body.is_active is not None:
        user.is_active = body.is_active
        changes["is_active"] = body.is_active
    if body.notes is not None:
        user.notes = body.notes
        changes["notes"] = True
    audit_service.record(db, admin.id, "user.update", "user", user.id, changes)
    db.commit()
    return _user_row(db, user)


@router.delete("/{user_id}", status_code=204)
def delete_user(user_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail={"error": "user_not_found"})
    if user.id == admin.id:
        raise HTTPException(status_code=422, detail={"error": "cannot_delete_self"})
    # Hard-delete the user's account rows; usage/audit history is kept
    # (it references user_id but is billing/forensic record).
    for model in (Subscription, DeviceSession, UserAnswer):
        for row in db.execute(select(model).where(model.user_id == user.id)).scalars():
            db.delete(row)
    db.delete(user)
    audit_service.record(db, admin.id, "user.delete", "user", user_id, {"email": user.email})
    db.commit()


@router.post("/{user_id}/reset-password")
def reset_password(user_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail={"error": "user_not_found"})
    temp = generate_temp_password()
    user.password_hash = hash_password(temp)
    # Force re-login everywhere.
    for session in db.execute(select(DeviceSession).where(DeviceSession.user_id == user.id)).scalars():
        session.revoked_at = session.revoked_at or utcnow()
    audit_service.record(db, admin.id, "user.reset_password", "user", user.id)
    db.commit()
    return {"temporary_password": temp}


@router.get("/{user_id}/usage")
def user_usage(
    user_id: int,
    days: int = Query(default=30, le=366),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    rows = db.execute(
        select(UsageCounter)
        .where(UsageCounter.user_id == user_id)
        .order_by(UsageCounter.date.desc())
        .limit(days)
    ).scalars().all()
    return {
        "usage": [
            {"date": r.date.isoformat(), "applications": r.applications_submitted, "ai_requests": r.ai_requests}
            for r in rows
        ]
    }


@router.get("/{user_id}/sessions")
def user_sessions(user_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    rows = db.execute(
        select(DeviceSession).where(DeviceSession.user_id == user_id).order_by(DeviceSession.last_used_at.desc()).limit(50)
    ).scalars().all()
    return {
        "sessions": [
            {
                "id": s.id,
                "device_name": s.device_name,
                "os": s.os,
                "app_version": s.app_version,
                "ip": s.ip,
                "created_at": as_utc(s.created_at).isoformat() if s.created_at else None,
                "last_used_at": as_utc(s.last_used_at).isoformat() if s.last_used_at else None,
                "revoked": s.revoked_at is not None,
            }
            for s in rows
        ]
    }


@router.delete("/{user_id}/sessions", status_code=204)
def revoke_sessions(user_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    for session in db.execute(select(DeviceSession).where(DeviceSession.user_id == user_id)).scalars():
        session.revoked_at = session.revoked_at or utcnow()
    audit_service.record(db, admin.id, "user.revoke_sessions", "user", user_id)
    db.commit()
