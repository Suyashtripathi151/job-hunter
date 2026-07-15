"""
Single source of truth for every CSS/text selector the bot uses on
naukri.com.

Naukri changes its markup periodically. Rather than hunt through the
automation package when a selector breaks, update the constants below -
every module in `automation/` imports from here instead of hardcoding
selectors inline. Most lookups are expressed as an ordered list of
candidate selectors; `automation/dom_utils.py`-style "first match wins"
helpers (see `browser_manager.first_matching_locator`) try each in turn
so a single markup tweak on Naukri's side doesn't take the whole flow
down.
"""

from __future__ import annotations

# ---------------------------------------------------------------------- #
# Login / session
# ---------------------------------------------------------------------- #

LOGIN_URL = "https://www.naukri.com/nlogin/login"

# Present only when the user is authenticated (top-right avatar/menu).
# Verified live: Naukri changed the drawer element's tag, so the old
# `div.nI-gNb-drawer__icon` matched nothing even while logged in and the
# app wrongly reported "logged out". These are tag-agnostic and anchored
# on things that only exist for an authenticated user (profile link,
# avatar image, the menu drawer icon) - kept as a list so one more
# markup tweak on Naukri's side doesn't break login detection entirely.
LOGGED_IN_MARKERS = [
    "a[href*='mnjuser/profile']",
    "img.nI-gNb-icon-img",
    ".nI-gNb-drawer__icon",
    "a[title='View Profile']",
]

# Present only when the user is NOT authenticated (a Login link/button in
# the top nav). Used as a corroborating signal: if none of the
# logged-in markers match BUT no login control is present either (e.g. a
# transient markup change), we treat the session as logged in rather
# than falsely bouncing the user to log in again.
LOGGED_OUT_MARKERS = [
    "a[href*='/nlogin/login']",
    "div.nI-gNb-log-reg",
    "a#login_Layer",
]

# Present on the login page / login modal.
LOGIN_FORM_MARKERS = [
    "#login_Layer",
    "input#usernameField",
    "input[placeholder='Enter your active Email ID / Username']",
]

# CAPTCHA / OTP challenge widgets - if any of these are visible we must
# pause and let the human solve it. We never attempt to solve or bypass
# these ourselves.
CHALLENGE_MARKERS = [
    "iframe[src*='recaptcha']",
    "div.g-recaptcha",
    "input[placeholder*='OTP']",
    "text=Verify you are human",
]

# ---------------------------------------------------------------------- #
# Search / results page
# ---------------------------------------------------------------------- #
#
# Search itself navigates straight to a constructed results URL (see
# JobSearchEngine._build_search_url) rather than driving the homepage
# search bar, so no keyword/location input selectors are needed here.

JOB_CARD = [
    "div.srp-jobtuple-wrapper",
    "article.jobTuple",
    "div.jobTuple",
]
JOB_TITLE = ["a.title", "a.title.ellipsis"]
JOB_COMPANY = ["a.comp-name", "a.subTitle.ellipsis"]
JOB_LOCATION = ["span.locWdth", "span.ellipsis.locWdth", "li.location"]
JOB_EXPERIENCE = ["span.expwdth", "li.experience"]
JOB_SALARY = ["span.sal", "li.salary"]
JOB_SKILLS_TAGS = ["ul.tags-gt li", "div.tags-gt li"]
JOB_POSTED_TEXT = ["span.job-post-day", "div.type.br2.fleft.grey-text"]
JOB_ALREADY_APPLIED_TAG = ["div.already-applied", "span.already-applied"]

# Verified live: Previous and Next share the exact same class
# (styles_btn-secondary__2AsIP), with Previous appearing first in DOM
# order and disabled via a bare `disabled` attribute on page 1. A plain
# class selector's `.first` always resolved to the disabled Previous
# link, silently breaking pagination past page 1. Disambiguated by text
# instead, which is stable regardless of which page/DOM-order state
# either button is in.
NEXT_PAGE_BUTTON = [
    "a.styles_btn-secondary__2AsIP:has-text('Next')",
    "a[href]:has-text('Next')",
]

# ---------------------------------------------------------------------- #
# Results page filter sidebar
# ---------------------------------------------------------------------- #
#
# Naukri has NO "Easy Apply" badge or filter chip anywhere in the current
# UI (verified against a live search - the word "apply" only shows up in
# unrelated nav/meta text). Whether a job applies directly on Naukri vs.
# redirects to an external company site can only be determined by
# actually opening the job and clicking Apply - see
# application_flow.py:_external_apply_detected(). Do not reintroduce a
# card-level "easy apply" pre-filter.
#
# Work-mode checkboxes use a stable `id="chk-<Label>-wfhType-"` pattern
# even though their surrounding classes are hashed CSS-module names that
# will change on every Naukri deploy.
WORK_MODE_CHECKBOX_IDS = {
    "office": "chk-Work from office-wfhType-",
    "hybrid": "chk-Hybrid-wfhType-",
    "remote": "chk-Remote-wfhType-",
}

