"""
Pluggable *detection* engines for the chatbot interaction loop.

Only detection - working out which `Interaction` (type + locator +
options, see types.py) corresponds to the currently active question -
is pluggable. Execution (`executor.submit_answer`) is shared by every
engine unconditionally: both engines act on the same local Playwright
`Page`/`Locator` objects (the Stagehand engine's sidecar is CDP-attached
to that same browser, not a separate one), so there is nothing about
*how an action is performed* that varies per engine - see the plan
doc's "Key design decision" for the full rationale. This is also why
`ApplicationFlow`, `executor.py`, and `types.py` need no changes at all
for Stagehand support.

`create_detection_engine()` is the single seam naukri_bot.py uses to
build whichever engine `automation_engine.engine` selects.
"""

from __future__ import annotations

import time
from typing import Any, Protocol, runtime_checkable

from playwright.async_api import Locator, Page

from automation.interaction_engine.detector import _PROBE_JS, InteractionDetector
from automation.interaction_engine.types import Interaction, InteractionOption, InteractionType
from config.config_manager import config
from utils.logger import get_logger

logger = get_logger(__name__)


@runtime_checkable
class DetectionEngine(Protocol):
    async def initialize(self) -> None: ...

    async def detect(self, scope: Locator, question: str = "") -> Interaction: ...

    async def rebind(self, page: Page) -> None: ...

    async def shutdown(self) -> None: ...


class PlaywrightDetectionEngine:
    """Default engine - unmodified behavior of today's semantic DOM
    probe. Every existing call site (including ApplicationFlow's default
    when no engine is injected) resolves to this class."""

    name = "playwright"

    def __init__(self, page: Page):
        self._detector = InteractionDetector(page)

    async def initialize(self) -> None:
        pass

    async def detect(self, scope: Locator, question: str = "") -> Interaction:
        return await self._detector.detect(scope, question)

    async def rebind(self, page: Page) -> None:
        self._detector = InteractionDetector(page)

    async def shutdown(self) -> None:
        pass


def _fuzzy_score(question: str, items: list[dict]) -> float:
    """Word-overlap score between the question text and every candidate
    item's label/placeholder in a probe group. Used only as a last-resort
    re-ranking of DOM groups (see StagehandDetectionEngine tier 4) - the
    normal semantic probe already picks a group deterministically (the
    one last in DOM order), so this only matters when that heuristic
    picked the wrong one."""
    q_words = {w for w in question.lower().split() if len(w) > 2}
    if not q_words:
        return 0.0
    text = " ".join((it.get("label") or "") + " " + (it.get("placeholder") or "") for it in items).lower()
    item_words = {w for w in text.split() if len(w) > 2}
    if not item_words:
        return 0.0
    overlap = q_words & item_words
    return len(overlap) / len(q_words)


