#!/usr/bin/env python3
"""Cross-platform build entry point for the desktop client.

Detects the OS it's running on and produces the right artifact for
that OS only - PyInstaller cannot cross-compile, so a Windows run
never produces a macOS/Linux build and vice versa (see BUILD.md).
Run this same script on each OS you want to ship for.

Usage (from client/):
    python build.py                 # folder build + this OS's installer
    python build.py --version 2.1.0
    python build.py --no-installer  # folder build only (skip iscc/dmg/AppImage)
    python build.py --installer-only  # skip pyinstaller, package an existing dist/

Equivalent to the manual steps in BUILD.md, just OS-aware and in one
command; it does not replace BUILD.md, which documents what each step
does and how code signing/notarization fit in.
"""

from __future__ import annotations

import argparse
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

CLIENT_DIR = Path(__file__).resolve().parent
VENV_DIR = CLIENT_DIR / ".venv"
DEFAULT_VERSION = os.environ.get("JOBHUNTER_VERSION", "2.0.0")


def venv_python() -> Path:
    if platform.system() == "Windows":
        return VENV_DIR / "Scripts" / "python.exe"
    return VENV_DIR / "bin" / "python"


def ensure_venv() -> Path:
    py = venv_python()
    if not py.exists():
        print(f"Creating venv at {VENV_DIR} ...")
        subprocess.run([sys.executable, "-m", "venv", str(VENV_DIR)], check=True)
    return py


def run(cmd: list[str], **kwargs) -> None:
    print("+", " ".join(str(c) for c in cmd))
    subprocess.run(cmd, check=True, **kwargs)


def build_folder(py: Path) -> None:
    run([str(py), "-m", "pip", "install", "-r", "requirements.txt"], cwd=CLIENT_DIR)
    run([str(py), "-m", "PyInstaller", "job_hunter.spec", "--noconfirm"], cwd=CLIENT_DIR)


def build_windows_installer(version: str) -> None:
    iscc = shutil.which("iscc") or shutil.which("ISCC")
    if not iscc:
        default_path = Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe")
        if default_path.exists():
            iscc = str(default_path)
    if not iscc:
        print(
            "Inno Setup (ISCC.exe) not found on PATH or in the default install "
            "location. Install it from https://jrsoftware.org/isinfo.php, then "
            "either re-run this script or run manually:\n"
            r"  iscc packaging\windows\job_hunter.iss"
        )
        return
    env = {**os.environ, "JOBHUNTER_VERSION": version}
    run([iscc, str(CLIENT_DIR / "packaging" / "windows" / "job_hunter.iss")], env=env)
    print(f"-> packaging\\windows\\output\\JobHunterSetup-{version}.exe")


def build_shell_installer(script: Path, version: str, label: str) -> None:
    if not script.exists():
        print(f"error: {script} not found")
        return
    script.chmod(script.stat().st_mode | 0o111)
    run(["bash", str(script), version], cwd=CLIENT_DIR)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--version", default=DEFAULT_VERSION, help="installer version string (default: %(default)s)")
    parser.add_argument("--no-installer", action="store_true", help="build the folder/app bundle only")
    parser.add_argument("--installer-only", action="store_true", help="skip pyinstaller, package an existing dist/")
    args = parser.parse_args()

    system = platform.system()
    print(f"Building for {system} (version {args.version})")

    if not args.installer_only:
        py = ensure_venv()
        build_folder(py)

    if args.no_installer:
        return 0

    if system == "Windows":
        build_windows_installer(args.version)
    elif system == "Darwin":
        build_shell_installer(CLIENT_DIR / "packaging" / "macos" / "build_dmg.sh", args.version, "macOS")
    elif system == "Linux":
        build_shell_installer(CLIENT_DIR / "packaging" / "linux" / "build_appimage.sh", args.version, "Linux")
    else:
        print(f"Unrecognized OS '{system}' - folder build done, but no installer step exists for it.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
