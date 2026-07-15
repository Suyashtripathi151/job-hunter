"""Typed representation of automation behavior settings."""

from __future__ import annotations

from dataclasses import dataclass

SCHEDULE_MODES = ["manual", "daily", "hourly", "custom"]


@dataclass
class AutomationSettings:
    apply_automatically: bool = False
    max_applications_per_day: int = 20
    delay_min_seconds: int = 8
    delay_max_seconds: int = 25
    random_delay: bool = True
    scroll_like_human: bool = True
    random_mouse_movement: bool = True
    pause_after_x_applications: int = 10
    pause_duration_seconds: int = 120
    stop_after_x_successful: int = 0
    schedule_mode: str = "manual"
    schedule_time: str = "09:00"
    schedule_interval_minutes: int = 60
    headless: bool = False
    # Safety net so an unrecognized screening question can never block
    # the whole run forever if nobody's watching: after this many
    # minutes without a manual answer, the job is marked FAILED and the
    # bot moves on to the next one. 0 = wait indefinitely (opt-in).
    manual_answer_timeout_minutes: int = 10

    @classmethod
    def from_row(cls, row: dict) -> "AutomationSettings":
        if not row:
            return cls()
        return cls(
            apply_automatically=bool(row.get("apply_automatically")),
            max_applications_per_day=int(row.get("max_applications_per_day") or 20),
            delay_min_seconds=int(row.get("delay_min_seconds") or 8),
            delay_max_seconds=int(row.get("delay_max_seconds") or 25),
            random_delay=bool(row.get("random_delay", 1)),
            scroll_like_human=bool(row.get("scroll_like_human", 1)),
            random_mouse_movement=bool(row.get("random_mouse_movement", 1)),
            pause_after_x_applications=int(row.get("pause_after_x_applications") or 10),
            pause_duration_seconds=int(row.get("pause_duration_seconds") or 120),
            stop_after_x_successful=int(row.get("stop_after_x_successful") or 0),
            schedule_mode=row.get("schedule_mode") or "manual",
            schedule_time=row.get("schedule_time") or "09:00",
            schedule_interval_minutes=int(row.get("schedule_interval_minutes") or 60),
            headless=bool(row.get("headless")),
            manual_answer_timeout_minutes=int(row.get("manual_answer_timeout_minutes", 10)),
        )

    def to_row(self) -> dict:
        return {
            "apply_automatically": int(self.apply_automatically),
            "max_applications_per_day": self.max_applications_per_day,
            "delay_min_seconds": self.delay_min_seconds,
            "delay_max_seconds": self.delay_max_seconds,
            "random_delay": int(self.random_delay),
            "scroll_like_human": int(self.scroll_like_human),
            "random_mouse_movement": int(self.random_mouse_movement),
            "pause_after_x_applications": self.pause_after_x_applications,
            "pause_duration_seconds": self.pause_duration_seconds,
            "stop_after_x_successful": self.stop_after_x_successful,
            "schedule_mode": self.schedule_mode,
            "schedule_time": self.schedule_time,
            "schedule_interval_minutes": self.schedule_interval_minutes,
            "headless": int(self.headless),
            "manual_answer_timeout_minutes": self.manual_answer_timeout_minutes,
        }
