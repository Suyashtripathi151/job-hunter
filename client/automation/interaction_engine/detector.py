"""
Generic interaction detector: given a Playwright `scope` Locator (any
container - a chat message, a form section, a modal), finds the
interactive control(s) belonging to the *currently active* question
within it and classifies them.

Classification is driven entirely by semantic DOM signals gathered via
a single in-page JS probe - HTML tag, `type` attribute, ARIA `role`,
`contenteditable`, associated `<label>`/`aria-label`/`aria-labelledby`
text, and `aria-autocomplete` - never by CSS class names, which are the
first thing to break when a site redeploys with new build hashes (the
exact failure mode this project hit repeatedly with hand-picked Naukri
selectors).

Grouping (requirement: "if multiple input controls exist, group them by
their nearest common container so only controls belonging to the active
question are processed") is done in-page too: candidates are walked
up their ancestor chain to the smallest container that holds more than
one of them, and the group that appears *last* in DOM order is treated
as the active question - new questions are appended to the end of a
chat transcript, so their controls are always the most recent additions.
"""

from __future__ import annotations

from typing import Any

from playwright.async_api import Locator, Page

from automation.interaction_engine.types import Interaction, InteractionOption, InteractionType
from utils.logger import get_logger

logger = get_logger(__name__)

# Executed in-page via `scope.evaluate(...)`. Tags every visible
# candidate control with a temporary `data-jh-iid` attribute so Python
# can build precise Locators afterward, without needing to compute a
# CSS selector path back in Python.
_PROBE_JS = r"""
(scopeEl) => {
    function isVisible(el) {
        const rect = el.getBoundingClientRect();
        if (rect.width <= 0 || rect.height <= 0) return false;
        const style = window.getComputedStyle(el);
        return style.visibility !== 'hidden' && style.display !== 'none';
    }

    const CANDIDATE_SELECTOR = [
        'input', 'textarea', 'select', 'button',
        '[contenteditable="true"]', '[role]'
    ].join(',');

    const allNodes = Array.from(scopeEl.querySelectorAll('*'));
    const domIndex = new Map();
    allNodes.forEach((el, i) => domIndex.set(el, i));

    // listbox/option excluded deliberately: a combobox's suggestion
    // list is frequently rendered lazily (only after the user types),
    // so treating it as a static candidate is unreliable - the
    // combobox's own input/trigger is the real, always-present control
    // (see InteractionType.COMBOBOX / handle_combobox, which resolves
    // matching options dynamically at answer-time instead).
    const IGNORED_ROLES = new Set(['presentation', 'none', 'group', 'list', 'listitem', 'document', 'region', 'listbox', 'option']);
    let allCandidates = Array.from(scopeEl.querySelectorAll(CANDIDATE_SELECTOR)).filter(isVisible);
    allCandidates = allCandidates.filter(el => {
        const role = (el.getAttribute('role') || '').toLowerCase();
        if (!role) return true;
        return !IGNORED_ROLES.has(role);
    });
    // Drop disabled controls - never a valid target to answer into.
    allCandidates = allCandidates.filter(el => !el.disabled && el.getAttribute('aria-disabled') !== 'true');

    // Identify a plausible confirm/submit control FIRST and exclude it
    // from the candidates used for grouping/classification below -
    // otherwise a trailing "Save"/"Send" button (common: sits as its
    // own un-grouped sibling, appended after the actual answer
    // control(s)) gets picked as "the active question" purely because
    // it's last in DOM order, masking the real control entirely.
    //
    // Search space is wider than the answer-control candidates: many
    // real widgets implement their confirm button as a bare
    // keyboard-focusable div (e.g. <div class="sendMsg" tabindex="0">
    // Save</div> - observed live) with no role or button tag at all,
    // so [tabindex] elements are considered here too. Only leaf-most
    // matches count ("exact" text equality is required for these
    // roleless elements), keeping a container that merely *contains*
    // the word "save" somewhere from being misidentified.
    const CONFIRM_KEYWORDS = ['save', 'submit', 'send', 'next', 'continue', 'done', 'ok', 'confirm', 'apply'];
    const confirmSearchSpace = Array.from(
        scopeEl.querySelectorAll('button, [role="button"], input[type="submit"], [tabindex]')
    ).filter(isVisible);
    let confirmEl = null;
    for (const el of confirmSearchSpace) {
        const isButtonish = el.tagName === 'BUTTON' || el.getAttribute('role') === 'button' ||
            (el.tagName === 'INPUT' && (el.getAttribute('type') || '').toLowerCase() === 'submit');
        const text = (el.textContent || el.value || el.getAttribute('aria-label') || '').trim().toLowerCase();
        if (!text || text.length > 30) continue;
        const matches = isButtonish
            ? CONFIRM_KEYWORDS.some(k => text === k || text.includes(k))
            : CONFIRM_KEYWORDS.some(k => text === k);  // roleless focusable: exact text only
        if (matches) {
            confirmEl = el;
            break;
        }
    }

    const candidates = allCandidates.filter(el => el !== confirmEl);

    let confirmIid = null;
    if (confirmEl) {
        if (!confirmEl.hasAttribute('data-jh-iid')) {
            confirmEl.setAttribute('data-jh-iid', 'jh-confirm-' + Math.random().toString(36).slice(2));
        }
        confirmIid = confirmEl.getAttribute('data-jh-iid');
    }

    if (candidates.length === 0) return { groups: [], confirmIid };

    candidates.forEach((el, i) => {
        if (!el.hasAttribute('data-jh-iid')) el.setAttribute('data-jh-iid', 'jh-' + i + '-' + Math.random().toString(36).slice(2));
    });

    function groupKeyFor(el) {
        let node = el.parentElement;
        let levels = 0;
        while (node && node !== scopeEl && levels < 6) {
            const count = candidates.filter(v => node.contains(v)).length;
            if (count > 1) {
                if (!node.hasAttribute('data-jh-gid')) {
                    node.setAttribute('data-jh-gid', 'jhg-' + Math.random().toString(36).slice(2));
                }
                return node.getAttribute('data-jh-gid');
            }
            node = node.parentElement;
            levels++;
        }
        return 'solo-' + el.getAttribute('data-jh-iid');
    }

    function labelFor(el) {
        if (el.id) {
            const lab = scopeEl.querySelector('label[for="' + CSS.escape(el.id) + '"]');
            if (lab && lab.textContent.trim()) return lab.textContent.trim();
        }
        const closestLabel = el.closest('label');
        if (closestLabel && closestLabel.textContent.trim()) return closestLabel.textContent.trim();
        const ariaLabel = el.getAttribute('aria-label');
        if (ariaLabel && ariaLabel.trim()) return ariaLabel.trim();
        const labelledBy = el.getAttribute('aria-labelledby');
        if (labelledBy) {
            const ref = document.getElementById(labelledBy);
            if (ref && ref.textContent.trim()) return ref.textContent.trim();
        }
        if (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA' || el.tagName === 'SELECT') {
            return (el.getAttribute('placeholder') || '').trim();
        }
        return (el.textContent || '').trim();
    }

    const groups = new Map();
    candidates.forEach(el => {
        const key = groupKeyFor(el);
        if (!groups.has(key)) groups.set(key, []);
        groups.get(key).push(el);
    });

    const groupList = [];
    for (const [key, els] of groups.entries()) {
        const items = els.map(el => ({
            iid: el.getAttribute('data-jh-iid'),
            tag: el.tagName.toLowerCase(),
            type: (el.getAttribute('type') || '').toLowerCase(),
            role: (el.getAttribute('role') || '').toLowerCase(),
            contenteditable: el.getAttribute('contenteditable') === 'true',
            name: el.getAttribute('name') || '',
            checked: !!el.checked,
            selected: !!el.selected,
            label: labelFor(el),
            placeholder: (el.getAttribute('placeholder') || '').trim(),
            ariaAutocomplete: (el.getAttribute('aria-autocomplete') || '').trim(),
            domOrder: domIndex.has(el) ? domIndex.get(el) : -1,
        }));
        const maxOrder = Math.max(...items.map(it => it.domOrder));
        groupList.push({ key, items, order: maxOrder });
    }
    groupList.sort((a, b) => a.order - b.order);

    return { groups: groupList, confirmIid };
}
"""

