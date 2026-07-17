from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.api.v1.client_config import get_client_config_row
from app.core.deps import get_current_user, get_db
from app.core.timeutils import utcnow
from app.db.models import Run, User
from app.schemas.runs import RunFinishRequest, RunStartRequest
from app.services import license_service, quota_service

router = APIRouter(prefix="/runs", tags=["runs"])


def _version_tuple(version: str) -> tuple[int, ...]:
    parts = []
    for piece in version.strip().split("."):
        digits = "".join(ch for ch in piece if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts) or (0,)


def _require_supported_client(request: Request, db: Session) -> None:
    """Outdated clients may still log in and sync, but may not run -
    the run is where stale selectors/enforcement logic does damage.
    min_client_version is set from the admin panel (Client Config)."""
    minimum = get_client_config_row(db).min_client_version or "0.0.0"
    reported = request.headers.get("x-client-version", "")
    if not reported:
        return  # pre-header clients; admin can force by raising minimum later
    if _version_tuple(reported) < _version_tuple(minimum):
        raise HTTPException(status_code=426, detail={
            "error": "client_outdated", "min_version": minimum, "your_version": reported,
        })


@router.post("/start")
def start_run(
    request: Request,
    body: RunStartRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """The client calls this before spawning an automation run. It is
    the authoritative 'may I run, and for how many applications?' check;
    the client caps its batch at min(its local setting, remaining)."""
    _require_supported_client(request, db)
    sub, limits = license_service.require_operational(db, user)
    applied_today = quota_service.applications_today(db, user.id)
    remaining = max(limits["max_applications_per_day"] - applied_today, 0)
    if remaining <= 0:
        raise HTTPException(status_code=429, detail={"error": "daily_cap_reached", "remaining_today": 0})

    run = Run(user_id=user.id, keywords=body.keywords)
    db.add(run)
    db.commit()
    return {
        "run_id": run.id,
        "remaining_applications_today": remaining,
        "applied_today": applied_today,
        "limits": limits,
        "license": license_service.build_license(db, user),
    }


@router.post("/{run_id}/finish", status_code=204)
def finish_run(
    run_id: str,
    body: RunFinishRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    run = db.get(Run, run_id)
    if run is None or run.user_id != user.id:
        raise HTTPException(status_code=404, detail={"error": "run_not_found"})
    run.applied = body.applied
    run.skipped = body.skipped
    run.failed = body.failed
    run.finished_at = utcnow()
    run.status = "finished"
    db.commit()
