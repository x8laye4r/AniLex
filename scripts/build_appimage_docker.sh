#!/bin/bash
set -euo pipefail

if [[ "${ARCH:-}" == "" ]]; then
    echo "Usage: env ARCH=... bash $0"
    exit 1
fi

case "$ARCH" in
    x86_64)
        platform=linux/amd64
        ;;
    aarch64)
        platform=linux/arm64/v8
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
    --build-arg "ARCH=$ARCH" \
    -f "$ROOT/scripts/Dockerfile" \
    -t "$IMAGE" \
    "$ROOT"
container="$(docker create --platform "$platform" "$IMAGE")"
trap 'docker rm -f "$container" >/dev/null 2>&1 || true' EXIT

docker cp "$container:/src/build/appimage/$APPIMAGE_NAME" "$OUTPUT_DIR/$APPIMAGE_NAME"