_TEXTLIKE_INPUT_TYPES = frozenset({"", "text", "email", "tel", "search", "url", "password", "number"})
_NON_INPUT_CLICKABLE_TAGS = frozenset({"button", "a", "div", "span", "li"})


class InteractionDetector:
    def __init__(self, page: Page):
        self.page = page

    async def detect(self, scope: Locator, question: str = "") -> Interaction:
        try:
            probe: dict[str, Any] = await scope.evaluate(_PROBE_JS)
        except Exception as exc:
            logger.warning("Interaction probe failed: %s", exc)
            return Interaction(type=InteractionType.UNKNOWN, question=question, scope=scope)

        groups = probe.get("groups") or []
        confirm_iid = probe.get("confirmIid")
        confirm_locator = scope.locator(f'[data-jh-iid="{confirm_iid}"]') if confirm_iid else None

        if not groups:
            interaction = Interaction(type=InteractionType.UNKNOWN, question=question, scope=scope)
        else:
            active_group = groups[-1]
            interaction = self._classify(scope, active_group["items"], question)

        interaction.confirm_locator = confirm_locator

        if interaction.type == InteractionType.UNKNOWN:
            interaction.debug_html = await self._safe_outer_html(scope)
            interaction.debug_accessibility = await self._safe_accessibility(scope)
            if not groups:
                interaction.metadata["reason"] = "no interactive controls found in scope"

        return interaction

    def _classify(self, scope: Locator, items: list[dict], question: str) -> Interaction:
        def loc(iid: str) -> Locator:
            return scope.locator(f'[data-jh-iid="{iid}"]')

        if not items:
            return Interaction(type=InteractionType.UNKNOWN, question=question, scope=scope)

        # Native radio group.
        if all(it["tag"] == "input" and it["type"] == "radio" for it in items):
            options = [
                InteractionOption(label=it["label"] or it["name"] or it["type"], locator=loc(it["iid"]), value=it["name"], selected=it["checked"])
                for it in items
            ]
            return Interaction(type=InteractionType.RADIO, question=question, scope=scope, options=options)

        # Native checkbox group (a single checkbox reads as a toggle).
        if all(it["tag"] == "input" and it["type"] == "checkbox" for it in items):
            options = [InteractionOption(label=it["label"], locator=loc(it["iid"]), selected=it["checked"]) for it in items]
            if len(options) == 1:
                return Interaction(type=InteractionType.TOGGLE, question=question, scope=scope, options=options, locator=options[0].locator)
            return Interaction(type=InteractionType.CHECKBOX, question=question, scope=scope, options=options, multiple=True)

        if len(items) == 1:
            item = items[0]
            iid = item["iid"]

            if item["tag"] == "select":
                return Interaction(type=InteractionType.DROPDOWN, question=question, scope=scope, locator=loc(iid))

            if item["role"] == "switch":
                return Interaction(type=InteractionType.TOGGLE, question=question, scope=scope, locator=loc(iid))

            if item["role"] == "combobox" or item["ariaAutocomplete"]:
                return Interaction(type=InteractionType.COMBOBOX, question=question, scope=scope, locator=loc(iid))

            if item["type"] == "date":
                return Interaction(type=InteractionType.DATE, question=question, scope=scope, locator=loc(iid))

            if item["type"] == "file":
                return Interaction(type=InteractionType.FILE, question=question, scope=scope, locator=loc(iid))

            if item["tag"] == "textarea":
                return Interaction(type=InteractionType.TEXTAREA, question=question, scope=scope, locator=loc(iid))

            if (item["tag"] == "input" and item["type"] in _TEXTLIKE_INPUT_TYPES) or item["contenteditable"]:
                return Interaction(type=InteractionType.TEXT, question=question, scope=scope, locator=loc(iid))

        # Multiple clickable, non-native-input elements (chip/button-style options).
        if len(items) > 1 and all(it["tag"] in _NON_INPUT_CLICKABLE_TAGS or it["role"] == "button" for it in items):
            options = [InteractionOption(label=it["label"], locator=loc(it["iid"])) for it in items if it["label"]]
            if options:
                return Interaction(type=InteractionType.BUTTONS, question=question, scope=scope, options=options)

        return Interaction(type=InteractionType.UNKNOWN, question=question, scope=scope, metadata={"raw_items": items})

    @staticmethod
    async def _safe_outer_html(scope: Locator) -> str | None:
        # Capture the TAIL of the scope, not the head: for a chat-style
        # widget the interactive control for the *current* question sits
        # at the bottom, after all the prior conversation - slicing from
        # the front just captured message history and cut off the actual
        # widget markup we need to add support for.
        try:
            return await scope.evaluate("el => el.outerHTML.slice(-6000)")
        except Exception:
            return None

    async def _safe_accessibility(self, scope: Locator) -> Any | None:
        try:
            handle = await scope.element_handle()
            if not handle:
                return None
            return await self.page.accessibility.snapshot(root=handle)
        except Exception:
            return None
