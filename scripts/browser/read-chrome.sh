#!/usr/bin/env bash
# read-chrome.sh <url>
#
# Example browser route: print a page's rendered text (the body's innerText) as
# the user's signed-in Google Chrome shows it. Requires macOS, Chrome with
# View > Developer > Allow JavaScript from Apple Events turned on, and automation
# access for the program running this script (System Settings > Privacy &
# Security > Automation). It runs where Chrome is signed in; another machine can
# use it over ssh.
#
# The page opens in a new Chrome window this script owns, so the user's tabs and
# their selection stay as they were. The owned tab is found only by the unique
# tab id Chrome gave it at creation, in whichever window it is now, and closed at
# the end, on success or failure, only while its URL still matches the URL
# observed in it. If ownership becomes uncertain the script stops, closes
# nothing, prints no page text and exits non-zero. Page text goes to stdout,
# diagnostics to stderr. Exit 0 only when page text was printed.
#
# Self-contained so it can be copied alone to the machine whose browser it reads.
set -uo pipefail

PROG="read-chrome"
case "${1:-}" in http://*|https://*) [ $# -eq 1 ] ;; *) false ;; esac \
  || { echo "usage: read-chrome.sh <http(s) url>" >&2; exit 2; }
URL="$1"
ERR="$(mktemp "${TMPDIR:-/tmp}/$PROG.XXXXXX")" || exit 1
trap 'rm -f "$ERR"' EXIT

fail() { printf '%s: %s\n' "$PROG" "$1" >&2; exit 1; }

# The reason an osascript call failed. Chrome's own JavaScript switch and denied
# macOS automation access are different fixes, so each is named apart.
why() {
  if grep -q 'JavaScript through AppleScript' "$ERR"; then
    echo "Chrome blocks JavaScript from Apple Events; turn on View > Developer > Allow JavaScript from Apple Events"
  elif grep -q -- '-1743' "$ERR"; then
    echo "macOS denied automation access to Google Chrome; allow it under System Settings > Privacy & Security > Automation"
  else
    echo "Chrome scripting failed: $(tr '\n' ' ' < "$ERR")"
  fi
}

# Open the page in a new window and print its tab's unique id.
open_page() {
  osascript - "$URL" 2>"$ERR" <<'APPLESCRIPT'
on run argv
  tell application "Google Chrome"
    set owned to active tab of (make new window)
    set tabID to id of owned
    set URL of owned to item 1 of argv
  end tell
  return tabID as text
end run
APPLESCRIPT
}

# Print OK, the tab URL and its rendered text; LOADING and the URL while it
# loads; FAILED, the URL and the error when the text cannot be read (so cleanup
# can still match the tab); GONE when no tab has the id; UNCERTAIN when more
# than one does.
read_page() {
  osascript - "$1" 2>"$ERR" <<'APPLESCRIPT'
on run argv
  set tabID to (item 1 of argv) as integer
  tell application "Google Chrome"
    set found to {}
    repeat with w in windows
      set found to found & (every tab of w whose id is tabID)
    end repeat
    if (count of found) is 0 then return "GONE"
    if (count of found) is not 1 then return "UNCERTAIN"
    set owned to item 1 of found
    set pageURL to URL of owned
    if loading of owned then return "LOADING" & linefeed & pageURL
    try
      set pageText to execute owned javascript "document.body ? document.body.innerText : ''"
    on error errText number errNum
      return "FAILED" & linefeed & pageURL & linefeed & errText & " (" & errNum & ")"
    end try
  end tell
  if pageText is missing value then set pageText to ""
  return "OK" & linefeed & pageURL & linefeed & pageText
end run
APPLESCRIPT
}

