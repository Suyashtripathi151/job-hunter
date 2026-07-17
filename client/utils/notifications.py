"""
Desktop notifications wrapper (plyer-based, cross-platform).

Falls back to a no-op with a logged warning if the platform
notification backend is unavailable, so automation never crashes
because a toast failed to display.
"""

from __future__ import annotations

from config.config_manager import config
from utils.logger import get_logger

logger = get_logger(__name__)

APP_NAME = "Job Hunter"


def _notify(title: str, message: str) -> None:
    if not config.get("notifications.enabled", True):
        return
    try:
        from plyer import notification

        notification.notify(
            title=title,
            message=message,
            app_name=APP_NAME,
            timeout=8,
        )
    except Exception as exc:  # pragma: no cover - platform dependent
        logger.warning("Desktop notification failed: %s", exc)


def notify_application_submitted(role: str, company: str) -> None:
    if config.get("notifications.on_application_submitted", True):
        _notify("Application Submitted", f"{role} at {company}")


def notify_automation_finished(applied: int, skipped: int, failed: int) -> None:
    if config.get("notifications.on_automation_finished", True):
        _notify(
            "Automation Finished",
            f"Applied: {applied}  Skipped: {skipped}  Failed: {failed}",
        )


def notify_error(message: str) -> None:
    if config.get("notifications.on_error", True):
        _notify("Job Hunter - Error", message)


def notify_manual_action_required(reason: str) -> None:
    _notify("Action Required", reason)
