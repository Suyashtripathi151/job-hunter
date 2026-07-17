from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, get_db
from app.db.models import User
from app.services import license_service

router = APIRouter(tags=["license"])


@router.get("/license")
def get_license(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return license_service.build_license(db, user)
