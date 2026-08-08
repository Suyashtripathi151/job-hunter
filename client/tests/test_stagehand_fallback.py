"""
Verifies StagehandDetectionEngine's fallback chain: when the Stagehand
sidecar can't produce a usable answer (simulated here via a fake sidecar
that always raises, without spawning any real Node process), detection
must fall through to tier 2 - the existing, unmodified semantic DOM
probe (InteractionDetector) - and the chatbot loop must still answer
every question correctly, identically to the pure-Playwright path
exercised by test_chatbot_flow.py.

This never touches Node.js, npm, or a real Stagehand sidecar - it
injects a fake `_sidecar` object directly onto a real
StagehandDetectionEngine instance, so only the Python-side fallback
logic in interaction_engine/engines.py is under test.

Usage:
    python tests/test_stagehand_fallback.py
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config.config_manager import config

_tmp_db = Path(tempfile.gettempdir()) / "job_hunter_test_stagehand_fallback.db"
if _tmp_db.exists():
    _tmp_db.unlink()
config.set("app.db_file", str(_tmp_db), persist=False)

from playwright.async_api import async_playwright

from automation.application_flow import ApplicationFlow
from automation.interaction_engine.engines import StagehandDetectionEngine
from models.application import ApplicationStatus
from models.automation_settings import AutomationSettings
from models.job import JobListing
from models.profile import Profile
from automation.question_handler import QuestionHandler

FIXTURE = Path(__file__).parent / "fixtures" / "naukri_chatbot_sim.html"


class _AlwaysFailingSidecar:
    """Stands in for a Stagehand sidecar that's unreachable/misconfigured
    (e.g. Node missing, sidecar crashed, model unreachable) - every
    observe() call raises, forcing StagehandDetectionEngine.detect()
    through its retry budget and into the tier-2 DOM-probe fallback."""

    async def observe(self, *, selector: str, question: str, timeout_ms: int) -> dict:
        raise RuntimeError("simulated sidecar failure - Stagehand unreachable")


async def main() -> int:
    manual_prompts: list[str] = []

    async def manual_answer(mq) -> str:
        manual_prompts.append(mq.question)
        return "No"

    profile = Profile(current_city="Noida", pref_relocate="yes", experience_years=3)

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True, channel="chrome")
        page = await browser.new_page()
        await page.goto("about:blank")
        await page.set_content(FIXTURE.read_text(encoding="utf-8"))

        question_handler = QuestionHandler(profile, manual_answer)
        settings = AutomationSettings(scroll_like_human=False, random_mouse_movement=False, random_delay=False,
                                      delay_min_seconds=0, delay_max_seconds=1)

        stagehand_engine = StagehandDetectionEngine(page, stagehand_cfg={"max_retries": 1, "detect_timeout_ms": 500})
        stagehand_engine._sidecar = _AlwaysFailingSidecar()  # skip real initialize()/Node spawn

        flow = ApplicationFlow(page, question_handler, settings, detection_engine=stagehand_engine)

        job = JobListing(title="Sim Job", company="SimCo", job_link="https://example.com/sim-job")
        result = await flow._run_chatbot_loop(job)

        submitted = await page.evaluate("() => window.__submitted")
        await browser.close()

    print("Submitted answers:", submitted)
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

    if result is None or result.status != ApplicationStatus.APPLIED:
        failures.append(f"expected loop to end APPLIED via success marker, got {result}")

    if failures:
        for f in failures:
            print("FAIL:", f)
        return 1

    print("\nALL_OK - Stagehand sidecar failure fell back to the existing DOM probe "
          "and answered the full conversation correctly")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
