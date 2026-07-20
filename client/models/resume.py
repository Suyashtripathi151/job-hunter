"""Typed representation of an uploaded resume file."""

from __future__ import annotations

from dataclasses import dataclass, field

from utils.validators import split_csv_field


@dataclass
class Resume:
    id: int | None = None
    label: str = ""
    file_path: str = ""
    keywords: list[str] = field(default_factory=list)
    is_default: bool = False
    # Server-side identity + original name - used by
    # automation/resume_cache.py to download the actual file on first
    # use when file_path is empty (server is the source of truth for
    # resume storage, see api/profile_sync.py).
    server_id: int | None = None
    original_filename: str = ""

    @classmethod
    def from_row(cls, row: dict) -> "Resume":
        return cls(
            id=row.get("id"),
            label=row.get("label") or "",
            file_path=row.get("file_path") or "",
            keywords=split_csv_field(row.get("keywords") or ""),
            is_default=bool(row.get("is_default")),
            server_id=row.get("server_id"),
            original_filename=row.get("original_filename") or "",
        )
