# Job Hunter Server

FastAPI backend + React admin panel for the Job Hunter desktop client.
Owns everything a SaaS needs to own centrally: **users, authentication,
subscriptions/licensing, usage quotas, AI proxying (provider API keys
never leave this server), the per-user answer memory, and audit logs.**

## Quick start (dev)

```powershell
cd server
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt pytest httpx tzdata

copy .env.example .env      # then edit: JWT_SECRET at minimum

# Create the first admin (also creates the default plan + tables):
python -m app.seed --email admin@example.com --password <password>

# Optionally create a normal user:
python -m app.seed --email user@example.com --password <password> --role user

# Run:
python -m uvicorn app.main:app --reload
```

- API docs: http://127.0.0.1:8000/docs
- Admin panel: http://127.0.0.1:8000/admin (build it first, see below)
- Health check: http://127.0.0.1:8000/health

## Admin panel

The admin panel is a **separate project** at `../job-hunter-admin`
(outside this repo). It is still served by FastAPI as static files at
`/admin` — building it writes its output into `app/static/admin` here:

```powershell
cd ..\..\job-hunter-admin      # d:\job-hunter-admin
npm install
npm run build                  # -> ..\job-hunter\server\app\static\admin
```

Then the running server serves it at `http://<server>/admin`. If those
static files are absent the API still works; only `/admin` 404s. See
`d:\job-hunter-admin\README.md` for dev mode and the `ADMIN_BUILD_OUT`
override.

## Configuration (.env)

| Variable | Meaning |
|---|---|
| `DATABASE_URL` | `sqlite:///./jobhunter.db` (dev) or `postgresql+psycopg://...` (prod) |
| `JWT_SECRET` | HS256 signing key - generate a long random value |
| `ACCESS_TOKEN_TTL_MINUTES` / `REFRESH_TOKEN_TTL_DAYS` | token lifetimes (30 / 30 default) |
| `QUOTA_TZ` | timezone daily quotas reset in (default `Asia/Kolkata`) |
| `AI_PROVIDER` | `none` \| `openai` \| `claude` \| `ollama` |
| `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` / `OLLAMA_BASE_URL` | provider credentials/endpoints |
| `AUTO_CREATE_TABLES` | `true` for dev; `false` in prod (use alembic) |
| `RATE_LIMIT_ENABLED` | in-memory per-IP rate limiting |

## Architecture

```
app/
  core/       settings, JWT/argon2 security, deps, rate limiting
  db/         SQLAlchemy models (users, plans, subscriptions,
              device_sessions, usage_counters, user_answers,
              ai_request_logs, application_logs, runs, auth/audit logs,
              client_config)
  services/   auth (refresh rotation + reuse revocation), license
              (plan + per-user overrides), quota (atomic counters),
              answers (per-user memory), ai (cache -> provider -> meter)
  ai/         prompt builder + providers - moved verbatim from the
              desktop client when AI went server-side
  api/v1/     user-facing + admin routers
```

Key invariants:

- **Quotas are enforced here, atomically.** `POST /applications` does a
  conditional `UPDATE ... SET n = n + 1 WHERE n < limit RETURNING n` -
  correct under concurrency on both SQLite and PostgreSQL. A modified
  client cannot exceed its caps.
- **AI cache hits are free.** `POST /ai/answer` checks the per-user
  answer memory before metering or calling a provider.
- **`normalize()` is a wire contract.** The question-key normalization
  in `app/services/answer_service.py` must stay byte-identical to the
  client's `automation/question_handler.py` copy (parity tests exist in
  both suites).
- **Refresh tokens rotate.** Presenting an already-rotated token
  revokes the whole session chain (theft detection).

## Tests

```powershell
python -m pytest tests/
```

Covers auth/rotation/reuse-detection, license overrides and expiry,
quota enforcement (including a concurrency test at the cap boundary),
the AI pipeline with a fake provider, answer sync, and admin CRUD +
audit logging.

## Migrations

```powershell
alembic upgrade head                              # apply
alembic revision --autogenerate -m "change"       # after model edits
```

## Production checklist

- PostgreSQL via `DATABASE_URL`, `AUTO_CREATE_TABLES=false`, `alembic upgrade head`.
- Long random `JWT_SECRET`; real provider API keys; `AI_PROVIDER` set.
- TLS terminated in front of uvicorn (the desktop client refuses plain
  http:// to remote hosts).
- `python -m app.seed` for the first admin; everything else via /admin.
