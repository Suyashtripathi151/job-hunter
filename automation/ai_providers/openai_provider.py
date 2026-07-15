"""OpenAI provider - requires an API key from the Settings tab."""

from __future__ import annotations

from automation.ai_providers.base import AIProvider
from utils.logger import get_logger

logger = get_logger(__name__)

OPENAI_CHAT_URL = "https://api.openai.com/v1/chat/completions"


class OpenAIProvider(AIProvider):
    def __init__(self, api_key: str, model: str):
        self.api_key = api_key
        self.model = model or "gpt-4o-mini"

    async def answer(self, question: str, profile_context: str, options: list[str] | None = None) -> str | None:
        if not self.api_key:
            logger.warning("OpenAI provider selected but no API key configured")
            return None

        prompt = self.build_prompt(question, profile_context, options)
        payload = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0,
            "max_tokens": 100,
        }
        headers = {"Content-Type": "application/json", "Authorization": f"Bearer {self.api_key}"}
        result = await self._post_json_async(OPENAI_CHAT_URL, payload, headers)
        if not result:
            return None
        try:
            text = result["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            logger.warning("Unexpected OpenAI response shape: %s", result)
            return None
        return self.clean_response(text)
