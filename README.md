# Job Hunter — Client (Desktop App)

Desktop app that automates **Easy Apply** applications on
[naukri.com](https://www.naukri.com) using the user's own account. This
is the **client** of a three-repo system:

| Repo | What it is |
|---|---|
| **job-hunter** (this repo) | Desktop client — CustomTkinter GUI + Playwright automation, packaged with PyInstaller. Installed on each user's machine. |
| **job-hunter-server** | FastAPI backend — auth/licensing, subscriptions, usage quotas, AI proxying, answer memory, audit logs. Always running. |
| **job-hunter-admin** | React app (public site + admin panel) — served by the backend at the site root. |

At runtime there are **two processes**: the backend server (which also
serves the admin panel) and this client on the user's device. The client
signs in to the backend, is authorized per subscription before each run,
reports every application for quota enforcement, and proxies AI
question-answering through the server (no AI keys live on the client).

The actual client code and detailed setup live in [`client/`](client/) —
see [client/README.md](client/README.md).

## Quick start

```powershell
cd client
python -m venv ..\.venv
..\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
playwright install chromium
python main.py
```

On launch you sign in with an account created in the admin panel
(`job-hunter-admin`, served by `job-hunter-server`). The backend address
is configured in `client/config/default_config.json` (`server.base_url`),
overridable per-install via `client/config/config.json`.

## Build a distributable .exe

```powershell
cd client
..\.venv\Scripts\python.exe -m PyInstaller job_hunter.spec --noconfirm
# -> client\dist\JobHunter\JobHunter.exe  (folder build; ship the whole folder)
```

## Related repos

- Backend: `job-hunter-server` (run this first; it must be reachable)
- Admin panel: `job-hunter-admin` (build it into the backend; open `/`, sign in at `/admin/login`)
