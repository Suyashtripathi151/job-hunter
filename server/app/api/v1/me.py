from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, get_db
from app.core.security import hash_password, verify_password
from app.db.models import User
from app.schemas.auth import PasswordChangeRequest
from app.services import license_service, quota_service

router = APIRouter(tags=["me"])


@router.get("/me")
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return {
        "user": {"id": user.id, "email": user.email, "full_name": user.full_name, "role": user.role},
        "license": license_service.build_license(db, user),
        "usage": {
            "applications_today": quota_service.applications_today(db, user.id),
            "ai_today": quota_service.ai_today(db, user.id),
            "ai_month": quota_service.ai_month(db, user.id),
        },
    }


@router.put("/me/password", status_code=204)
def change_password(
    body: PasswordChangeRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(status_code=403, detail={"error": "bad_credentials"})
    user.password_hash = hash_password(body.new_password)
    db.commit()
