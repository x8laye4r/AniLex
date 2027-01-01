#!/bin/bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
flatpak-builder --repo=repo --force-clean build-flatpak manifest.yml
flatpak build-bundle repo AniLex.flatpak net.x8laye4r.anilex