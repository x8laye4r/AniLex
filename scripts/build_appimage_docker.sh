#!/bin/bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
IMAGE="${ANILEX_APPIMAGE_IMAGE:-anilex-appimage-builder}"
APPIMAGE_NAME="AniLex-x86_64.AppImage"
OUTPUT_DIR="$ROOT/build/appimage"

mkdir -p "$OUTPUT_DIR"

docker build --pull -f "$ROOT/scripts/Dockerfile" -t "$IMAGE" "$ROOT"
container="$(docker create "$IMAGE")"
trap 'docker rm -f "$container" >/dev/null 2>&1 || true' EXIT

docker cp "$container:/src/build/appimage/$APPIMAGE_NAME" "$OUTPUT_DIR/$APPIMAGE_NAME"