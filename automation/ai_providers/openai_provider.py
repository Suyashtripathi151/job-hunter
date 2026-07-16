"""OpenAI provider - requires an API key from the Settings tab."""

from __future__ import annotations

from automation.ai_providers.base import AIAnswer, AIProvider
from utils.logger import get_logger

logger = get_logger(__name__)

OPENAI_CHAT_URL = "https://api.openai.com/v1/chat/completions"


class OpenAIProvider(AIProvider):
    def __init__(self, api_key: str, model: str):
        self.api_key = api_key
        self.model = model or "gpt-4o-mini"

    async def answer(
        self, question: str, profile_context: str,
        options: list[str] | None = None, positivity: str = "balanced",
    ) -> AIAnswer:
        if not self.api_key:
            logger.warning("OpenAI provider selected but no API key configured")
            return AIAnswer(value=None)

        prompt = self.build_prompt(question, profile_context, options, positivity)
        payload = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0,
            "max_tokens": 200,
            "response_format": {"type": "json_object"},
        }
        headers = {"Content-Type": "application/json", "Authorization": f"Bearer {self.api_key}"}
        result = await self._post_json_async(OPENAI_CHAT_URL, payload, headers)
        if not result:
            return AIAnswer(value=None)
        try:
            text = result["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            logger.warning("Unexpected OpenAI response shape: %s", result)
            return AIAnswer(value=None)
        return self.parse_response(text)
