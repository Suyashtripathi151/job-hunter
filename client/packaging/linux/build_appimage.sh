#!/bin/bash
# Builds a Linux AppImage from the PyInstaller folder build.
# Must run ON Linux (PyInstaller cannot cross-compile - see BUILD.md).
#
# Usage (from client/):
#   pyinstaller job_hunter.spec --noconfirm      # produces dist/JobHunter/
#   ./packaging/linux/build_appimage.sh [version]
#
# Produces: packaging/linux/output/JobHunter-<version>-x86_64.AppImage
#
# A single-file AppImage needs no installation step at all - the user
# downloads it, `chmod +x`, and runs it directly (or double-clicks it in
# a file manager with AppImage support). No system package manager
# involved, no root required.

set -euo pipefail

VERSION="${1:-${JOBHUNTER_VERSION:-2.0.0}}"
CLIENT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
DIST_DIR="$CLIENT_DIR/dist/JobHunter"
OUT_DIR="$CLIENT_DIR/packaging/linux/output"
APPDIR="$CLIENT_DIR/packaging/linux/JobHunter.AppDir"
ARCH="${ARCH:-x86_64}"

if [ ! -d "$DIST_DIR" ]; then
  echo "error: $DIST_DIR not found - run 'pyinstaller job_hunter.spec --noconfirm' first" >&2
  exit 1
fi

rm -rf "$APPDIR"
mkdir -p "$APPDIR/usr/bin" "$OUT_DIR"

# Copy the whole PyInstaller folder build in as-is.
cp -R "$DIST_DIR"/. "$APPDIR/usr/bin/"

# AppRun is the AppImage's entry point; it just execs our binary,
# resolving relative to its own location so the AppImage is relocatable.
cat > "$APPDIR/AppRun" <<'EOF'
#!/bin/bash
HERE="$(dirname "$(readlink -f "${0}")")"
exec "$HERE/usr/bin/JobHunter" "$@"
EOF
chmod +x "$APPDIR/AppRun"

cp "$CLIENT_DIR/packaging/linux/job-hunter.desktop" "$APPDIR/job-hunter.desktop"
if [ -f "$CLIENT_DIR/packaging/icons/icon.png" ]; then
  cp "$CLIENT_DIR/packaging/icons/icon.png" "$APPDIR/job-hunter.png"
fi

APPIMAGETOOL="$CLIENT_DIR/packaging/linux/appimagetool.AppImage"
if [ ! -x "$APPIMAGETOOL" ]; then
  echo "Downloading appimagetool..."
  curl -L -o "$APPIMAGETOOL" \
    "https://github.com/AppImage/AppImageKit/releases/download/continuous/appimagetool-${ARCH}.AppImage"
  chmod +x "$APPIMAGETOOL"
fi

OUTPUT="$OUT_DIR/JobHunter-${VERSION}-${ARCH}.AppImage"
rm -f "$OUTPUT"
# appimagetool is itself an AppImage and needs FUSE to run directly;
# --appimage-extract-and-run works everywhere, including FUSE-less CI
# runners, without requiring libfuse2 to be installed.
ARCH="$ARCH" "$APPIMAGETOOL" --appimage-extract-and-run "$APPDIR" "$OUTPUT"

echo "Built: $OUTPUT"
