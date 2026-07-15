# PyInstaller spec for Job Hunter.
#
# Build with:
#   pyinstaller job_hunter.spec
#
# Produces a FOLDER build at dist/JobHunter/ (run dist/JobHunter/JobHunter.exe).
# Folder mode is deliberate: the bundled Playwright driver is large, and a
# single-file exe would re-extract it to a temp dir on every launch (slow
# startup); a folder build starts immediately. The app also stores all its
# persistent state (data/, logs/, exports/, resumes/, config.json) NEXT TO
# the exe (see config/config_manager.py frozen-mode handling), so the whole
# dist/JobHunter folder is self-contained and portable.
#
# Notes:
# - Playwright's BROWSER binaries are NOT bundled. The app launches your
#   installed Google Chrome by default (browser.channel = "chrome"); no
#   `playwright install` needed as long as Chrome is present. The
#   Playwright Python driver itself IS bundled via collect_data_files.
# - customtkinter ships theme/font assets as package data;
#   collect_data_files pulls those in automatically.
# - config/default_config.json and database/schema.sql are read at runtime
#   via bundle-relative paths, so they're added explicitly to `datas`.

import os
import sys

from PyInstaller.utils.hooks import collect_data_files

block_cipher = None

# Anaconda-based Pythons keep several C-extension runtime DLLs in
# Library/bin, a location PyInstaller's dependency scan doesn't cover -
# without these the built exe dies on startup with "DLL load failed
# while importing _sqlite3" / "_tkinter" / etc. (both observed when
# building from this machine's Anaconda-derived venv). No-op on
# non-Anaconda Pythons (the files simply won't exist there, and
# PyInstaller's normal scan finds everything).
_CONDA_RUNTIME_DLLS = [
    "sqlite3.dll",     # _sqlite3 (the app's local database)
    "tcl86t.dll",      # _tkinter (the GUI)
    "tk86t.dll",       # _tkinter (the GUI)
    "ffi.dll",         # _ctypes (conda's _ctypes.pyd links plain ffi.dll)
    "ffi-7.dll",       # _ctypes (other conda builds)
    "ffi-8.dll",       # _ctypes (other conda builds)
    "libbz2.dll",      # _bz2
    "liblzma.dll",     # _lzma
]
binaries = []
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

hidden_imports = [
    "playwright.async_api",
    "plyer.platforms.win.notification",
]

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
    icon=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="JobHunter",
)
