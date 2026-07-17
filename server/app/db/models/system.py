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


class AIProviderConfig(Base):
    """Singleton (id=1). Server-wide AI provider selection + credentials,
    editable from the admin panel. Once a row exists it is authoritative
    and OVERRIDES the .env AI_* values (which then only seed the initial
    form). API keys are stored here (server-side, admin-only) and are
    NEVER returned to any client - the GET endpoint reports only whether
    each key is set."""

    __tablename__ = "ai_provider_config"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    provider: Mapped[str] = mapped_column(String(16), default="none")  # none | openai | claude | ollama
    openai_api_key: Mapped[str] = mapped_column(Text, default="")
    openai_model: Mapped[str] = mapped_column(String(64), default="gpt-4o-mini")
    anthropic_api_key: Mapped[str] = mapped_column(Text, default="")
    claude_model: Mapped[str] = mapped_column(String(64), default="claude-sonnet-5")
    ollama_base_url: Mapped[str] = mapped_column(String(255), default="http://localhost:11434")
    ollama_model: Mapped[str] = mapped_column(String(64), default="llama3")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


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
