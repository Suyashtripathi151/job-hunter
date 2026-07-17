from __future__ import annotations

from pydantic import BaseModel, EmailStr, Field


class AdminUserCreate(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)
    full_name: str = ""
    role: str = "user"
    plan_id: int | None = None
    expires_at: str | None = None  # ISO datetime, null = never


class AdminUserPatch(BaseModel):
    full_name: str | None = None
    role: str | None = None
    is_active: bool | None = None
    notes: str | None = None


class PlanCreate(BaseModel):
    name: str
    description: str = ""
    max_applications_per_day: int = 50
    max_ai_requests_per_day: int = 200
    max_ai_requests_per_month: int = 3000
    features: dict = Field(default_factory=lambda: {"ai": True, "scheduler": True})
    is_active: bool = True


class PlanPatch(BaseModel):
    name: str | None = None
    description: str | None = None
    max_applications_per_day: int | None = None
    max_ai_requests_per_day: int | None = None
    max_ai_requests_per_month: int | None = None
    features: dict | None = None
    is_active: bool | None = None


class SubscriptionPatch(BaseModel):
    plan_id: int | None = None
    expires_at: str | None = None  # "" clears the expiry (never expires)
    is_active: bool | None = None
    override_max_apps_per_day: int | None = None
    override_max_ai_per_day: int | None = None
    override_max_ai_per_month: int | None = None
    override_features: dict | None = None
    clear_overrides: bool = False


class AIConfigUpdate(BaseModel):
    provider: str | None = None  # none | openai | claude | ollama
    openai_api_key: str | None = None  # blank/None keeps the existing key
    openai_model: str | None = None
    anthropic_api_key: str | None = None
    claude_model: str | None = None
    ollama_base_url: str | None = None
    ollama_model: str | None = None
    clear_openai_key: bool = False
    clear_anthropic_key: bool = False


class ClientConfigUpdate(BaseModel):
    min_client_version: str | None = None
    latest_client_version: str | None = None
    flags: dict | None = None
    message_of_the_day: str | None = None
