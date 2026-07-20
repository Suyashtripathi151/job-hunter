-- Job Hunter local schema. SQLite dialect.
-- Single-user, single-row tables (profile, filters, automation_settings)
-- use a fixed id = 1 and are upserted rather than duplicated.

-- Local READ CACHE of the server's per-user profile (see
-- app/db/models/profile.py::UserProfile on the server). The server is
-- the source of truth - api/profile_sync.py pulls it at login and
-- pushes writes there before refreshing this cache. Kept for
-- synchronous local reads during automation runs.
CREATE TABLE IF NOT EXISTS profile (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    full_name TEXT DEFAULT '',
    email TEXT DEFAULT '',
    phone TEXT DEFAULT '',
    current_city TEXT DEFAULT '',
    preferred_cities TEXT DEFAULT '',        -- comma-separated
    experience_years REAL DEFAULT 0,
    current_ctc TEXT DEFAULT '',
    expected_ctc TEXT DEFAULT '',
    notice_period TEXT DEFAULT '',
    skills TEXT DEFAULT '',                  -- comma-separated
    skill_experience TEXT DEFAULT '',        -- "python:5, django:3" style
    default_skill_experience_years REAL DEFAULT 0,  -- 0 = disabled
    education TEXT DEFAULT '',
    portfolio_url TEXT DEFAULT '',
    linkedin_url TEXT DEFAULT '',
    github_url TEXT DEFAULT '',
    resume_headline TEXT DEFAULT '',
    cover_letter_template TEXT DEFAULT '',
    willing_to_relocate INTEGER DEFAULT 0,   -- legacy; mirrors pref_relocate
    work_authorization TEXT DEFAULT '',
    -- Employment (factual)
    current_company TEXT DEFAULT '',
    current_role TEXT DEFAULT '',
    relevant_experience TEXT DEFAULT '',
    last_working_day TEXT DEFAULT '',
    earliest_joining_date TEXT DEFAULT '',
    currently_serving_notice TEXT DEFAULT '',  -- '' | yes | no
    can_buyout_notice TEXT DEFAULT '',
    -- Preferences (tri-state: '' = not specified -> AI positivity applies)
    pref_relocate TEXT DEFAULT '',
    pref_anywhere_india TEXT DEFAULT '',
    pref_international TEXT DEFAULT '',
    pref_travel TEXT DEFAULT '',
    pref_wfo TEXT DEFAULT '',
    pref_hybrid TEXT DEFAULT '',
    pref_remote TEXT DEFAULT '',
    pref_rotational_shifts TEXT DEFAULT '',
    pref_night_shifts TEXT DEFAULT '',
    pref_weekends TEXT DEFAULT '',
    pref_overtime TEXT DEFAULT '',
    pref_f2f_interviews TEXT DEFAULT '',
    -- Personal details
    age INTEGER DEFAULT NULL,
    gender TEXT DEFAULT '',
    has_disability INTEGER DEFAULT 0,
    disability_details TEXT DEFAULT '',
    updated_at TEXT DEFAULT (datetime('now'))
);

-- Local READ CACHE of the server's resume metadata (server is the
-- source of truth for both the row and the file bytes - see
-- app/api/v1/resumes.py). file_path is empty until the file is
-- actually downloaded on first automation use (see
-- automation/resume_cache.py); server_id maps this cache row to the
-- server's resume id for re-download/edit/delete calls.
CREATE TABLE IF NOT EXISTS resumes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    server_id INTEGER,
    label TEXT NOT NULL,
    file_path TEXT NOT NULL DEFAULT '',
    original_filename TEXT DEFAULT '',
    keywords TEXT DEFAULT '',                -- comma-separated match keywords
    is_default INTEGER DEFAULT 0,
    uploaded_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS filters (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    keywords TEXT DEFAULT '',
    skills TEXT DEFAULT '',
    experience_min REAL DEFAULT 0,
    experience_max REAL DEFAULT 0,
    locations TEXT DEFAULT '',
    remote INTEGER DEFAULT 0,
    hybrid INTEGER DEFAULT 0,
    work_from_home INTEGER DEFAULT 0,
    salary_min REAL DEFAULT 0,
    salary_max REAL DEFAULT 0,
    company_size TEXT DEFAULT '',
    industry TEXT DEFAULT '',
    posted_within TEXT DEFAULT 'any',        -- today | 3days | 7days | any
    easy_apply_only INTEGER DEFAULT 1,
    permanent_only INTEGER DEFAULT 0,
    require_skill_match INTEGER DEFAULT 1,   -- 0 = apply to all, ignore keyword/skill match
    negative_keywords TEXT DEFAULT 'sales,bpo,call center,voice process,marketing'
);