class StagehandDetectionEngine:
    """AI-assisted detection with a bounded fallback chain:

    1. Ask the Stagehand sidecar to observe `scope` for the control(s)
       answering `question`.
    2. Timeout/error/low confidence -> existing semantic DOM probe
       (InteractionDetector.detect), unchanged from the Playwright
       engine - this *is* "fallback to existing Playwright semantic
       locators".
    3. Still unknown -> accessibility-tree pass: match a node's
       accessible role/name against the question.
    4. Still unknown -> fuzzy re-ranking of the DOM-probe's candidate
       groups (see _fuzzy_score) instead of trusting DOM order alone.
    5. Still unknown -> UNKNOWN, exactly like today; ApplicationFlow's
       existing UNKNOWN handling already fails the job for manual
       review, so no new "give up" logic is needed here.

    Every attempt records {engine, model, provider, confidence, retries,
    execution_time_ms, reasoning} into Interaction.metadata for logging
    (see application_flow.py::_record_qa).
    """

    name = "stagehand"
    MIN_CONFIDENCE = 0.55

    def __init__(self, page: Page, stagehand_cfg: dict, cdp_endpoint: str | None = None):
        self.page = page
        self.cfg = stagehand_cfg
        self.cdp_endpoint = cdp_endpoint
        self._fallback_detector = InteractionDetector(page)
        self._sidecar = None  # set in initialize()

    async def initialize(self) -> None:
        # Imported lazily so importing this module never requires the
        # sidecar client (and its subprocess machinery) unless Stagehand
        # is actually selected.
        from automation.stagehand_client import StagehandSidecarClient

        if not self.cdp_endpoint:
            raise RuntimeError(
                "Stagehand engine requires a CDP endpoint - BrowserManager.start() "
                "must be called with enable_cdp=True when this engine is selected."
            )
        self._sidecar = StagehandSidecarClient(self.cfg)
        await self._sidecar.start(cdp_endpoint=self.cdp_endpoint)

    async def rebind(self, page: Page) -> None:
        self.page = page
        self._fallback_detector = InteractionDetector(page)
        if self._sidecar is not None:
            await self._sidecar.rebind_page(page)

    async def shutdown(self) -> None:
        if self._sidecar is not None:
            await self._sidecar.stop()

    async def detect(self, scope: Locator, question: str = "") -> Interaction:
        start = time.monotonic()
        retries = 0
        max_retries = int(self.cfg.get("max_retries", 2))
        timeout_ms = int(self.cfg.get("detect_timeout_ms", 8000))

        scope_selector = await self._tag_scope(scope)
        reasoning = ""
        confidence = 0.0

        for attempt in range(max_retries + 1):
            retries = attempt
            try:
                response = await self._sidecar.observe(
                    selector=scope_selector, question=question, timeout_ms=timeout_ms,
                )
            except Exception as exc:
                logger.warning("Stagehand observe() failed (attempt %d): %s", attempt + 1, exc)
                continue  # transport/timeout error - worth retrying

            if response and response.get("elements"):
                confidence = float(response.get("confidence", 0.0))
                reasoning = response.get("reasoning", "")
                if confidence >= self.MIN_CONFIDENCE:
                    interaction = await self._interaction_from_stagehand(scope, question, response)
                    if interaction is not None:
                        self._attach_metadata(
                            interaction, tier="stagehand", confidence=confidence, retries=retries,
                            start=start, reasoning=reasoning,
                        )
                        return interaction
            break  # a genuine (low-confidence/empty/unmapped) response - retrying won't help, go to fallback tiers

        # Tier 2: existing semantic DOM probe, unchanged.
        interaction = await self._fallback_detector.detect(scope, question)
        if interaction.type != InteractionType.UNKNOWN:
            self._attach_metadata(interaction, tier="dom_probe", confidence=0.0, retries=retries, start=start)
            return interaction

        # Tier 3: accessibility-tree role/name match.
        interaction = await self._detect_via_accessibility(scope, question)
        if interaction is not None:
            self._attach_metadata(interaction, tier="accessibility", confidence=0.0, retries=retries, start=start)
            return interaction

        # Tier 4: fuzzy re-ranking of the DOM probe's candidate groups.
        interaction = await self._detect_via_fuzzy_groups(scope, question)
        if interaction is not None:
            self._attach_metadata(interaction, tier="fuzzy", confidence=0.0, retries=retries, start=start)
            return interaction

        # Tier 5: give up - identical UNKNOWN handling to today.
        unknown = Interaction(type=InteractionType.UNKNOWN, question=question, scope=scope)
        self._attach_metadata(unknown, tier="none", confidence=0.0, retries=retries, start=start)
        return unknown

    @staticmethod
    async def _tag_scope(scope: Locator) -> str:
        """Tags `scope` with a unique attribute so the Node sidecar
        (a separate process, CDP-attached to the same page) can locate
        the exact same DOM element the Python side means."""
        marker = f"jh-scope-{id(scope)}-{int(time.time() * 1000) % 100000}"
        await scope.evaluate("(el, m) => el.setAttribute('data-jh-scope', m)", marker)
        return f'[data-jh-scope="{marker}"]'

    async def _interaction_from_stagehand(
        self, scope: Locator, question: str, response: dict
    ) -> Interaction | None:
        """Maps the sidecar's response (a primary element plus optional
        options, each described by an xpath resolvable on `scope.page`)
        onto the shared `Interaction` dataclass so the rest of the app -
        submit_answer(), ApplicationFlow - needs no Stagehand awareness
        at all."""
        page = scope.page
        elements = response.get("elements") or []
        if not elements:
            return None

        kind = (elements[0].get("kind") or "").lower()
        kind_map = {
            "text": InteractionType.TEXT, "textarea": InteractionType.TEXTAREA,
            "radio": InteractionType.RADIO, "checkbox": InteractionType.CHECKBOX,
            "dropdown": InteractionType.DROPDOWN, "select": InteractionType.DROPDOWN,
            "combobox": InteractionType.COMBOBOX, "buttons": InteractionType.BUTTONS,
            "toggle": InteractionType.TOGGLE, "switch": InteractionType.TOGGLE,
            "date": InteractionType.DATE, "file": InteractionType.FILE,
        }
        itype = kind_map.get(kind)
        if itype is None:
            return None

        def locator_for(xpath: str) -> Locator:
            return page.locator(f"xpath={xpath}")

        if itype in (InteractionType.RADIO, InteractionType.CHECKBOX, InteractionType.BUTTONS):
            options = [
                InteractionOption(label=el.get("label") or "", locator=locator_for(el["xpath"]))
                for el in elements if el.get("xpath") and el.get("label")
            ]
            if not options:
                return None
            return Interaction(type=itype, question=question, scope=scope, options=options,
                                multiple=itype == InteractionType.CHECKBOX)

        primary = elements[0]
        if not primary.get("xpath"):
            return None
        return Interaction(type=itype, question=question, scope=scope, locator=locator_for(primary["xpath"]))

    async def _detect_via_accessibility(self, scope: Locator, question: str) -> Interaction | None:
        snapshot = await self._fallback_detector._safe_accessibility(scope)
        if not snapshot:
            return None
        q_words = {w for w in question.lower().split() if len(w) > 2}

        editable_roles = {
            "textbox": InteractionType.TEXT, "searchbox": InteractionType.TEXT,
            "combobox": InteractionType.COMBOBOX, "switch": InteractionType.TOGGLE,
            "checkbox": InteractionType.CHECKBOX, "radio": InteractionType.RADIO,
        }

        best_node, best_score, best_role = None, 0.0, None
        stack = [snapshot]
        while stack:
            node = stack.pop()
            role = (node.get("role") or "").lower()
            if role in editable_roles:
                name = (node.get("name") or "").lower()
                name_words = {w for w in name.split() if len(w) > 2}
                score = len(q_words & name_words) if name_words else 0
                if score >= best_score:
                    best_node, best_score, best_role = node, score, role
            stack.extend(node.get("children") or [])

        if best_node is None:
            return None
        role = best_role
        name = best_node.get("name") or ""
        try:
            locator = scope.page.get_by_role(role, name=name, exact=False).first
            if await locator.count() == 0:
                return None
        except Exception:
            return None

        itype = editable_roles[role]
        if itype in (InteractionType.CHECKBOX, InteractionType.RADIO):
            return Interaction(type=itype, question=question, scope=scope,
                                options=[InteractionOption(label=name, locator=locator)])
        return Interaction(type=itype, question=question, scope=scope, locator=locator)

    async def _detect_via_fuzzy_groups(self, scope: Locator, question: str) -> Interaction | None:
        try:
            probe: dict[str, Any] = await scope.evaluate(_PROBE_JS)
        except Exception:
            return None
        groups = probe.get("groups") or []
        if not groups:
            return None
        best = max(groups, key=lambda g: _fuzzy_score(question, g["items"]))
        if _fuzzy_score(question, best["items"]) <= 0:
            return None
        interaction = self._fallback_detector._classify(scope, best["items"], question)
        if interaction.type == InteractionType.UNKNOWN:
            return None
        return interaction

    def _attach_metadata(
        self, interaction: Interaction, *, tier: str, confidence: float, retries: int, start: float, reasoning: str = "",
    ) -> None:
        interaction.metadata.update({
            "engine": "stagehand",
            "provider": self.cfg.get("provider", ""),
            "model": self.cfg.get("model") or self.cfg.get("ollama_model", ""),
            "detection_tier": tier,
            "confidence": confidence,
            "retries": retries,
            "execution_time_ms": int((time.monotonic() - start) * 1000),
            "reasoning": reasoning,
        })


def create_detection_engine(page: Page, cdp_endpoint: str | None = None) -> DetectionEngine:
    """The one seam naukri_bot.py needs: build whichever engine
    automation_engine.engine selects. Unknown/missing config values fall
    back to Playwright, matching "Playwright (Default)" in Settings.
    `cdp_endpoint` (from BrowserManager.cdp_endpoint) is required when
    the selected engine is Stagehand - see StagehandDetectionEngine."""
    engine_name = config.get("automation_engine.engine", "playwright")
    if engine_name == "stagehand":
        stagehand_cfg = config.get("automation_engine.stagehand", {}) or {}
        return StagehandDetectionEngine(page, stagehand_cfg, cdp_endpoint=cdp_endpoint)
    return PlaywrightDetectionEngine(page)