# Close the owned tab only while its id is unique and it is at the observed URL.
close_page() {
  osascript - "$1" "$2" 2>"$ERR" <<'APPLESCRIPT'
on run argv
  set tabID to (item 1 of argv) as integer
  set expected to item 2 of argv
  tell application "Google Chrome"
    set found to {}
    repeat with w in windows
      set found to found & (every tab of w whose id is tabID)
    end repeat
    if (count of found) is 0 then return "GONE"
    if (count of found) is not 1 then return "UNCERTAIN"
    set owned to item 1 of found
    considering case
      if (URL of owned) is not expected then return "UNCERTAIN"
    end considering
    close owned
  end tell
  return "CLOSED"
end run
APPLESCRIPT
}

OWNED="$(open_page)" || fail "could not open the page: $(why); cleanup incomplete if a new Chrome window opened, it was left alone"

# Close the owned tab; report incomplete cleanup and fail when that is not safe.
cleanup() {
  result="$(close_page "$OWNED" "$1")" || fail "cleanup incomplete: $(why); tab id $OWNED may remain open"
  case "$result" in
    CLOSED) ;;
    GONE) printf '%s: the opened tab had already closed; no other tab was touched\n' "$PROG" >&2 ;;
    *) fail "tab ownership became uncertain at cleanup; left every tab open, including tab id $OWNED" ;;
  esac
}

# The text read failed in the owned tab: report why, close the tab at the URL
# observed in it, and fail. Argument: the URL, a newline, the error.
read_failed() {
  printf '%s\n' "${1#*$'\n'}" > "$ERR"
  printf '%s: could not read the page: %s\n' "$PROG" "$(why)" >&2
  cleanup "${1%%$'\n'*}"
  exit 1
}

# Poll until the rendered text and URL stay unchanged for 4 seconds (pages and
# comments load late, and a short stub can sit still for a few seconds before
# they arrive), or about 20 seconds pass. A redirect is followed in the same tab: the
# URL observed there becomes the URL that cleanup must match.
text="" final="$URL" prev_len=-1 prev_url="" stable=0
for _ in $(seq 1 25); do
  sleep 0.8
  reply="$(read_page "$OWNED")" || { printf '%s: could not read the page: %s\n' "$PROG" "$(why)" >&2; cleanup "$final"; exit 1; }
  case "$reply" in
    GONE) fail "the opened tab disappeared before it was read; no other tab was touched" ;;
    OK$'\n'*) ;;
    FAILED$'\n'*) read_failed "${reply#FAILED$'\n'}" ;;
    LOADING$'\n'*) final="${reply#LOADING$'\n'}" stable=0 prev_len=-1; continue ;;
    *) fail "tab ownership became uncertain; left every tab open, including tab id $OWNED" ;;
  esac
  rest="${reply#OK$'\n'}"
  final="${rest%%$'\n'*}"
  text=""; [ "$rest" = "$final" ] || text="${rest#*$'\n'}"
  if [ "${#text}" -gt 0 ] && [ "${#text}" -eq "$prev_len" ] && [ "$final" = "$prev_url" ]; then
    stable=$((stable + 1)); [ "$stable" -ge 5 ] && break
  else
    stable=0
  fi
  prev_len="${#text}" prev_url="$final"
done
[ "$stable" -ge 5 ] || printf '%s: the page did not settle in time; using the last text read\n' "$PROG" >&2

cleanup "$final"
[ -n "${text//[[:space:]]/}" ] || fail "the page at $final returned no text"

# Reddit pages carry promoted blocks; drop them, and only there.
host="$(printf '%s' "$final" | sed -nE 's#^[A-Za-z]+://([^/:?#]+).*#\1#p' | tr 'A-Z' 'a-z')"
case "$host" in
  reddit.com|*.reddit.com)
    printf '%s\n' "$text" \
      | grep -ivE 'promoted|advertise on reddit|reddit ads|ads\.reddit\.com|redditforbusiness|target subreddits|learn more|taylormade|quisitive|orthofeet|^\$[0-9]' \
      | sed '/^[[:space:]]*$/d' ;;
  *) printf '%s\n' "$text" ;;
esac
exit 0
