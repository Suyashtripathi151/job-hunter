"""Durable retry queue for writes that must survive the server being
temporarily unreachable mid-run: application reports and manual-answer
saves. Rows live in the local SQLite `outbox` table (see
database/schema.sql) so a crash doesn't lose them.

Replay rules:
  - ApiUnreachable stops the flush (still offline; keep everything).
  - ApiQuotaError drops the row: the server refused the count and a
    retry tomorrow would wrongly consume tomorrow's quota.
  - Any other 4xx/auth/license error drops the row too - replaying a
    request the server rejects deterministically would poison the queue.
"""

from __future__ import annotations

import json

from api.client import ApiClient
from api.errors import ApiUnreachable
from database.db_manager import DatabaseManager
from utils.logger import get_logger

logger = get_logger(__name__)

MAX_FLUSH_BATCH = 50


class Outbox:
    def __init__(self, api: ApiClient, db: DatabaseManager | None = None):
        self.api = api
        self.db = db or DatabaseManager()

    def enqueue(self, method: str, path: str, payload: dict) -> None:
        self.db.outbox_add(method, path, json.dumps(payload))
        logger.info("Queued offline request %s %s (outbox)", method, path)

    def pending_count(self) -> int:
        return self.db.outbox_count()

    def flush(self) -> tuple[int, int]:
        """Attempts to send every queued row, oldest first.
        Returns (sent, still_pending). Never raises."""
        sent = 0
        for row in self.db.outbox_pending(MAX_FLUSH_BATCH):
            try:
                payload = json.loads(row["payload_json"])
            except json.JSONDecodeError:
                self.db.outbox_delete(row["id"])
                continue
            try:
                self.api.send(row["method"], row["path"], payload)
            except ApiUnreachable as exc:
                self.db.outbox_mark_attempt(row["id"], str(exc))
                break  # still offline; stop hammering
            except Exception as exc:
                # Deterministic rejection (quota/auth/validation): drop.
                logger.warning("Dropping outbox row %s %s: %s", row["method"], row["path"], exc)
                self.db.outbox_delete(row["id"])
                continue
            self.db.outbox_delete(row["id"])
            sent += 1
        return sent, self.db.outbox_count()
