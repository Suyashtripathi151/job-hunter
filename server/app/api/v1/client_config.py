from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, get_db
from app.db.models import ClientConfig, User

router = APIRouter(tags=["client-config"])


def get_client_config_row(db: Session) -> ClientConfig:
    row = db.get(ClientConfig, 1)
    if row is None:
        row = ClientConfig(id=1)
        db.add(row)
        db.commit()
    return row


@router.get("/client-config")
def client_config(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    row = get_client_config_row(db)
    return {
        "min_client_version": row.min_client_version,
        "latest_client_version": row.latest_client_version,
        "flags": row.flags or {},
        "message_of_the_day": row.message_of_the_day,
    }
