"""
Job Hunter - Naukri Application Automation
Entry point: initializes logging/config/database, authenticates against
the Job Hunter backend (licensing), then launches the CustomTkinter GUI.

Usage:
    python main.py
"""

from __future__ import annotations

import sys
import threading

from config.config_manager import config
from database.db_manager import DatabaseManager
from utils.logger import get_logger, setup_logging

logger = get_logger(__name__)


def _ensure_authenticated(api) -> bool:
    """Startup licensing gate. Order of attempts:
    1. Existing session -> refresh the license from the server.
    2. Server unreachable -> offline grace window on the cached license.
    3. Anything else -> the login window.
    Returns False only when the user closes the login window."""
    from api.errors import ApiAuthError, ApiError, ApiUnreachable
    from api.license import OK, evaluate_cached_license
    from gui.login_window import LoginWindow

    login_message = ""
    if api.session.refresh_token and api.base_url:
        try:
            license_payload = api.get_license()
            api.refresh_client_flags()
            if not license_payload.get("active"):
                logger.warning("License not operational: %s (app opens; automation is blocked)",
                               license_payload.get("status"))
            return True
        except ApiUnreachable:
            grace_hours = float(api.client_flag(
                "offline_grace_hours", config.get("server.offline_grace_hours", 72)))
            status = evaluate_cached_license(api.session, grace_hours)
            if status == OK:
                logger.warning("Server unreachable; running on cached license (grace %sh)", grace_hours)
                return True
            login_message = "Server unreachable and no valid cached license. Please sign in."
            logger.warning("Server unreachable and cached license is '%s'; showing login", status)
        except ApiAuthError:
            login_message = "Your session has expired. Please sign in again."
        except ApiError as exc:
            login_message = f"Could not validate your session ({exc}). Please sign in."

    return LoginWindow(api, message=login_message).run()


def _ensure_browser_ready() -> bool:
    """First-launch gate: the installers do not bundle Chromium (kept
    small across all three OS installers), so it must be downloaded
    once, into Playwright's own per-user cache, before any automation
    run can work. Returns False only if the user closes the setup
    window without completing the download."""
    from automation.browser_bootstrap import is_chromium_installed
    from gui.browser_setup_window import BrowserSetupWindow

    if is_chromium_installed():
        return True
    logger.info("Chromium not yet installed; showing first-run setup window")
    return BrowserSetupWindow().run()


def main() -> int:
    setup_logging()
    logger.info("Job Hunter starting up")
    logger.info("Data directory: %s", config.resolve_path("app.data_dir"))

    from gui.splash_window import SplashWindow
    SplashWindow().run()

    # Initializes the SQLite schema before the GUI touches it.
    db = DatabaseManager()

    try:
        from api.client import ApiClient
        from gui.app import JobHunterApp
    except ImportError as exc:
        logger.error("Failed to import GUI dependencies: %s", exc)
        print(
            "Missing dependencies. Run 'pip install -r requirements.txt' and "
            "'playwright install chromium' before launching Job Hunter.",
            file=sys.stderr,
        )
        return 1

    api = ApiClient()
    # A server connection + a signed-in account are mandatory - profile
    # and resume data live only on the server now, so there is no
    # local-only mode to fall back into. A fresh install has no server
    # address configured yet either; that still routes through the
    # login window (its Server field is where the address gets entered).
    if not _ensure_authenticated(api):
        logger.info("Login window closed without signing in; exiting")
        return 1
    from api.sync import initial_sync
    threading.Thread(target=initial_sync, args=(api, db), daemon=True).start()

    if not _ensure_browser_ready():
        logger.info("Browser setup window closed before completion; exiting")
        return 1

    # JobHunterApp is recreated on every logout->login cycle (same
    # pattern this codebase already uses for Splash->Login->App: each
    # is a full ctk.CTk() root created, run, and destroyed in turn) so
    # logging out returns to the sign-in screen instead of exiting.
    while True:
        app = JobHunterApp(api=api)
        app.mainloop()
        if app.exit_reason != "logout":
            break
        if not _ensure_authenticated(api):
            break
        threading.Thread(target=initial_sync, args=(api, db), daemon=True).start()

    logger.info("Job Hunter closed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
