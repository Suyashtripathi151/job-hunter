#!/bin/bash
# Builds a macOS .dmg installer from the PyInstaller .app bundle.
# Must run ON macOS (hdiutil is macOS-only; PyInstaller cannot
# cross-compile the .app itself either - see BUILD.md).
#
# Usage (from client/):
#   pyinstaller job_hunter.spec --noconfirm      # produces dist/JobHunter.app
#   ./packaging/macos/build_dmg.sh [version]
#
# Produces: packaging/macos/output/JobHunter-<version>-mac.dmg
#
# Code signing / notarization (optional, requires a paid Apple Developer
# account): without it, Gatekeeper shows "Apple could not verify this
# app is free of malware" and users must right-click -> Open the first
# time. To sign + notarize, set these env vars before running this
# script and uncomment the codesign/notarytool block below:
#   APPLE_SIGNING_IDENTITY="Developer ID Application: Your Name (TEAMID)"
#   APPLE_ID / APPLE_TEAM_ID / APPLE_APP_PASSWORD (an app-specific password)

set -euo pipefail

VERSION="${1:-${JOBHUNTER_VERSION:-2.0.0}}"
CLIENT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
APP_PATH="$CLIENT_DIR/dist/JobHunter.app"
OUT_DIR="$CLIENT_DIR/packaging/macos/output"
DMG_NAME="JobHunter-${VERSION}-mac.dmg"
STAGING_DIR="$(mktemp -d)"

if [ ! -d "$APP_PATH" ]; then
  echo "error: $APP_PATH not found - run 'pyinstaller job_hunter.spec --noconfirm' first" >&2
  exit 1
fi

mkdir -p "$OUT_DIR"
rm -f "$OUT_DIR/$DMG_NAME"

# Uncomment to code-sign (requires APPLE_SIGNING_IDENTITY in a Keychain
# on this machine):
# codesign --deep --force --options runtime --sign "$APPLE_SIGNING_IDENTITY" "$APP_PATH"
# codesign --verify --verbose "$APP_PATH"

cp -R "$APP_PATH" "$STAGING_DIR/"
ln -s /Applications "$STAGING_DIR/Applications"

hdiutil create -volname "Job Hunter" \
  -srcfolder "$STAGING_DIR" \
  -ov -format UDZO \
  "$OUT_DIR/$DMG_NAME"

rm -rf "$STAGING_DIR"
echo "Built: $OUT_DIR/$DMG_NAME"

# Uncomment to notarize (requires a paid Apple Developer account + an
# app-specific password stored via `xcrun notarytool store-credentials`):
# xcrun notarytool submit "$OUT_DIR/$DMG_NAME" \
#   --apple-id "$APPLE_ID" --team-id "$APPLE_TEAM_ID" --password "$APPLE_APP_PASSWORD" \
#   --wait
# xcrun stapler staple "$OUT_DIR/$DMG_NAME"
