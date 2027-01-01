#!/bin/bash
set -euo pipefail

ARCH="${ARCH:-$(uname -m)}"

case "$ARCH" in
    x86_64)
        platform=linux/amd64
        base_image=debian:bookworm
        ;;
    aarch64)
        platform=linux/arm64/v8
        base_image=debian:trixie
        ;;
    *)
        echo "unknown architecture: $ARCH"
        exit 2
        ;;
esac

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
IMAGE="${ANILEX_APPIMAGE_IMAGE:-anilex-appimage-builder-${ARCH}}"
APPIMAGE_NAME="AniLex-${ARCH}.AppImage"
OUTPUT_DIR="$ROOT/build/appimage"

mkdir -p "$OUTPUT_DIR"

docker build \
    --pull \
    --platform "$platform" \
    --build-arg "BASE_IMAGE=$base_image" \
    --build-arg "ARCH=$ARCH" \
    -f "$ROOT/scripts/Dockerfile" \
    -t "$IMAGE" \
    "$ROOT"
container="$(docker create --platform "$platform" "$IMAGE")"
trap 'docker rm -f "$container" >/dev/null 2>&1 || true' EXIT

docker cp "$container:/src/build/appimage/$APPIMAGE_NAME" "$OUTPUT_DIR/$APPIMAGE_NAME"