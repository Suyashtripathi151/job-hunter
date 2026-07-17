"""
Generic executor: given a structured Interaction (see types.py) and an
answer, performs the Playwright actions needed to submit it. Dispatch
only - no site-specific knowledge lives here.

Extensibility (requirement: adding a new widget type should require
only implementing another handler, not touching the rest of the
system): `_HANDLERS` is a plain dict keyed by interaction type string.
`register_handler(type_name, handler)` lets a caller add or override an
entry - including for an entirely new type never seen in types.py -
without editing this module.
"""

from __future__ import annotations

from typing import Any, Awaitable, Callable

from automation.interaction_engine.types import Interaction, InteractionOption, InteractionType, SubmitResult
from utils.logger import get_logger

logger = get_logger(__name__)

Handler = Callable[[Interaction, Any], Awaitable[SubmitResult]]


def _find_matching_options(interaction: Interaction, answer: Any) -> list[InteractionOption]:
    """Matches `answer` (a single string, or a list/tuple/set of strings
    for multi-select) against the interaction's available options:
    exact (case-insensitive) matches first, then substring matches."""
    wanted_raw = answer if isinstance(answer, (list, tuple, set)) else [answer]
    wanted = [str(w).strip().lower() for w in wanted_raw if str(w).strip()]
    if not wanted:
        return []

    exact = [opt for opt in interaction.options if opt.label.strip().lower() in wanted]
    if exact:
        return exact

    return [
        opt for opt in interaction.options
        if any(w in opt.label.strip().lower() or opt.label.strip().lower() in w for w in wanted)
    ]


async def handle_text(interaction: Interaction, answer: Any) -> SubmitResult:
    if interaction.locator is None:
        return SubmitResult(False, "no locator for text control", interaction_type=interaction.type)
    try:
        await interaction.locator.click()
        try:
            await interaction.locator.fill(str(answer))
        except Exception:
            # contenteditable elements don't always support fill(); type() works universally.
            await interaction.locator.type(str(answer), delay=25)
        return SubmitResult(True, "filled text value", interaction_type=interaction.type)
    except Exception as exc:
        return SubmitResult(False, f"failed to fill text control: {exc}", interaction_type=interaction.type)


_OPTION_CLICK_TIMEOUT_MS = 5000

# Fallback for custom-styled form controls: sites routinely position the
# native <input type=radio|checkbox> off-screen and render a styled
# <label> in its place. Playwright's pointer click then fails with
# "element is outside of the viewport" no matter how long it retries
# (observed live). Clicking the associated label - the actual visible
# control - via a DOM click works regardless of the input's position and
# still triggers the input's activation (checked state + click/change
# events), which is what the site's own handlers listen for.
_DOM_CLICK_JS = """
el => {
    let label = null;
    if (el.id) {
        try { label = document.querySelector('label[for="' + CSS.escape(el.id) + '"]'); } catch (e) {}
    }
    if (!label) label = el.closest('label');
    (label || el).click();
}
"""


async def _click_option_control(locator) -> None:
    """Normal pointer click with a short timeout, then the DOM
    label-click fallback above. Both are bounded - the evaluate() also
    gets an explicit timeout, because without one it inherits Playwright's
    30s default and a busy/stuck page made it hang the whole 30s
    (observed live: 'Locator.evaluate: Timeout 30000ms exceeded').
    Raises only if both fail."""
    try:
        await locator.click(timeout=_OPTION_CLICK_TIMEOUT_MS)
    except Exception as exc:
        logger.debug("Pointer click failed (%s); falling back to DOM label click", exc)
        await locator.evaluate(_DOM_CLICK_JS, timeout=_OPTION_CLICK_TIMEOUT_MS)


async def handle_radio(interaction: Interaction, answer: Any) -> SubmitResult:
    matches = _find_matching_options(interaction, answer)
    if not matches:
        return SubmitResult(False, "no option matched the answer", interaction_type=interaction.type)
    try:
        await _click_option_control(matches[0].locator)
        return SubmitResult(True, "selected option", matched_option=matches[0].label, interaction_type=interaction.type)
    except Exception as exc:
        return SubmitResult(False, f"failed to click option: {exc}", interaction_type=interaction.type)


async def handle_checkbox(interaction: Interaction, answer: Any) -> SubmitResult:
    matches = _find_matching_options(interaction, answer)
    if not matches:
        return SubmitResult(False, "no option(s) matched the answer", interaction_type=interaction.type)
    clicked: list[str] = []
    for option in matches:
        try:
            await _click_option_control(option.locator)
            clicked.append(option.label)
        except Exception as exc:
            logger.debug("Failed clicking checkbox option %r: %s", option.label, exc)
    if not clicked:
        return SubmitResult(False, "matching option(s) found but every click failed", interaction_type=interaction.type)
    return SubmitResult(True, "selected option(s)", matched_option=", ".join(clicked), interaction_type=interaction.type)


