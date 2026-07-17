"""Server-wide AI provider configuration, editable from the admin panel.

Resolution order for the effective provider:
  1. The AIProviderConfig DB row, if it exists (set via the admin UI).
  2. Otherwise the .env AI_* values (the initial defaults).

Once an admin saves the config, the DB row is authoritative. API keys
live only here on the server and are never returned to any client - the
admin GET reports only whether each key is set.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.ai.providers.base import AIProvider
from app.ai.providers.claude_provider import ClaudeProvider
from app.ai.providers.ollama_provider import OllamaProvider
from app.ai.providers.openai_provider import OpenAIProvider
from app.core.config import settings
from app.db.models import AIProviderConfig

PROVIDERS = ["none", "openai", "claude", "ollama"]


def get_row(db: Session) -> AIProviderConfig | None:
    return db.get(AIProviderConfig, 1)


def _resolved(db: Session) -> dict:
    """The concrete values to build a provider from - DB row if present,
    else env. Includes raw keys (internal use only; never serialized to
    a response)."""
    row = get_row(db)
    if row is not None:
        return {
            "source": "database",
            "provider": row.provider,
            "openai_api_key": row.openai_api_key,
            "openai_model": row.openai_model,
            "anthropic_api_key": row.anthropic_api_key,
            "claude_model": row.claude_model,
            "ollama_base_url": row.ollama_base_url,
            "ollama_model": row.ollama_model,
        }
    return {
        "source": "env",
        "provider": settings.ai_provider,
        "openai_api_key": settings.openai_api_key,
        "openai_model": settings.openai_model,
        "anthropic_api_key": settings.anthropic_api_key,
        "claude_model": settings.claude_model,
        "ollama_base_url": settings.ollama_base_url,
        "ollama_model": settings.ollama_model,
    }


def public_config(db: Session) -> dict:
    """Admin-safe view: provider + models + base url, plus booleans for
    whether each key is set. Never exposes the raw keys."""
    c = _resolved(db)
    return {
        "source": c["source"],
        "provider": c["provider"],
        "openai_model": c["openai_model"],
        "claude_model": c["claude_model"],
        "ollama_base_url": c["ollama_base_url"],
        "ollama_model": c["ollama_model"],
        "openai_key_set": bool(c["openai_api_key"]),
        "anthropic_key_set": bool(c["anthropic_api_key"]),
        "available_providers": PROVIDERS,
    }


def build_provider(db: Session) -> AIProvider | None:
    c = _resolved(db)
    provider = c["provider"]
    if provider == "openai":
        return OpenAIProvider(c["openai_api_key"], c["openai_model"])
    if provider == "claude":
        return ClaudeProvider(c["anthropic_api_key"], c["claude_model"])
    if provider == "ollama":
        return OllamaProvider(c["ollama_base_url"], c["ollama_model"])
    return None


def update_config(db: Session, patch: dict) -> AIProviderConfig:
    """Upsert the singleton. Keys are only overwritten when a non-empty
    value is supplied (blank = keep the existing key); explicit clear
    flags wipe them. Caller commits."""
    row = get_row(db)
    if row is None:
        # Seed from env so unspecified fields keep sensible defaults.
        row = AIProviderConfig(
            provider=settings.ai_provider,
            openai_api_key=settings.openai_api_key,
            openai_model=settings.openai_model,
            anthropic_api_key=settings.anthropic_api_key,
            claude_model=settings.claude_model,
            ollama_base_url=settings.ollama_base_url,
            ollama_model=settings.ollama_model,
        )
        db.add(row)

    if patch.get("provider") is not None:
        row.provider = patch["provider"]
    for field in ("openai_model", "claude_model", "ollama_base_url", "ollama_model"):
        if patch.get(field) is not None:
            setattr(row, field, patch[field])

    # Keys: set only when a non-empty value is given; clear on request.
    if patch.get("clear_openai_key"):
        row.openai_api_key = ""
    elif patch.get("openai_api_key"):
        row.openai_api_key = patch["openai_api_key"].strip()
    if patch.get("clear_anthropic_key"):
        row.anthropic_api_key = ""
    elif patch.get("anthropic_api_key"):
        row.anthropic_api_key = patch["anthropic_api_key"].strip()

    db.flush()
    return row
