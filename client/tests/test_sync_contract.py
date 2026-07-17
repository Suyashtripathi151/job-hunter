"""Wire-contract and offline-outbox tests for the backend integration.

1. normalize() parity: the client's question normalization must produce
   byte-identical keys to the server's copy (server/app/services/
   answer_service.py) or answer-cache lookups silently miss.
2. Outbox: queued requests survive and replay in order; rows the server
   rejects deterministically are dropped instead of poisoning the queue.

Usage:
    python tests/test_sync_contract.py
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config.config_manager import config

_tmp_db = Path(tempfile.gettempdir()) / "job_hunter_test_sync.db"
if _tmp_db.exists():
    _tmp_db.unlink()
config.set("app.db_file", str(_tmp_db), persist=False)

from api.errors import ApiQuotaError, ApiUnreachable  # noqa: E402
from api.outbox import Outbox  # noqa: E402
from automation.question_handler import normalize  # noqa: E402
from database.db_manager import DatabaseManager  # noqa: E402

PASS = FAIL = 0


def check(name: str, condition: bool) -> None:
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"[PASS] {name}")
    else:
        FAIL += 1
        print(f"[FAIL] {name}")


# --- 1. normalize() parity (same samples as server tests/test_answers.py) ---
PARITY_SAMPLES = [
    ("  What is your\n Notice   Period? ", "what is your notice period?"),
    ("ARE YOU WILLING TO RELOCATE", "are you willing to relocate"),
    ("Tabs\tand\tspaces", "tabs and spaces"),
]
for raw, expected in PARITY_SAMPLES:
    check(f"normalize parity: {expected!r}", normalize(raw) == expected)


# --- 2. Outbox behavior with a scripted fake ApiClient ---
class FakeApi:
    """Scripted responses per call index: 'ok', 'offline', 'quota'."""

    def __init__(self, script: list[str]):
        self.script = script
        self.sent: list[tuple[str, str]] = []
        self._calls = 0

    def send(self, method: str, path: str, payload: dict) -> dict:
        action = self.script[min(self._calls, len(self.script) - 1)]
        self._calls += 1
        if action == "offline":
            raise ApiUnreachable("connection refused")
        if action == "quota":
            raise ApiQuotaError("daily_cap_reached")
        self.sent.append((method, path))
        return {}


db = DatabaseManager()

# Queued rows replay in order once online.
outbox = Outbox(FakeApi(["ok"]), db)
outbox.enqueue("POST", "/applications", {"client_event_id": "e1"})
outbox.enqueue("PUT", "/answers", {"question_key": "q", "answer_value": "a"})
check("outbox stores queued rows", outbox.pending_count() == 2)
sent, pending = outbox.flush()
check("outbox flush sends everything when online", sent == 2 and pending == 0)
check("outbox preserves order", outbox.api.sent == [("POST", "/applications"), ("PUT", "/answers")])

# Offline stops the flush and keeps rows.
outbox = Outbox(FakeApi(["offline"]), db)
outbox.enqueue("POST", "/applications", {"client_event_id": "e2"})
sent, pending = outbox.flush()
check("outbox keeps rows while offline", sent == 0 and pending == 1)
row = db.outbox_pending(10)[0]
check("outbox records the attempt", row["attempts"] == 1 and "refused" in row["last_error"])

# Deterministic rejection (quota) drops the row instead of retrying forever.
sent, pending = Outbox(FakeApi(["quota"]), db).flush()
check("outbox drops server-rejected rows", sent == 0 and pending == 0)

print(f"\n{PASS} passed, {FAIL} failed")
sys.exit(1 if FAIL else 0)
