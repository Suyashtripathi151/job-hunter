"""HTTP client for the Job Hunter backend.

Deliberately dependency-free: stdlib urllib only, same as the AI
providers this project used to ship (see the rationale comment that
lived in automation/ai_providers/base.py - flaky package-index access
made every extra dependency a packaging risk). Thread-safe: called from
GUI worker threads and from the automation loop via asyncio.to_thread.

Every response error is mapped to a typed exception (api/errors.py).
A 401 triggers ONE transparent refresh-token rotation + retry; if that
fails the caller gets ApiAuthError and must send the user to login.
"""

from __future__ import annotations

import json
import mimetypes
import threading
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path

from api.errors import (
    ApiAuthError,
    ApiEmailNotVerifiedError,
    ApiHttpError,
    ApiLicenseError,
    ApiQuotaError,
    ApiUnreachable,
)
from api.session_store import SessionStore
from config.config_manager import config
from utils.logger import get_logger
from utils.version import APP_VERSION

logger = get_logger(__name__)

DEFAULT_TIMEOUT_SECONDS = 20
AI_TIMEOUT_SECONDS = 60

_LICENSE_ERROR_CODES = {
    "account_disabled", "no_subscription", "license_inactive", "license_expired", "feature_disabled",
}


class ApiClient:
    def __init__(self, session: SessionStore | None = None):
        self.session = session or SessionStore()
        self._refresh_lock = threading.Lock()
        self.base_url = ""
        configured = str(config.get("server.base_url", "") or "").rstrip("/")
        if configured:
            try:
                self.set_base_url(configured, persist=False)
            except ValueError as exc:
                # A build is never shipped with a bad URL baked in on
                # purpose - this only fires if someone hand-edited
                # config.json badly. Don't crash the app over it; clear
                # it so the login window's server field starts empty
                # and the user can type a working one.
                logger.warning("Ignoring invalid configured server.base_url (%s): %s", configured, exc)

    @property
    def enabled(self) -> bool:
        # Server connectivity is mandatory now (profile/resumes live
        # server-side) - the only thing left to check is whether a
        # server address has been configured at all.
        return bool(self.base_url)

    def set_base_url(self, url: str, persist: bool = True) -> None:
        """Validates and applies a new backend address - this is what
        the login window's "Server" field calls, so end users configure
        the backend per-install from the UI instead of a URL being baked
        into the build (one installer then works for any deployment).
        Raises ValueError with a user-facing message on anything invalid;
        callers show that inline rather than letting it propagate."""
        url = (url or "").strip().rstrip("/")
        if not url:
            raise ValueError("Enter your Job Hunter server address.")
        if "://" not in url:
            # Friendly default for less technical users who just type a
            # bare host/IP: assume https:// unless it's plainly local.
            host_only = url.split("/")[0].split(":")[0]
            url = ("http://" if host_only in ("localhost", "127.0.0.1") else "https://") + url
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise ValueError("Enter a valid server address, e.g. https://api.yourcompany.com")
        if parsed.scheme == "http" and not config.get("server.allow_insecure", False):
            if parsed.hostname not in ("localhost", "127.0.0.1"):
                raise ValueError(
                    "This address uses plain http://, which would send your login in "
                    "cleartext. Use https:// (or localhost for local testing)."
                )
        self.base_url = url
        if persist:
            config.set("server.base_url", url, persist=True)

    # ------------------------------------------------------------------ #
    # Transport
    # ------------------------------------------------------------------ #

    def _request(
        self,
        method: str,
        path: str,
        payload: dict | None = None,
        params: dict | None = None,
        auth: bool = True,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        _allow_refresh: bool = True,
    ) -> dict:
        url = f"{self.base_url}/api/v1{path}"
        if params:
            url += "?" + urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {"Content-Type": "application/json", "X-Client-Version": APP_VERSION}
        if auth and self.session.access_token:
            headers["Authorization"] = f"Bearer {self.session.access_token}"

        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                body = response.read().decode("utf-8")
                return json.loads(body) if body else {}
        except urllib.error.HTTPError as exc:
            if exc.code == 401 and auth and _allow_refresh and self._try_refresh():
                return self._request(method, path, payload, params, auth, timeout, _allow_refresh=False)
            raise self._map_http_error(exc)
        except urllib.error.URLError as exc:
            raise ApiUnreachable(str(exc.reason))
        except TimeoutError as exc:
            raise ApiUnreachable(f"timeout: {exc}")

    @staticmethod
    def _read_error_detail(exc: urllib.error.HTTPError) -> dict:
        try:
            body = json.loads(exc.read().decode("utf-8"))
            detail = body.get("detail", body)
            return detail if isinstance(detail, dict) else {"error": str(detail)}
        except Exception:
            return {}

    def _map_http_error(self, exc: urllib.error.HTTPError) -> Exception:
        """Shared HTTPError -> typed-exception mapping, used by every
        transport (_request, and the multipart upload/download methods
        below) so the 401/403/426/429 handling never has to be
        duplicated."""
        detail = self._read_error_detail(exc)
        code = detail.get("error", "")
        if exc.code == 401:
            return ApiAuthError(code or "not_authenticated")
        if exc.code == 403 and code == "email_not_verified":
            return ApiEmailNotVerifiedError()
        if exc.code == 403 and code in _LICENSE_ERROR_CODES:
            return ApiLicenseError(code, detail)
        if exc.code == 426:
            return ApiLicenseError("client_outdated", detail)
        if exc.code == 429:
            return ApiQuotaError(code or "rate_limited", detail)
        return ApiHttpError(exc.code, detail)

    def _build_multipart_body(self, boundary: str, file_path: str | Path, fields: dict[str, str]) -> bytes:
        path = Path(file_path)
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        parts: list[bytes] = []
        for name, value in fields.items():
            parts.append(
                f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode("utf-8")
            )
        parts.append(
            (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{path.name}"\r\n'
             f'Content-Type: {content_type}\r\n\r\n').encode("utf-8")
        )
        parts.append(path.read_bytes())
        parts.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))
        return b"".join(parts)

    def _multipart_request(
        self, method: str, path: str, boundary: str, body: bytes,
        timeout: float = DEFAULT_TIMEOUT_SECONDS, _allow_refresh: bool = True,
    ) -> dict:
        url = f"{self.base_url}/api/v1{path}"
        headers = {"Content-Type": f"multipart/form-data; boundary={boundary}", "X-Client-Version": APP_VERSION}
        if self.session.access_token:
            headers["Authorization"] = f"Bearer {self.session.access_token}"
        request = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                resp_body = response.read().decode("utf-8")
                return json.loads(resp_body) if resp_body else {}
        except urllib.error.HTTPError as exc:
            if exc.code == 401 and _allow_refresh and self._try_refresh():
                return self._multipart_request(method, path, boundary, body, timeout, _allow_refresh=False)
            raise self._map_http_error(exc)
        except urllib.error.URLError as exc:
            raise ApiUnreachable(str(exc.reason))
        except TimeoutError as exc:
            raise ApiUnreachable(f"timeout: {exc}")

    def _try_refresh(self) -> bool:
        """Rotate the refresh token; serialized so parallel 401s don't
        each burn a rotation (the second use of a rotated token revokes
        the whole session server-side)."""
        with self._refresh_lock:
            refresh_token = self.session.refresh_token
            if not refresh_token:
                return False
            try:
                bundle = self._request(
                    "POST", "/auth/refresh", {"refresh_token": refresh_token},
                    auth=False, _allow_refresh=False,
                )
            except ApiUnreachable:
                raise
            except Exception as exc:
                logger.info("Token refresh failed: %s", exc)
                return False
            self._store_bundle(bundle)
            return True

    def _store_bundle(self, bundle: dict) -> None:
        self.session.update(
            access_token=bundle.get("access_token", ""),
            refresh_token=bundle.get("refresh_token", ""),
            user=bundle.get("user", self.session.user),
            license=bundle.get("license", {}),
            license_fetched_at=datetime.now(timezone.utc).isoformat(),
        )

    def _device_info(self, device_name: str = "") -> dict:
        import platform

        return {
            "name": device_name or platform.node(),
            "os": f"{platform.system()} {platform.release()}",
            "machine_id": self.session.machine_id(),
            "app_version": APP_VERSION,
        }

    # ------------------------------------------------------------------ #
    # Auth + account
    # ------------------------------------------------------------------ #

    def login(self, email: str, password: str) -> dict:
        bundle = self._request(
            "POST", "/auth/login",
            {"email": email, "password": password, "device": self._device_info()},
            auth=False,
        )
        self._store_bundle(bundle)
        return bundle

    def signup(self, email: str, password: str, full_name: str = "") -> None:
        self._request("POST", "/auth/signup", {"email": email, "password": password, "full_name": full_name},
                      auth=False)

    def resend_verification(self, email: str) -> None:
        self._request("POST", "/auth/resend-verification", {"email": email}, auth=False)

    def revoke_session(self, refresh_token: str) -> None:
        """Best-effort server-side revoke of a specific (already-
        captured) refresh token - split out from logout() so a caller
        that needs to clear self.session synchronously first (e.g. the
        app's logout->login restart loop, which must never let main.py
        observe a stale session after request_logout() returns) can
        still fire the network revoke afterwards, on a background
        thread, without racing its own capture-then-clear."""
        if not refresh_token:
            return
        try:
            self._request("POST", "/auth/logout", {"refresh_token": refresh_token}, auth=False)
        except Exception:
            pass

    def logout(self) -> None:
        refresh_token = self.session.refresh_token
        self.session.clear()
        self.revoke_session(refresh_token)

    def get_me(self) -> dict:
        return self._request("GET", "/me")

    def get_license(self) -> dict:
        payload = self._request("GET", "/license")
        self.session.update(license=payload, license_fetched_at=datetime.now(timezone.utc).isoformat())
        return payload

    def get_client_config(self) -> dict:
        return self._request("GET", "/client-config")

    def list_plans(self) -> list[dict]:
        return self._request("GET", "/plans").get("plans", [])

    def request_plan_upgrade(self, plan_id: int, note: str = "") -> dict:
        return self._request("POST", "/plans/upgrade-request", {"plan_id": plan_id, "note": note})

    def get_my_upgrade_request(self) -> dict | None:
        return self._request("GET", "/plans/upgrade-request").get("request")

    def client_flag(self, name: str, default):
        """Cached admin-tunable behavior knob (fetched with the license)."""
        flags = self.session._data.get("client_flags", {})
        return flags.get(name, default)

    def refresh_client_flags(self) -> None:
        try:
            cfg = self.get_client_config()
            self.session.update(client_flags=cfg.get("flags", {}), motd=cfg.get("message_of_the_day", ""))
        except Exception:
            pass  # flags keep their previous/default values

    # ------------------------------------------------------------------ #
    # Runs / applications / usage
    # ------------------------------------------------------------------ #

    def run_start(self, keywords: str = "", local_cap: int | None = None) -> dict:
        return self._request("POST", "/runs/start", {
            "device_name": self._device_info()["name"], "keywords": keywords, "local_cap": local_cap,
        })

    def run_finish(self, run_id: str, applied: int, skipped: int, failed: int) -> None:
        self._request("POST", f"/runs/{run_id}/finish",
                      {"applied": applied, "skipped": skipped, "failed": failed})

    def report_application(self, payload: dict) -> dict:
        return self._request("POST", "/applications", payload)

    def list_applications(self, limit: int = 200, since: str | None = None) -> list[dict]:
        result = self._request("GET", "/applications", params={"limit": limit, "since": since})
        return result.get("applications", [])

    def applications_summary(self) -> dict:
        return self._request("GET", "/applications/summary")

    # ------------------------------------------------------------------ #
    # AI + answers
    # ------------------------------------------------------------------ #

    def ai_answer(self, payload: dict) -> dict:
        return self._request("POST", "/ai/answer", payload, timeout=AI_TIMEOUT_SECONDS)

    def answers_since(self, since_iso: str | None) -> list[dict]:
        result = self._request("GET", "/answers", params={"since": since_iso})
        return result.get("answers", [])

    def put_answer(self, question_key: str, answer_value: str, options: list[str] | None = None) -> dict:
        return self._request("PUT", "/answers", {
            "question_key": question_key, "answer_value": answer_value,
            "source": "manual", "options_snapshot": options,
        })

    def bulk_answers(self, items: list[dict]) -> dict:
        return self._request("POST", "/answers/bulk", {"answers": items})

    # ------------------------------------------------------------------ #
    # Profile + resumes (server is the source of truth; see
    # api/profile_sync.py and automation/resume_cache.py for how the
    # local cache is kept in sync with these)
    # ------------------------------------------------------------------ #

    def get_profile(self) -> dict:
        return self._request("GET", "/profile")

    def update_profile(self, payload: dict) -> dict:
        return self._request("PUT", "/profile", payload)

    def list_resumes(self) -> list[dict]:
        return self._request("GET", "/resumes").get("resumes", [])

    def update_resume_meta(self, resume_id: int, payload: dict) -> dict:
        return self._request("PATCH", f"/resumes/{resume_id}", payload)

    def delete_resume(self, resume_id: int) -> None:
        self._request("DELETE", f"/resumes/{resume_id}")

    def upload_resume(self, file_path: str | Path, label: str, keywords: str, is_default: bool) -> dict:
        """multipart/form-data POST, built by hand with stdlib only
        (mimetypes + uuid + urllib) - this project deliberately avoids
        requests/httpx (see the module docstring)."""
        boundary = uuid.uuid4().hex
        body = self._build_multipart_body(boundary, file_path, {
            "label": label, "keywords": keywords, "is_default": "true" if is_default else "false",
        })
        return self._multipart_request("POST", "/resumes", boundary, body)

    def download_resume(self, server_resume_id: int, dest_path: str | Path) -> None:
        """Streams the resume bytes to dest_path in chunks so large
        files never fully buffer in memory."""
        self._download(f"/resumes/{server_resume_id}/download", dest_path)

    def _download(self, path: str, dest_path: str | Path, _allow_refresh: bool = True) -> None:
        url = f"{self.base_url}/api/v1{path}"
        headers = {"X-Client-Version": APP_VERSION}
        if self.session.access_token:
            headers["Authorization"] = f"Bearer {self.session.access_token}"
        request = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(request, timeout=DEFAULT_TIMEOUT_SECONDS) as response:
                dest = Path(dest_path)
                dest.parent.mkdir(parents=True, exist_ok=True)
                with open(dest, "wb") as out:
                    while True:
                        chunk = response.read(65536)
                        if not chunk:
                            break
                        out.write(chunk)
        except urllib.error.HTTPError as exc:
            if exc.code == 401 and _allow_refresh and self._try_refresh():
                return self._download(path, dest_path, _allow_refresh=False)
            raise self._map_http_error(exc)
        except urllib.error.URLError as exc:
            raise ApiUnreachable(str(exc.reason))
        except TimeoutError as exc:
            raise ApiUnreachable(f"timeout: {exc}")

    # Generic entry point used by the offline outbox replay.
    def send(self, method: str, path: str, payload: dict) -> dict:
        timeout = AI_TIMEOUT_SECONDS if path.startswith("/ai/") else DEFAULT_TIMEOUT_SECONDS
        return self._request(method, path, payload, timeout=timeout)
