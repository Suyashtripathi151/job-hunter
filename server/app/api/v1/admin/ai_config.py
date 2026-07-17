from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.deps import get_db, require_admin
from app.db.models import User
from app.schemas.admin import AIConfigUpdate
from app.services import ai_config_service, audit_service

router = APIRouter(prefix="/ai-config", tags=["admin"])


@router.get("")
def get_ai_config(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Provider selection + models + whether each API key is set. Never
    returns the raw keys."""
    return ai_config_service.public_config(db)


@router.put("")
def update_ai_config(body: AIConfigUpdate, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    if body.provider is not None and body.provider not in ai_config_service.PROVIDERS:
        raise HTTPException(status_code=422, detail={"error": "invalid_provider"})
    ai_config_service.update_config(db, body.model_dump())
    # Audit without leaking key material.
    detail = {k: v for k, v in body.model_dump().items() if "api_key" not in k}
    detail["openai_key_changed"] = bool(body.openai_api_key) or body.clear_openai_key
    detail["anthropic_key_changed"] = bool(body.anthropic_api_key) or body.clear_anthropic_key
    audit_service.record(db, admin.id, "ai_config.update", "ai_config", 1, detail)
    db.commit()
    return ai_config_service.public_config(db)


@router.post("/test")
async def test_ai_config(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Runs a sample question through the currently-saved provider so the
    admin can confirm the key/model actually work before relying on it."""
    provider = ai_config_service.build_provider(db)
    if provider is None:
        return {"ok": False, "provider": "none", "error": "AI is disabled (provider = none)."}
    result = await provider.answer(
        "Are you willing to relocate for this role?",
        "Total experience: 5 years\nCurrent city: Bengaluru",
        options=["Yes", "No"],
        positivity="balanced",
    )
    ok = result.value is not None
    return {
        "ok": ok,
        "provider": provider.name,
        "model": provider.model,
        "sample_answer": result.value,
        "confidence": result.confidence,
        "error": None if ok else "Provider returned no answer - check the API key, model name, and network.",
    }
