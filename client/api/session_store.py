"""Persists the login session (tokens + last license payload) to
data/session.json, next to the SQLite DB, so the user stays logged in
across app restarts. The refresh token is the only long-lived secret on
disk; a stolen copy is single-use (the server rotates on refresh and
revokes the chain on replay).

Also owns the per-install machine_id (random UUID) sent as device info
at login so the admin panel can tell devices apart.
"""

from __future__ import annotations

import json
import threading
import uuid
from pathlib import Path

from config.config_manager import config


class SessionStore:
    def __init__(self, path: Path | None = None):
        self._path = path or (config.resolve_path("app.data_dir") / "session.json")
        self._lock = threading.Lock()
        self._data: dict = {}
        self._load()

    def _load(self) -> None:
        try:
            with open(self._path, "r", encoding="utf-8") as fh:
                self._data = json.load(fh)
        except (FileNotFoundError, json.JSONDecodeError):
            self._data = {}

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with open(self._path, "w", encoding="utf-8") as fh:
            json.dump(self._data, fh, indent=2)

    # ------------------------------------------------------------------ #

    @property
    def access_token(self) -> str:
        return self._data.get("access_token", "")

    @property
    def refresh_token(self) -> str:
        return self._data.get("refresh_token", "")

    @property
    def user(self) -> dict:
        return self._data.get("user", {})

    @property
    def license(self) -> dict:
        return self._data.get("license", {})

    @property
    def license_fetched_at(self) -> str:
        return self._data.get("license_fetched_at", "")

    def update(self, **fields) -> None:
        with self._lock:
            self._data.update(fields)
            self._save()

    def set_tokens(self, access_token: str, refresh_token: str) -> None:
        self.update(access_token=access_token, refresh_token=refresh_token)

    def clear(self) -> None:
        """Logout: drop everything except the stable machine id."""
        with self._lock:
            machine_id = self._data.get("machine_id", "")
            self._data = {"machine_id": machine_id} if machine_id else {}
            self._save()

    def machine_id(self) -> str:
        if not self._data.get("machine_id"):
            self.update(machine_id=str(uuid.uuid4()))
        return self._data["machine_id"]
