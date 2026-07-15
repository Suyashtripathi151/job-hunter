"""
Central logging setup for Job Hunter.

Provides:
- Rotating file handler under logs/job_hunter.log
- Console handler
- An in-memory queue (`log_queue`) that the GUI Logs tab polls to
  render live log entries without touching the logging internals.
- A SQLite-backed handler so log history survives restarts and can
  be exported to CSV from the Logs tab.

Call `setup_logging()` exactly once at application startup (main.py).
Everywhere else, use `get_logger(__name__)`.
"""

from __future__ import annotations

import logging
import logging.handlers
import queue
from pathlib import Path

from config.config_manager import config

LOG_RECORD_QUEUE: "queue.Queue[logging.LogRecord]" = queue.Queue()

_LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

_configured = False


class QueueLogHandler(logging.Handler):
    """Pushes formatted log records into a queue for GUI consumption."""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            LOG_RECORD_QUEUE.put_nowait(record)
        except queue.Full:
            pass


class SQLiteLogHandler(logging.Handler):
    """Persists log records to the `logs` table for history/export.

    Imports the database layer lazily to avoid a circular import
    (database modules themselves log through this module).
    """

    def emit(self, record: logging.LogRecord) -> None:
        try:
            from database.db_manager import DatabaseManager

            DatabaseManager().insert_log(
                level=record.levelname,
                logger_name=record.name,
                message=record.getMessage(),
            )
        except Exception:
            # Never let logging failures crash the app.
            pass


def setup_logging(level: int = logging.INFO) -> None:
    global _configured
    if _configured:
        return

    logs_dir: Path = config.resolve_path("app.logs_dir")
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_file = logs_dir / "job_hunter.log"

    formatter = logging.Formatter(_LOG_FORMAT, datefmt=_DATE_FORMAT)

    file_handler = logging.handlers.RotatingFileHandler(
        log_file, maxBytes=5 * 1024 * 1024, backupCount=5, encoding="utf-8"
    )
    file_handler.setFormatter(formatter)

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)

    queue_handler = QueueLogHandler()
    queue_handler.setFormatter(formatter)

    db_handler = SQLiteLogHandler()
    db_handler.setFormatter(formatter)

    root_logger = logging.getLogger()
    root_logger.setLevel(level)
    root_logger.addHandler(file_handler)
    root_logger.addHandler(console_handler)
    root_logger.addHandler(queue_handler)
    root_logger.addHandler(db_handler)

    # Quiet down noisy third-party loggers.
    logging.getLogger("asyncio").setLevel(logging.WARNING)
    logging.getLogger("PIL").setLevel(logging.WARNING)

    _configured = True


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
