"""Typed representation of the AI-backed question-answering configuration."""

from __future__ import annotations

from dataclasses import dataclass

PROVIDERS = ["none", "ollama", "openai", "claude"]

PROVIDER_LABELS = {
    "none": "No AI (rule-based only)",
    "ollama": "Ollama (local)",
    "openai": "OpenAI",
    "claude": "Claude (Anthropic)",
}

# How optimistic the AI may be on preference questions the profile
# doesn't cover. NONE of these levels ever allow fabricating factual
# information (experience, salary, notice, degree, skills, employer,
# visa, certifications) - that is enforced in the prompt regardless.
POSITIVITY_LEVELS = ["conservative", "balanced", "aggressive"]

POSITIVITY_LABELS = {
    "conservative": "Conservative (only answer from known profile info)",
    "balanced": "Balanced (answer low-risk preferences positively)",
    "aggressive": "Aggressive (maximize interviews on preference questions)",
}


@dataclass
class AISettings:
    provider: str = "none"
    api_key: str = ""                              # used by openai / claude
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3"
    openai_model: str = "gpt-4o-mini"
    claude_model: str = "claude-sonnet-5"
    positivity_level: str = "balanced"

    @classmethod
    def from_row(cls, row: dict) -> "AISettings":
        if not row:
            return cls()
        provider = row.get("provider") or "none"
        if provider not in PROVIDERS:
            provider = "none"
        positivity = row.get("positivity_level") or "balanced"
        if positivity not in POSITIVITY_LEVELS:
            positivity = "balanced"
        return cls(
            provider=provider,
            api_key=row.get("api_key") or "",
            ollama_base_url=row.get("ollama_base_url") or "http://localhost:11434",
            ollama_model=row.get("ollama_model") or "llama3",
            openai_model=row.get("openai_model") or "gpt-4o-mini",
            claude_model=row.get("claude_model") or "claude-sonnet-5",
            positivity_level=positivity,
        )

    def to_row(self) -> dict:
        return {
            "provider": self.provider,
            "api_key": self.api_key,
            "ollama_base_url": self.ollama_base_url,
            "ollama_model": self.ollama_model,
            "openai_model": self.openai_model,
            "claude_model": self.claude_model,
            "positivity_level": self.positivity_level,
        }
