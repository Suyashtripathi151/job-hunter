"""
Resolves the standard screening questions Naukri's Easy Apply chatbot asks
(current CTC, notice period, relocation, work authorization, etc.), in
order:
  1. Profile rules - fast, deterministic, zero cost (see RULES below).
  2. Remembered answers - anything answered before (by a rule, an AI
     provider, or manually) for the exact same question text.
  3. An AI provider, if configured in Settings (Ollama/OpenAI/Claude) -
     see automation/ai_providers/. Answers are grounded in the profile
     and saved to "remembered answers" so the AI is only ever consulted
     once per distinct question. Skipped entirely in "No AI" mode
     (the default), which preserves the exact original behavior.
  4. A manual prompt via the GUI, as the final fallback.

The pattern-matching in tier 1 is intentionally conservative: a question
is only auto-answered when we're confident which profile field it maps
to. Anything ambiguous falls through to the next tier.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Awaitable, Callable

from automation.ai_providers.base import AIProvider
from database.db_manager import DatabaseManager
from models.profile import Profile
from utils.logger import get_logger

logger = get_logger(__name__)

ManualAnswerFn = Callable[[str], Awaitable[str]]


class ManualAnswerTimeout(Exception):
    """Raised by the manual-answer callback (see automation/naukri_bot.py)
    when nobody answers an unrecognized question within the configured
    timeout. Propagates up through answer() -> the chatbot loop -> the
    apply flow, where it's caught and turned into a clean FAILED result
    for that one job, so a question nobody answers can never block the
    rest of the run."""


@dataclass
class QuestionRule:
    name: str
    patterns: list[str]
    resolve: Callable[[Profile], str | None]


def _first_preferred_city(profile: Profile) -> str | None:
    if profile.preferred_cities:
        return profile.preferred_cities[0]
    return profile.current_city or None


# Matches skill-specific experience questions like "How many years of
# experience do you have in Langchain?" so they can be intercepted
# *before* the generic "experience" rule below, which would otherwise
# wrongly match on "years of experience" and answer with total
# experience_years instead of experience in that specific skill.
# Excludes bare unit words ("in years"/"in months") so genuine total-
# experience questions phrased that way still fall through correctly.
_SKILL_EXPERIENCE_RE = re.compile(r"experience\s*(?:do you have\s*)?(?:in|with)\s+([a-z0-9+#./\- ]+?)[\?\.]?$")
_SKILL_EXPERIENCE_NON_TARGETS = {"years", "year", "yrs", "yr", "months", "month"}


def _extract_skill_experience_target(normalized_question: str) -> str | None:
    match = _SKILL_EXPERIENCE_RE.search(normalized_question)
    if not match:
        return None
    target = match.group(1).strip()
    if not target or target in _SKILL_EXPERIENCE_NON_TARGETS:
        return None
    return target


def _resolve_skill_experience(profile: Profile, skill_target: str) -> str | None:
    for skill, years in profile.skill_experience.items():
        if skill in skill_target or skill_target in skill:
            return f"{years:g}"
    return None


RULES: list[QuestionRule] = [
    QuestionRule(
        "current_ctc",
        [r"current\s*ctc", r"current\s*salary", r"present\s*ctc"],
        lambda p: p.current_ctc or None,
    ),
    QuestionRule(
        "expected_ctc",
        [r"expected\s*ctc", r"expected\s*salary"],
        lambda p: p.expected_ctc or None,
    ),
    QuestionRule(
        "notice_period",
        [r"notice\s*period"],
        lambda p: p.notice_period or None,
    ),
    QuestionRule(
        "experience",
        [
            r"total\s*experience", r"years?\s*of\s*experience", r"relevant\s*experience",
            # Anchored at both ends - only matches the question being
            # *entirely* "experience" / "experience in years", never
            # "experience" appearing as part of a longer sentence (e.g.
            # "Do you have Django experience" must NOT match here, or
            # it would wrongly answer with total experience instead of
            # falling through to the skill-specific / manual path).
            r"^experience\s*(?:\(?\s*in\s*years?\s*\)?)?$",
        ],
        lambda p: (f"{p.experience_years:g}" if p.experience_years else None),
    ),
    QuestionRule(
        "current_location",
        [r"current\s*location", r"current\s*city", r"where\s*are\s*you\s*(currently\s*)?located"],
        lambda p: p.current_city or None,
    ),
    QuestionRule(
        "preferred_location",
        [r"preferred\s*location", r"which\s*location.*prefer"],
        lambda p: _first_preferred_city(p),
    ),
    QuestionRule(
        "willing_to_relocate",
        [r"willing\s*to\s*relocate", r"open\s*to\s*relocat"],
        lambda p: ("Yes" if p.willing_to_relocate else "No"),
    ),
    QuestionRule(
        "work_authorization",
        [r"work\s*authoriz", r"work\s*permit", r"visa\s*status", r"legally\s*eligible\s*to\s*work"],
        lambda p: p.work_authorization or None,
    ),
    QuestionRule(
        "highest_qualification",
        [r"highest\s*qualification", r"education", r"degree"],
        lambda p: p.education or None,
    ),
    QuestionRule(
        "skills",
        [r"key\s*skills", r"primary\s*skills"],
        lambda p: (", ".join(p.skills) if p.skills else None),
    ),
    QuestionRule(
        "email",
        [r"email\s*id", r"email\s*address"],
        lambda p: p.email or None,
    ),
    QuestionRule(
        "phone",
        [r"phone\s*number", r"contact\s*number", r"mobile\s*number"],
        lambda p: p.phone or None,
    ),
]


def normalize(question_text: str) -> str:
    return re.sub(r"\s+", " ", question_text).strip().lower()


def snap_to_closest_option(value: str, options: list[str] | None) -> str:
    """When the interaction engine reports the real, on-screen option
    labels for a radio/checkbox/buttons question (requirement: "extract
    all visible option labels so the AI can map its answer to one of
    the available choices"), a rule/remembered/AI-produced value should
    be normalized to the option's exact text before being submitted -
    exact text is what the executor's option matching wants, and it's
    what should be persisted as the remembered answer. Falls back to the
    raw value unchanged if nothing matches (the executor will make one
    more matching attempt itself; if that also fails, the caller sees a
    clean SubmitResult failure rather than a silent wrong click)."""
    if not options:
        return value
    value_lower = value.strip().lower()
    for opt in options:
        if opt.strip().lower() == value_lower:
            return opt
    for opt in options:
        if value_lower in opt.strip().lower() or opt.strip().lower() in value_lower:
            return opt
    return value


def build_profile_context(profile: Profile) -> str:
    """Compact, human-readable profile summary given to an AI provider
    as grounding context - kept short and factual (no cover-letter-style
    prose) so the model has just enough to answer truthfully."""
    skill_experience = ", ".join(f"{skill}: {years:g} yrs" for skill, years in profile.skill_experience.items())
    fields = [
        ("Total experience", f"{profile.experience_years:g} years" if profile.experience_years else ""),
        ("Current city", profile.current_city),
        ("Preferred cities", ", ".join(profile.preferred_cities)),
        ("Current CTC", profile.current_ctc),
        ("Expected CTC", profile.expected_ctc),
        ("Notice period", profile.notice_period),
        ("Skills", ", ".join(profile.skills)),
        ("Per-skill experience", skill_experience),
        ("Highest education", profile.education),
        ("Willing to relocate", "Yes" if profile.willing_to_relocate else "No"),
        ("Work authorization", profile.work_authorization),
    ]
    return "\n".join(f"{label}: {value}" for label, value in fields if value)


class QuestionHandler:
    def __init__(
        self,
        profile: Profile,
        request_manual_answer: ManualAnswerFn,
        ai_provider: AIProvider | None = None,
        on_activity=None,
    ):
        self.profile = profile
        self._request_manual_answer = request_manual_answer
        self._db = DatabaseManager()
        self._ai_provider = ai_provider
        self._profile_context = build_profile_context(profile)
        # Optional callback(str) surfacing slow steps (AI call, manual
        # wait) as live status in the GUI.
        self._on_activity = on_activity
        # Which tier produced the most recent answer() result -
        # "rule:<name>" | "skill_experience" | "default_skill_years" |
        # "remembered" | "ai" | "manual". Read by the caller right after
        # answer() returns, for the qa_log audit trail (see
        # application_flow._run_chatbot_loop + qa_log in schema.sql).
        self.last_answer_source: str = ""

    async def answer(self, question_text: str, options: list[str] | None = None) -> str:
        """`options`, when given, are the real on-screen choice labels
        for a radio/checkbox/buttons interaction (see
        automation/interaction_engine). Every resolution tier below
        snaps its result to the closest real option so what's returned
        is always something the executor can actually click, not a
        free-form guess that happens to be close."""
        normalized = normalize(question_text)

        # Checked first and in isolation: once a question is identified
        # as skill-specific ("...experience in Langchain?"), it must
        # never fall through to the generic "experience" rule below,
        # which would otherwise answer with *total* experience_years -
        # wrong, and misleading to the recruiter reading the answer.
        skill_target = _extract_skill_experience_target(normalized)
        if skill_target:
            value = _resolve_skill_experience(self.profile, skill_target)
            if value:
                logger.info("Answered skill-experience question for '%s': %s", skill_target, question_text)
                self.last_answer_source = "skill_experience"
                return snap_to_closest_option(value, options)

            if self.profile.default_skill_experience_years:
                value = f"{self.profile.default_skill_experience_years:g}"
                logger.info(
                    "Skill '%s' not in your per-skill list; using default fallback (%s years): %s",
                    skill_target, value, question_text,
                )
                self.last_answer_source = "default_skill_years"
                return snap_to_closest_option(value, options)

            return await self._answer_from_memory_ai_or_manual(normalized, question_text, options)

        for rule in RULES:
            if any(re.search(pattern, normalized) for pattern in rule.patterns):
                value = rule.resolve(self.profile)
                if value:
                    logger.info("Answered question via profile rule '%s': %s", rule.name, question_text)
                    self.last_answer_source = f"rule:{rule.name}"
                    return snap_to_closest_option(value, options)

        return await self._answer_from_memory_ai_or_manual(normalized, question_text, options)

    async def _answer_from_memory_ai_or_manual(
        self, normalized: str, question_text: str, options: list[str] | None
    ) -> str:
        remembered = self._db.get_answer(normalized)
        if remembered:
            logger.info("Answered question via remembered answer: %s", question_text)
            self.last_answer_source = "remembered"
            return snap_to_closest_option(remembered, options)

        if self._ai_provider:
            if self._on_activity:
                try:
                    self._on_activity("Asking AI for an answer (local models can take a while)...")
                except Exception:
                    pass
            ai_answer = await self._try_ai_answer(question_text, options)
            if ai_answer:
                ai_answer = snap_to_closest_option(ai_answer, options)
                logger.info("Answered question via AI provider: %s -> %s", question_text, ai_answer)
                self._db.save_answer(normalized, ai_answer)
                self.last_answer_source = "ai"
                return ai_answer

        prompt_text = question_text if not options else f"{question_text} (choose one of: {', '.join(options)})"
        logger.info("Unknown question, requesting manual input: %s", prompt_text)
        if self._on_activity:
            try:
                self._on_activity("Waiting for YOUR answer in the Automation tab...")
            except Exception:
                pass
        answer = await self._request_manual_answer(prompt_text)
        if answer:
            answer = snap_to_closest_option(answer, options)
            self._db.save_answer(normalized, answer)
        self.last_answer_source = "manual"
        return answer

    async def _try_ai_answer(self, question_text: str, options: list[str] | None) -> str | None:
        try:
            return await self._ai_provider.answer(question_text, self._profile_context, options)
        except Exception:
            logger.exception("AI provider raised while answering: %s", question_text)
            return None
