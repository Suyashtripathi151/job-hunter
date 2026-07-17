"""Rate limiting via slowapi (in-memory buckets, keyed by client IP).

The desktop client is not a browser, so per-IP limiting is the right
first line; per-user quota enforcement (the thing that actually costs
money) lives in services/quota_service.py, not here.
"""

from __future__ import annotations

from slowapi import Limiter
from slowapi.util import get_remote_address

from app.core.config import settings

limiter = Limiter(
    key_func=get_remote_address,
    default_limits=["240/minute"],
    enabled=settings.rate_limit_enabled,
)

LOGIN_LIMIT = "5/minute"
AI_LIMIT = "60/minute"
