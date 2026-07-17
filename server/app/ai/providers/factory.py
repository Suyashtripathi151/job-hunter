"""Builds the configured AIProvider from server settings (env vars).

Returns None for AI_PROVIDER=none - /ai/answer then responds with
value=null and clients fall through to their manual-answer flow.
"""

from __future__ import annotations

from app.ai.providers.base import AIProvider
from app.ai.providers.claude_provider import ClaudeProvider
from app.ai.providers.ollama_provider import OllamaProvider
from app.ai.providers.openai_provider import OpenAIProvider
from app.core.config import Settings


def build_ai_provider(settings: Settings) -> AIProvider | None:
    if settings.ai_provider == "ollama":
        return OllamaProvider(settings.ollama_base_url, settings.ollama_model)
    if settings.ai_provider == "openai":
        return OpenAIProvider(settings.openai_api_key, settings.openai_model)
    if settings.ai_provider == "claude":
        return ClaudeProvider(settings.anthropic_api_key, settings.claude_model)
    return None
