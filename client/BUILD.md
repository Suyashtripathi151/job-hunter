# Building & Distributing the Job Hunter Client

One codebase, three installers — Windows (`.exe`), macOS (`.dmg`), Linux
(`.AppImage`). Each is a self-contained package: users just download and
run it, no separate Python/dependency install required.

## Why three separate builds (not one universal file)

PyInstaller — like every Python packager — **cannot cross-compile**. It
bundles the OS-native GUI toolkit (Tkinter) and browser-automation driver
(Playwright) for whatever OS it's *running on*, so a build produced on
Windows only runs on Windows. There is no single artifact that runs on
all three OSes; you always end up with three builds from the same
source. GitHub Actions (below) is what lets one push produce all three
without you owning a Windows PC, a Mac, and a Linux box yourself.

## Automatic builds (recommended path)

`.github/workflows/build-client.yml` builds all three installers on
their native runners and, on a version tag, publishes them together as
a GitHub Release:

```bash
git tag v2.0.0
git push origin v2.0.0
```

A few minutes later, `https://github.com/<you>/job-hunter/releases`
has `JobHunterSetup-2.0.0.exe`, `JobHunter-2.0.0-mac.dmg`, and
`JobHunter-2.0.0-x86_64.AppImage` attached to the release. Users always
download the one for their OS from there.

To test the pipeline without cutting a real version, use **Actions →
Build client → Run workflow** — builds all three as downloadable
artifacts, no release is created.

## Building one locally (for testing on that OS)

`build.py` wraps everything below into one OS-aware command: creates
`.venv`, installs `requirements.txt`, runs PyInstaller, then builds
that OS's installer (`iscc` / `build_dmg.sh` / `build_appimage.sh`).
Run it **on each OS** you want to ship for — it never cross-compiles:

```bash
cd client
python build.py                  # folder build + this OS's installer
python build.py --version 2.1.0  # override the version string
python build.py --no-installer   # folder build only
```

Manual equivalent, if you'd rather run each step yourself:

```bash
cd client
python -m venv .venv
# Windows: .venv\Scripts\Activate.ps1   |   macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
pyinstaller job_hunter.spec --noconfirm
```

That alone produces a runnable folder build (`dist/JobHunter/`, or
`dist/JobHunter.app` on macOS) — enough to test the app itself. Each
OS's actual installer needs one more step, using **that OS's own
tooling** (none of these run cross-platform; `build.py` picks the
right one automatically):

**Windows** — [Inno Setup](https://jrsoftware.org/isinfo.php):
```powershell
iscc packaging\windows\job_hunter.iss
# -> packaging\windows\output\JobHunterSetup-<version>.exe
```

**macOS**:
```bash
chmod +x packaging/macos/build_dmg.sh
packaging/macos/build_dmg.sh 2.0.0
# -> packaging/macos/output/JobHunter-2.0.0-mac.dmg
```

**Linux**:
```bash
chmod +x packaging/linux/build_appimage.sh
packaging/linux/build_appimage.sh 2.0.0
# -> packaging/linux/output/JobHunter-2.0.0-x86_64.AppImage
```

## What the installer does (and doesn't) include

- **Bundled**: Python runtime, the GUI toolkit, the app code, and the
  Playwright *driver* (the launcher scripts, not a browser).
- **Not bundled**: the Chromium browser itself (~150 MB). It downloads
  once, automatically, the first time the app launches — a small setup
  window shows progress. This keeps all three installers small and
  avoids shipping a huge OS-specific binary in each one. Requires
  internet access on first launch only; Chromium is then cached and
  reused on every later run.
- **No manual dependency steps for users** — no "install Python", no
  `pip install`, no `playwright install`. The installer (or, on Linux,
  just running the AppImage) is the only step.

## Where user data lives (per OS)

Installers place the *program* somewhere the user may not be able to
write to (Program Files, `/Applications`, a read-only AppImage mount),
so all persistent state (the SQLite DB, saved Naukri browser session,
logs, exports, resumes, `config.json` overrides) lives in a per-user,
writable, OS-standard data directory instead — resolved automatically
by `config/config_manager.py`:

| OS | Location |
|---|---|
| Windows | `%LOCALAPPDATA%\JobHunter` |
| macOS | `~/Library/Application Support/JobHunter` |
| Linux | `$XDG_DATA_HOME/JobHunter` (usually `~/.local/share/JobHunter`) |

Uninstalling the app does **not** delete this directory — a reinstall
or upgrade keeps the user's profile, resumes, and application history.
Delete it manually for a full reset.

## Pointing the client at your backend

**Nothing to configure before building.** The backend address is not
baked into the installer at all — the same installer works against any
deployment. On first launch, the login window has a **Server** field
where the user (or whoever hands them their login) enters the backend's
address once; it's validated and remembered from then on (stored in the
per-user config, not the install directory, so it survives upgrades).

For a real deployment the address must be `https://...` — the client
refuses plain `http://` to any non-localhost host, to avoid sending
login credentials in cleartext. `http://` is only accepted for
`localhost`/`127.0.0.1`, which is what local development uses.

## Code signing (optional, not yet configured)

Unsigned builds trigger OS security warnings the first time a user
opens them:
- **Windows**: SmartScreen "unrecognized app" — users click "More info
  → Run anyway". Fixable with an Authenticode code-signing certificate.
- **macOS**: Gatekeeper "Apple could not verify this app is free of
  malware" — users right-click → Open the first time. Fixable only
  with a **paid Apple Developer account** (code signing + notarization;
  hooks for this are already commented out in
  `packaging/macos/build_dmg.sh`).
- **Linux**: AppImages have no equivalent gatekeeping; users just need
  to `chmod +x` the file.

None of this blocks distribution — it's a one-time trust prompt, not a
functional limitation.
