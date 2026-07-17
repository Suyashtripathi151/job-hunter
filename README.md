# Job Hunter - SaaS Edition

Automated **Easy Apply** applications on [naukri.com](https://www.naukri.com).

## Two things run

1. **The server** (always on, one deployable) — the FastAPI backend
   *with the admin panel bundled in*. Owns users, auth, subscriptions/
   licensing, usage quotas, ALL AI processing (provider keys never leave
   the server), the per-user answer memory, and audit logging. Admins
   use it in a browser at `/admin`.
2. **The client** — a desktop app installed on each user's machine.

```
job-hunter/            (this repo)
  client/       Desktop app (CustomTkinter + Playwright, packaged with
                PyInstaller). Browser automation on the user's machine.
  server/       FastAPI backend + bundled admin panel.
    app/        API + serves the admin panel at /admin
    admin-ui/   React + Vite source (builds into app/static/admin)
```

There are three *codebases* (client, server, admin-ui) but only **two
running processes**: the server (which serves the admin panel itself)
and the client. The admin panel is not a separate process.

## How the pieces fit

```
Desktop client ──JWT──▶ Backend API ──▶ AI provider (OpenAI/Claude/Ollama)
     │                     │
     │ browser automation  │ users / plans / quotas / logs
     ▼                     ▼
  naukri.com          Admin panel (/admin)
```

- The client **signs in** at launch (offline grace window applies) and
  asks the server for authorization before every run.
- Every submitted application is **reported to the server**, which
  atomically enforces the per-plan daily cap - a modified client cannot
  exceed it. Offline submissions queue in a local outbox and pause the
  run after a configurable threshold.
- Screening-question answers come from profile rules first (local,
  free), then the **server-side answer cache** (free), then the
  server-proxied **AI** (metered per plan), then a manual prompt.
- Admins manage users, plans, per-user limit overrides, expiry, and
  view logins / AI requests / applications / audit logs at `/admin`.

## Quick start

1. **Server** - see [server/README.md](server/README.md):
   `pip install -r requirements.txt`, seed an admin with
   `python -m app.seed`, run `uvicorn app.main:app`.
2. **Admin panel** (bundled in the server) - `cd server\admin-ui && npm install && npm run build`
   (outputs into the server's static dir), then open
   http://127.0.0.1:8000/admin and create users/plans. See
   [server/admin-ui/README.md](server/admin-ui/README.md).
3. **Client** - see [client/README.md](client/README.md):
   `pip install -r requirements.txt`, `playwright install chromium`,
   `python main.py`, then sign in with a user created in the admin panel.

The client's server address lives in `client/config/default_config.json`
(`server.base_url`), overridable per-install via `config.json`.