async def handle_dropdown(interaction: Interaction, answer: Any) -> SubmitResult:
    if interaction.locator is None:
        return SubmitResult(False, "no locator for dropdown", interaction_type=interaction.type)
    for kwargs in ({"label": str(answer)}, {"value": str(answer)}):
        try:
            await interaction.locator.select_option(**kwargs)
            return SubmitResult(True, "selected dropdown option", matched_option=str(answer), interaction_type=interaction.type)
        except Exception:
            continue
    return SubmitResult(False, "no matching dropdown option (tried label and value)", interaction_type=interaction.type)


async def handle_combobox(interaction: Interaction, answer: Any) -> SubmitResult:
    if interaction.locator is None:
        return SubmitResult(False, "no locator for combobox", interaction_type=interaction.type)
    try:
        await interaction.locator.click()
        await interaction.locator.fill(str(answer))
        page = interaction.locator.page
        await page.wait_for_timeout(400)
        option = page.get_by_role("option", name=str(answer), exact=False).first
        if await option.count():
            await option.click()
            return SubmitResult(True, "selected combobox option", matched_option=str(answer), interaction_type=interaction.type)
        await interaction.locator.press("Enter")
        return SubmitResult(
            True, "typed value and pressed Enter (no option list appeared)",
            matched_option=str(answer), interaction_type=interaction.type,
        )
    except Exception as exc:
        return SubmitResult(False, f"combobox interaction failed: {exc}", interaction_type=interaction.type)


async def handle_toggle(interaction: Interaction, answer: Any) -> SubmitResult:
    truthy = str(answer).strip().lower() in {"yes", "y", "true", "1", "on", "agree", "checked"}
    target = interaction.locator or (interaction.options[0].locator if interaction.options else None)
    if target is None:
        return SubmitResult(False, "no locator for toggle", interaction_type=interaction.type)
    try:
        try:
            is_checked = await target.is_checked()
        except Exception:
            is_checked = None
        if is_checked is None or is_checked != truthy:
            await _click_option_control(target)
        return SubmitResult(True, f"set toggle to {truthy}", matched_option=str(truthy), interaction_type=interaction.type)
    except Exception as exc:
        return SubmitResult(False, f"failed to set toggle: {exc}", interaction_type=interaction.type)


async def handle_date(interaction: Interaction, answer: Any) -> SubmitResult:
    if interaction.locator is None:
        return SubmitResult(False, "no locator for date control", interaction_type=interaction.type)
    try:
        await interaction.locator.fill(str(answer))
        return SubmitResult(True, "filled date value", interaction_type=interaction.type)
    except Exception as exc:
        return SubmitResult(
            False, f"failed to fill date (only native <input type=date> is supported today): {exc}",
            interaction_type=interaction.type,
        )


async def handle_file(interaction: Interaction, answer: Any) -> SubmitResult:
    if interaction.locator is None:
        return SubmitResult(False, "no locator for file input", interaction_type=interaction.type)
    try:
        await interaction.locator.set_input_files(str(answer))
        return SubmitResult(True, "uploaded file", interaction_type=interaction.type)
    except Exception as exc:
        return SubmitResult(False, f"failed to upload file: {exc}", interaction_type=interaction.type)


async def handle_unknown(interaction: Interaction, answer: Any) -> SubmitResult:
    logger.warning(
        "Unrecognized chatbot widget for question %r. debug_html=%s",
        interaction.question, (interaction.debug_html or "")[:1500],
    )
    return SubmitResult(
        False,
        "unrecognized widget type - see Interaction.debug_html / debug_accessibility for the raw DOM",
        interaction_type=interaction.type,
    )


_HANDLERS: dict[str, Handler] = {
    InteractionType.TEXT: handle_text,
    InteractionType.TEXTAREA: handle_text,
    InteractionType.RADIO: handle_radio,
    InteractionType.CHECKBOX: handle_checkbox,
    InteractionType.DROPDOWN: handle_dropdown,
    InteractionType.COMBOBOX: handle_combobox,
    InteractionType.BUTTONS: handle_radio,
    InteractionType.TOGGLE: handle_toggle,
    InteractionType.DATE: handle_date,
    InteractionType.FILE: handle_file,
    InteractionType.UNKNOWN: handle_unknown,
}


def register_handler(interaction_type: str, handler: Handler) -> None:
    """Extension point: register (or override) a handler for a given
    interaction type - including a brand-new type string never defined
    in types.py - without modifying this module. See module docstring."""
    _HANDLERS[interaction_type] = handler


async def submit_answer(interaction: Interaction, answer: Any) -> SubmitResult:
    handler = _HANDLERS.get(interaction.type, handle_unknown)
    result = await handler(interaction, answer)

    if result.success and interaction.confirm_locator is not None:
        try:
            await interaction.confirm_locator.click(timeout=3000)
            result.confirmed = True
        except Exception as exc:
            logger.debug("Confirm/submit control click failed after answering: %s", exc)
            result.confirmed = False

    return result
