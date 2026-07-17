"""Backend-proxied AI question answering.

Replaces the local AI providers (which moved to the server): the client
sends (question, profile_context, options, positivity) to
POST /api/v1/ai/answer and gets back {value, confidence, reasoning}.
The server owns provider keys, prompt assembly, per-user answer memory,
and AI usage metering.

Degradation mirrors the old never-raise provider contract:
  - AI quota exhausted -> value=None from then on (manual flow takes over)
  - 3 consecutive network failures -> stop trying AI for this run
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from api.client import ApiClient
from api.errors import ApiError, ApiQuotaError, ApiUnreachable
from api.outbox import Outbox
from utils.logger import get_logger

logger = get_logger(__name__)

MAX_CONSECUTIVE_FAILURES = 3


@dataclass
class AIAnswer:
    """Same shape the local providers used to return - the
    QuestionHandler contract is unchanged."""
    value: str | None
    confidence: float = 0.0
    reasoning: str = ""


class BackendAnswerService:
    def __init__(self, api: ApiClient, run_id: str | None = None, on_activity=None):
        self.api = api
        self.run_id = run_id
        self._outbox = Outbox(api)
        self._consecutive_failures = 0
        self.quota_exhausted = False
        self._on_activity = on_activity

    @property
    def available(self) -> bool:
        return not self.quota_exhausted and self._consecutive_failures < MAX_CONSECUTIVE_FAILURES

    async def answer(
        self, question: str, profile_context: str,
        options: list[str] | None = None, positivity: str = "balanced",
    ) -> AIAnswer:
        if not self.available:
            return AIAnswer(value=None)
        payload = {
            "question": question,
            "question_key": question,
            "options": options,
            "input_type": "text",
            "positivity": positivity,
            "profile_context": profile_context,
            "run_id": self.run_id,
        }
        try:
            result = await asyncio.to_thread(self.api.ai_answer, payload)
        except ApiQuotaError as exc:
            self.quota_exhausted = True
            logger.warning("AI quota exhausted (%s); remaining questions go to manual", exc.code)
            self._activity("AI quota exhausted - unknown questions will be asked to you directly")
            return AIAnswer(value=None)
        except ApiUnreachable:
            self._consecutive_failures += 1
            if not self.available:
                logger.warning("Server unreachable %s times; disabling AI for this run",
                               self._consecutive_failures)
                self._activity("Server unreachable - AI answering disabled for this run")
            return AIAnswer(value=None)
        except ApiError as exc:
            logger.warning("AI answer request failed: %s", exc)
            return AIAnswer(value=None)

        self._consecutive_failures = 0
        remaining = (result.get("remaining") or {}).get("ai_day")
        if remaining is not None and remaining <= 5 and result.get("source") == "ai":
            self._activity(f"AI answers remaining today: {remaining}")
        return AIAnswer(
            value=result.get("value"),
            confidence=float(result.get("confidence") or 0.0),
            reasoning=result.get("reasoning") or "",
        )

    async def warmup(self) -> None:
        return None

    async def save_manual_answer(self, question_key: str, answer_value: str,
                                 options: list[str] | None = None) -> None:
        """Pushes a manual answer into the server's answer memory;
        queues it in the outbox when offline."""
        def _push() -> None:
            try:
                self.api.put_answer(question_key, answer_value, options)
            except ApiUnreachable:
                self._outbox.enqueue("PUT", "/answers", {
                    "question_key": question_key, "answer_value": answer_value,
                    "source": "manual", "options_snapshot": options,
                })
            except ApiError as exc:
                logger.warning("Could not save manual answer to server: %s", exc)

        await asyncio.to_thread(_push)

    def _activity(self, message: str) -> None:
        if self._on_activity:
            try:
                self._on_activity(message)
            except Exception:
                pass
