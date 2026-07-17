from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, get_db
from app.core.timeutils import as_utc
from app.db.models import User
from app.schemas.ai import AnswerDeleteRequest, AnswerUpsertRequest, BulkAnswerRequest
from app.services import answer_service

router = APIRouter(prefix="/answers", tags=["answers"])


def _row(a) -> dict:
    return {
        "question_key": a.question_key,
        "answer_value": a.answer_value,
        "source": a.source,
        "updated_at": as_utc(a.updated_at).isoformat(),
    }


@router.get("")
def list_answers(
    since: str | None = Query(default=None, description="ISO datetime; only answers updated after this"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    since_dt = None
    if since:
        try:
            since_dt = datetime.fromisoformat(since)
        except ValueError:
            raise HTTPException(status_code=422, detail={"error": "invalid_since"})
    rows = answer_service.list_since(db, user.id, since_dt)
    return {"answers": [_row(a) for a in rows]}


@router.put("")
def upsert_answer(body: AnswerUpsertRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    key = answer_service.normalize(body.question_key)
    if not key or not body.answer_value.strip():
        raise HTTPException(status_code=422, detail={"error": "empty_answer"})
    source = body.source if body.source in ("manual", "ai", "imported") else "manual"
    row = answer_service.upsert_answer(
        db, user.id, key, body.answer_value.strip(), source=source, options_snapshot=body.options_snapshot
    )
    db.commit()
    return _row(row)


@router.post("/delete", status_code=204)
def delete_answer(body: AnswerDeleteRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    answer_service.delete_answer(db, user.id, answer_service.normalize(body.question_key))
    db.commit()


@router.post("/bulk")
def bulk_import(body: BulkAnswerRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    imported = answer_service.bulk_import(db, user.id, [item.model_dump() for item in body.answers])
    db.commit()
    return {"imported": imported, "received": len(body.answers)}
