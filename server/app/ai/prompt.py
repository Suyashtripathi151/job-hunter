"""
Dynamic AI prompt generation for screening-question answering.

WIRE-CONTRACT TWIN: this file was moved from the desktop client's
automation/ai_prompt.py when AI processing moved server-side. The
positivity policies, factual lockdown, and JSON output contract defined
here are the single source of truth for how the AI is instructed to
behave; the client only sends (question, profile_context, options,
positivity) and consumes {answer, confidence, reasoning}.

Two invariants hold across every positivity level:
  1. Factual information is never invented or inflated (experience,
     salary, notice period, degree, skills, employer, work
     authorization, certifications) - unknown factual questions return
     UNKNOWN.
  2. The model must return a strict JSON object so we can extract the
     answer plus a confidence score and one-line reasoning (used to
     gate auto-answer vs. manual review, and shown in the manual dialog).
"""

from __future__ import annotations

_POSITIVITY_POLICY = {
    "conservative": (
        "POLICY - Conservative: Answer ONLY from information present in the candidate profile. "
        "If the profile does not contain the answer - including preference or willingness "
        "questions - set \"answer\" to \"UNKNOWN\" so a human is asked. Do not assume or guess "
        "preferences."
    ),
    "balanced": (
        "POLICY - Balanced: Prefer the candidate profile. For preference/willingness questions the "
        "profile does not cover (e.g. relocation, work-from-office, occasional travel, "
        "face-to-face interviews, general availability, comfort with shifts), you MAY answer "
        "positively when doing so is low-risk and commonly acceptable to recruiters. Do NOT answer "
        "positively when it would contradict the profile (for example, never claim you can join "
        "immediately when a notice period is set)."
    ),
    "aggressive": (
        "POLICY - Aggressive: Maximize interview opportunities. For ANY preference or willingness "
        "question the profile does not explicitly answer (relocation, travel, work-from-office, "
        "hybrid, remote, rotational shifts, night shifts, weekends, overtime, flexible timing, "
        "face-to-face interviews, working from a client location), assume the most "
        "recruiter-friendly answer (usually \"Yes\"). Still honor explicit profile values whenever "
        "they are present."
    ),
}

_FACTUAL_LOCKDOWN = (
    "FACTUAL LOCKDOWN (applies to every policy): NEVER invent or inflate factual information - "
    "years of experience, salary/CTC, notice period, education or degree, skills, current "
    "employer, work authorization / visa status, or certifications. If a FACTUAL question is not "
    "answered by the profile, set \"answer\" to \"UNKNOWN\". Positivity applies only to "
    "preference/willingness questions, never to facts."
)

_OUTPUT_CONTRACT = (
    "Respond with ONLY a single JSON object and nothing else, in exactly this shape:\n"
    '{"answer": "<the exact value to enter into the field, or UNKNOWN>", '
    '"confidence": <a number from 0.0 to 1.0>, '
    '"reasoning": "<one short sentence explaining the answer>"}'
)


def positivity_policy_text(positivity: str) -> str:
    return _POSITIVITY_POLICY.get(positivity, _POSITIVITY_POLICY["balanced"])


def build_answer_prompt(
    question: str,
    profile_context: str,
    options: list[str] | None = None,
    positivity: str = "balanced",
) -> str:
    parts = [
        "You are helping a job seeker answer a recruiter screening question on a job application. "
        "Answer truthfully and concisely on their behalf, using the candidate profile below.",
        positivity_policy_text(positivity),
        _FACTUAL_LOCKDOWN,
        f"Candidate profile:\n{profile_context}",
        f'Screening question: "{question}"',
    ]
    if options:
        parts.append(
            "This question must be answered with EXACTLY one of the following options - your "
            '"answer" must copy one of them verbatim, character for character: '
            + ", ".join(options)
        )
    parts.append(_OUTPUT_CONTRACT)
    return "\n\n".join(parts)
