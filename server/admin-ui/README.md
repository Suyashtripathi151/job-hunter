# Job Hunter — Admin Panel (bundled)

React + Vite admin panel for the Job Hunter backend. It is **bundled
with the server**: FastAPI serves the compiled assets at `/admin`
(same-origin, so no CORS). Building it writes straight into the
backend's static directory (`../app/static/admin`).

At runtime this is **not a separate process** — the backend serves it.
The whole server side (API + admin panel) is one deployable.

## Develop

```powershell
npm install
# Proxy API calls to your running backend (default http://127.0.0.1:8000):
$env:VITE_API_PROXY = "http://127.0.0.1:8010"
npm run dev            # http://localhost:5173/admin
```

## Build (so the server serves it)

```powershell
npm run build          # -> ..\app\static\admin
```

Then start the backend and open **http://<server>/admin**. Sign in with
an **admin** account. The panel talks to the same origin it's served
from (`/api/v1`), so there's no API URL to configure.
