# Job Hunter - Naukri Application Automation

A desktop application that automates applying to **Easy Apply** jobs on
[naukri.com](https://www.naukri.com) using **your own account**, based on
filters and preferences you configure once.

## Important: what this tool does and does not do

- It automates the *repetitive clicking* of an application flow you would
  otherwise do yourself: searching, filtering, opening jobs, uploading a
  resume, answering standard screening questions, and clicking submit.
- It **never** attempts to bypass CAPTCHAs, OTP/MFA, or Naukri's rate
  limiting. Whenever one of those appears, the bot **pauses** and asks
  you, in the app, to complete it manually in the visible browser window.
  Automation resumes only after you confirm.
- It reuses your logged-in browser session (stored locally in
  `data/browser_profile/`) so you don't have to log in every run - exactly
  like staying logged into Naukri in your normal browser.
- Profile, resumes, filters, and applied-job history stay on your
  machine in a local SQLite database. The app additionally talks to the
  Job Hunter backend for **account licensing, usage limits, AI question
  answering, and your screening-answer memory** (see "Account &
  licensing" below) - AI API keys never live on your machine.
- Automating a site is subject to that site's Terms of Service. You are
  responsible for using this tool in a way that complies with Naukri's
  terms and for keeping your usage reasonable (the built-in delays, daily
  caps, and pacing controls exist for that reason - don't disable them
  and blast through hundreds of applications an hour).

## Tech stack

- Python 3.12
- Playwright (async) for browser automation
- CustomTkinter for the desktop GUI
- SQLite for local storage
- PyInstaller for packaging into a standalone `.exe`

## Project structure

```
client/
  main.py                  Entry point (sign-in gate, then GUI)
  requirements.txt
  job_hunter.spec           PyInstaller build spec
  config/
    default_config.json     Baseline app settings (incl. server.base_url)
    config_manager.py       Loads/merges config.json overrides
  api/
    client.py                Backend HTTP client (JWT + auto token refresh)
    session_store.py         Tokens + cached license (data/session.json)
    license.py                Offline-grace evaluation
    outbox.py                 Durable retry queue for offline reports
    sync.py                   Answer-memory sync with the server
  database/
    schema.sql               SQLite schema
    db_manager.py             All CRUD access, single connection, thread-safe
  models/                    Typed dataclasses (Profile, JobFilters, ...)
  automation/
    backend_ai.py              Server-proxied AI question answering
    browser_manager.py        Playwright lifecycle + persistent session
    human_behavior.py         Randomized delay / scroll / mouse movement
    naukri_selectors.py       Every CSS/text selector, centralized
    job_search.py              Search + scrape + client-side filter safety net
    question_handler.py        Answers screening questions from profile/memory
    resume_selector.py         Keyword-based resume picker
    application_flow.py        Click Apply -> chatbot Q&A -> upload -> submit
    naukri_bot.py               Orchestrates a full run
    controller.py               Thread-safe bridge to the GUI
    scheduler.py                Daily/hourly/custom run scheduler
  gui/
    app.py                     Main window, tab wiring, event polling
    tabs/                      Dashboard, Profile, Filters, Resume, Automation,
                                Applied Jobs, Logs, Settings
    widgets/                   Reusable form helpers + dark Treeview table
  utils/                      Logger, notifications, CSV export, validators
  data/                       SQLite DB + browser session (created at runtime)
  logs/                       Rotating log files (created at runtime)
  exports/                    CSV exports (created at runtime)
  resumes/                    Uploaded resume files (created at runtime)
```

## Installation

1. **Install Python 3.12** if you don't already have it.

2. **Create and activate a virtual environment** (recommended):

   ```powershell
   python -m venv .venv
   .venv\Scripts\Activate.ps1
   ```

3. **Install dependencies:**

   ```powershell
   pip install -r requirements.txt
   ```

4. **Install the Playwright browser binary** (one-time; downloads Chromium):

   ```powershell
   playwright install chromium
   ```

   By default the app tries to launch your installed Google Chrome
   (`browser.channel = "chrome"` in Settings) and falls back to the
   bundled Chromium automatically if Chrome isn't found.

## Running

```powershell
python main.py
```

On first run the app creates `data/`, `logs/`, `exports/`, and
`resumes/` next to `main.py`, plus a local SQLite database at
`data/job_hunter.db`.

### Account & licensing

On launch the app shows a **sign-in window**: use the account an admin
created for you in the Job Hunter admin panel. The server address comes
from `server.base_url` in `config/default_config.json` (override it in
`config.json` next to the app).

- Your plan controls the **daily application cap** and **AI request
  limits**; the server enforces them regardless of local settings (your
  local "Maximum Applications per Day" can only lower the effective cap).
- If the server is unreachable, the app still opens within a grace
  window (default 72 h), but **starting a run requires the server**.
  If the connection drops mid-run, submissions queue locally and the
  run pauses/stops after a few unreported applications.
- Check plan, expiry, and today's usage in **Settings -> Account &
  Subscription**.

### First-time setup checklist

0. **Sign in** with your Job Hunter account when the app starts.
1. **My Profile** tab - fill in your details and click *Save Profile*.
2. **Resume** tab - upload one or more resumes and tag each with
   keywords (e.g. `AI.pdf` -> `python, ml, ai`); mark one as *Default*.
3. **Job Filters** tab - set keywords, locations, experience range,
   Easy Apply / posted-within filters, and negative keywords
   (e.g. `sales, bpo, call center, voice process, marketing`).
4. **Automation** tab - configure pacing (delays, daily cap, pause
   batches), then click **Start Automation**.
5. A browser window opens. If you're not already logged in, the app
   pauses and shows a banner: log in to Naukri yourself (including any
   CAPTCHA/OTP), then click **"I've Logged In - Continue"** in the app.
6. If the bot hits a screening question it doesn't recognize, it pauses
   and shows the question in the Automation tab - type your answer and
   click **Submit Answer**. It remembers that answer for next time.
7. Watch progress on the **Dashboard** tab; review results in **Applied
   Jobs**; inspect what happened in **Logs**.

### Search templates

On the **Automation** tab, click **New Template**, give it a name (e.g.
"Python Developer") and keywords, and it's saved for one-click reruns
using a snapshot of your current Job Filters. Select a template and
click **Run Selected** any time.

### Scheduling

Also on the **Automation** tab: set *Schedule Mode* to Daily, Hourly, or
Custom Interval and save. A background scheduler thread checks every 30
seconds and starts a run automatically when due, using your main Job
Filters configuration.

## Keeping selectors up to date

Naukri periodically changes its page markup. Every selector the bot
relies on lives in one file: `automation/naukri_selectors.py`, with
ordered fallback lists for the most change-prone elements. If the bot
stops finding job cards, the Apply button, or the chatbot dialog, check
the **Logs** tab for the specific step that failed, inspect the current
Naukri page markup (right-click -> Inspect in your browser), and update
the relevant constant in that one file. No other module hardcodes
selectors.

## Packaging into a standalone .exe

Build (from the project root, inside the venv):

```powershell
.venv\Scripts\python.exe -m PyInstaller job_hunter.spec --noconfirm
```

Run the built app:

```powershell
dist\JobHunter\JobHunter.exe
```

(Or double-click `JobHunter.exe` in Explorer. It's a folder build - the
exe needs the `_internal` folder sitting next to it, so move/copy the
whole `dist\JobHunter` folder as one unit, never the exe alone.)

Notes:

- **Requirements on the target machine:** just Google Chrome. Playwright's
  browser binaries are not bundled; the app launches installed Chrome
  (`browser.channel = "chrome"`, the default). No Python needed.
- **Data is fully self-contained and portable:** the packaged app stores
  everything - `data/` (database + saved Naukri session), `logs/`,
  `exports/`, `resumes/`, and `config.json` overrides - *next to the
  exe*, inside `dist\JobHunter\`. Copy that folder to another machine
  and everything moves with it. This also means the packaged app's data
  is **separate** from the dev checkout's data: first run of the exe
  starts fresh (profile, resumes, Naukri login). To carry your dev data
  over, copy the repo's `data/` folder (and `resumes/`) into
  `dist\JobHunter\` before first launch.
- **Folder build on purpose:** a single-file exe would re-extract the
  bundled Playwright driver (~100 MB) to a temp dir on every launch,
  adding 10-30 s of startup; the folder build starts instantly.
- **Anaconda-based Pythons:** the spec explicitly bundles the runtime
  DLLs Anaconda keeps in `Library/bin` (`sqlite3.dll`, `tcl86t.dll`,
  `tk86t.dll`, `ffi.dll`, ...) that PyInstaller's scan misses - without
  them the exe dies at startup with "DLL load failed while importing
  _sqlite3 / _tkinter / _ctypes". Already handled in `job_hunter.spec`;
  harmless no-op when building from a standard python.org install.

## Troubleshooting

- **"Could not locate the search keyword box"** or similar - Naukri's
  homepage markup changed; update `automation/naukri_selectors.py`.
- **Stuck on "Not logged in"** - make sure you completed login *in the
  automation's browser window* (not a different browser), then click
  "I've Logged In - Continue".
- **Resume upload fails** - check the Logs tab; the flow retries the
  rest of the application even if upload fails, but flags it as failed
  so you can review it in Applied Jobs.
- **Browser won't launch** - run `playwright install chromium` again,
  or set `browser.channel` to `chromium` in the Settings tab to use the
  bundled browser instead of system Chrome.