# The "Freshness" (posted-within) control is a custom dropdown: click the
# button to open it, then click the option by its stable `data-id`.
FRESHNESS_DROPDOWN_BUTTON = "button#filter-freshness"
FRESHNESS_OPTION_DATA_ID = {
    "today": "filter-freshness-1",
    "3days": "filter-freshness-3",
    "7days": "filter-freshness-7",
}

# ---------------------------------------------------------------------- #
# Job detail page / apply flow
# ---------------------------------------------------------------------- #

# Verified live on 4 real job listings: the Apply button is
# consistently `button#apply-button` with text "Apply".
APPLY_BUTTON = [
    "button#apply-button",
    "button.apply-button",
    "button:has-text('Apply')",
]
# Verified live: the exact same element confirms both "you already
# applied to this job" (checked before clicking Apply) and "this
# application just succeeded" (checked after Apply on jobs with no
# further screening questions - see APPLY_SUCCESS_MARKERS below). The
# `id="already-applied"` is a real id, not a hashed CSS-module class,
# so it should stay stable across Naukri redeploys.
ALREADY_APPLIED_BANNER = [
    "#already-applied",
    "span.already-applied",
]
# A text-based fallback only - the authoritative signal for "this job
# redirects to an external company site" is a *new browser tab opening*
# on Apply click, handled directly in application_flow.py via
# `context.expect_page(...)` around the click. This text pattern is
# unverified and kept only as a secondary check for jobs that show an
# inline warning instead of opening a new tab.
COMPANY_SITE_APPLY_WARNING = [
    "text=This action will open a new window",
]

# Naukri's chatbot follow-up questionnaire that appears after clicking
# Apply for jobs with screening questions. Verified live on 4 real jobs
# (Infosys x2, Persistent, Kivi Tronics Consulting) - identical markup
# across all of them:
#   <div class="chatbot_Drawer ..."><div class="chatbot_DrawerContentWrapper">
#     ...
#     <li class="botItem chatbot_ListItem"><div class="botMsg msg"><div><span>{question text}</span></div></div></li>
#     ...
#     <div id="...InputBox" class="chatbot_SendMessageContainer">  (or "d-none chatbot_SendMessageContainer" when this question is NOT free-text - see single-select below)
#       <div class="textArea" contenteditable="true" data-placeholder="Type message here..."></div>
#     </div>
#     <div class="send ..."><div class="sendMsg" tabindex="0">Save</div></div>
# Observed real free-text questions: "Current Location", "How many years
# of experience do you have in <Skill>?". Observed real single-choice
# question (Kivi Tronics job): native radio inputs + labels (always
# including a "Skip this question" option), with the text input hidden
# via `d-none` and the same shared "Save" button confirming the choice.
#
# Per-widget interaction (which control to fill/click and how) is now
# handled generically by automation/interaction_engine/, which
# classifies controls from semantic DOM info (tag/type/role/labels)
# rather than these CSS classes - the selectors below are only the
# chatbot's stable *landmarks*: the drawer container the engine scopes
# its detection to, the message text to read questions from, and the
# shared send/save fallback.
CHATBOT_CONTAINER = ["div.chatbot_DrawerContentWrapper", "div.chatbot_Drawer"]
CHATBOT_QUESTION_TEXT = ["div.botMsg span"]
CHATBOT_SEND_BUTTON = ["div.sendMsg"]
CHATBOT_CLOSE_BUTTON = ["div.crossIcon.chatBot-ic-cross", "div.chatBot-ic-cross"]
CHATBOT_SKIP_QUESTION_TEXT = "Skip this question"

CHATBOT_SUBMIT_APPLICATION = ["text=Submit Application", "button:has-text('Submit')"]
RESUME_UPLOAD_INPUT = ["input#attachCV", "input[type='file'][name='file']", "input.chatbot_Uploader"]
RESUME_UPLOAD_SUCCESS = ["text=Resume uploaded successfully", "div.upload-success"]

# Verified live on 2 real jobs with NO screening questions at all: Apply
# completes immediately (no chatbot ever appears) and this exact
# "already-applied" element is what confirms success - same selector as
# ALREADY_APPLIED_BANNER above.
APPLY_SUCCESS_MARKERS = ALREADY_APPLIED_BANNER
MANDATORY_FIELD_ERROR = ["div.error-txt", "span.error-message"]

# ---------------------------------------------------------------------- #
# Applied jobs / profile page (used for reconciliation, optional)
# ---------------------------------------------------------------------- #

PROFILE_APPLIED_JOBS_LINK = ["a[title='Applications']", "a:has-text('My Applications')"]
