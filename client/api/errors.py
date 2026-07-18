"""Typed errors raised by api.client.ApiClient.

Callers map these to behavior:
  ApiUnreachable         -> offline handling (grace window, outbox, degrade AI)
  ApiAuthError           -> session ended; user must log in again
  ApiEmailNotVerifiedError -> login blocked until the account's email is confirmed
  ApiLicenseError        -> subscription problem; stop operating and show why
  ApiQuotaError          -> a cap was hit; stop the consuming activity
  ApiHttpError           -> anything else (bug/version skew); surfaced as-is
"""

from __future__ import annotations


class ApiError(Exception):
    """Base class for every backend-communication failure."""


class ApiUnreachable(ApiError):
    """Network-level failure: server down, DNS, timeout."""


class ApiAuthError(ApiError):
    def __init__(self, code: str = "not_authenticated"):
        super().__init__(f"authentication failed: {code}")
        self.code = code


class ApiEmailNotVerifiedError(ApiError):
    """Login rejected because the account's email hasn't been confirmed
    yet. Distinct from ApiAuthError so the login window can offer a
    "resend verification email" action instead of just "log in again"."""

    def __init__(self):
        super().__init__("email not verified")


class ApiLicenseError(ApiError):
    """account_disabled | no_subscription | license_inactive |
    license_expired | feature_disabled"""

    MESSAGES = {
        "account_disabled": "Your account has been disabled. Contact support.",
        "no_subscription": "No subscription is attached to your account. Contact support.",
        "license_inactive": "Your subscription is inactive. Contact support.",
        "license_expired": "Your subscription has expired. Please renew to continue.",
        "feature_disabled": "This feature is not included in your plan.",
        "client_outdated": "This version of Job Hunter is no longer supported. Please update the app.",
    }

    def __init__(self, code: str, detail: dict | None = None):
        super().__init__(self.MESSAGES.get(code, f"license error: {code}"))
        self.code = code
        self.detail = detail or {}


class ApiQuotaError(ApiError):
    """daily_cap_reached | ai_quota_exceeded | rate_limited"""

    def __init__(self, code: str, detail: dict | None = None):
        super().__init__(f"quota exceeded: {code}")
        self.code = code
        self.detail = detail or {}


class ApiHttpError(ApiError):
    def __init__(self, status: int, detail: dict | None = None):
        super().__init__(f"HTTP {status}: {detail}")
        self.status = status
        self.detail = detail or {}
