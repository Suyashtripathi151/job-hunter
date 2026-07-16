"""Local Ollama provider - no API key required."""

from __future__ import annotations

from automation.ai_providers.base import AIAnswer, AIProvider
from utils.logger import get_logger

logger = get_logger(__name__)


# Local models need far more headroom than cloud APIs: the first request
# after Ollama starts (or after its idle unload) has to load the whole
# model into GPU/CPU memory before generating - observed live to exceed
# the default 20s cloud timeout on a GTX 1650, making every request
# "time out" even though Ollama was working fine.
OLLAMA_TIMEOUT_SECONDS = 180
# Keep the model loaded between questions so only the first question of
# a run pays the load cost (Ollama's default unloads after 5 minutes,
# which is shorter than typical gaps between jobs with unknown questions).
OLLAMA_KEEP_ALIVE = "30m"


class OllamaProvider(AIProvider):
    def __init__(self, base_url: str, model: str):
        self.base_url = (base_url or "http://localhost:11434").rstrip("/")
        self.model = model or "llama3"

    async def warmup(self) -> None:
        """Loads the model into GPU/CPU memory ahead of time (measured
        ~2 minutes cold on modest hardware). Fired as a background task
        at automation start, so the model is typically ready long before
        the first unrecognized question needs it."""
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
            # Ask Ollama to constrain output to JSON where the model
            # supports it - makes confidence/reasoning parsing reliable.
            "format": "json",
        }
        result = await self._post_json_async(
            f"{self.base_url}/api/generate", payload, {"Content-Type": "application/json"},
            timeout_seconds=OLLAMA_TIMEOUT_SECONDS,
        )
        if not result:
            return AIAnswer(value=None)
        return self.parse_response(result.get("response"))
