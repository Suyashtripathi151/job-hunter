from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.v1.client_config import get_client_config_row
from app.core.deps import get_current_user, get_db
from app.db.models import ClientLogEntry, User
from app.schemas.runs import TelemetryLogsRequest

router = APIRouter(tags=["telemetry"])

MAX_BATCH = 500


@router.post("/telemetry/logs")
def upload_logs(body: TelemetryLogsRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    flags = get_client_config_row(db).flags or {}
    if not flags.get("telemetry_logs_enabled", False):
        return {"accepted": 0, "enabled": False}
    accepted = 0
    for entry in body.entries[:MAX_BATCH]:
        db.add(ClientLogEntry(
            user_id=user.id,
            level=entry.level[:16],
            logger_name=entry.logger[:128],
            message=entry.message[:4000],
        ))
        accepted += 1
    db.commit()
    return {"accepted": accepted, "enabled": True}
