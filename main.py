"""
Job Hunter - Naukri Application Automation
Entry point: initializes logging/config/database, then launches the
CustomTkinter GUI.

Usage:
    python main.py
"""

from __future__ import annotations

import sys

from config.config_manager import config
from database.db_manager import DatabaseManager
from utils.logger import get_logger, setup_logging


def main() -> int:
    setup_logging()
    logger = get_logger(__name__)
    logger.info("Job Hunter starting up")
    logger.info("Data directory: %s", config.resolve_path("app.data_dir"))

    # Initializes the SQLite schema before the GUI touches it.
    DatabaseManager()

    try:
        from gui.app import JobHunterApp
    except ImportError as exc:
        logger.error("Failed to import GUI dependencies: %s", exc)
        print(
            "Missing dependencies. Run 'pip install -r requirements.txt' and "
            "'playwright install chromium' before launching Job Hunter.",
            file=sys.stderr,
        )
        return 1

    app = JobHunterApp()
    app.mainloop()
    logger.info("Job Hunter closed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