CREATE TABLE IF NOT EXISTS automation_settings (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    apply_automatically INTEGER DEFAULT 0,
    max_applications_per_day INTEGER DEFAULT 20,
    delay_min_seconds INTEGER DEFAULT 8,
    delay_max_seconds INTEGER DEFAULT 25,
    random_delay INTEGER DEFAULT 1,
    scroll_like_human INTEGER DEFAULT 1,
    random_mouse_movement INTEGER DEFAULT 1,
    pause_after_x_applications INTEGER DEFAULT 10,
    pause_duration_seconds INTEGER DEFAULT 120,
    stop_after_x_successful INTEGER DEFAULT 0,  -- 0 = disabled
    schedule_mode TEXT DEFAULT 'manual',        -- manual | daily | hourly | custom
    schedule_time TEXT DEFAULT '09:00',         -- for daily
    schedule_interval_minutes INTEGER DEFAULT 60, -- for hourly/custom
    headless INTEGER DEFAULT 0,
    manual_answer_timeout_minutes INTEGER DEFAULT 10  -- 0 = wait indefinitely
);

-- Note: api_key is stored in plaintext, same local-only posture as the
-- rest of this app's data (Naukri session, applied-job history, etc.)
-- - nothing here is transmitted anywhere except directly to the chosen
-- AI provider's own API when answering a question.
CREATE TABLE IF NOT EXISTS ai_settings (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    provider TEXT DEFAULT 'none',              -- none | ollama | openai | claude
    api_key TEXT DEFAULT '',                   -- used by openai / claude only
    ollama_base_url TEXT DEFAULT 'http://localhost:11434',
    ollama_model TEXT DEFAULT 'llama3',
    openai_model TEXT DEFAULT 'gpt-4o-mini',
    claude_model TEXT DEFAULT 'claude-sonnet-5'
);

CREATE TABLE IF NOT EXISTS search_templates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    keywords TEXT DEFAULT '',
    filters_json TEXT DEFAULT '{}',
    created_at TEXT DEFAULT (datetime('now')),
    last_run_at TEXT
);

CREATE TABLE IF NOT EXISTS applied_jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    company TEXT DEFAULT '',
    role TEXT DEFAULT '',
    location TEXT DEFAULT '',
    salary TEXT DEFAULT '',
    job_link TEXT NOT NULL UNIQUE,
    applied_time TEXT DEFAULT (datetime('now')),
    status TEXT DEFAULT 'applied',     -- applied | failed | skipped | already_applied
    resume_used TEXT DEFAULT '',
    notes TEXT DEFAULT ''
);

-- Local READ CACHE of the server's per-user answer memory (plus the
-- write path for answers produced offline, which sync up via the
-- outbox). The server is the source of truth; api/sync.py delta-pulls
-- updates into this table at login and run start.
CREATE TABLE IF NOT EXISTS question_answers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    question_key TEXT NOT NULL UNIQUE,   -- normalized question text
    answer_value TEXT DEFAULT '',
    source TEXT DEFAULT '',              -- ai | manual | imported | '' (legacy)
    synced INTEGER DEFAULT 0,            -- 1 once the server has this answer
    updated_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT DEFAULT (datetime('now')),
    level TEXT DEFAULT 'INFO',
    logger_name TEXT DEFAULT '',
    message TEXT DEFAULT ''
);

-- Full history of every question the Easy Apply chatbot asked and what
-- was answered, per job, including HOW the answer was produced
-- (profile rule / remembered / AI / manual) and what the on-screen
-- choices were. Distinct from question_answers above (which is the
-- one-row-per-question memory used to *produce* answers): this is an
-- append-only audit log for reviewing and improving answers later.
-- Recording is toggled from the Settings tab (config: qa_logging.enabled).
CREATE TABLE IF NOT EXISTS qa_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT DEFAULT (datetime('now')),
    job_title TEXT DEFAULT '',
    company TEXT DEFAULT '',
    job_link TEXT DEFAULT '',
    question TEXT DEFAULT '',
    answer TEXT DEFAULT '',
    answer_source TEXT DEFAULT '',   -- rule:<name> | skill_experience | default_skill_years | remembered | ai | manual
    interaction_type TEXT DEFAULT '',-- text | radio | checkbox | ... (see automation/interaction_engine)
    options TEXT DEFAULT '',         -- on-screen choices at the time, comma-separated
    submitted INTEGER DEFAULT 0      -- 1 if the answer was successfully submitted to the widget
);

-- Durable retry queue for backend writes made while the server was
-- unreachable (application reports, manual-answer saves). Replayed by
-- api/outbox.py; rows are deleted once the server accepts (or
-- deterministically rejects) them.
CREATE TABLE IF NOT EXISTS outbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    method TEXT NOT NULL,            -- POST | PUT
    path TEXT NOT NULL,              -- API path, e.g. /applications
    payload_json TEXT NOT NULL,
    created_at TEXT DEFAULT (datetime('now')),
    attempts INTEGER DEFAULT 0,
    last_error TEXT DEFAULT ''
);

-- Key/value bookkeeping for server synchronization (answer-sync
-- watermark, one-time legacy import flag). See api/sync.py.
CREATE TABLE IF NOT EXISTS sync_state (
    key TEXT PRIMARY KEY,
    value TEXT DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_applied_jobs_time ON applied_jobs(applied_time);
CREATE INDEX IF NOT EXISTS idx_logs_timestamp ON logs(timestamp);
CREATE INDEX IF NOT EXISTS idx_qa_log_timestamp ON qa_log(timestamp);
