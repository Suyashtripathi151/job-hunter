"""The /ai/answer pipeline: license -> quota -> cache -> provider ->
meter/log -> (maybe) save to answer memory.

Cache hits are free (not metered) - that is the whole point of the
server-side answer cache: a question a user has answered before never
costs another AI call.
"""

from __future__ import annotations

import time

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.ai.providers.base import AIAnswer, AIProvider
from app.db.models import AIRequestLog, User
from app.services import answer_service, quota_service

# Auto-save an AI answer to the user's answer memory only when the
# model's self-reported confidence meets the threshold for the chosen
# positivity level. PARITY NOTE: identical values live in the desktop
# client's automation/question_handler.py (_CONFIDENCE_THRESHOLD),
# where they gate auto-use vs. manual handoff.
CONFIDENCE_THRESHOLD = {"conservative": 0.75, "balanced": 0.6, "aggressive": 0.5}


async def answer_question(
    db: Session,
    user: User,
    limits: dict,
    provider: AIProvider | None,
    *,
    question: str,
    question_key: str,
    options: list[str] | None,
    input_type: str,
    positivity: str,
    profile_context: str,
    run_id: str | None,
) -> dict:
    key = answer_service.normalize(question_key or question)

    def _remaining() -> dict:
        return {
            "ai_day": max(limits["max_ai_requests_per_day"] - quota_service.ai_today(db, user.id), 0),
            "ai_month": max(limits["max_ai_requests_per_month"] - quota_service.ai_month(db, user.id), 0),
        }

    # 1. Cache - free, unmetered.
    cached = answer_service.get_answer(db, user.id, key)
    if cached is not None:
        db.add(AIRequestLog(
            user_id=user.id, question=question, options=options, input_type=input_type,
            positivity=positivity, cache_hit=True, answer_value=cached.answer_value,
            confidence=1.0, profile_context_chars=len(profile_context), run_id=run_id,
        ))
        db.commit()
        return {
            "value": cached.answer_value,
            "confidence": 1.0,
            "reasoning": "Previously answered (server answer memory).",
            "source": "cache",
            "remaining": _remaining(),
        }

    # 2. No provider configured: respond like a declined answer so the
    # client falls through to its manual dialog (never-raise contract).
    if provider is None:
        db.add(AIRequestLog(
            user_id=user.id, question=question, options=options, input_type=input_type,
            positivity=positivity, cache_hit=False, answer_value=None,
            profile_context_chars=len(profile_context), error="no_provider_configured", run_id=run_id,
        ))
        db.commit()
        return {"value": None, "confidence": 0.0, "reasoning": "", "source": "ai", "remaining": _remaining()}

    # 3. Meter the attempt BEFORE the provider call so parallel requests
    # can't sail past the cap; refund on network-level failure.
    allowed, scope = quota_service.try_increment_ai(
        db, user.id, limits["max_ai_requests_per_day"], limits["max_ai_requests_per_month"]
    )
    if not allowed:
        db.commit()
        raise HTTPException(status_code=429, detail={"error": "ai_quota_exceeded", "scope": scope})
    db.commit()

    started = time.monotonic()
    try:
        result: AIAnswer = await provider.answer(question, profile_context, options, positivity)
        error = None
    except Exception as exc:  # providers promise never to raise; belt and braces
        result = AIAnswer(value=None)
        error = str(exc)[:255]
        quota_service.refund_ai(db, user.id)
    latency_ms = int((time.monotonic() - started) * 1000)

    # 4. Server-authoritative save of confident answers.
    threshold = CONFIDENCE_THRESHOLD.get(positivity, 0.6)
    if result.value and result.confidence >= threshold:
        answer_service.upsert_answer(db, user.id, key, result.value, source="ai", options_snapshot=options)

    db.add(AIRequestLog(
        user_id=user.id, question=question, options=options, input_type=input_type,
        positivity=positivity, provider=provider.name, model=provider.model, cache_hit=False,
        answer_value=result.value, confidence=result.confidence, latency_ms=latency_ms,
        profile_context_chars=len(profile_context), error=error, run_id=run_id,
    ))
    db.commit()

    return {
        "value": result.value,
        "confidence": result.confidence,
        "reasoning": result.reasoning,
        "source": "ai",
        "remaining": _remaining(),
    }
