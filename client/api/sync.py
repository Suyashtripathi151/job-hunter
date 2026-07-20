"""Answer-memory synchronization between the local read cache
(question_answers table) and the server-authoritative UserAnswer store.

- pull_answers(): delta-sync server -> local, tracked by the
  answers_last_synced_at watermark in sync_state. Called at login and
  at the start of every automation run, so remembered-answer lookups
  during a run stay instant and offline-safe.
- import_legacy_answers(): ONE-TIME push of the pre-SaaS local answer
  memory up to the server (additive only; server copies win).
"""

from __future__ import annotations

from api.client import ApiClient
from database.db_manager import DatabaseManager
from utils.logger import get_logger

logger = get_logger(__name__)

_IMPORT_FLAG = "answers_imported"
_WATERMARK = "answers_last_synced_at"


def import_legacy_answers(api: ApiClient, db: DatabaseManager) -> None:
    if db.get_sync_state(_IMPORT_FLAG):
        return
    items = [
        {"question_key": row["question_key"], "answer_value": row["answer_value"]}
        for row in db.get_all_answers()
        if row.get("answer_value")
    ]
    if items:
        result = api.bulk_answers(items)
        logger.info("Imported %s legacy answers to the server (%s sent)",
                    result.get("imported", 0), len(items))
    db.set_sync_state(_IMPORT_FLAG, "1")


def pull_answers(api: ApiClient, db: DatabaseManager) -> int:
    since = db.get_sync_state(_WATERMARK) or None
    answers = api.answers_since(since)
    latest = since or ""
    for item in answers:
        db.save_answer(item["question_key"], item["answer_value"],
                       source=item.get("source", ""), synced=True)
        latest = max(latest, item.get("updated_at", ""))
    if latest:
        db.set_sync_state(_WATERMARK, latest)
    if answers:
        logger.info("Pulled %s answer(s) from the server", len(answers))
    return len(answers)


def initial_sync(api: ApiClient, db: DatabaseManager) -> None:
    """Best-effort post-login sync; failures are non-fatal (the run-start
    sync will retry)."""
    from api import profile_sync

    try:
        import_legacy_answers(api, db)
        pull_answers(api, db)
        api.refresh_client_flags()
    except Exception as exc:
        logger.warning("Post-login sync failed (will retry at run start): %s", exc)

    profile_sync.initial_sync(api, db)
