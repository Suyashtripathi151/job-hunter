from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from sqlalchemy.orm import Session

from app.ai.providers.base import AIProvider
from app.core.deps import get_current_user, get_db
from app.core.rate_limit import AI_LIMIT, limiter
from app.db.models import User
from app.schemas.ai import AIAnswerRequest
from app.services import ai_config_service, ai_service, license_service

router = APIRouter(tags=["ai"])


def get_ai_provider(db: Session = Depends(get_db)) -> AIProvider | None:
    """Dependency so tests can override the provider with a fake. The
    real provider comes from the admin-configured AI settings (DB row),
    falling back to the .env AI_* values before any admin edit."""
    return ai_config_service.build_provider(db)


@router.post("/ai/answer")
@limiter.limit(AI_LIMIT)
async def ai_answer(
    request: Request,
    body: AIAnswerRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    provider: AIProvider | None = Depends(get_ai_provider),
):
    sub, limits = license_service.require_operational(db, user)
    if not license_service.effective_features(sub).get("ai", True):
        raise HTTPException(status_code=403, detail={"error": "feature_disabled", "feature": "ai"})
    return await ai_service.answer_question(
        db,
        user,
        limits,
        provider,
        question=body.question,
        question_key=body.question_key,
        options=body.options,
        input_type=body.input_type,
        positivity=body.positivity,
        profile_context=body.profile_context,
        run_id=body.run_id,
    )
