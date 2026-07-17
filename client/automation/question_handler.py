"""
Resolves the screening questions Naukri's Easy Apply chatbot asks, in
priority order:
  1. Known profile info - deterministic, zero-cost, and always wins:
       a. skill-specific experience ("...experience in Langchain?")
       b. explicit preferences ("willing to relocate?", "night shifts?")
          answered only when the user set that preference explicitly.
       c. factual profile rules (CTC, notice period, education, ...).
  2. Remembered answers - anything answered before for the exact same
     question (so the AI is never consulted twice for one question).
  3. The backend AI service (automation/backend_ai.py), when the
     user's plan includes AI. The AI is the first responder for anything
     the profile doesn't cover, and it applies the configured AI
     Positivity Level to unknown *preference* questions (never to
     facts). It returns an answer + confidence + reasoning; a confident
     answer is used automatically, a low-confidence one is offered to
     the user in the manual dialog.
  4. A manual prompt via the GUI, as the final fallback - shown with the
     AI's suggestion, confidence, and reasoning so the user can Accept,
     type their own, or Skip quickly.

"No AI" mode skips tiers 3's AI call entirely (unknown questions go
straight to manual), preserving the original rule-based-only behavior.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Awaitable, Callable

from automation.backend_ai import AIAnswer, BackendAnswerService
from database.db_manager import DatabaseManager
from models.profile import Profile
from utils.logger import get_logger

logger = get_logger(__name__)


@dataclass
class ManualQuestion:
    """Everything the manual-answer dialog needs to help the user decide
    fast: the question, its detected widget type, the available options,
    and the AI's suggestion/confidence/reasoning (if any)."""
    question: str
    input_type: str = "text"
    options: list[str] = field(default_factory=list)
    ai_suggestion: str | None = None
    ai_confidence: float = 0.0
    ai_reasoning: str = ""


# The callback resolves a ManualQuestion to the user's typed/selected
# answer (see automation/naukri_bot.py + the GUI manual dialog).
ManualAnswerFn = Callable[["ManualQuestion"], Awaitable[str]]

# Auto-answer only when the AI's self-reported confidence meets the
# threshold for the chosen positivity level; below it, hand off to the
# user (with the AI suggestion pre-filled). More optimistic levels
# accept slightly lower confidence.
_CONFIDENCE_THRESHOLD = {"conservative": 0.75, "balanced": 0.6, "aggressive": 0.5}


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


# Maps a preference/notice question to a Profile tri-state attribute.
# When the attribute is explicitly set (yes/no) we answer deterministically
# (profile always wins); when it's unset we return None so the question
# falls through to the AI, which applies the positivity policy. Ordered
# most-specific-first (e.g. "work from home" before a bare "home").
_PREFERENCE_PATTERNS = [
    (r"willing to travel|comfortable.*travel|open to travel|can you travel|ready to travel", "pref_travel"),
    (r"anywhere in india|any location in india|pan.?india", "pref_anywhere_india"),
    (r"internationa|abroad|overseas|outside india|relocate to another country", "pref_international"),
    (r"relocat", "pref_relocate"),
    (r"work from office|from office|wfo|office based|work at office", "pref_wfo"),
    (r"hybrid", "pref_hybrid"),
    (r"remote|work from home|wfh", "pref_remote"),
    (r"rotational shift|rotating shift", "pref_rotational_shifts"),
    (r"night shift", "pref_night_shifts"),
    (r"weekend", "pref_weekends"),
    (r"overtime|extra hours|extended hours", "pref_overtime"),
    (r"face.?to.?face|in.?person interview|f2f|physical interview|onsite interview", "pref_f2f_interviews"),
    (r"currently serving notice|serving your notice|on notice period currently", "currently_serving_notice"),
    (r"buy.?out|buyout", "can_buyout_notice"),
]


def _resolve_preference(profile: Profile, normalized_question: str) -> str | None:
    """Returns 'Yes'/'No' when the matched preference is explicitly set
    on the profile, else None (unset -> let the AI apply positivity)."""
    for pattern, attr in _PREFERENCE_PATTERNS:
        if re.search(pattern, normalized_question):
            from models.profile import tristate_display  # local import avoids cycle at module load
            return tristate_display(getattr(profile, attr, ""))
    return None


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
    """Compact, factual profile summary given to the AI as grounding
    context. Data-driven over the employment/preference tables in
    models/profile.py: only fields the user actually filled in are
    included, so unset preferences are genuinely absent (which is what
    lets the positivity policy decide them) rather than defaulting to No."""
    from models.profile import (
        EMPLOYMENT_TEXT_FIELDS,
        EMPLOYMENT_TRISTATE_FIELDS,
        PREFERENCE_FIELDS,
        tristate_display,
    )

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
        ("Work authorization", profile.work_authorization),
    ]
    for attr, label in EMPLOYMENT_TEXT_FIELDS:
        fields.append((label, str(getattr(profile, attr, "") or "")))
    for attr, label in EMPLOYMENT_TRISTATE_FIELDS + PREFERENCE_FIELDS:
        disp = tristate_display(getattr(profile, attr, ""))
        fields.append((label, disp or ""))
    return "\n".join(f"{label}: {value}" for label, value in fields if value)


