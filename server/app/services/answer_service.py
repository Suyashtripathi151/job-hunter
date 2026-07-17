"""Per-user answer memory (the server-authoritative screening-question
cache) and the question-key normalization wire contract."""

from __future__ import annotations

import re
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.timeutils import utcnow
from app.db.models import UserAnswer


def normalize(question_text: str) -> str:
    """WIRE-CONTRACT TWIN of normalize() in the desktop client's
    automation/question_handler.py. Both sides must produce identical
    keys for the same question or cache lookups silently miss - keep
    the two implementations byte-for-byte in sync (there are parity
    tests in both test suites)."""
    return re.sub(r"\s+", " ", question_text).strip().lower()


def get_answer(db: Session, user_id: int, question_key: str) -> UserAnswer | None:
    return db.execute(
        select(UserAnswer).where(UserAnswer.user_id == user_id, UserAnswer.question_key == question_key)
    ).scalar_one_or_none()


def upsert_answer(
    db: Session,
    user_id: int,
    question_key: str,
    answer_value: str,
    source: str,
    options_snapshot: list | None = None,
    overwrite: bool = True,
) -> UserAnswer | None:
    """Caller commits. Returns the row, or None when overwrite=False
    and an answer already existed (bulk import must never clobber)."""
    existing = get_answer(db, user_id, question_key)
    if existing is not None:
        if not overwrite:
            return None
        existing.answer_value = answer_value
        existing.source = source
        if options_snapshot is not None:
            existing.options_snapshot = options_snapshot
        existing.updated_at = utcnow()
        return existing
    row = UserAnswer(
        user_id=user_id,
        question_key=question_key,
        answer_value=answer_value,
        source=source,
        options_snapshot=options_snapshot,
    )
    db.add(row)
    return row


def delete_answer(db: Session, user_id: int, question_key: str) -> bool:
    row = get_answer(db, user_id, question_key)
    if row is None:
        return False
    db.delete(row)
    return True


def list_since(db: Session, user_id: int, since: datetime | None) -> list[UserAnswer]:
    stmt = select(UserAnswer).where(UserAnswer.user_id == user_id)
    if since is not None:
        stmt = stmt.where(UserAnswer.updated_at > since)
    return list(db.execute(stmt.order_by(UserAnswer.updated_at)).scalars())


def bulk_import(db: Session, user_id: int, items: list[dict]) -> int:
    """One-time import of a client's legacy local question_answers
    table. Additive only - existing server answers always win."""
    imported = 0
    for item in items:
        key = normalize(item.get("question_key", ""))
        value = (item.get("answer_value") or "").strip()
        if not key or not value:
            continue
        if upsert_answer(db, user_id, key, value, source="imported", overwrite=False) is not None:
            imported += 1
    return imported
