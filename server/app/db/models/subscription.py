from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.timeutils import utcnow
from app.db.base import Base

DEFAULT_FEATURES = {"ai": True, "scheduler": True}


class SubscriptionPlan(Base):
    __tablename__ = "subscription_plans"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True)
    description: Mapped[str] = mapped_column(Text, default="")
    max_applications_per_day: Mapped[int] = mapped_column(Integer, default=50)
    max_ai_requests_per_day: Mapped[int] = mapped_column(Integer, default=200)
    max_ai_requests_per_month: Mapped[int] = mapped_column(Integer, default=3000)
    features: Mapped[dict] = mapped_column(JSON, default=lambda: dict(DEFAULT_FEATURES))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Subscription(Base):
    """One current subscription per user. Effective limit for any value
    is the nullable per-user override when set, else the plan default -
    admins can bump a single user without cloning a plan."""

    __tablename__ = "subscriptions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), unique=True, index=True)
    plan_id: Mapped[int] = mapped_column(Integer, ForeignKey("subscription_plans.id"))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    override_max_apps_per_day: Mapped[int | None] = mapped_column(Integer, nullable=True)
    override_max_ai_per_day: Mapped[int | None] = mapped_column(Integer, nullable=True)
    override_max_ai_per_month: Mapped[int | None] = mapped_column(Integer, nullable=True)
    override_features: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    plan: Mapped[SubscriptionPlan] = relationship(lazy="joined")
