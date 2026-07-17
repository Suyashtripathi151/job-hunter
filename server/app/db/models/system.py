from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.timeutils import utcnow
from app.db.base import Base

# Client-behavior knobs tunable from the admin panel without shipping a
# new client build. The client fetches these from GET /client-config.
DEFAULT_CLIENT_FLAGS = {
    "offline_grace_hours": 72,
    "max_unreported_applications": 3,
    "outbox_give_up_minutes": 10,
    "telemetry_logs_enabled": False,
}


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    admin_user_id: Mapped[int] = mapped_column(Integer, index=True)
    action: Mapped[str] = mapped_column(String(64))
    target_type: Mapped[str] = mapped_column(String(32), default="")
    target_id: Mapped[str] = mapped_column(String(64), default="")
    detail: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class ClientConfig(Base):
    """Singleton row (id=1)."""

    __tablename__ = "client_config"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    min_client_version: Mapped[str] = mapped_column(String(32), default="0.0.0")
    latest_client_version: Mapped[str] = mapped_column(String(32), default="0.0.0")
    flags: Mapped[dict] = mapped_column(JSON, default=lambda: dict(DEFAULT_CLIENT_FLAGS))
    message_of_the_day: Mapped[str] = mapped_column(Text, default="")


class ClientLogEntry(Base):
    """Optional client telemetry (POST /telemetry/logs), gated by the
    telemetry_logs_enabled client flag."""

    __tablename__ = "client_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, index=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    level: Mapped[str] = mapped_column(String(16), default="INFO")
    logger_name: Mapped[str] = mapped_column(String(128), default="")
    message: Mapped[str] = mapped_column(Text, default="")
