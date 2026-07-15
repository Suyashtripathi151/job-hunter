"""
End-to-end test of ApplicationFlow._run_chatbot_loop against a local,
scripted simulation of Naukri's Easy Apply chatbot
(fixtures/naukri_chatbot_sim.html) built from markup captured live.

Runs the REAL production chatbot loop - question reading, stale-message
waiting, closing-message handling, the generic interaction engine's
detection/answering, and success detection - with no network access and
no real site touched. QuestionHandler runs with a real (temp) database
and a scripted manual-answer callback.

Usage:
    python tests/test_chatbot_flow.py
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config.config_manager import config

_tmp_db = Path(tempfile.gettempdir()) / "job_hunter_test_chatflow.db"
if _tmp_db.exists():
    _tmp_db.unlink()
config.set("app.db_file", str(_tmp_db), persist=False)

from playwright.async_api import async_playwright

from automation.application_flow import ApplicationFlow
from models.application import ApplicationStatus
from models.automation_settings import AutomationSettings
from models.job import JobListing
from models.profile import Profile
from automation.question_handler import QuestionHandler

FIXTURE = Path(__file__).parent / "fixtures" / "naukri_chatbot_sim.html"


async def main() -> int:
    manual_prompts: list[str] = []

    async def manual_answer(question_text: str) -> str:
        manual_prompts.append(question_text)
        return "No"  # the military question has no profile rule -> manual tier answers "No"

    profile = Profile(current_city="Noida", willing_to_relocate=True, experience_years=3)

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True, channel="chrome")
        page = await browser.new_page()
        await page.goto("about:blank")
        await page.set_content(FIXTURE.read_text(encoding="utf-8"))

        question_handler = QuestionHandler(profile, manual_answer)
        settings = AutomationSettings(scroll_like_human=False, random_mouse_movement=False, random_delay=False,
                                      delay_min_seconds=0, delay_max_seconds=1)
        flow = ApplicationFlow(page, question_handler, settings)

        job = JobListing(title="Sim Job", company="SimCo", job_link="https://example.com/sim-job")
        result = await flow._run_chatbot_loop(job)

        submitted = await page.evaluate("() => window.__submitted")
        await browser.close()

    print("Submitted answers:", submitted)
    print("Manual prompts triggered:", manual_prompts)
    print("Loop result:", result)

    failures = []

    if len(submitted) != 3:
        failures.append(f"expected 3 submitted answers, got {len(submitted)}")
    else:
        if not (submitted[0]["kind"] == "radio" and submitted[0]["value"] == "Yes"):
            failures.append(f"step 1 (relocate radio) expected Yes, got {submitted[0]}")
        if not (submitted[1]["kind"] == "text" and submitted[1]["value"] == "Noida"):
            failures.append(f"step 2 (location text) expected 'Noida', got {submitted[1]}")
        if not (submitted[2]["kind"] == "radio" and submitted[2]["value"] == "No"):
            failures.append(f"step 3 (military radio) expected No, got {submitted[2]}")

    if len(manual_prompts) != 1 or "military" not in manual_prompts[0].lower():
        failures.append(f"expected exactly one manual prompt (the military question), got {manual_prompts}")

    if result is None or result.status != ApplicationStatus.APPLIED:
        failures.append(f"expected loop to end APPLIED via success marker, got {result}")

    # Q&A history: every question/answer pair must be recorded, with the
    # tier that produced the answer, since qa_logging.enabled defaults on.
    from database.db_manager import DatabaseManager

    qa_rows = DatabaseManager().get_qa_log()
    print("Q&A history rows:", [(r["question"][:40], r["answer"], r["answer_source"], r["interaction_type"]) for r in qa_rows])
    if len(qa_rows) != 3:
        failures.append(f"expected 3 qa_log rows, got {len(qa_rows)}")
    else:
        by_question = {r["question"]: r for r in qa_rows}
        reloc = next((r for q, r in by_question.items() if "relocate" in q.lower()), None)
        if not reloc or reloc["answer"] != "Yes" or not reloc["answer_source"].startswith("rule:"):
            failures.append(f"relocate qa_log row wrong: {reloc}")
        military = next((r for q, r in by_question.items() if "military" in q.lower()), None)
        if not military or military["answer"] != "No" or military["answer_source"] != "manual":
            failures.append(f"military qa_log row wrong: {military}")
        if military and "Skip this question" not in (military["options"] or ""):
            failures.append(f"military qa_log row should record the on-screen options, got {military['options']!r}")
        if any(not r["submitted"] for r in qa_rows):
            failures.append("all three answers were submitted successfully; qa_log should reflect that")

    if failures:
        for f in failures:
            print("[FAIL]", f)
        return 1

    print("\nALL_OK - full chatbot conversation handled end-to-end by the generic engine, Q&A history recorded")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
