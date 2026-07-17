"""Typed representation of the AI question-answering preferences.

Since the SaaS refactor, AI processing happens on the Job Hunter
backend: the client holds no provider choice, no models, and no API
keys (the legacy ai_settings columns for those are retired; a migration
in database/db_manager.py blanks any stored key). The only client-side
knob left is the positivity level, which is sent along with each AI
request and also gates auto-use vs. manual handoff locally.
"""

from __future__ import annotations

from dataclasses import dataclass

# How optimistic the AI may be on preference questions the profile
# doesn't cover. NONE of these levels ever allow fabricating factual
# information (experience, salary, notice, degree, skills, employer,
# visa, certifications) - that is enforced in the server-side prompt
# regardless.
POSITIVITY_LEVELS = ["conservative", "balanced", "aggressive"]

POSITIVITY_LABELS = {
    "conservative": "Conservative (only answer from known profile info)",
    "balanced": "Balanced (answer low-risk preferences positively)",
    "aggressive": "Aggressive (maximize interviews on preference questions)",
}


@dataclass
class AISettings:
    positivity_level: str = "balanced"

    @classmethod
    def from_row(cls, row: dict) -> "AISettings":
        if not row:
            return cls()
        positivity = row.get("positivity_level") or "balanced"
        if positivity not in POSITIVITY_LEVELS:
            positivity = "balanced"
        return cls(positivity_level=positivity)

    def to_row(self) -> dict:
        return {"positivity_level": self.positivity_level}