class QuestionHandler:
    def __init__(
        self,
        profile: Profile,
        request_manual_answer: ManualAnswerFn,
        answer_service: BackendAnswerService | None = None,
        on_activity=None,
        positivity: str = "balanced",
    ):
        self.profile = profile
        self._request_manual_answer = request_manual_answer
        self._db = DatabaseManager()
        # Backend AI proxy (or any object with the same async
        # answer(question, profile_context, options, positivity)
        # contract - tests inject fakes). None = "No AI" mode.
        self._answer_service = answer_service
        self._profile_context = build_profile_context(profile)
        self._positivity = positivity
        self._confidence_threshold = _CONFIDENCE_THRESHOLD.get(positivity, 0.6)
        # Optional callback(str) surfacing slow steps (AI call, manual
        # wait) as live status in the GUI.
        self._on_activity = on_activity
        # Which tier produced the most recent answer() result -
        # "rule:<name>" | "skill_experience" | "default_skill_years" |
        # "preference" | "remembered" | "ai" | "manual". Read by the
        # caller right after answer() returns, for the qa_log audit trail.
        self.last_answer_source: str = ""

    async def answer(
        self, question_text: str, options: list[str] | None = None, input_type: str = "text",
    ) -> str:
        """`options`, when given, are the real on-screen choice labels
        for a radio/checkbox/buttons interaction; `input_type` is the
        detected widget type (both used to help the AI and the manual
        dialog). Every tier snaps its result to the closest real option
        so what's returned is always something the executor can click."""
        normalized = normalize(question_text)

        # 1a. Skill-specific experience, checked first and in isolation so
        # it never falls through to the generic "experience" rule (which
        # would wrongly answer with *total* experience_years).
        skill_target = _extract_skill_experience_target(normalized)
        if skill_target:
            value = _resolve_skill_experience(self.profile, skill_target)
            if value:
                logger.info("Answered skill-experience question for '%s': %s", skill_target, question_text)
                self.last_answer_source = "skill_experience"
                return snap_to_closest_option(value, options)
            if self.profile.default_skill_experience_years:
                value = f"{self.profile.default_skill_experience_years:g}"
                logger.info("Skill '%s' not listed; using default (%s yrs): %s", skill_target, value, question_text)
                self.last_answer_source = "default_skill_years"
                return snap_to_closest_option(value, options)
            return await self._answer_from_memory_ai_or_manual(normalized, question_text, options, input_type)

        # 1b. Explicit preference (profile always wins over any AI guess).
        pref_value = _resolve_preference(self.profile, normalized)
        if pref_value:
            logger.info("Answered preference question from profile: %s -> %s", question_text, pref_value)
            self.last_answer_source = "preference"
            return snap_to_closest_option(pref_value, options)

        # 1c. Factual profile rules.
        for rule in RULES:
            if any(re.search(pattern, normalized) for pattern in rule.patterns):
                value = rule.resolve(self.profile)
                if value:
                    logger.info("Answered question via profile rule '%s': %s", rule.name, question_text)
                    self.last_answer_source = f"rule:{rule.name}"
                    return snap_to_closest_option(value, options)

        return await self._answer_from_memory_ai_or_manual(normalized, question_text, options, input_type)

    async def _answer_from_memory_ai_or_manual(
        self, normalized: str, question_text: str, options: list[str] | None, input_type: str = "text",
    ) -> str:
        # 2. Remembered answer for this exact question.
        remembered = self._db.get_answer(normalized)
        if remembered:
            logger.info("Answered question via remembered answer: %s", question_text)
            self.last_answer_source = "remembered"
            return snap_to_closest_option(remembered, options)

        # 3. AI (proxied through the backend) - the first responder for
        # anything the profile doesn't cover. A confident answer
        # auto-applies; a low-confidence one is kept and offered to the
        # user in the manual dialog. The server saves confident answers
        # to the per-user answer memory itself; the local write below is
        # just the read cache.
        ai_result: AIAnswer | None = None
        if self._answer_service:
            self._activity("Asking AI for an answer...")
            ai_result = await self._try_ai_answer(question_text, options)
            if ai_result and ai_result.value and ai_result.confidence >= self._confidence_threshold:
                value = snap_to_closest_option(ai_result.value, options)
                logger.info(
                    "AI auto-answered (confidence %.2f >= %.2f): %s -> %s",
                    ai_result.confidence, self._confidence_threshold, question_text, value,
                )
                self._db.save_answer(normalized, value, source="ai", synced=True)
                self.last_answer_source = "ai"
                return value
            if ai_result and ai_result.value:
                logger.info(
                    "AI answer below confidence threshold (%.2f < %.2f); deferring to manual: %s",
                    ai_result.confidence, self._confidence_threshold, question_text,
                )

        # 4. Manual - with the AI's suggestion / confidence / reasoning so
        # the user can Accept, override, or Skip quickly.
        logger.info("Requesting manual input for: %s", question_text)
        self._activity("Waiting for YOUR answer in the Automation tab...")
        mq = ManualQuestion(
            question=question_text,
            input_type=input_type,
            options=list(options or []),
            ai_suggestion=(ai_result.value if ai_result else None),
            ai_confidence=(ai_result.confidence if ai_result else 0.0),
            ai_reasoning=(ai_result.reasoning if ai_result else ""),
        )
        answer = await self._request_manual_answer(mq)
        if answer:
            answer = snap_to_closest_option(answer, options)
            self._db.save_answer(normalized, answer, source="manual")
            # Push into the server's answer memory too (outbox-buffered
            # when offline) so it follows the user across devices.
            if self._answer_service and hasattr(self._answer_service, "save_manual_answer"):
                await self._answer_service.save_manual_answer(normalized, answer, list(options or []))
        self.last_answer_source = "manual"
        return answer

    def _activity(self, message: str) -> None:
        if self._on_activity:
            try:
                self._on_activity(message)
            except Exception:
                pass

    async def _try_ai_answer(self, question_text: str, options: list[str] | None) -> AIAnswer | None:
        try:
            return await self._answer_service.answer(
                question_text, self._profile_context, options, self._positivity,
            )
        except Exception:
            logger.exception("AI answer service raised while answering: %s", question_text)
            return None
