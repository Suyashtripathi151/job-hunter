from __future__ import annotations

from sqlalchemy.orm import Session

from app.db.models import AuditLog


def record(
    db: Session,
    admin_user_id: int,
    action: str,
    target_type: str = "",
    target_id: str | int = "",
    detail: dict | None = None,
) -> None:
    """Called by every admin mutation. Caller commits."""
    db.add(
        AuditLog(
            admin_user_id=admin_user_id,
            action=action,
            target_type=target_type,
            target_id=str(target_id),
            detail=detail,
        )
    )
