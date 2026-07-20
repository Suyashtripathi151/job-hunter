# Cross-platform PyInstaller spec for Job Hunter.
#
# Build (on each OS separately - PyInstaller does not cross-compile;
# see BUILD.md and .github/workflows/build-client.yml for how all three
# installers get produced from one codebase):
#   pyinstaller job_hunter.spec --noconfirm
#
# Produces:
#   Windows/Linux : a FOLDER build at dist/JobHunter/ (run JobHunter.exe
#                    or ./JobHunter). Folder mode is deliberate: the
#                    bundled Playwright driver is sizeable, and a
#                    single-file exe/binary would re-extract it to a
#                    temp dir on every launch (slow startup); a folder
#                    build starts immediately.
#   macOS         : additionally wraps the folder build into a proper
#                    dist/JobHunter.app bundle (see BUNDLE() below), the
#                    form macOS installers (.dmg) expect.
#
# Persistent state (SQLite DB, saved browser session, logs, exports,
# resumes, config.json overrides) lives in a per-user OS data directory
# resolved at runtime (see config/config_manager.py:_per_user_data_root),
# NOT next to the executable - installers place the app itself somewhere
# the user may not be able to write to (Program Files, /Applications, a
# read-only AppImage mount).
#
# Notes:
# - Playwright's BROWSER binaries (Chromium) are NOT bundled here - they
#   download once on first launch (see automation/browser_bootstrap.py),
#   keeping all three installers small. The Playwright Python driver
#   itself IS bundled via collect_data_files.
# - customtkinter ships theme/font assets as package data;
#   collect_data_files pulls those in automatically.
# - config/default_config.json and database/schema.sql are read at
#   runtime via bundle-relative paths, so they're added explicitly to
#   `datas`.

import glob
import os
import sys

from PyInstaller.utils.hooks import collect_data_files

block_cipher = None

# One PNG source icon; PyInstaller converts it to .ico (Windows) / .icns
# (macOS) automatically via Pillow (already a project dependency) - no
# need to maintain separate per-OS icon files. Swap this file for real
# branding whenever it's ready; falls back to no icon if it's missing.
_ICON_PNG = "packaging/icons/icon.png"
ICON = _ICON_PNG if os.path.exists(_ICON_PNG) else None

# Anaconda-based Pythons on Windows keep several C-extension runtime
# DLLs in Library/bin, a location PyInstaller's dependency scan doesn't
# cover - without them the built exe dies on startup with "DLL load
# failed while importing _sqlite3" / "_tkinter" / etc. No-op on
# non-Windows and non-Anaconda Pythons (the files simply won't exist,
# and PyInstaller's normal scan finds everything).
_CONDA_RUNTIME_DLLS = [
    "sqlite3.dll", "tcl86t.dll", "tk86t.dll",
    "ffi.dll", "ffi-7.dll", "ffi-8.dll",
    "libbz2.dll", "liblzma.dll",
    # OpenSSL, used by the ssl/hashlib stdlib modules (and thus every
    # HTTPS call the app makes). Missing these produces a runtime
    # "[DSO: LOAD_FAILED] could not load the shared library (_ssl.c:...)"
    # error instead of a build-time failure, since PyInstaller's import
    # scan finds _ssl.pyd but not the native DLLs it dlopen()s. Covers
    # both the OpenSSL 3.x and 1.1 naming conventions since that varies
    # by conda-forge package version.
    "libssl-3-x64.dll", "libcrypto-3-x64.dll",
    "libssl-1_1-x64.dll", "libcrypto-1_1-x64.dll",
]
binaries = []
if sys.platform == "win32":
    for _dll in _CONDA_RUNTIME_DLLS:
        _path = os.path.join(sys.base_prefix, "Library", "bin", _dll)
        if os.path.exists(_path):
            binaries.append((_path, "."))

datas = []
datas += collect_data_files("customtkinter")
datas += collect_data_files("playwright")
datas += [
    ("config/default_config.json", "config"),
    ("database/schema.sql", "database"),
]
# Branding PNG/ICO files read at runtime by gui/assets.py - same
# bundle-relative resolution as the two entries above.
datas += [(f, "assets/branding") for f in glob.glob(os.path.join("assets", "branding", "*"))
          if not f.endswith(".py")]

# plyer (desktop notifications) needs its concrete backend as a hidden
# import per OS - it isn't discoverable via static analysis since plyer
# picks it at runtime based on sys.platform.
hidden_imports = ["playwright.async_api"]
if sys.platform == "win32":
    hidden_imports.append("plyer.platforms.win.notification")
elif sys.platform == "darwin":
    hidden_imports.append("plyer.platforms.macosx.notification")
else:
    hidden_imports.append("plyer.platforms.linux.notification")

a = Analysis(
    ["main.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hidden_imports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="JobHunter",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=ICON,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    # UPX-compressing OpenSSL's DLLs is a known cause of runtime
    # "[DSO: LOAD_FAILED] ... (_ssl.c:...)" failures - the compressed
    # binary loads fine on the build machine but fails to dlopen on
    # install (see _CONDA_RUNTIME_DLLS above for why these are bundled
    # in the first place). Left uncompressed rather than risk that.
    upx_exclude=[dll for dll in _CONDA_RUNTIME_DLLS if "ssl" in dll or "crypto" in dll],
    name="JobHunter",
)

if sys.platform == "darwin":
    # Wraps the folder build into a real macOS .app bundle - the form
    # Finder, Launchpad, and .dmg installers expect. Unsigned: Gatekeeper
    # will show an "unidentified developer" warning until this is
    # code-signed + notarized with a paid Apple Developer account (see
    # BUILD.md); users can still open it via right-click -> Open.
    app = BUNDLE(
        coll,
        name="JobHunter.app",
        icon=ICON,
        bundle_identifier="com.jobhunter.client",
        info_plist={
            "CFBundleName": "Job Hunter",
            "CFBundleDisplayName": "Job Hunter",
            "CFBundleShortVersionString": "2.0.0",
            "NSHighResolutionCapable": True,
            "LSApplicationCategoryType": "public.app-category.productivity",
        },
    )
