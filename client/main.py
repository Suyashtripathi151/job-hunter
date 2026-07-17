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
    if api.session.refresh_token:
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


def main() -> int:
    setup_logging()
    logger.info("Job Hunter starting up")
    logger.info("Data directory: %s", config.resolve_path("app.data_dir"))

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
    if api.enabled:
        if not _ensure_authenticated(api):
            logger.info("Login window closed without signing in; exiting")
            return 1
        # Post-login sync (legacy answer import + answer cache pull) is
        # best-effort and must not delay the window opening.
        from api.sync import initial_sync
        threading.Thread(target=initial_sync, args=(api, db), daemon=True).start()
    else:
        logger.warning("server.enabled is false - running in legacy local-only mode "
                       "(no licensing, no AI). Not supported for production builds.")

    app = JobHunterApp(api=api)
    app.mainloop()
    logger.info("Job Hunter closed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
