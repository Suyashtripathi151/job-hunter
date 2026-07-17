"""
Application-level configuration manager.

Loads config/default_config.json as a baseline, then overlays
config/config.json (user overrides, created on first run and
excluded from version control). Provides dotted-path get/set
access and handles resolving/creating the runtime directories
(data, logs, exports, resumes) relative to the project root.
"""

from __future__ import annotations

import copy
import json
import os
import sys
import threading
from pathlib import Path
from typing import Any


def _per_user_data_root(app_name: str = "JobHunter") -> Path:
    """OS-appropriate, per-user, writable directory for persistent app
    state (the SQLite DB, saved browser session, logs, exports, resumes,
    config.json overrides). Used only for installed/frozen builds -
    proper installers place the app itself in a location the user does
    not have write access to (Program Files, /Applications, or a
    read-only AppImage mount), so persistent state cannot live next to
    the executable there. stdlib-only (os.environ + pathlib), no
    platformdirs dependency, matching this project's existing
    dependency-light posture."""
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") \
            or str(Path.home() / "AppData" / "Local")
    elif sys.platform == "darwin":
        base = str(Path.home() / "Library" / "Application Support")
    else:
        base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / app_name


if getattr(sys, "frozen", False):
    # Running as a packaged build. Persistent state goes to a per-user
    # OS-standard data directory (see _per_user_data_root) - NOT next to
    # the executable, since installers put the executable somewhere the
    # user may not be able to write to. Only the read-only bundled
    # default_config.json stays bundle-relative (PyInstaller's folder
    # build extracts it next to the exe at a fixed location, so __file__
    # resolves correctly here on every OS).
    PROJECT_ROOT = _per_user_data_root()
    PROJECT_ROOT.mkdir(parents=True, exist_ok=True)
    DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent / "default_config.json"
    USER_CONFIG_PATH = PROJECT_ROOT / "config.json"
else:
    PROJECT_ROOT = Path(__file__).resolve().parent.parent
    DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent / "default_config.json"
    USER_CONFIG_PATH = Path(__file__).resolve().parent / "config.json"


def _deep_merge(base: dict, overlay: dict) -> dict:
    merged = copy.deepcopy(base)
    for key, value in overlay.items():
        if key in merged and isinstance(merged[key], dict) and isinstance(value, dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


class ConfigManager:
    """Thread-safe accessor for application configuration."""

    _instance: "ConfigManager | None" = None
    _lock = threading.Lock()

    def __new__(cls) -> "ConfigManager":
        with cls._lock:
            if cls._instance is None:
                instance = super().__new__(cls)
                instance._init()
                cls._instance = instance
            return cls._instance

    def _init(self) -> None:
        self._data_lock = threading.Lock()
        self._config: dict[str, Any] = {}
        self.reload()
        self._ensure_directories()

    def reload(self) -> None:
        with self._data_lock:
            default = self._read_json(DEFAULT_CONFIG_PATH, required=True)
            user = self._read_json(USER_CONFIG_PATH, required=False)
            self._config = _deep_merge(default, user or {})

    @staticmethod
    def _read_json(path: Path, required: bool) -> dict:
        if not path.exists():
            if required:
                raise FileNotFoundError(f"Required config file missing: {path}")
            return {}
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)

    def _ensure_directories(self) -> None:
        for key in ("data_dir", "logs_dir", "exports_dir", "resumes_dir"):
            rel = self.get(f"app.{key}")
            if rel:
                (PROJECT_ROOT / rel).mkdir(parents=True, exist_ok=True)

    def get(self, dotted_key: str, default: Any = None) -> Any:
        parts = dotted_key.split(".")
        node: Any = self._config
        for part in parts:
            if not isinstance(node, dict) or part not in node:
                return default
            node = node[part]
        return node

    def set(self, dotted_key: str, value: Any, persist: bool = True) -> None:
        parts = dotted_key.split(".")
        with self._data_lock:
            node = self._config
            for part in parts[:-1]:
                node = node.setdefault(part, {})
            node[parts[-1]] = value
        if persist:
            self.save()

    def save(self) -> None:
        with self._data_lock:
            with open(USER_CONFIG_PATH, "w", encoding="utf-8") as fh:
                json.dump(self._config, fh, indent=2)

    def resolve_path(self, dotted_key: str) -> Path:
        """Resolve a config value that represents a relative path
        into an absolute path under the project root."""
        rel = self.get(dotted_key)
        if rel is None:
            raise KeyError(f"Config key not found: {dotted_key}")
        return PROJECT_ROOT / rel

    @property
    def all(self) -> dict:
        return copy.deepcopy(self._config)


config = ConfigManager()
