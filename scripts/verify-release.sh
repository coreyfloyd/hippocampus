#!/bin/bash
set -euo pipefail

USAGE="usage: verify-release.sh ARCHIVE KEYRING EXPECTED_FINGERPRINT"
case "${1:-}" in -h|--help) echo "$USAGE"; exit 0 ;; esac
[ "$#" -eq 3 ] || { echo "$USAGE" >&2; exit 2; }

ARCHIVE="${1:?archive required}"
KEYRING="${2:?keyring required}"
EXPECTED_FINGERPRINT="${3:?expected signing fingerprint required}"
for tool in gpg shasum tar; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    echo "verify-release.sh: $tool is required but was not found on PATH" >&2
    exit 1
  fi
done
test -f "$ARCHIVE" && test -f "$ARCHIVE.sha256" && test -f "$ARCHIVE.asc"
GNUPGHOME="$(mktemp -d)"
trap 'rm -rf "$GNUPGHOME"' EXIT
export GNUPGHOME
gpg --batch --import "$KEYRING" >/dev/null
NORMALIZED_EXPECTED="$(printf '%s' "$EXPECTED_FINGERPRINT" | tr -d '[:space:]' | tr '[:lower:]' '[:upper:]')"
VERIFY_STATUS="$(gpg --batch --status-fd 1 --verify "$ARCHIVE.asc" "$ARCHIVE.sha256" 2>/dev/null)"
SIGNING_FINGERPRINT="$(printf '%s\n' "$VERIFY_STATUS" | awk '$1 == "[GNUPG:]" && $2 == "VALIDSIG" {print $NF; exit}')"
if [ "$SIGNING_FINGERPRINT" != "$NORMALIZED_EXPECTED" ]; then
  echo "signing fingerprint mismatch" >&2
  exit 1
fi
if [ "$(awk 'END {print NR}' "$ARCHIVE.sha256")" != "1" ]; then
  echo "checksum file must contain exactly one line" >&2
  exit 1
fi
CHECKSUM_LINE=""
IFS= read -r CHECKSUM_LINE < "$ARCHIVE.sha256" || [ -n "$CHECKSUM_LINE" ]
CHECKSUM_PATTERN='^([[:xdigit:]]{64}) [ *](.*)$'
if [[ ! "$CHECKSUM_LINE" =~ $CHECKSUM_PATTERN ]] || [ "${BASH_REMATCH[2]}" != "$(basename "$ARCHIVE")" ]; then
  echo "checksum must name the archive being verified" >&2
  exit 1
fi
EXPECTED_CHECKSUM="$(printf '%s' "${BASH_REMATCH[1]}" | tr '[:upper:]' '[:lower:]')"
ACTUAL_CHECKSUM="$(shasum -a 256 < "$ARCHIVE" | awk '{print $1}')"
if [ "$ACTUAL_CHECKSUM" != "$EXPECTED_CHECKSUM" ]; then
  echo "archive checksum mismatch" >&2
  exit 1
fi
