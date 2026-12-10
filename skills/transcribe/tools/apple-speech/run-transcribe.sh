#!/bin/bash
set -euo pipefail

PACKAGE_DIR="$(cd "$(dirname "$0")" && pwd)"
# No cd: relative media and output paths resolve against the caller's directory.
swift build -c release --package-path "$PACKAGE_DIR"
exec "$PACKAGE_DIR/.build/release/transcribe" "$@"
