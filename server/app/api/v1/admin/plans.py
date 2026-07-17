from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.deps import get_db, require_admin
from app.db.models import Subscription, SubscriptionPlan, User
from app.schemas.admin import PlanCreate, PlanPatch
from app.services import audit_service

router = APIRouter(prefix="/plans", tags=["admin"])


def _plan_row(db: Session, plan: SubscriptionPlan) -> dict:
    user_count = db.execute(
        select(func.count()).select_from(Subscription).where(Subscription.plan_id == plan.id)
    ).scalar_one()
    return {
        "id": plan.id,
        "name": plan.name,
        "description": plan.description,
        "max_applications_per_day": plan.max_applications_per_day,
        "max_ai_requests_per_day": plan.max_ai_requests_per_day,
        "max_ai_requests_per_month": plan.max_ai_requests_per_month,
        "features": plan.features or {},
        "is_active": plan.is_active,
        "user_count": user_count,
    }


@router.get("")
def list_plans(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    plans = db.execute(select(SubscriptionPlan).order_by(SubscriptionPlan.id)).scalars().all()
    return {"plans": [_plan_row(db, p) for p in plans]}


@router.post("", status_code=201)
def create_plan(body: PlanCreate, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    if db.execute(select(SubscriptionPlan).where(SubscriptionPlan.name == body.name)).scalar_one_or_none():
        raise HTTPException(status_code=409, detail={"error": "plan_name_exists"})
    plan = SubscriptionPlan(**body.model_dump())
    db.add(plan)
    db.flush()
    audit_service.record(db, admin.id, "plan.create", "plan", plan.id, {"name": plan.name})
    db.commit()
    return _plan_row(db, plan)


@router.get("/{plan_id}")
def get_plan(plan_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    plan = db.get(SubscriptionPlan, plan_id)
    if plan is None:
        raise HTTPException(status_code=404, detail={"error": "plan_not_found"})
    return _plan_row(db, plan)


@router.patch("/{plan_id}")
def patch_plan(plan_id: int, body: PlanPatch, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    plan = db.get(SubscriptionPlan, plan_id)
    if plan is None:
        raise HTTPException(status_code=404, detail={"error": "plan_not_found"})
    changes = body.model_dump(exclude_none=True)
    for field, value in changes.items():
        setattr(plan, field, value)
    audit_service.record(db, admin.id, "plan.update", "plan", plan.id, changes)
    db.commit()
    return _plan_row(db, plan)
