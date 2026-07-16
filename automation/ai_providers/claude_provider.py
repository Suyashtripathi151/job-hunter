"""Anthropic Claude provider - requires an API key from the Settings tab."""

from __future__ import annotations

from automation.ai_providers.base import AIAnswer, AIProvider
from utils.logger import get_logger

logger = get_logger(__name__)

CLAUDE_MESSAGES_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VERSION = "2023-06-01"


class ClaudeProvider(AIProvider):
    def __init__(self, api_key: str, model: str):
        self.api_key = api_key
        self.model = model or "claude-sonnet-5"

    async def answer(
        self, question: str, profile_context: str,
        options: list[str] | None = None, positivity: str = "balanced",
    ) -> AIAnswer:
        if not self.api_key:
            logger.warning("Claude provider selected but no API key configured")
            return AIAnswer(value=None)

        prompt = self.build_prompt(question, profile_context, options, positivity)
        payload = {
            "model": self.model,
            "max_tokens": 200,
            "messages": [{"role": "user", "content": prompt}],
        }
        headers = {
            "Content-Type": "application/json",
            "x-api-key": self.api_key,
            "anthropic-version": ANTHROPIC_VERSION,
        }
        result = await self._post_json_async(CLAUDE_MESSAGES_URL, payload, headers)
        if not result:
            return AIAnswer(value=None)
        try:
            text = result["content"][0]["text"]
        except (KeyError, IndexError, TypeError):
            logger.warning("Unexpected Claude response shape: %s", result)
            return AIAnswer(value=None)
        return self.parse_response(text)
