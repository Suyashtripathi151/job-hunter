from __future__ import annotations

from pydantic import BaseModel


class RunStartRequest(BaseModel):
    device_name: str = ""
    keywords: str = ""
    local_cap: int | None = None


class RunFinishRequest(BaseModel):
    applied: int = 0
    skipped: int = 0
    failed: int = 0


class ApplicationReport(BaseModel):
    client_event_id: str
    run_id: str | None = None
    company: str = ""
    title: str = ""
    location: str = ""
    salary: str = ""
    job_link: str = ""
    status: str = "applied"  # applied | failed | skipped | already_applied
    resume_used: str = ""
    notes: str = ""
    client_reported_at: str | None = None


class TelemetryLogEntry(BaseModel):
    ts: str = ""
    level: str = "INFO"
    logger: str = ""
    message: str = ""


class TelemetryLogsRequest(BaseModel):
    entries: list[TelemetryLogEntry] = []
