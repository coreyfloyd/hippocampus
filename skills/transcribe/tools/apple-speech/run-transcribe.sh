#!/bin/bash
set -euo pipefail

PACKAGE_DIR="$(cd "$(dirname "$0")" && pwd)"
# Build in the package directory (its toolchain pins apply), but exec without cd
# so relative media and output paths resolve against the caller's directory.
(cd "$PACKAGE_DIR" && swift build -c release)
exec "$PACKAGE_DIR/.build/release/transcribe" "$@"
