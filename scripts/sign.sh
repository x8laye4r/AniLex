#!/bin/bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BUILD_DIR="$ROOT/build"
APPIMAGE_DIR="$BUILD_DIR/appimage"
SYSTEM_ARCHITECTURE="x86_64"
KEY_ID="C1FA5807FAED23DA0C49BCF9D458A8140D51AEC2"
APPIMAGE="$APPIMAGE_DIR/AniLex-$SYSTEM_ARCHITECTURE.AppImage"
APPIMAGETOOL="$BUILD_DIR/appimagetool-$SYSTEM_ARCHITECTURE.AppImage"

if [[ ! -f "$APPIMAGE" ]]; then
    echo "AppImage not found"
    exit 1
fi

if [[ ! -f "$APPIMAGETOOL" ]]; then
    mkdir -p "$BUILD_DIR"
    wget --quiet -P "$BUILD_DIR" \
        "https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-$SYSTEM_ARCHITECTURE.AppImage"
    chmod +x "$APPIMAGETOOL"
fi

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

chmod +x "$APPIMAGE"
(cd "$TMP_DIR" && "$APPIMAGE" --appimage-extract >/dev/null)
chmod -R a+rX "$TMP_DIR/squashfs-root"

ARCH="$SYSTEM_ARCHITECTURE" "$APPIMAGETOOL" \
    --sign \
    --sign-key "$KEY_ID" \
    "$TMP_DIR/squashfs-root" \
    "$APPIMAGE"
