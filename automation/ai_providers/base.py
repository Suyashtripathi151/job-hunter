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
import urllib.error
import urllib.request
from abc import ABC, abstractmethod

from utils.logger import get_logger

logger = get_logger(__name__)

REQUEST_TIMEOUT_SECONDS = 20

PROMPT_TEMPLATE = """You are helping a job seeker fill out a screening question on a job application, truthfully and concisely, based on their profile below.

Respond with ONLY the exact value to enter into the form field - no explanation, no punctuation beyond what belongs in the answer itself. If the profile does not contain enough information to answer confidently, respond with exactly: UNKNOWN

Candidate profile:
{profile_context}

Screening question: "{question}"
{options_block}
Answer:"""

OPTIONS_BLOCK_TEMPLATE = (
    "\nThis question must be answered with EXACTLY one of the following options "
    "(copy your chosen option's text exactly, character for character): {options}\n"
)


class AIProvider(ABC):
    """Every provider must never raise - on any failure (network,
    auth, malformed response, low confidence) it returns None so the
    caller (QuestionHandler) falls through to remembered answers /
    manual prompt instead of blocking or crashing the run."""

    @abstractmethod
    async def answer(self, question: str, profile_context: str, options: list[str] | None = None) -> str | None:
        raise NotImplementedError

    async def warmup(self) -> None:
        """Optional pre-loading hook, fired in the background at run
        start. No-op for cloud providers; local providers (Ollama)
        override it to load the model into memory so the first real
        question doesn't stall for the whole load time."""
        return None

    @staticmethod
    def build_prompt(question: str, profile_context: str, options: list[str] | None = None) -> str:
        options_block = OPTIONS_BLOCK_TEMPLATE.format(options=", ".join(options)) if options else ""
        return PROMPT_TEMPLATE.format(profile_context=profile_context, question=question, options_block=options_block)

    @staticmethod
    def clean_response(text: str | None) -> str | None:
        if not text:
            return None
        cleaned = text.strip().strip('"').strip()
        if not cleaned or cleaned.upper() == "UNKNOWN":
            return None
        return cleaned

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
