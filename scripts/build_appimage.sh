#!/bin/bash

set -eu

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BUILD_DIR="$ROOT/build"
RELEASE_DIR="$BUILD_DIR/release"
APPIMAGE_DIR="$BUILD_DIR/appimage"
APPDIR_PATH="$APPIMAGE_DIR/AppDir"
SYSTEM_ARCHITECTURE="x86_64" # change if needed for another architecture
OUTPUT_APPIMAGE="$APPIMAGE_DIR/AniLex-$SYSTEM_ARCHITECTURE.AppImage"

# create needed dirs
mkdir -p "$BUILD_DIR" "$APPIMAGE_DIR"

# first get the dependencies if they do not exist already in the right directory
if [[ ! -f "$BUILD_DIR/linuxdeploy-$SYSTEM_ARCHITECTURE.AppImage" ]]; then
    wget --quiet -P "$BUILD_DIR" \
     "https://github.com/linuxdeploy/linuxdeploy/releases/download/1-alpha-20251107-1/linuxdeploy-$SYSTEM_ARCHITECTURE.AppImage"
    chmod +x "$BUILD_DIR/linuxdeploy-$SYSTEM_ARCHITECTURE.AppImage"
fi
if [[ ! -f "$BUILD_DIR/linuxdeploy-plugin-qt-$SYSTEM_ARCHITECTURE.AppImage" ]]; then
  wget --quiet -P "$BUILD_DIR" \
   "https://github.com/linuxdeploy/linuxdeploy-plugin-qt/releases/download/1-alpha-20250213-1/linuxdeploy-plugin-qt-$SYSTEM_ARCHITECTURE.AppImage"
  chmod +x "$BUILD_DIR/linuxdeploy-plugin-qt-$SYSTEM_ARCHITECTURE.AppImage"
fi
if [[ ! -f "$BUILD_DIR/appimagetool-$SYSTEM_ARCHITECTURE.AppImage" ]]; then
  wget --quiet -P "$BUILD_DIR" \
   "https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-$SYSTEM_ARCHITECTURE.AppImage"
  chmod +x "$BUILD_DIR/appimagetool-$SYSTEM_ARCHITECTURE.AppImage"
fi

# configure CMake and build it
cmake -S "$ROOT" -B "$RELEASE_DIR" -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=/usr
cmake --build "$RELEASE_DIR" -j"$(nproc)"


QMAKE="$(command -v qmake6)"
QT_PLUGINS_DIR="$("$QMAKE" -query QT_INSTALL_PLUGINS)"


# build AppImage
cd "$APPIMAGE_DIR"
QMAKE="$(command -v qmake6)" "$BUILD_DIR/linuxdeploy-$SYSTEM_ARCHITECTURE.AppImage" \
    --appdir "$APPDIR_PATH" \
    -e "$RELEASE_DIR/src/AniLex" \
    --desktop-file "$ROOT/assets/anilex.desktop" \
    --library "$QT_PLUGINS_DIR/platforms/libqwayland.so" \
    --icon-file "$ROOT/assets/icons/hicolor/16x16/anilex.png" \
    --icon-file "$ROOT/assets/icons/hicolor/32x32/anilex.png" \
    --icon-file "$ROOT/assets/icons/hicolor/64x64/anilex.png" \
    --icon-file "$ROOT/assets/icons/hicolor/128x128/anilex.png" \
    --icon-file "$ROOT/assets/icons/hicolor/256x256/anilex.png" \
    --icon-file "$ROOT/assets/icons/hicolor/scalable/anilex.svg" \
    --plugin qt

# package the finished AppDir
ARCH="$SYSTEM_ARCHITECTURE" "$BUILD_DIR/appimagetool-$SYSTEM_ARCHITECTURE.AppImage" \
    "$APPDIR_PATH" \
    "$OUTPUT_APPIMAGE"