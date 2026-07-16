"""
Shared interface + HTTP helper for AI-backed screening-question
answering. Every provider is a last-resort tier that runs *after*
profile rules and remembered answers, and *before* pausing for a
manual prompt - see automation/question_handler.py.

Deliberately dependency-free: uses the stdlib `urllib` (via
asyncio.to_thread so it doesn't block the event loop) instead of
requests/httpx, since this project already hit flaky package-index
access once (Playwright's own browser download) and a local screening-
question helper is not worth adding a dependency that might fail to
install on a similarly restricted network.
"""

from __future__ import annotations

import asyncio
import json
import re
import urllib.error
import urllib.request
from abc import ABC, abstractmethod
from dataclasses import dataclass

from automation.ai_prompt import build_answer_prompt
from utils.logger import get_logger

logger = get_logger(__name__)

REQUEST_TIMEOUT_SECONDS = 20


@dataclass
class AIAnswer:
    """Structured result of an AI answering attempt. `value` is None
    when the model declined/couldn't answer (UNKNOWN). `confidence` is
    the model's self-reported 0.0-1.0 certainty (best-effort - small
    local models are noisy, so it's a gate, not gospel). `reasoning` is
    a one-line justification surfaced in the manual dialog."""
    value: str | None
    confidence: float = 0.0
    reasoning: str = ""

class AIProvider(ABC):
    """Every provider must never raise - on any failure (network,
    auth, malformed response) it returns an AIAnswer with value=None so
    the caller (QuestionHandler) falls through to remembered answers /
    manual prompt instead of blocking or crashing the run."""

    @abstractmethod
    async def answer(
        self, question: str, profile_context: str,
        options: list[str] | None = None, positivity: str = "balanced",
    ) -> AIAnswer:
        raise NotImplementedError

    async def warmup(self) -> None:
        """Optional pre-loading hook, fired in the background at run
        start. No-op for cloud providers; local providers (Ollama)
        override it to load the model into memory so the first real
        question doesn't stall for the whole load time."""
        return None

    @staticmethod
    def build_prompt(
        question: str, profile_context: str,
        options: list[str] | None = None, positivity: str = "balanced",
    ) -> str:
        # The prompt (profile summary + positivity policy + JSON output
        # contract) is assembled in automation/ai_prompt.py, built
        # dynamically from configuration - see that module.
        return build_answer_prompt(question, profile_context, options, positivity)

    @staticmethod
    def parse_response(text: str | None) -> AIAnswer:
        """Parses the model's reply into an AIAnswer. Expects the JSON
        contract from ai_prompt (answer/confidence/reasoning) but
        degrades gracefully: if JSON can't be found, the whole cleaned
        reply is treated as the answer at low-ish confidence, so a small
        model that ignores the format still produces a usable result."""
        if not text:
            return AIAnswer(value=None)
        obj = _extract_json_object(text)
        if obj is not None:
            raw = obj.get("answer")
            value = None if raw is None else str(raw).strip()
            if not value or value.upper() == "UNKNOWN":
                return AIAnswer(value=None, confidence=_coerce_confidence(obj.get("confidence")),
                                reasoning=str(obj.get("reasoning") or "").strip())
            return AIAnswer(
                value=value.strip('"').strip(),
                confidence=_coerce_confidence(obj.get("confidence")),
                reasoning=str(obj.get("reasoning") or "").strip(),
            )
        # No JSON - fall back to treating the whole reply as the answer.
        cleaned = text.strip().strip("`").strip().strip('"').strip()
        if not cleaned or cleaned.upper() == "UNKNOWN":
            return AIAnswer(value=None)
        return AIAnswer(value=cleaned, confidence=0.4, reasoning="")

    @staticmethod
    def _post_json(url: str, payload: dict, headers: dict, timeout_seconds: float = REQUEST_TIMEOUT_SECONDS) -> dict | None:
        """Blocking JSON POST - always called via asyncio.to_thread.
        Returns the parsed response body, or None on any failure."""
        data = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(url, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
                body = response.read().decode("utf-8")
                return json.loads(body)
        except urllib.error.HTTPError as exc:
            try:
                detail = exc.read().decode("utf-8")[:300]
            except Exception:
                detail = ""
            logger.warning("AI provider request to %s failed: HTTP %s %s", url, exc.code, detail)
            return None
        except Exception as exc:
            logger.warning("AI provider request to %s failed: %s", url, exc)
            return None

    async def _post_json_async(
        self, url: str, payload: dict, headers: dict, timeout_seconds: float = REQUEST_TIMEOUT_SECONDS
    ) -> dict | None:
        return await asyncio.to_thread(self._post_json, url, payload, headers, timeout_seconds)


def _extract_json_object(text: str) -> dict | None:
    """Finds and parses the first {...} JSON object in a reply, tolerant
    of models that wrap it in prose or ```json fences."""
    # Direct parse first (well-behaved models).
    try:
        obj = json.loads(text.strip().strip("`").strip())
        if isinstance(obj, dict):
            return obj
    except Exception:
        pass
    # Otherwise grab the first balanced-looking {...} span.
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        try:
            obj = json.loads(match.group(0))
            if isinstance(obj, dict):
                return obj
        except Exception:
            return None
    return None


def _coerce_confidence(value) -> float:
    try:
        c = float(value)
    except (TypeError, ValueError):
        return 0.5  # model gave a non-numeric confidence; treat as middling
    if c > 1.0:  # some models answer 0-100 instead of 0-1
        c = c / 100.0
    return max(0.0, min(1.0, c))
