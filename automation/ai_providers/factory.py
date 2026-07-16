"""Builds the configured AIProvider instance from AISettings, or None
for "No AI" mode (in which case QuestionHandler never consults an AI at
all - behavior is identical to before this feature existed)."""

from __future__ import annotations

from automation.ai_providers.base import AIProvider
from automation.ai_providers.claude_provider import ClaudeProvider
from automation.ai_providers.ollama_provider import OllamaProvider
from automation.ai_providers.openai_provider import OpenAIProvider
from models.ai_settings import AISettings


def build_ai_provider(settings: AISettings) -> AIProvider | None:
    if settings.provider == "ollama":
        return OllamaProvider(settings.ollama_base_url, settings.ollama_model)
    if settings.provider == "openai":
        return OpenAIProvider(settings.api_key, settings.openai_model)
    if settings.provider == "claude":
        return ClaudeProvider(settings.api_key, settings.claude_model)
    return None
