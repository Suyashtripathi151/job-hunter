"""
Regression test for automation/interaction_engine/.

Runs entirely against a local, static HTML fixture (fixtures/interaction_
engine.html) - no network access, no naukri.com, no real site of any
kind. Exercises every widget type the engine supports, the "pick the
active (last) question when multiple are present" grouping behavior,
and the confirm-button click that follows a successful answer.

Usage:
    python tests/test_interaction_engine.py

Requires a Chrome install (uses channel="chrome", not the Playwright-
bundled Chromium, so it works even where `playwright install` can't
reach its CDN).
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from playwright.async_api import async_playwright

from automation.interaction_engine import InteractionDetector, InteractionType, submit_answer

FIXTURE = Path(__file__).parent / "fixtures" / "interaction_engine.html"

_results = {"pass": 0, "fail": 0}


def check(label: str, condition: bool, detail: str = "") -> None:
    status = "PASS" if condition else "FAIL"
    _results["pass" if condition else "fail"] += 1
    print(f"[{status}] {label}" + (f" - {detail}" if detail else ""))


async def main() -> int:
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True, channel="chrome")
        page = await browser.new_page()
        await page.goto("about:blank")
        await page.set_content(FIXTURE.read_text(encoding="utf-8"))

        detector = InteractionDetector(page)

        # Grouping: scope covers TWO radio questions; must pick the active (last) one.
        scope = page.locator("#chat")
        interaction = await detector.detect(scope, question="Are you willing to relocate?")
        check(
            "grouping picks the active (last) question, not an earlier one",
            interaction.type == InteractionType.RADIO
            and set(interaction.option_labels) == {"Yes", "No", "Skip this question"},
            f"got type={interaction.type}, options={interaction.option_labels}",
        )

        result = await submit_answer(interaction, "Yes")
        check("radio: correct option selected", result.success and result.matched_option == "Yes", str(result))
        check("radio: confirm (Save) button clicked", result.confirmed, str(result))
        check("radio: underlying input actually checked", await page.locator("#reloc-yes").is_checked())

        interaction2 = await detector.detect(page.locator("#chat"), question="Are you willing to relocate?")
        result2 = await submit_answer(interaction2, "Maybe possibly")
        check("radio: no match reported as failure, not a crash", result2.success is False, str(result2))

        scope = page.locator("#chat-checkbox")
        interaction = await detector.detect(scope, question="Which languages do you know?")
        check(
            "checkbox: classified with 3 options",
            interaction.type == InteractionType.CHECKBOX and len(interaction.options) == 3,
            f"got type={interaction.type}, options={interaction.option_labels}",
        )
        result = await submit_answer(interaction, ["Python", "Go"])
        check("checkbox: multi-select answer succeeds", result.success, str(result))
        py_c, js_c, go_c = (
            await page.locator("#lang-py").is_checked(),
            await page.locator("#lang-js").is_checked(),
            await page.locator("#lang-go").is_checked(),
        )
        check("checkbox: exactly the right boxes are checked", py_c and go_c and not js_c, f"py={py_c} js={js_c} go={go_c}")

        scope = page.locator("#chat-toggle")
        interaction = await detector.detect(scope, question="Do you agree to the terms?")
        check("toggle: classified correctly", interaction.type == InteractionType.TOGGLE, f"got {interaction.type}")
        result = await submit_answer(interaction, "yes")
        check("toggle: set successfully", result.success, str(result))
        check("toggle: underlying checkbox is checked", await page.locator("#agree-toggle").is_checked())

        scope = page.locator("#chat-text")
        interaction = await detector.detect(scope, question="What is your current location?")
        check("text: classified correctly", interaction.type == InteractionType.TEXT, f"got {interaction.type}")
        result = await submit_answer(interaction, "Bengaluru")
        check("text: fill succeeds", result.success, str(result))
        value = await page.locator("#location-input").input_value()
        check("text: value actually filled", value == "Bengaluru", f"got {value!r}")

        scope = page.locator("#chat-textarea")
        interaction = await detector.detect(scope, question="Tell us about yourself")
        check("textarea: classified correctly", interaction.type == InteractionType.TEXTAREA, f"got {interaction.type}")
        result = await submit_answer(interaction, "Experienced backend engineer.")
        check("textarea: fill succeeds", result.success, str(result))

        scope = page.locator("#chat-dropdown")
        interaction = await detector.detect(scope, question="Select your notice period")
        check("dropdown: classified correctly", interaction.type == InteractionType.DROPDOWN, f"got {interaction.type}")
        result = await submit_answer(interaction, "30 days")
        check("dropdown: select succeeds", result.success, str(result))
        value = await page.locator("#notice-select").input_value()
        check("dropdown: correct value selected", value == "30", f"got {value!r}")

        scope = page.locator("#chat-combobox")
        interaction = await detector.detect(scope, question="Search your city")
        check("combobox: classified correctly", interaction.type == InteractionType.COMBOBOX, f"got {interaction.type}")
        result = await submit_answer(interaction, "Noida")
        check("combobox: interaction succeeds", result.success, str(result))

        scope = page.locator("#chat-buttons")
        interaction = await detector.detect(scope, question="Pick your work mode")
        check(
            "buttons: classified with 3 options",
            interaction.type == InteractionType.BUTTONS and len(interaction.options) == 3,
            f"got type={interaction.type} options={interaction.option_labels}",
        )
        result = await submit_answer(interaction, "Hybrid")
        check("buttons: correct chip selected", result.success and result.matched_option == "Hybrid", str(result))

        scope = page.locator("#chat-date")
        interaction = await detector.detect(scope, question="When can you join?")
        check("date: classified correctly", interaction.type == InteractionType.DATE, f"got {interaction.type}")
        result = await submit_answer(interaction, "2026-08-01")
        check("date: fill succeeds", result.success, str(result))

        scope = page.locator("#chat-file")
        interaction = await detector.detect(scope, question="Upload your resume")
        check("file: classified correctly", interaction.type == InteractionType.FILE, f"got {interaction.type}")
        result = await submit_answer(interaction, str(FIXTURE))
        check("file: upload succeeds", result.success, str(result))

        scope = page.locator("#chat-unknown")
        interaction = await detector.detect(scope, question="Rate your mood")
        check("unknown: classified as unknown, not a crash", interaction.type == InteractionType.UNKNOWN, f"got {interaction.type}")
        result = await submit_answer(interaction, "great")
        check("unknown: submit_answer reports failure cleanly (never raises)", result.success is False, str(result))
        check(
            "unknown: debug info is exposed instead of failing silently",
            bool(interaction.debug_html) or bool(interaction.metadata),
        )

        # Off-screen-styled radios (Naukri-style: input at left:-9999px,
        # visible label). Pointer click on the input fails; the executor
        # must fall back to a DOM click on the associated label.
        scope = page.locator("#chat-offscreen-radio")
        interaction = await detector.detect(scope, question="Are you willing to work night shifts?")
        check(
            "offscreen radio: classified with 3 options",
            interaction.type == InteractionType.RADIO and len(interaction.options) == 3,
            f"got type={interaction.type} options={interaction.option_labels}",
        )
        result = await submit_answer(interaction, "No")
        check("offscreen radio: option selected via label fallback", result.success and result.matched_option == "No", str(result))
        check("offscreen radio: underlying input actually checked", await page.locator("#night-no").is_checked())

        await browser.close()

    print(f"\n{_results['pass']} passed, {_results['fail']} failed")
    return 1 if _results["fail"] else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
