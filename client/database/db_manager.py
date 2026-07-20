"""
SQLite persistence layer for Job Hunter.

A single `DatabaseManager` singleton owns the connection and exposes
typed CRUD methods for every table. `check_same_thread=False` plus an
internal RLock lets the GUI (main thread) and the automation engine
(background thread running its own asyncio loop) share one connection
safely, since Playwright automation and CustomTkinter both need to
read/write profile, filters, and applied-job data concurrently.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Any

from config.config_manager import config

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"


class DatabaseManager:
    _instance: "DatabaseManager | None" = None
    _create_lock = threading.Lock()

    def __new__(cls) -> "DatabaseManager":
        with cls._create_lock:
            if cls._instance is None:
                instance = super().__new__(cls)
                instance._init()
                cls._instance = instance
            return cls._instance

    def _init(self) -> None:
        self._lock = threading.RLock()
        db_path: Path = config.resolve_path("app.db_file")
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._apply_schema()
        self._run_migrations()
        self._ensure_singleton_rows()

    def _apply_schema(self) -> None:
        with self._lock:
            with open(SCHEMA_PATH, "r", encoding="utf-8") as fh:
                self._conn.executescript(fh.read())
            self._conn.commit()

    def _run_migrations(self) -> None:
        """`CREATE TABLE IF NOT EXISTS` in schema.sql only helps on a
        fresh database - existing installs need new columns added
        explicitly. Each entry here is a no-op if the column already
        exists."""
        self._add_column_if_missing("profile", "skill_experience", "TEXT DEFAULT ''")
        self._add_column_if_missing("profile", "default_skill_experience_years", "REAL DEFAULT 0")
        self._add_column_if_missing("automation_settings", "manual_answer_timeout_minutes", "INTEGER DEFAULT 10")
        self._add_column_if_missing("filters", "require_skill_match", "INTEGER DEFAULT 1")
        # Candidate-configuration expansion (employment + preferences).
        for col in (
            "current_company", "current_role", "relevant_experience",
            "last_working_day", "earliest_joining_date",
            "currently_serving_notice", "can_buyout_notice",
            "pref_relocate", "pref_anywhere_india", "pref_international",
            "pref_travel", "pref_wfo", "pref_hybrid", "pref_remote",
            "pref_rotational_shifts", "pref_night_shifts", "pref_weekends",
            "pref_overtime", "pref_f2f_interviews",
        ):
            self._add_column_if_missing("profile", col, "TEXT DEFAULT ''")
        # AI positivity level (see models/ai_settings.py).
        self._add_column_if_missing("ai_settings", "positivity_level", "TEXT DEFAULT 'balanced'")
        # SaaS refactor: question_answers became the local read cache of
        # the server's per-user answer memory.
        self._add_column_if_missing("question_answers", "source", "TEXT DEFAULT ''")
        self._add_column_if_missing("question_answers", "synced", "INTEGER DEFAULT 0")
        # SaaS refactor: profile/resumes became local read caches of the
        # server's UserProfile/UserResume tables.
        for col in ("age INTEGER DEFAULT NULL", "gender TEXT DEFAULT ''",
                    "has_disability INTEGER DEFAULT 0", "disability_details TEXT DEFAULT ''"):
            name, col_def = col.split(" ", 1)
            self._add_column_if_missing("profile", name, col_def)
        self._add_column_if_missing("resumes", "server_id", "INTEGER")
        self._add_column_if_missing("resumes", "original_filename", "TEXT DEFAULT ''")
        # AI calls moved server-side; a provider API key must never
        # linger on disk from a pre-SaaS install.
        with self._lock:
            self._conn.execute("UPDATE ai_settings SET api_key = '' WHERE api_key != ''")
            self._conn.commit()

    def _add_column_if_missing(self, table: str, column: str, column_def: str) -> None:
        with self._lock:
            existing = {row["name"] for row in self._conn.execute(f"PRAGMA table_info({table})")}
            if column not in existing:
                self._conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {column_def}")
                self._conn.commit()

    def _ensure_singleton_rows(self) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT OR IGNORE INTO profile (id) VALUES (1)"
            )
            self._conn.execute(
                "INSERT OR IGNORE INTO filters (id) VALUES (1)"
            )
            self._conn.execute(
                "INSERT OR IGNORE INTO automation_settings (id) VALUES (1)"
            )
            self._conn.execute(
                "INSERT OR IGNORE INTO ai_settings (id) VALUES (1)"
            )
            self._conn.commit()

    # ------------------------------------------------------------------ #
    # Generic helpers
    # ------------------------------------------------------------------ #

    def _query(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        with self._lock:
            cur = self._conn.execute(sql, params)
            return cur.fetchall()

    def _execute(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        with self._lock:
            cur = self._conn.execute(sql, params)
            self._conn.commit()
            return cur

    @staticmethod
    def _row_to_dict(row: sqlite3.Row | None) -> dict | None:
        return dict(row) if row is not None else None

    # ------------------------------------------------------------------ #
    # Profile
    # ------------------------------------------------------------------ #

    def get_profile(self) -> dict:
        rows = self._query("SELECT * FROM profile WHERE id = 1")
        return self._row_to_dict(rows[0]) if rows else {}

    def save_profile(self, data: dict[str, Any]) -> None:
        # Data-driven: persist exactly the columns Profile.to_row()
        # produces, so new profile fields need no change here. Guard
        # against unknown keys by intersecting with the live table
        # schema (id/updated_at are managed separately).
        valid = {r["name"] for r in self._query("PRAGMA table_info(profile)")} - {"id", "updated_at"}
        columns = [c for c in data.keys() if c in valid]
        values = [data.get(col) for col in columns]
        set_clause = ", ".join(f"{col} = ?" for col in columns)
        self._execute(
            f"UPDATE profile SET {set_clause}, updated_at = datetime('now') WHERE id = 1",
            tuple(values),
        )

    def clear_profile_cache(self) -> None:
        """Wipes the cached profile back to defaults - called on logout
        so the next signed-in account never sees a stale profile."""
        self._execute("DELETE FROM profile WHERE id = 1")
        self._execute("INSERT OR IGNORE INTO profile (id) VALUES (1)")

    # ------------------------------------------------------------------ #
    # Resumes (local cache of the server's resume metadata + files
    # downloaded on first automation use - see automation/resume_cache.py)
    # ------------------------------------------------------------------ #

    def add_resume(
        self, label: str, keywords: str, server_id: int | None = None,
        original_filename: str = "", is_default: bool = False, file_path: str = "",
    ) -> int:
        if is_default:
            self._execute("UPDATE resumes SET is_default = 0")
        cur = self._execute(
            """INSERT INTO resumes (label, file_path, keywords, server_id, original_filename, is_default)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (label, file_path, keywords, server_id, original_filename, int(is_default)),
        )
        return cur.lastrowid

    def update_resume(self, resume_id: int, label: str, keywords: str, is_default: bool = False) -> None:
        if is_default:
            self._execute("UPDATE resumes SET is_default = 0")
        self._execute(
            "UPDATE resumes SET label = ?, keywords = ?, is_default = ? WHERE id = ?",
            (label, keywords, int(is_default), resume_id),
        )

    def set_resume_cache_path(self, resume_id: int, file_path: str) -> None:
        self._execute("UPDATE resumes SET file_path = ? WHERE id = ?", (file_path, resume_id))

    def delete_resume(self, resume_id: int) -> None:
        rows = self._query("SELECT file_path FROM resumes WHERE id = ?", (resume_id,))
        if rows and rows[0]["file_path"]:
            Path(rows[0]["file_path"]).unlink(missing_ok=True)
        self._execute("DELETE FROM resumes WHERE id = ?", (resume_id,))

    def get_resumes(self) -> list[dict]:
        return [dict(r) for r in self._query("SELECT * FROM resumes ORDER BY id")]

    def get_resume_by_server_id(self, server_id: int) -> dict | None:
        rows = self._query("SELECT * FROM resumes WHERE server_id = ?", (server_id,))
        return self._row_to_dict(rows[0]) if rows else None

    def get_default_resume(self) -> dict | None:
        rows = self._query("SELECT * FROM resumes WHERE is_default = 1 LIMIT 1")
        if rows:
            return dict(rows[0])
        rows = self._query("SELECT * FROM resumes ORDER BY id LIMIT 1")
        return self._row_to_dict(rows[0]) if rows else None

    def clear_resume_cache(self) -> None:
        """Deletes every cached resume row and unlinks any downloaded
        file - called on logout so the next signed-in account never
        sees another account's resumes."""
        for row in self.get_resumes():
            if row.get("file_path"):
                Path(row["file_path"]).unlink(missing_ok=True)
        self._execute("DELETE FROM resumes")

    # ------------------------------------------------------------------ #
    # Filters
    # ------------------------------------------------------------------ #

    def get_filters(self) -> dict:
        rows = self._query("SELECT * FROM filters WHERE id = 1")
        return self._row_to_dict(rows[0]) if rows else {}

    def save_filters(self, data: dict[str, Any]) -> None:
        columns = [
            "keywords", "skills", "experience_min", "experience_max", "locations",
            "remote", "hybrid", "work_from_home", "salary_min", "salary_max",
            "company_size", "industry", "posted_within", "easy_apply_only",
            "permanent_only", "require_skill_match", "negative_keywords",
        ]
        values = [data.get(col) for col in columns]
        set_clause = ", ".join(f"{col} = ?" for col in columns)
        self._execute(f"UPDATE filters SET {set_clause} WHERE id = 1", tuple(values))

    # ------------------------------------------------------------------ #
    # Automation settings
    # ------------------------------------------------------------------ #

    def get_automation_settings(self) -> dict:
        rows = self._query("SELECT * FROM automation_settings WHERE id = 1")
        return self._row_to_dict(rows[0]) if rows else {}

    def save_automation_settings(self, data: dict[str, Any]) -> None:
        columns = [
            "apply_automatically", "max_applications_per_day", "delay_min_seconds",
            "delay_max_seconds", "random_delay", "scroll_like_human",
            "random_mouse_movement", "pause_after_x_applications",
            "pause_duration_seconds", "stop_after_x_successful", "schedule_mode",
            "schedule_time", "schedule_interval_minutes", "headless",
            "manual_answer_timeout_minutes",
        ]
        values = [data.get(col) for col in columns]
        set_clause = ", ".join(f"{col} = ?" for col in columns)
        self._execute(f"UPDATE automation_settings SET {set_clause} WHERE id = 1", tuple(values))

    # ------------------------------------------------------------------ #
    # AI settings
    # ------------------------------------------------------------------ #

    def get_ai_settings(self) -> dict:
        rows = self._query("SELECT * FROM ai_settings WHERE id = 1")
        return self._row_to_dict(rows[0]) if rows else {}

    def save_ai_settings(self, data: dict[str, Any]) -> None:
        # Only the positivity level lives client-side since AI moved to
        # the backend (provider/model/api_key columns are retired).
        self._execute(
            "UPDATE ai_settings SET positivity_level = ? WHERE id = 1",
            (data.get("positivity_level", "balanced"),),
        )

    # ------------------------------------------------------------------ #
    # Search templates
    # ------------------------------------------------------------------ #

    def save_search_template(self, name: str, keywords: str, filters: dict) -> int:
        cur = self._execute(
            """INSERT INTO search_templates (name, keywords, filters_json)
               VALUES (?, ?, ?)
               ON CONFLICT(name) DO UPDATE SET keywords = excluded.keywords,
                                                filters_json = excluded.filters_json""",
            (name, keywords, json.dumps(filters)),
        )
        return cur.lastrowid

    def delete_search_template(self, template_id: int) -> None:
        self._execute("DELETE FROM search_templates WHERE id = ?", (template_id,))

    def get_search_templates(self) -> list[dict]:
        rows = self._query("SELECT * FROM search_templates ORDER BY id")
        results = []
        for row in rows:
            item = dict(row)
            try:
                item["filters"] = json.loads(item.get("filters_json") or "{}")
            except json.JSONDecodeError:
                item["filters"] = {}
            results.append(item)
        return results

    def touch_search_template(self, template_id: int) -> None:
        self._execute(
            "UPDATE search_templates SET last_run_at = datetime('now') WHERE id = ?",
            (template_id,),
        )

    # ------------------------------------------------------------------ #
    # Applied jobs
    # ------------------------------------------------------------------ #

    def is_already_applied(self, job_link: str) -> bool:
        """True only if this job was genuinely completed before -
        successfully submitted, or detected as already-applied on
        Naukri. A prior `failed` or `skipped` attempt does NOT count:
        those never actually submitted (a transient error, a stuck
        chatbot, a since-fixed bug), so they must remain retryable.
        Treating every recorded row as 'applied' caused most jobs to be
        wrongly skipped once the local history filled with failures."""
        return self.get_prior_status(job_link) in ("applied", "already_applied")

    def get_prior_status(self, job_link: str) -> str | None:
        """The recorded outcome of the most recent attempt on this job,
        or None if never attempted. Lets the apply flow distinguish
        'already done' (skip quietly) from 'previously failed' (retry)
        from 'external redirect' (skip without re-opening)."""
        rows = self._query("SELECT status FROM applied_jobs WHERE job_link = ?", (job_link,))
        return rows[0]["status"] if rows else None

    def record_applied_job(
        self,
        company: str,
        role: str,
        location: str,
        salary: str,
        job_link: str,
        status: str,
        resume_used: str,
        notes: str = "",
    ) -> None:
        self._execute(
            """INSERT INTO applied_jobs (company, role, location, salary, job_link,
                                          status, resume_used, notes)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(job_link) DO UPDATE SET
                   status = excluded.status,
                   resume_used = excluded.resume_used,
                   notes = excluded.notes,
                   applied_time = datetime('now')""",
            (company, role, location, salary, job_link, status, resume_used, notes),
        )

    def get_applied_jobs(self, limit: int | None = None) -> list[dict]:
        sql = "SELECT * FROM applied_jobs ORDER BY applied_time DESC"
        if limit:
            sql += f" LIMIT {int(limit)}"
        return [dict(r) for r in self._query(sql)]

    def count_applied_today(self) -> int:
        rows = self._query(
            """SELECT COUNT(*) as c FROM applied_jobs
               WHERE status = 'applied' AND date(applied_time) = date('now')"""
        )
        return rows[0]["c"] if rows else 0

    def count_applied_since(self, since_iso: str) -> int:
        rows = self._query(
            "SELECT COUNT(*) as c FROM applied_jobs WHERE status = 'applied' AND applied_time >= ?",
            (since_iso,),
        )
        return rows[0]["c"] if rows else 0

    # ------------------------------------------------------------------ #
    # Question / answer memory
    # ------------------------------------------------------------------ #

    def get_answer(self, question_key: str) -> str | None:
        rows = self._query(
            "SELECT answer_value FROM question_answers WHERE question_key = ?",
            (question_key.strip().lower(),),
        )
        return rows[0]["answer_value"] if rows else None

    def save_answer(self, question_key: str, answer_value: str, source: str = "", synced: bool = False) -> None:
        self._execute(
            """INSERT INTO question_answers (question_key, answer_value, source, synced)
               VALUES (?, ?, ?, ?)
               ON CONFLICT(question_key) DO UPDATE SET
                   answer_value = excluded.answer_value,
                   source = excluded.source,
                   synced = excluded.synced,
                   updated_at = datetime('now')""",
            (question_key.strip().lower(), answer_value, source, int(synced)),
        )

    def get_all_answers(self) -> list[dict]:
        return [dict(r) for r in self._query("SELECT * FROM question_answers ORDER BY question_key")]

    def clear_question_answers_cache(self) -> None:
        self._execute("DELETE FROM question_answers")

    # ------------------------------------------------------------------ #
    # Server sync bookkeeping (see api/sync.py) + offline outbox
    # (see api/outbox.py)
    # ------------------------------------------------------------------ #

    def get_sync_state(self, key: str) -> str | None:
        rows = self._query("SELECT value FROM sync_state WHERE key = ?", (key,))
        return rows[0]["value"] if rows else None

    def set_sync_state(self, key: str, value: str) -> None:
        self._execute(
            """INSERT INTO sync_state (key, value) VALUES (?, ?)
               ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
            (key, value),
        )

    def reset_sync_watermarks(self) -> None:
        """Clears sync progress markers on logout so the next signed-in
        account does a full fresh pull. Deliberately leaves
        'answers_imported' untouched - that's a one-time, device-level
        legacy-migration flag unrelated to which account is signed in."""
        self._execute(
            "DELETE FROM sync_state WHERE key IN "
            "('answers_last_synced_at', 'profile_last_synced_at', 'resumes_last_synced_at')"
        )

    def outbox_add(self, method: str, path: str, payload_json: str) -> None:
        self._execute(
            "INSERT INTO outbox (method, path, payload_json) VALUES (?, ?, ?)",
            (method, path, payload_json),
        )

    def outbox_pending(self, limit: int = 50) -> list[dict]:
        return [dict(r) for r in self._query("SELECT * FROM outbox ORDER BY id LIMIT ?", (limit,))]

    def outbox_count(self) -> int:
        rows = self._query("SELECT COUNT(*) AS c FROM outbox")
        return rows[0]["c"] if rows else 0

    def outbox_delete(self, row_id: int) -> None:
        self._execute("DELETE FROM outbox WHERE id = ?", (row_id,))

    def outbox_mark_attempt(self, row_id: int, error: str) -> None:
        self._execute(
            "UPDATE outbox SET attempts = attempts + 1, last_error = ? WHERE id = ?",
            (error[:300], row_id),
        )

    # ------------------------------------------------------------------ #
    # Chatbot Q&A history (audit log - see qa_log in schema.sql)
    # ------------------------------------------------------------------ #

    def insert_qa_log(
        self,
        job_title: str,
        company: str,
        job_link: str,
        question: str,
        answer: str,
        answer_source: str,
        interaction_type: str,
        options: str,
        submitted: bool,
    ) -> None:
        self._execute(
            """INSERT INTO qa_log (job_title, company, job_link, question, answer,
                                    answer_source, interaction_type, options, submitted)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (job_title, company, job_link, question, answer,
             answer_source, interaction_type, options, int(submitted)),
        )

    def get_qa_log(self, limit: int = 1000) -> list[dict]:
        rows = self._query("SELECT * FROM qa_log ORDER BY id DESC LIMIT ?", (limit,))
        return [dict(r) for r in rows]

    def clear_qa_log(self) -> None:
        self._execute("DELETE FROM qa_log")

    # ------------------------------------------------------------------ #
    # Logs
    # ------------------------------------------------------------------ #

    def insert_log(self, level: str, logger_name: str, message: str) -> None:
        self._execute(
            "INSERT INTO logs (level, logger_name, message) VALUES (?, ?, ?)",
            (level, logger_name, message),
        )

    def get_logs(self, limit: int = 500) -> list[dict]:
        rows = self._query(
            "SELECT * FROM logs ORDER BY id DESC LIMIT ?", (limit,)
        )
        return [dict(r) for r in rows]

    def clear_logs(self) -> None:
        self._execute("DELETE FROM logs")

    # ------------------------------------------------------------------ #
    # Reports
    # ------------------------------------------------------------------ #

    def get_top_companies(self, limit: int = 10) -> list[dict]:
        rows = self._query(
            """SELECT company, COUNT(*) as applications
               FROM applied_jobs WHERE status = 'applied'
               GROUP BY company ORDER BY applications DESC LIMIT ?""",
            (limit,),
        )
        return [dict(r) for r in rows]

    def get_status_breakdown(self) -> list[dict]:
        rows = self._query(
            "SELECT status, COUNT(*) as count FROM applied_jobs GROUP BY status"
        )
        return [dict(r) for r in rows]

    def get_common_failure_reasons(self, limit: int = 10) -> list[dict]:
        rows = self._query(
            """SELECT notes as reason, COUNT(*) as count FROM applied_jobs
               WHERE status = 'failed' AND notes != ''
               GROUP BY notes ORDER BY count DESC LIMIT ?""",
            (limit,),
        )
        return [dict(r) for r in rows]

    def get_applications_between(self, start_iso: str, end_iso: str) -> list[dict]:
        rows = self._query(
            "SELECT * FROM applied_jobs WHERE applied_time BETWEEN ? AND ? ORDER BY applied_time",
            (start_iso, end_iso),
        )
        return [dict(r) for r in rows]
