from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.deps import get_db, require_admin
from app.core.timeutils import as_utc
from app.db.models import AIRequestLog, ApplicationLog, AuditLog, AuthLog, ClientLogEntry, User

router = APIRouter(prefix="/logs", tags=["admin"])


def _paginate(db: Session, stmt, limit: int, offset: int):
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(stmt.limit(limit).offset(offset)).scalars().all()
    return total, rows


def _range_filter(stmt, column, date_from: str | None, date_to: str | None):
    if date_from:
        try:
            stmt = stmt.where(column >= datetime.fromisoformat(date_from))
        except ValueError:
            raise HTTPException(status_code=422, detail={"error": "invalid_date_from"})
    if date_to:
        try:
            stmt = stmt.where(column <= datetime.fromisoformat(date_to))
        except ValueError:
            raise HTTPException(status_code=422, detail={"error": "invalid_date_to"})
    return stmt


CommonParams = {
    "user_id": None,
    "date_from": None,
    "date_to": None,
}


@router.get("/logins")
def login_logs(
    user_id: int | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    limit: int = Query(default=50, le=500),
    offset: int = 0,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    stmt = select(AuthLog).order_by(AuthLog.ts.desc())
    if user_id is not None:
        stmt = stmt.where(AuthLog.user_id == user_id)
    stmt = _range_filter(stmt, AuthLog.ts, date_from, date_to)
    total, rows = _paginate(db, stmt, limit, offset)
    return {
        "total": total,
        "logs": [
            {
                "id": r.id, "ts": as_utc(r.ts).isoformat(), "email": r.email_attempted,
                "user_id": r.user_id, "success": r.success, "reason": r.reason,
                "ip": r.ip, "device_name": r.device_name, "app_version": r.app_version,
            }
            for r in rows
        ],
    }


@router.get("/ai-requests")
def ai_request_logs(
    user_id: int | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    limit: int = Query(default=50, le=500),
    offset: int = 0,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    stmt = select(AIRequestLog).order_by(AIRequestLog.ts.desc())
    if user_id is not None:
        stmt = stmt.where(AIRequestLog.user_id == user_id)
    stmt = _range_filter(stmt, AIRequestLog.ts, date_from, date_to)
    total, rows = _paginate(db, stmt, limit, offset)
    return {
        "total": total,
        "logs": [
            {
                "id": r.id, "ts": as_utc(r.ts).isoformat(), "user_id": r.user_id,
                "question": r.question, "provider": r.provider, "model": r.model,
                "cache_hit": r.cache_hit, "answer_value": r.answer_value,
                "confidence": r.confidence, "latency_ms": r.latency_ms,
                "error": r.error, "run_id": r.run_id,
            }
            for r in rows
        ],
    }


@router.get("/applications")
def application_logs(
    user_id: int | None = None,
    status: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    limit: int = Query(default=50, le=500),
    offset: int = 0,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    stmt = select(ApplicationLog).order_by(ApplicationLog.ts.desc())
    if user_id is not None:
        stmt = stmt.where(ApplicationLog.user_id == user_id)
    if status:
        stmt = stmt.where(ApplicationLog.status == status)
    stmt = _range_filter(stmt, ApplicationLog.ts, date_from, date_to)
    total, rows = _paginate(db, stmt, limit, offset)
    return {
        "total": total,
        "logs": [
            {
                "id": r.id, "ts": as_utc(r.ts).isoformat(), "user_id": r.user_id,
                "company": r.company, "title": r.title, "location": r.location,
                "job_link": r.job_link, "status": r.status, "resume_used": r.resume_used,
                "notes": r.notes, "run_id": r.run_id,
            }
            for r in rows
        ],
    }


@router.get("/audit")
def audit_logs(
    user_id: int | None = Query(default=None, description="filter by admin user id"),
    date_from: str | None = None,
    date_to: str | None = None,
    limit: int = Query(default=50, le=500),
    offset: int = 0,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    stmt = select(AuditLog).order_by(AuditLog.ts.desc())
    if user_id is not None:
        stmt = stmt.where(AuditLog.admin_user_id == user_id)
    stmt = _range_filter(stmt, AuditLog.ts, date_from, date_to)
    total, rows = _paginate(db, stmt, limit, offset)
    return {
        "total": total,
        "logs": [
            {
                "id": r.id, "ts": as_utc(r.ts).isoformat(), "admin_user_id": r.admin_user_id,
                "action": r.action, "target_type": r.target_type, "target_id": r.target_id,
                "detail": r.detail,
            }
            for r in rows
        ],
    }


@router.get("/client")
def client_logs(
    user_id: int | None = None,
    level: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    limit: int = Query(default=50, le=500),
    offset: int = 0,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    stmt = select(ClientLogEntry).order_by(ClientLogEntry.ts.desc())
    if user_id is not None:
        stmt = stmt.where(ClientLogEntry.user_id == user_id)
    if level:
        stmt = stmt.where(ClientLogEntry.level == level)
    stmt = _range_filter(stmt, ClientLogEntry.ts, date_from, date_to)
    total, rows = _paginate(db, stmt, limit, offset)
    return {
        "total": total,
        "logs": [
            {
                "id": r.id, "ts": as_utc(r.ts).isoformat(), "user_id": r.user_id,
                "level": r.level, "logger": r.logger_name, "message": r.message,
            }
            for r in rows
        ],
    }
