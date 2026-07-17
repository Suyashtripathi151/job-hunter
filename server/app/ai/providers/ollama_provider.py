"""Local Ollama provider - the model runs on/next to this server."""

from __future__ import annotations

import logging

from app.ai.providers.base import AIAnswer, AIProvider

logger = logging.getLogger(__name__)


# Local models need far more headroom than cloud APIs: the first request
# after Ollama starts (or after its idle unload) has to load the whole
# model into GPU/CPU memory before generating.
OLLAMA_TIMEOUT_SECONDS = 180
# Keep the model loaded between questions so only the first question of
# a burst pays the load cost.
OLLAMA_KEEP_ALIVE = "30m"


class OllamaProvider(AIProvider):
    name = "ollama"

    def __init__(self, base_url: str, model: str):
        self.base_url = (base_url or "http://localhost:11434").rstrip("/")
        self.model = model or "llama3"

    async def warmup(self) -> None:
        payload = {
            "model": self.model,
            "prompt": "OK",
            "stream": False,
            "keep_alive": OLLAMA_KEEP_ALIVE,
            "options": {"num_predict": 1},
        }
        await self._post_json_async(
            f"{self.base_url}/api/generate", payload, {"Content-Type": "application/json"},
            timeout_seconds=OLLAMA_TIMEOUT_SECONDS,
        )
        logger.info("Ollama model '%s' warmed up and ready", self.model)

    async def answer(
        self, question: str, profile_context: str,
        options: list[str] | None = None, positivity: str = "balanced",
    ) -> AIAnswer:
        prompt = self.build_prompt(question, profile_context, options, positivity)
        payload = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
            "keep_alive": OLLAMA_KEEP_ALIVE,
            "format": "json",
        }
        result = await self._post_json_async(
            f"{self.base_url}/api/generate", payload, {"Content-Type": "application/json"},
            timeout_seconds=OLLAMA_TIMEOUT_SECONDS,
        )
        if not result:
            return AIAnswer(value=None)
        return self.parse_response(result.get("response"))
