#!/usr/bin/env bash
# read-safari.sh <url>
#
# Example browser route: print a page's rendered text as the user's signed-in
# Safari shows it. Requires macOS, Safari and automation access for the program
# running this script (System Settings > Privacy & Security > Automation). It
# runs where Safari is signed in; another machine can use it over ssh.
#
# The page opens in a new Safari window this script owns, so the user's tabs and
# their selection stay as they were. The owned window is identified when it is
# created and read only through that identity; its single tab is closed at the
# end, on success or failure, only while its URL still matches the URL observed
# in it. If ownership becomes uncertain the script stops, closes nothing, prints
# no page text and exits non-zero. Page text goes to stdout, diagnostics to
# stderr. Exit 0 only when page text was printed.
#
# Self-contained so it can be copied alone to the machine whose browser it reads.
set -uo pipefail

PROG="read-safari"
case "${1:-}" in http://*|https://*) [ $# -eq 1 ] ;; *) false ;; esac \
  || { echo "usage: read-safari.sh <http(s) url>" >&2; exit 2; }
URL="$1"
ERR="$(mktemp "${TMPDIR:-/tmp}/$PROG.XXXXXX")" || exit 1
trap 'rm -f "$ERR"' EXIT

fail() { printf '%s: %s\n' "$PROG" "$1" >&2; exit 1; }

# The reason an osascript call failed, with denied automation access named apart.
why() {
  if grep -q -- '-1743' "$ERR"; then
    echo "macOS denied automation access to Safari; allow it under System Settings > Privacy & Security > Automation"
  else
    echo "Safari scripting failed: $(tr '\n' ' ' < "$ERR")"
  fi
}

# Open the page in a new window and print that window's id: the one window id
# that did not exist before. Anything else cannot be attributed to this script.
open_page() {
  osascript - "$URL" 2>"$ERR" <<'APPLESCRIPT'
on run argv
  -- A Safari that starts now restores or opens windows on its own schedule;
  -- wait until their count holds before taking the list of existing windows.
  if application "Safari" is not running then
    tell application "Safari" to launch
    set lastCount to -1
    set steady to 0
    repeat 40 times
      delay 0.25
      tell application "Safari" to set nowCount to count of windows
      if nowCount is lastCount then
        set steady to steady + 1
        if steady > 5 then exit repeat
      else
        set steady to 0
      end if
      set lastCount to nowCount
    end repeat
  end if
  tell application "Safari"
    set existing to id of every window
    make new document with properties {URL:(item 1 of argv)}
    set added to {}
    repeat with candidate in (id of every window)
      if existing does not contain (contents of candidate) then set end of added to (contents of candidate)
    end repeat
    if (count of added) is not 1 then return "UNCERTAIN"
    return (item 1 of added) as text
  end tell
end run
APPLESCRIPT
}

# Print OK, the tab URL and its rendered text; FAILED, the URL and the error
# when the text cannot be read (so cleanup can still match the tab); GONE when
# the window has closed; UNCERTAIN when the window no longer holds exactly one tab.
read_page() {
  osascript - "$1" 2>"$ERR" <<'APPLESCRIPT'
on run argv
  set wid to (item 1 of argv) as integer
  tell application "Safari"
    if not (exists window id wid) then return "GONE"
    set owned to window id wid
    if (count of tabs of owned) is not 1 then return "UNCERTAIN"
    set pageURL to URL of tab 1 of owned
    if pageURL is missing value then set pageURL to ""
    try
      set pageText to text of tab 1 of owned
    on error errText number errNum
      return "FAILED" & linefeed & pageURL & linefeed & errText & " (" & errNum & ")"
    end try
  end tell
  if pageText is missing value then set pageText to ""
  return "OK" & linefeed & pageURL & linefeed & pageText
end run
APPLESCRIPT
}

# Close the owned tab only while it is still the window's one tab at the observed URL.
close_page() {
  osascript - "$1" "$2" 2>"$ERR" <<'APPLESCRIPT'
on run argv
  set wid to (item 1 of argv) as integer
  set expected to item 2 of argv
  tell application "Safari"
    if not (exists window id wid) then return "GONE"
    set owned to window id wid
    if (count of tabs of owned) is not 1 then return "UNCERTAIN"
    set pageURL to URL of tab 1 of owned
    if pageURL is missing value then set pageURL to ""
    considering case
      if pageURL is not expected then return "UNCERTAIN"
    end considering
    close tab 1 of owned
  end tell
  return "CLOSED"
end run
APPLESCRIPT
}

OWNED="$(open_page)" || fail "could not open the page: $(why)"
[ "$OWNED" != "UNCERTAIN" ] || fail "could not identify the window it opened; cleanup incomplete: a new Safari window may remain open and was left alone"

# Close the owned tab; report incomplete cleanup and fail when that is not safe.
cleanup() {
  result="$(close_page "$OWNED" "$1")" || fail "cleanup incomplete: $(why); window id $OWNED may remain open"
  case "$result" in
    CLOSED) ;;
    GONE) printf '%s: the opened tab had already closed; no other tab was touched\n' "$PROG" >&2 ;;
    *) fail "tab ownership became uncertain at cleanup; left every tab open, including window id $OWNED" ;;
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
    *) fail "tab ownership became uncertain; left every tab open, including window id $OWNED" ;;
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
