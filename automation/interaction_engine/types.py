"""
Type definitions for the generic Playwright interaction engine.

This module (and its siblings detector.py / executor.py) has no
knowledge of Naukri, job applications, or any other specific site or
domain. It works against whatever `scope` (a Playwright Locator
bounding some form/chat-widget/question) it's given, classifies the
interactive control(s) within that scope using semantic DOM
information (tag, input type, ARIA role, associated labels) rather than
site-specific CSS classes, and exposes a uniform way to submit an
answer regardless of the underlying widget's implementation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from playwright.async_api import Locator

# Common, well-known interaction types. This is a set of string
# constants, not a closed enum: `Interaction.type` is a plain `str`, so
# a caller can introduce an entirely new type (e.g. "slider") and pair
# it with a handler registered via executor.register_handler() without
# modifying this module or executor.py's dispatch logic - see
# executor.register_handler for the extension point.
TEXT = "text"
TEXTAREA = "textarea"
RADIO = "radio"
CHECKBOX = "checkbox"
DROPDOWN = "dropdown"
COMBOBOX = "combobox"
BUTTONS = "buttons"
TOGGLE = "toggle"
DATE = "date"
FILE = "file"
UNKNOWN = "unknown"

KNOWN_TYPES = frozenset({TEXT, TEXTAREA, RADIO, CHECKBOX, DROPDOWN, COMBOBOX, BUTTONS, TOGGLE, DATE, FILE, UNKNOWN})


class InteractionType:
    """Namespaced access to the constants above (`InteractionType.RADIO`
    etc.), kept as a plain class rather than an Enum so `Interaction.type`
    stays a bare, freely-extensible string - see the module docstring."""

    TEXT = TEXT
    TEXTAREA = TEXTAREA
    RADIO = RADIO
    CHECKBOX = CHECKBOX
    DROPDOWN = DROPDOWN
    COMBOBOX = COMBOBOX
    BUTTONS = BUTTONS
    TOGGLE = TOGGLE
    DATE = DATE
    FILE = FILE
    UNKNOWN = UNKNOWN


@dataclass
class InteractionOption:
    """One selectable choice within a radio/checkbox/dropdown/buttons
    interaction."""

    label: str
    locator: Locator
    value: str | None = None
    selected: bool = False


@dataclass
class Interaction:
    """Structured description of the currently active question's
    control(s), as returned by InteractionDetector.detect()."""

    type: str
    question: str
    scope: Locator
    locator: Locator | None = None
    options: list[InteractionOption] = field(default_factory=list)
    multiple: bool = False
    confirm_locator: Locator | None = None
    debug_html: str | None = None
    debug_accessibility: Any | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def option_labels(self) -> list[str]:
        return [opt.label for opt in self.options if opt.label]


@dataclass
class SubmitResult:
    """Outcome of executor.submit_answer(...). Handlers never raise -
    every failure mode (no match, click failed, unsupported widget) is
    reported here so callers can decide what to do next (retry, escalate
    to a human, fall back to a different question) instead of the whole
    automation crashing over one bad widget."""

    success: bool
    message: str = ""
    matched_option: str | None = None
    confirmed: bool = False
    interaction_type: str | None = None
