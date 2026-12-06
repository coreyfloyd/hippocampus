#!/usr/bin/env bash
# PreToolUse(file edits), Claude Code and Codex: refuse an edit to a rules file
# the composer generated and name its source. Set-up registers it. Fails open: a
# broken or removed guard must not block every edit, so it always exits 0.
set -uo pipefail
python3 "$(dirname "$0")/../scripts/lib/rules_guard.py" 2>/dev/null
exit 0
