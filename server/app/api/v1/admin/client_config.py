from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.v1.client_config import get_client_config_row
from app.core.deps import get_db, require_admin
from app.db.models import User
from app.schemas.admin import ClientConfigUpdate
from app.services import audit_service

router = APIRouter(prefix="/client-config", tags=["admin"])


def _row(row) -> dict:
    return {
        "min_client_version": row.min_client_version,
        "latest_client_version": row.latest_client_version,
        "flags": row.flags or {},
        "message_of_the_day": row.message_of_the_day,
    }


@router.get("")
def get_config(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    return _row(get_client_config_row(db))


@router.put("")
def update_config(body: ClientConfigUpdate, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    row = get_client_config_row(db)
    changes = body.model_dump(exclude_none=True)
    for field, value in changes.items():
        setattr(row, field if field != "flags" else "flags", value)
    audit_service.record(db, admin.id, "client_config.update", "client_config", 1, changes)
    db.commit()
    return _row(row)
