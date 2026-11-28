"""Persists the login session (tokens + last license payload) to
data/session.json, next to the SQLite DB, so the user stays logged in
across app restarts. The refresh token is the only long-lived secret on
disk; a stolen copy is single-use (the server rotates on refresh and
revokes the chain on replay).

"Remember Me" (see login_window.py) controls whether that session
survives to the next launch at all - unchecked, the login/user/license
fields are kept in memory for the current run (so the app keeps working
normally) but are never written to disk, and any previously-persisted
copy is wiped immediately. No password is ever stored, on disk or in
memory, by this or any other part of the client - that would be a
strictly worse secret to leak than a single-use refresh token.

Also owns the per-install machine_id (random UUID) sent as device info
at login so the admin panel can tell devices apart; the machine id is
never dropped by "Remember Me" since it's an install identifier, not a
credential.
"""

from __future__ import annotations

import json
import os
import threading
import uuid
from pathlib import Path

from config.config_manager import config

_SESSION_FIELDS = ("access_token", "refresh_token", "user", "license", "license_fetched_at")


class SessionStore:
    def __init__(self, path: Path | None = None):
        self._path = path or (config.resolve_path("app.data_dir") / "session.json")
        self._lock = threading.Lock()
        self._data: dict = {}
        self._persist_session = True
        self._load()

    def _load(self) -> None:
        try:
            with open(self._path, "r", encoding="utf-8") as fh:
                self._data = json.load(fh)
        except (FileNotFoundError, json.JSONDecodeError):
            self._data = {}

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        on_disk = self._data
        if not self._persist_session:
            on_disk = {k: v for k, v in self._data.items() if k not in _SESSION_FIELDS}
        # Owner-only (0600) on macOS/Linux: this file holds the refresh
        # token, and the default umask would leave it readable by every
        # local account. (Windows ignores the mode; the per-user data
        # dir's ACL already restricts it there.)
        fd = os.open(self._path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        if os.name != "nt":
            os.chmod(self._path, 0o600)  # also tighten files created by older builds
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(on_disk, fh, indent=2)

    def set_remember_me(self, remember: bool) -> None:
        """Call before login. When False, this run's session (including
        anything a previous "remembered" login already wrote) never
        touches disk; the app still works normally until it's closed."""
        with self._lock:
            self._persist_session = remember
            if not remember:
                self._save()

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
