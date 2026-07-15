"""
Small validation helpers shared by the GUI (form validation) and the
automation engine (sanity-checking profile data before it drives a
browser session).
"""

from __future__ import annotations

import re

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_RE = re.compile(r"^\+?\d[\d\s-]{7,14}\d$")


def is_valid_email(value: str) -> bool:
    return bool(value) and bool(EMAIL_RE.match(value.strip()))


def is_valid_phone(value: str) -> bool:
    return bool(value) and bool(PHONE_RE.match(value.strip()))


def is_valid_number(value: str) -> bool:
    if value is None or str(value).strip() == "":
        return False
    try:
        float(value)
        return True
    except ValueError:
        return False


def is_non_empty(value: str) -> bool:
    return bool(value) and bool(value.strip())


def parse_int(value, default: int = 0) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def parse_float(value, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def split_csv_field(value: str) -> list[str]:
    """Splits a comma-separated GUI text field into a clean list."""
    if not value:
        return []
    return [item.strip() for item in value.split(",") if item.strip()]


def join_csv_field(items: list[str]) -> str:
    return ", ".join(items or [])


def parse_skill_experience_field(value: str) -> dict[str, float]:
    """Parses a "Python:5, Django:3, Langchain:1" style GUI field into a
    skill (lowercase) -> years dict. Entries without a ":" are ignored -
    this field is specifically for per-skill experience, not a general
    skills list (see Profile.skills for that)."""
    result: dict[str, float] = {}
    for item in split_csv_field(value):
        if ":" not in item:
            continue
        skill, _, years = item.partition(":")
        skill = skill.strip().lower()
        if skill and is_valid_number(years.strip()):
            result[skill] = float(years.strip())
    return result


def join_skill_experience_field(mapping: dict[str, float]) -> str:
    return ", ".join(f"{skill}:{years:g}" for skill, years in (mapping or {}).items())
