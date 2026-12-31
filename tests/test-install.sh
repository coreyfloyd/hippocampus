#!/bin/bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VERSION="$(tr -d '[:space:]' < "$ROOT/VERSION")"
TEST_HOME="$(mktemp -d)"
SOURCE_ROOT="$TEST_HOME/source"
cp -R "$ROOT" "$SOURCE_ROOT"
BUILD_SENTINEL="$SOURCE_ROOT/skills/transcribe/tools/apple-speech/.build/hippocampus-test-sentinel"
mkdir -p "$(dirname "$BUILD_SENTINEL")"
touch "$BUILD_SENTINEL"
mkdir -p "$SOURCE_ROOT/skills/absorb/scripts/__pycache__"
printf 'test cache\n' > "$SOURCE_ROOT/skills/absorb/scripts/__pycache__/distribution.test.pyc"
printf 'test cache\n' > "$SOURCE_ROOT/skills/absorb/scripts/distribution.test.pyo"
cleanup() {
  status=$?
  rm -rf "$TEST_HOME" "${COLLISION_HOME:-}" "${PROFILE_HOME:-}" "${CONCURRENT_HOME:-}" "${TAMPER_HOME:-}" "${UPGRADE_HOME:-}" "${BROKEN_HOME:-}" "${CURRENT_DIR_HOME:-}" "${RETIRED_HOME:-}" "${NOPY_HOME:-}" "${MISSINGLINK_HOME:-}" "${REMEDY_HOME:-}" "${DSSTORE_HOME:-}" "${MODIFIED_HOME:-}" "${MIGRATE_HOME:-}" "${DIRTY_HOME:-}" "${JUNK_HOME:-}" "${READER_HOME:-}" "$BUILD_SENTINEL"
  exit "$status"
}
trap cleanup EXIT
release_manifest() {
  (
    cd "$1"
    manifest_paths="skills contracts"
    [ ! -d profiles ] || manifest_paths="$manifest_paths profiles"
    [ ! -d scripts ] || manifest_paths="$manifest_paths scripts"
    [ ! -d hooks ] || manifest_paths="$manifest_paths hooks"
    [ ! -f INTERFACE.md ] || manifest_paths="$manifest_paths INTERFACE.md"
    [ ! -f VERSION ] || manifest_paths="$manifest_paths VERSION"
    [ ! -f install.sh ] || manifest_paths="$manifest_paths install.sh"
    [ ! -d .claude-plugin ] || manifest_paths="$manifest_paths .claude-plugin"
    find $manifest_paths -type f -not -path '*/.build/*' -not -path '*/.Ulysses-*/*' -not -path '*/__pycache__/*' -not -name '*.pyc' -not -name '*.pyo' -not -name '.DS_Store' -not -name '.Ulysses-*' -exec cksum {} \; | LC_ALL=C sort | cksum | awk '{print $1 ":" $2}'
  )
}
release_manifest_legacy() {
  (
    cd "$1"
    manifest_paths="skills contracts"
    [ ! -d profiles ] || manifest_paths="$manifest_paths profiles"
    [ ! -f scripts/validate_profile.py ] || manifest_paths="$manifest_paths scripts/validate_profile.py"
    [ ! -f scripts/compose_rules.py ] || manifest_paths="$manifest_paths scripts/compose_rules.py"
    [ ! -f scripts/rules_setup.py ] || manifest_paths="$manifest_paths scripts/rules_setup.py"
    find $manifest_paths -type f -not -path '*/.build/*' -exec cksum {} \; | LC_ALL=C sort | cksum | awk '{print $1 ":" $2}'
  )
}
# The extractor may finish at the end-of-archive marker before the writer has sent
# its final padding (#779). A tar stand-in delays that padding, or fails one side.
TAR_DIR="$TEST_HOME/slow-tar"
mkdir -p "$TAR_DIR"
cat >"$TAR_DIR/tar" <<'PY'
#!/usr/bin/env python3
import os, subprocess, sys, time
real, mode, args = os.environ["REAL_TAR"], os.environ["TAR_MODE"], sys.argv[1:]
if "-cf" not in args:
    if mode == "extract-fails":
        sys.exit(2)
    os.execv(real, [real] + args)
data = subprocess.run([real] + args, stdout=subprocess.PIPE, check=True).stdout
end = len(data.rstrip(b"\0"))
end += -end % 512 + 1024
sys.stdout.buffer.write(data[:end])
sys.stdout.buffer.flush()
time.sleep(0.5)
sys.stdout.buffer.write(data[end:] + bytes(10240))
sys.stdout.buffer.flush()
sys.exit(2 if mode == "create-fails" else 0)
PY
chmod +x "$TAR_DIR/tar"
REAL_TAR="$(command -v tar)"
slow_tar_install() {
  HOME="$TAR_DIR/$1" CODEX_HOME="$TAR_DIR/$1/.codex" PATH="$TAR_DIR:$PATH" REAL_TAR="$REAL_TAR" TAR_MODE="$1" \
    bash "$SOURCE_ROOT/install.sh"
}
slow_tar_install delayed-padding
test -L "$TAR_DIR/delayed-padding/.local/share/hippocampus/current"
for mode in extract-fails create-fails; do
  if slow_tar_install "$mode"; then echo "install succeeded although $mode" >&2; exit 1; fi
  test ! -e "$TAR_DIR/$mode/.local/share/hippocampus/current"
done
PYTHONDONTWRITEBYTECODE=1 python3 "$ROOT/tests/test-compose-rules.py"
PYTHONDONTWRITEBYTECODE=1 python3 "$ROOT/tests/test-rules-setup.py"
HOME="$TEST_HOME" CODEX_HOME="$TEST_HOME/.codex" bash "$SOURCE_ROOT/install.sh"
test ! -e "$TEST_HOME/.local/share/hippocampus/releases/$VERSION/skills/absorb/scripts/__pycache__"
test ! -e "$TEST_HOME/.local/share/hippocampus/releases/$VERSION/skills/absorb/scripts/distribution.test.pyo"
if HOME="$TEST_HOME" CODEX_HOME="$TEST_HOME/.codex" bash "$SOURCE_ROOT/install.sh" --verify; then
  exit 1
fi
# The four renamed commands install identically for both clients.
for name in dev-research feature-research feedback-research quick-research; do
  for client in .claude .codex; do
    test -f "$TEST_HOME/$client/skills/$name/SKILL.md"
    grep -Fxq "name: $name" "$TEST_HOME/$client/skills/$name/SKILL.md"
  done
done
# Package-owned old links (current, direct release, and legacy roots) retire;
# local directories and external symlinks at those names remain user-owned.
for old in research-dev research-feature research-feedback research-quick; do
  for client in .claude .codex; do
    old_target="$TEST_HOME/$client/skills/$old"
    for root in "$TEST_HOME/.local/share/hippocampus/current" \
                "$TEST_HOME/.local/share/hippocampus/releases/0.0.9" \
                "$TEST_HOME/.local/share/research-tools/current" \
                "$TEST_HOME/.local/share/research-tools/releases/0.7.0"; do
      ln -s "$root/skills/$old" "$old_target"
      HOME="$TEST_HOME" CODEX_HOME="$TEST_HOME/.codex" bash "$SOURCE_ROOT/install.sh"
      test ! -e "$old_target"
      test ! -L "$old_target"
    done
    mkdir -p "$old_target"
    printf 'local skill\n' > "$old_target/local.md"
    HOME="$TEST_HOME" CODEX_HOME="$TEST_HOME/.codex" bash "$SOURCE_ROOT/install.sh" 2>"$TEST_HOME/preserved.log"
    grep -Fq "preserved user-owned retired skill: $old_target" "$TEST_HOME/preserved.log"
    grep -Fxq 'local skill' "$old_target/local.md"
    rm "$old_target/local.md"
    rmdir "$old_target"
    mkdir -p "$TEST_HOME/mine/$old"
    ln -s "$TEST_HOME/mine/$old" "$old_target"
    HOME="$TEST_HOME" CODEX_HOME="$TEST_HOME/.codex" bash "$SOURCE_ROOT/install.sh" 2>"$TEST_HOME/preserved.log"
    grep -Fq "preserved user-owned retired skill: $old_target" "$TEST_HOME/preserved.log"
    test "$(readlink "$old_target")" = "$TEST_HOME/mine/$old"
    rm "$old_target"
  done
done
test ! -e "$TEST_HOME/.config/hippocampus/profile.md"
test -L "$TEST_HOME/.local/share/hippocampus/current"
test -L "$TEST_HOME/.claude/skills/hippocampus-set-up"
test -L "$TEST_HOME/.codex/skills/hippocampus-set-up"
test -L "$TEST_HOME/.claude/skills/meeting-capture"
test -L "$TEST_HOME/.codex/skills/meeting-capture"
test -f "$TEST_HOME/.claude/skills/meeting-capture/../knowledge-capture/references/meetings.md"
test -f "$TEST_HOME/.codex/skills/meeting-capture/../knowledge-capture/references/meetings.md"
test -f "$TEST_HOME/.local/share/hippocampus/releases/$VERSION/profiles/karpathy-wiki.example.md"
test -f "$TEST_HOME/.local/share/hippocampus/releases/$VERSION/scripts/validate_profile.py"
test -f "$TEST_HOME/.local/share/hippocampus/releases/$VERSION/scripts/compose_rules.py"
test -f "$TEST_HOME/.local/share/hippocampus/releases/$VERSION/scripts/rules_setup.py"
INSTALLED_RULES_SETUP="$TEST_HOME/.local/share/hippocampus/releases/$VERSION/scripts/rules_setup.py"
INSTALLED_HOMES="{\"claude-code\": \"$TEST_HOME/installed-claude\", \"codex\": \"$TEST_HOME/installed-codex\"}"
PYTHONDONTWRITEBYTECODE=1 python3 "$INSTALLED_RULES_SETUP" inspect --homes "$INSTALLED_HOMES" > "$TEST_HOME/installed-rules-inspect.json"
PYTHONDONTWRITEBYTECODE=1 python3 "$INSTALLED_RULES_SETUP" plan --homes "$INSTALLED_HOMES" > "$TEST_HOME/installed-rules-plan.json"
mkdir -p "$TEST_HOME/.config/hippocampus" "$TEST_HOME/knowledge/raw" "$TEST_HOME/knowledge/wiki" "$TEST_HOME/knowledge/output" "$TEST_HOME/knowledge/docs"
touch "$TEST_HOME/knowledge/wiki/hot.md" "$TEST_HOME/knowledge/docs/log.md" "$TEST_HOME/knowledge/docs/DECISIONS.md"
sed "s|/absolute/path/to/knowledge|$TEST_HOME/knowledge|" "$SOURCE_ROOT/profiles/karpathy-wiki.example.md" > "$TEST_HOME/.config/hippocampus/profile.md"
HOME="$TEST_HOME" CODEX_HOME="$TEST_HOME/.codex" bash "$SOURCE_ROOT/install.sh"
HOME="$TEST_HOME" CODEX_HOME="$TEST_HOME/.codex" bash "$SOURCE_ROOT/install.sh"
HOME="$TEST_HOME" CODEX_HOME="$TEST_HOME/.codex" bash "$SOURCE_ROOT/install.sh" --verify
test -L "$TEST_HOME/.local/share/hippocampus/current"
test "$(readlink "$TEST_HOME/.local/share/hippocampus/current")" = "$TEST_HOME/.local/share/hippocampus/releases/$VERSION"
test -f "$TEST_HOME/.local/share/hippocampus/releases/$VERSION/contracts/karpathy-wiki.md"
test -f "$TEST_HOME/.local/share/hippocampus/releases/$VERSION/profiles/karpathy-wiki.example.md"
test -f "$TEST_HOME/.local/share/hippocampus/releases/$VERSION/scripts/validate_profile.py"
test -f "$TEST_HOME/.local/share/hippocampus/releases/$VERSION/scripts/compose_rules.py"
test -f "$TEST_HOME/.local/share/hippocampus/releases/$VERSION/scripts/rules_setup.py"
test -x "$TEST_HOME/.local/share/hippocampus/releases/$VERSION/scripts/browser/read-safari.sh"
test -x "$TEST_HOME/.local/share/hippocampus/releases/$VERSION/scripts/browser/read-chrome.sh"
test -x "$TEST_HOME/.local/share/hippocampus/releases/$VERSION/skills/transcribe/tools/apple-speech/run-transcribe.sh"
test ! -e "$TEST_HOME/.local/share/hippocampus/releases/$VERSION/skills/transcribe/tools/apple-speech/.build/hippocampus-test-sentinel"
for skill in "$ROOT"/skills/*; do
  test -f "$skill/SKILL.md" || continue
  name="$(basename "$skill")"
  case "$(readlink "$TEST_HOME/.claude/skills/$name")" in
    "$TEST_HOME/.local/share/hippocampus/current/skills/"*) ;;
    *) exit 1 ;;
  esac
  case "$(readlink "$TEST_HOME/.codex/skills/$name")" in
    "$TEST_HOME/.local/share/hippocampus/current/skills/"*) ;;
    *) exit 1 ;;
  esac
done
# New canonical/wrapper skills and the same bundled template/helper reach both clients.
for added in absorb wiki-compile vault-compile vault-audit; do
  test -f "$TEST_HOME/.claude/skills/$added/SKILL.md"
  test -f "$TEST_HOME/.codex/skills/$added/SKILL.md"
  cmp "$TEST_HOME/.claude/skills/$added/SKILL.md" "$TEST_HOME/.codex/skills/$added/SKILL.md"
done
test -f "$TEST_HOME/.codex/skills/meeting-capture/assets/meeting.md"
test -f "$TEST_HOME/.claude/skills/absorb/scripts/distribution.py"
PYTHONDONTWRITEBYTECODE=1 python3 "$TEST_HOME/.codex/skills/absorb/scripts/distribution.py" \
  --profile "$TEST_HOME/.config/hippocampus/profile.md" --help >/dev/null
# A root-owned custom template is configuration, never an installer copy target.
mkdir -p "$TEST_HOME/knowledge/templates"
cp "$SOURCE_ROOT/skills/meeting-capture/assets/meeting.md" "$TEST_HOME/knowledge/templates/custom.md"
sed '2a\
meeting_record_template: templates/custom.md' "$TEST_HOME/.config/hippocampus/profile.md" > "$TEST_HOME/profile-new.md"
mv "$TEST_HOME/profile-new.md" "$TEST_HOME/.config/hippocampus/profile.md"
cp "$TEST_HOME/knowledge/templates/custom.md" "$TEST_HOME/custom-before.md"
HOME="$TEST_HOME" CODEX_HOME="$TEST_HOME/.codex" bash "$SOURCE_ROOT/install.sh"
cmp "$TEST_HOME/custom-before.md" "$TEST_HOME/knowledge/templates/custom.md"
HOME="$TEST_HOME" CODEX_HOME="$TEST_HOME/.codex" bash "$SOURCE_ROOT/install.sh" --verify
# Both clients must refuse an unowned compatibility-name collision before activation.
for client in .claude .codex; do
  for added in absorb wiki-compile vault-compile vault-audit; do
    NEW_COLLISION="$TEST_HOME/collision-$client-$added"
    mkdir -p "$NEW_COLLISION/$client/skills/$added"
    printf 'local policy\n' > "$NEW_COLLISION/$client/skills/$added/local.md"
    if HOME="$NEW_COLLISION" CODEX_HOME="$NEW_COLLISION/.codex" bash "$SOURCE_ROOT/install.sh" 2>"$NEW_COLLISION/refusal.log"; then exit 1; fi
    grep -Fq "collision: $NEW_COLLISION/$client/skills/$added" "$NEW_COLLISION/refusal.log"
    grep -Fxq 'local policy' "$NEW_COLLISION/$client/skills/$added/local.md"
    test ! -e "$NEW_COLLISION/.local/share/hippocampus/current"
  done
done
COLLISION_HOME="$(mktemp -d)"
mkdir -p "$COLLISION_HOME/.claude/skills"
mkdir -p "$COLLISION_HOME/custom-skill"
ln -s "$COLLISION_HOME/custom-skill" "$COLLISION_HOME/.claude/skills/research-topic"
if HOME="$COLLISION_HOME" CODEX_HOME="$COLLISION_HOME/.codex" bash "$SOURCE_ROOT/install.sh"; then
  exit 1
fi
test "$(readlink "$COLLISION_HOME/.claude/skills/research-topic")" = "$COLLISION_HOME/custom-skill"
test ! -e "$COLLISION_HOME/.config/hippocampus/profile.md"
test ! -e "$COLLISION_HOME/.local/share/hippocampus/releases"

BROKEN_HOME="$(mktemp -d)"
mkdir -p "$BROKEN_HOME/.config/hippocampus" "$BROKEN_HOME/knowledge/raw" "$BROKEN_HOME/knowledge/wiki" "$BROKEN_HOME/knowledge/output" "$BROKEN_HOME/knowledge/docs" "$BROKEN_HOME/.claude/skills"
touch "$BROKEN_HOME/knowledge/wiki/hot.md" "$BROKEN_HOME/knowledge/docs/log.md" "$BROKEN_HOME/knowledge/docs/DECISIONS.md"
sed "s|/absolute/path/to/knowledge|$BROKEN_HOME/knowledge|" "$SOURCE_ROOT/profiles/karpathy-wiki.example.md" > "$BROKEN_HOME/.config/hippocampus/profile.md"
ln -s "$BROKEN_HOME/.local/share/hippocampus/releases/0.2.0/skills/research-topic" "$BROKEN_HOME/.claude/skills/research-topic"
if HOME="$BROKEN_HOME" CODEX_HOME="$BROKEN_HOME/.codex" bash "$SOURCE_ROOT/install.sh"; then
  exit 1
fi
test "$(readlink "$BROKEN_HOME/.claude/skills/research-topic")" = "$BROKEN_HOME/.local/share/hippocampus/releases/0.2.0/skills/research-topic"
test ! -e "$BROKEN_HOME/.local/share/hippocampus/current"
test ! -e "$BROKEN_HOME/.local/share/hippocampus/releases"

CURRENT_DIR_HOME="$(mktemp -d)"
mkdir -p "$CURRENT_DIR_HOME/.config/hippocampus" "$CURRENT_DIR_HOME/knowledge/raw" "$CURRENT_DIR_HOME/knowledge/wiki" "$CURRENT_DIR_HOME/knowledge/output" "$CURRENT_DIR_HOME/knowledge/docs" "$CURRENT_DIR_HOME/.claude/skills" "$CURRENT_DIR_HOME/.local/share/hippocampus/current/skills/research-topic"
touch "$CURRENT_DIR_HOME/knowledge/wiki/hot.md" "$CURRENT_DIR_HOME/knowledge/docs/log.md" "$CURRENT_DIR_HOME/knowledge/docs/DECISIONS.md" "$CURRENT_DIR_HOME/.local/share/hippocampus/current/skills/research-topic/SKILL.md"
sed "s|/absolute/path/to/knowledge|$CURRENT_DIR_HOME/knowledge|" "$SOURCE_ROOT/profiles/karpathy-wiki.example.md" > "$CURRENT_DIR_HOME/.config/hippocampus/profile.md"
ln -s "$CURRENT_DIR_HOME/.local/share/hippocampus/current/skills/research-topic" "$CURRENT_DIR_HOME/.claude/skills/research-topic"
if HOME="$CURRENT_DIR_HOME" CODEX_HOME="$CURRENT_DIR_HOME/.codex" bash "$SOURCE_ROOT/install.sh"; then
  exit 1
fi
test -d "$CURRENT_DIR_HOME/.local/share/hippocampus/current"
test ! -e "$CURRENT_DIR_HOME/.codex/skills/research-topic"
test ! -e "$CURRENT_DIR_HOME/.local/share/hippocampus/releases"

RETIRED_HOME="$(mktemp -d)"
mkdir -p "$RETIRED_HOME/.config/hippocampus" "$RETIRED_HOME/knowledge/raw" "$RETIRED_HOME/knowledge/wiki" "$RETIRED_HOME/knowledge/output" "$RETIRED_HOME/knowledge/docs" "$RETIRED_HOME/.claude/skills" "$RETIRED_HOME/.codex/skills" "$RETIRED_HOME/.local/share/hippocampus/releases/0.0.9/skills/retired-skill" "$RETIRED_HOME/.local/share/hippocampus/releases/0.0.9/contracts"
touch "$RETIRED_HOME/knowledge/wiki/hot.md" "$RETIRED_HOME/knowledge/docs/log.md" "$RETIRED_HOME/knowledge/docs/DECISIONS.md"
sed "s|/absolute/path/to/knowledge|$RETIRED_HOME/knowledge|" "$SOURCE_ROOT/profiles/karpathy-wiki.example.md" > "$RETIRED_HOME/.config/hippocampus/profile.md"
printf '%s\n' '---' 'name: retired-skill' 'description: retired fixture' '---' > "$RETIRED_HOME/.local/share/hippocampus/releases/0.0.9/skills/retired-skill/SKILL.md"
printf '# contract\n' > "$RETIRED_HOME/.local/share/hippocampus/releases/0.0.9/contracts/karpathy-wiki.md"
release_manifest "$RETIRED_HOME/.local/share/hippocampus/releases/0.0.9" > "$RETIRED_HOME/.local/share/hippocampus/releases/0.0.9/manifest"
ln -s "$RETIRED_HOME/.local/share/hippocampus/releases/0.0.9" "$RETIRED_HOME/.local/share/hippocampus/current"
ln -s "$RETIRED_HOME/.local/share/hippocampus/current/skills/retired-skill" "$RETIRED_HOME/.claude/skills/retired-skill"
ln -s "$RETIRED_HOME/.local/share/hippocampus/current/skills/retired-skill" "$RETIRED_HOME/.codex/skills/retired-skill"
if HOME="$RETIRED_HOME" CODEX_HOME="$RETIRED_HOME/.codex" bash "$SOURCE_ROOT/install.sh" --verify; then
  exit 1
fi
if HOME="$RETIRED_HOME" CODEX_HOME="$RETIRED_HOME/.codex" bash "$SOURCE_ROOT/install.sh"; then
  exit 1
fi
test "$(readlink "$RETIRED_HOME/.claude/skills/retired-skill")" = "$RETIRED_HOME/.local/share/hippocampus/current/skills/retired-skill"
test "$(readlink "$RETIRED_HOME/.codex/skills/retired-skill")" = "$RETIRED_HOME/.local/share/hippocampus/current/skills/retired-skill"
test "$(readlink "$RETIRED_HOME/.local/share/hippocampus/current")" = "$RETIRED_HOME/.local/share/hippocampus/releases/0.0.9"

PROFILE_HOME="$(mktemp -d)"
mkdir -p "$PROFILE_HOME/.config/hippocampus" "$PROFILE_HOME/knowledge/raw" "$PROFILE_HOME/knowledge/wiki" "$PROFILE_HOME/knowledge/output" "$PROFILE_HOME/knowledge/docs"
touch "$PROFILE_HOME/knowledge/wiki/hot.md" "$PROFILE_HOME/knowledge/docs/log.md" "$PROFILE_HOME/knowledge/docs/DECISIONS.md"
sed "s|/absolute/path/to/knowledge|$PROFILE_HOME/knowledge|" "$ROOT/profiles/karpathy-wiki.example.md" > "$PROFILE_HOME/.config/hippocampus/profile.md"
HOME="$PROFILE_HOME" CODEX_HOME="$PROFILE_HOME/.codex" bash "$SOURCE_ROOT/install.sh"
HOME="$PROFILE_HOME" CODEX_HOME="$PROFILE_HOME/.codex" bash "$SOURCE_ROOT/install.sh" --verify

CONCURRENT_HOME="$(mktemp -d)"
mkdir -p "$CONCURRENT_HOME/.config/hippocampus" "$CONCURRENT_HOME/knowledge/raw" "$CONCURRENT_HOME/knowledge/wiki" "$CONCURRENT_HOME/knowledge/output" "$CONCURRENT_HOME/knowledge/docs"
touch "$CONCURRENT_HOME/knowledge/wiki/hot.md" "$CONCURRENT_HOME/knowledge/docs/log.md" "$CONCURRENT_HOME/knowledge/docs/DECISIONS.md"
sed "s|/absolute/path/to/knowledge|$CONCURRENT_HOME/knowledge|" "$SOURCE_ROOT/profiles/karpathy-wiki.example.md" > "$CONCURRENT_HOME/.config/hippocampus/profile.md"
HOME="$CONCURRENT_HOME" CODEX_HOME="$CONCURRENT_HOME/.codex" bash "$SOURCE_ROOT/install.sh" >"$CONCURRENT_HOME/one.log" 2>&1 &
ONE_PID=$!
HOME="$CONCURRENT_HOME" CODEX_HOME="$CONCURRENT_HOME/.codex" bash "$SOURCE_ROOT/install.sh" >"$CONCURRENT_HOME/two.log" 2>&1 &
TWO_PID=$!
wait "$ONE_PID"
wait "$TWO_PID"
HOME="$CONCURRENT_HOME" CODEX_HOME="$CONCURRENT_HOME/.codex" bash "$SOURCE_ROOT/install.sh" --verify
rm -rf "$CONCURRENT_HOME"

UPGRADE_HOME="$(mktemp -d)"
mkdir -p "$UPGRADE_HOME/.config/hippocampus" "$UPGRADE_HOME/knowledge/raw" "$UPGRADE_HOME/knowledge/wiki" "$UPGRADE_HOME/knowledge/output" "$UPGRADE_HOME/knowledge/docs"
touch "$UPGRADE_HOME/knowledge/wiki/hot.md" "$UPGRADE_HOME/knowledge/docs/log.md" "$UPGRADE_HOME/knowledge/docs/DECISIONS.md"
sed "s|/absolute/path/to/knowledge|$UPGRADE_HOME/knowledge|" "$SOURCE_ROOT/profiles/karpathy-wiki.example.md" > "$UPGRADE_HOME/.config/hippocampus/profile.md"
for skill in "$ROOT"/skills/*; do
  test -f "$skill/SKILL.md" || continue
  name="$(basename "$skill")"
  mkdir -p "$UPGRADE_HOME/.local/share/hippocampus/releases/0.0.9/skills/$name" "$UPGRADE_HOME/.claude/skills" "$UPGRADE_HOME/.codex/skills"
  cp -R "$SOURCE_ROOT/skills/$name/." "$UPGRADE_HOME/.local/share/hippocampus/releases/0.0.9/skills/$name/"
  ln -s "$UPGRADE_HOME/.local/share/hippocampus/releases/0.0.9/skills/$name" "$UPGRADE_HOME/.claude/skills/$name"
  ln -s "$UPGRADE_HOME/.local/share/hippocampus/releases/0.0.9/skills/$name" "$UPGRADE_HOME/.codex/skills/$name"
done
cp -R "$SOURCE_ROOT/contracts" "$UPGRADE_HOME/.local/share/hippocampus/releases/0.0.9/contracts"
release_manifest "$UPGRADE_HOME/.local/share/hippocampus/releases/0.0.9" > "$UPGRADE_HOME/.local/share/hippocampus/releases/0.0.9/manifest"
HOME="$UPGRADE_HOME" CODEX_HOME="$UPGRADE_HOME/.codex" bash "$SOURCE_ROOT/install.sh"
for skill in "$ROOT"/skills/*; do
  test -f "$skill/SKILL.md" || continue
  name="$(basename "$skill")"
  test "$(readlink "$UPGRADE_HOME/.claude/skills/$name")" = "$UPGRADE_HOME/.local/share/hippocampus/current/skills/$name"
  test "$(readlink "$UPGRADE_HOME/.codex/skills/$name")" = "$UPGRADE_HOME/.local/share/hippocampus/current/skills/$name"
done
test "$(readlink "$UPGRADE_HOME/.local/share/hippocampus/current")" = "$UPGRADE_HOME/.local/share/hippocampus/releases/$VERSION"

TAMPER_HOME="$(mktemp -d)"
mkdir -p "$TAMPER_HOME/.config/hippocampus" "$TAMPER_HOME/knowledge/raw" "$TAMPER_HOME/knowledge/wiki" "$TAMPER_HOME/knowledge/output" "$TAMPER_HOME/knowledge/docs"
touch "$TAMPER_HOME/knowledge/wiki/hot.md" "$TAMPER_HOME/knowledge/docs/log.md" "$TAMPER_HOME/knowledge/docs/DECISIONS.md"
sed "s|/absolute/path/to/knowledge|$TAMPER_HOME/knowledge|" "$SOURCE_ROOT/profiles/karpathy-wiki.example.md" > "$TAMPER_HOME/.config/hippocampus/profile.md"
HOME="$TAMPER_HOME" CODEX_HOME="$TAMPER_HOME/.codex" bash "$SOURCE_ROOT/install.sh"
printf x >> "$TAMPER_HOME/.local/share/hippocampus/releases/$VERSION/skills/research-topic/SKILL.md"
if HOME="$TAMPER_HOME" CODEX_HOME="$TAMPER_HOME/.codex" bash "$SOURCE_ROOT/install.sh" --verify; then
  exit 1
fi
rm -rf "$TAMPER_HOME"

# Each browser reader is in the release manifest and required by --verify.
INTACT_MANIFEST="$(release_manifest "$SOURCE_ROOT")"
for reader in read-safari.sh read-chrome.sh; do
  cp -p "$SOURCE_ROOT/scripts/browser/$reader" "$TEST_HOME/$reader.orig"
  printf '# changed\n' >> "$SOURCE_ROOT/scripts/browser/$reader"
  test "$(release_manifest "$SOURCE_ROOT")" != "$INTACT_MANIFEST"
  cp -p "$TEST_HOME/$reader.orig" "$SOURCE_ROOT/scripts/browser/$reader"
done
test "$(release_manifest "$SOURCE_ROOT")" = "$INTACT_MANIFEST"
for reader in read-safari.sh read-chrome.sh; do
  READER_HOME="$(mktemp -d)"
  mkdir -p "$READER_HOME/.config/hippocampus" "$READER_HOME/knowledge/raw" "$READER_HOME/knowledge/wiki" "$READER_HOME/knowledge/output" "$READER_HOME/knowledge/docs"
  touch "$READER_HOME/knowledge/wiki/hot.md" "$READER_HOME/knowledge/docs/log.md" "$READER_HOME/knowledge/docs/DECISIONS.md"
  sed "s|/absolute/path/to/knowledge|$READER_HOME/knowledge|" "$SOURCE_ROOT/profiles/karpathy-wiki.example.md" > "$READER_HOME/.config/hippocampus/profile.md"
  HOME="$READER_HOME" CODEX_HOME="$READER_HOME/.codex" bash "$SOURCE_ROOT/install.sh"
  HOME="$READER_HOME" CODEX_HOME="$READER_HOME/.codex" bash "$SOURCE_ROOT/install.sh" --verify
  READER_RELEASE="$READER_HOME/.local/share/hippocampus/releases/$VERSION"
  rm "$READER_RELEASE/scripts/browser/$reader"
  # A matching manifest isolates the reader check from the manifest hash check.
  release_manifest "$READER_RELEASE" > "$READER_RELEASE/manifest"
  if HOME="$READER_HOME" CODEX_HOME="$READER_HOME/.codex" bash "$SOURCE_ROOT/install.sh" --verify 2>"$READER_HOME/stderr.log"; then
    exit 1
  fi
  grep -Fq "verify failed: browser reader $READER_HOME/.local/share/hippocampus/current/scripts/browser/$reader" "$READER_HOME/stderr.log"
  rm -rf "$READER_HOME"
done

# F2: no python3 on PATH must refuse before any filesystem changes, naming the tool.
NOPY_HOME="$(mktemp -d)"
NOPY_BIN="$NOPY_HOME/bin"
mkdir -p "$NOPY_BIN" "$NOPY_HOME/home"
ln -s "$(command -v bash)" "$NOPY_BIN/bash"
NOPY_STDERR="$NOPY_HOME/stderr.log"
if PATH="$NOPY_BIN" HOME="$NOPY_HOME/home" CODEX_HOME="$NOPY_HOME/home/.codex" bash "$SOURCE_ROOT/install.sh" 2>"$NOPY_STDERR"; then
  exit 1
fi
grep -q python3 "$NOPY_STDERR"
test ! -e "$NOPY_HOME/home/.local/share/hippocampus/releases"

# F3: --verify must name a missing client skill link instead of failing silently.
MISSINGLINK_HOME="$(mktemp -d)"
mkdir -p "$MISSINGLINK_HOME/.config/hippocampus" "$MISSINGLINK_HOME/knowledge/raw" "$MISSINGLINK_HOME/knowledge/wiki" "$MISSINGLINK_HOME/knowledge/output" "$MISSINGLINK_HOME/knowledge/docs"
touch "$MISSINGLINK_HOME/knowledge/wiki/hot.md" "$MISSINGLINK_HOME/knowledge/docs/log.md" "$MISSINGLINK_HOME/knowledge/docs/DECISIONS.md"
sed "s|/absolute/path/to/knowledge|$MISSINGLINK_HOME/knowledge|" "$SOURCE_ROOT/profiles/karpathy-wiki.example.md" > "$MISSINGLINK_HOME/.config/hippocampus/profile.md"
HOME="$MISSINGLINK_HOME" CODEX_HOME="$MISSINGLINK_HOME/.codex" bash "$SOURCE_ROOT/install.sh"
MISSINGLINK_PATH="$MISSINGLINK_HOME/.claude/skills/quick-research"
rm -f "$MISSINGLINK_PATH"
MISSINGLINK_STDERR="$MISSINGLINK_HOME/stderr.log"
if HOME="$MISSINGLINK_HOME" CODEX_HOME="$MISSINGLINK_HOME/.codex" bash "$SOURCE_ROOT/install.sh" --verify 2>"$MISSINGLINK_STDERR"; then
  exit 1
fi
grep -Fq "$MISSINGLINK_PATH" "$MISSINGLINK_STDERR"

# F7: refusal messages must carry a remedy.
REMEDY_HOME="$(mktemp -d)"
mkdir -p "$REMEDY_HOME/.claude/skills/quick-research"
REMEDY_STDERR="$REMEDY_HOME/stderr.log"
if HOME="$REMEDY_HOME" CODEX_HOME="$REMEDY_HOME/.codex" bash "$SOURCE_ROOT/install.sh" 2>"$REMEDY_STDERR"; then
  exit 1
fi
grep -Fq "collision: $REMEDY_HOME/.claude/skills/quick-research" "$REMEDY_STDERR"
grep -Fq "move or remove it and re-run install.sh" "$REMEDY_STDERR"

# F1: Finder droppings in the source tree must not change the manifest.
DSSTORE_HOME="$(mktemp -d)"
DSSTORE_SOURCE="$DSSTORE_HOME/source"
cp -R "$SOURCE_ROOT" "$DSSTORE_SOURCE"
HOME="$DSSTORE_HOME" CODEX_HOME="$DSSTORE_HOME/.codex" bash "$DSSTORE_SOURCE/install.sh"
DSSTORE_MANIFEST_BEFORE="$(cat "$DSSTORE_HOME/.local/share/hippocampus/releases/$VERSION/manifest")"
touch "$DSSTORE_SOURCE/skills/.DS_Store"
touch "$DSSTORE_SOURCE/skills/quick-research/.Ulysses-Group.plist"
HOME="$DSSTORE_HOME" CODEX_HOME="$DSSTORE_HOME/.codex" bash "$DSSTORE_SOURCE/install.sh"
DSSTORE_MANIFEST_AFTER="$(cat "$DSSTORE_HOME/.local/share/hippocampus/releases/$VERSION/manifest")"
test "$DSSTORE_MANIFEST_BEFORE" = "$DSSTORE_MANIFEST_AFTER"
rm -rf "$DSSTORE_HOME"

MODIFIED_HOME="$(mktemp -d)"
MODIFIED_SOURCE="$MODIFIED_HOME/source"
cp -R "$SOURCE_ROOT" "$MODIFIED_SOURCE"
HOME="$MODIFIED_HOME" CODEX_HOME="$MODIFIED_HOME/.codex" bash "$MODIFIED_SOURCE/install.sh"
printf x >> "$MODIFIED_SOURCE/skills/research-topic/SKILL.md"
if HOME="$MODIFIED_HOME" CODEX_HOME="$MODIFIED_HOME/.codex" bash "$MODIFIED_SOURCE/install.sh" 2>"$MODIFIED_HOME/err.log"; then
  exit 1
fi
grep -Fq "skills/research-topic/SKILL.md" "$MODIFIED_HOME/err.log"
rm -rf "$MODIFIED_HOME"

MIGRATE_HOME="$(mktemp -d)"
MIGRATE_SOURCE="$MIGRATE_HOME/source"
cp -R "$SOURCE_ROOT" "$MIGRATE_SOURCE"
mkdir -p "$MIGRATE_HOME/.config/hippocampus" "$MIGRATE_HOME/knowledge/raw" "$MIGRATE_HOME/knowledge/wiki" "$MIGRATE_HOME/knowledge/output" "$MIGRATE_HOME/knowledge/docs"
touch "$MIGRATE_HOME/knowledge/wiki/hot.md" "$MIGRATE_HOME/knowledge/docs/log.md" "$MIGRATE_HOME/knowledge/docs/DECISIONS.md"
sed "s|/absolute/path/to/knowledge|$MIGRATE_HOME/knowledge|" "$MIGRATE_SOURCE/profiles/karpathy-wiki.example.md" > "$MIGRATE_HOME/.config/hippocampus/profile.md"
# Use the current runtime layout with the pre-#6 manifest exclusion rules.
# This isolates manifest-format compatibility from package-layout additions.
# Build a release as the legacy installer would have produced
# from a tree with .DS_Store present: the copied tree kept it (no tar
# exclusion) and the stored manifest was computed over it (no find
# exclusion). MIGRATE_SOURCE itself has since been cleaned (no .DS_Store) --
# the most likely real upgrade path (Finder cleanup, `git clean`, a fresh
# clone), not an edge case, and the harder of the two: it requires content
# equivalence to be judged by what's actually on disk now, not by replaying
# the legacy exclusion rules against a tree that no longer has the junk.
MIGRATE_RELEASE="$MIGRATE_HOME/.local/share/hippocampus/releases/$VERSION"
mkdir -p "$MIGRATE_RELEASE" "$MIGRATE_HOME/.claude/skills" "$MIGRATE_HOME/.codex/skills"
cp -R "$MIGRATE_SOURCE/skills" "$MIGRATE_RELEASE/skills"
touch "$MIGRATE_RELEASE/skills/.DS_Store"
cp -R "$MIGRATE_SOURCE/contracts" "$MIGRATE_RELEASE/contracts"
cp -R "$MIGRATE_SOURCE/profiles" "$MIGRATE_RELEASE/profiles"
mkdir -p "$MIGRATE_RELEASE/scripts"
cp -R "$MIGRATE_SOURCE/scripts/." "$MIGRATE_RELEASE/scripts"
cp -R "$MIGRATE_SOURCE/hooks" "$MIGRATE_RELEASE/hooks"
cp -p "$MIGRATE_SOURCE/INTERFACE.md" "$MIGRATE_RELEASE/INTERFACE.md"
cp -p "$MIGRATE_SOURCE/install.sh" "$MIGRATE_RELEASE/install.sh"
cp -R "$MIGRATE_SOURCE/.claude-plugin" "$MIGRATE_RELEASE/.claude-plugin"
release_manifest_legacy "$MIGRATE_RELEASE" > "$MIGRATE_RELEASE/manifest"
MIGRATE_LEGACY_MANIFEST="$(cat "$MIGRATE_RELEASE/manifest")"
ln -s "$MIGRATE_RELEASE" "$MIGRATE_HOME/.local/share/hippocampus/current"
for skill in "$ROOT"/skills/*; do
  test -f "$skill/SKILL.md" || continue
  name="$(basename "$skill")"
  ln -s "$MIGRATE_HOME/.local/share/hippocampus/current/skills/$name" "$MIGRATE_HOME/.claude/skills/$name"
  ln -s "$MIGRATE_HOME/.local/share/hippocampus/current/skills/$name" "$MIGRATE_HOME/.codex/skills/$name"
done
# --verify is documented as a standalone check, so it must accept a legacy
# install before any install.sh run has had a chance to heal the manifest.
HOME="$MIGRATE_HOME" CODEX_HOME="$MIGRATE_HOME/.codex" bash "$MIGRATE_SOURCE/install.sh" --verify
test "$(cat "$MIGRATE_RELEASE/manifest")" = "$MIGRATE_LEGACY_MANIFEST"
HOME="$MIGRATE_HOME" CODEX_HOME="$MIGRATE_HOME/.codex" bash "$MIGRATE_SOURCE/install.sh" 2>"$MIGRATE_HOME/err.log"
grep -Fq "migrated release manifest: $MIGRATE_RELEASE" "$MIGRATE_HOME/err.log"
test "$(cat "$MIGRATE_RELEASE/manifest")" != "$MIGRATE_LEGACY_MANIFEST"
test -L "$MIGRATE_HOME/.local/share/hippocampus/current"
test -d "$(readlink "$MIGRATE_HOME/.local/share/hippocampus/current")"
HOME="$MIGRATE_HOME" CODEX_HOME="$MIGRATE_HOME/.codex" bash "$MIGRATE_SOURCE/install.sh" --verify
rm -rf "$MIGRATE_HOME"

# The other legacy upgrade path: the source tree still carries the droppings.
# Both must migrate, because the legacy hash is computed over the release
# directory on disk, which kept whatever the old tar copied into it.
DIRTY_HOME="$(mktemp -d)"
DIRTY_SOURCE="$DIRTY_HOME/source"
cp -R "$SOURCE_ROOT" "$DIRTY_SOURCE"
touch "$DIRTY_SOURCE/skills/.DS_Store" "$DIRTY_SOURCE/skills/quick-research/.Ulysses-Group.plist"
mkdir -p "$DIRTY_HOME/.config/hippocampus" "$DIRTY_HOME/knowledge/raw" "$DIRTY_HOME/knowledge/wiki" "$DIRTY_HOME/knowledge/output" "$DIRTY_HOME/knowledge/docs"
touch "$DIRTY_HOME/knowledge/wiki/hot.md" "$DIRTY_HOME/knowledge/docs/log.md" "$DIRTY_HOME/knowledge/docs/DECISIONS.md"
sed "s|/absolute/path/to/knowledge|$DIRTY_HOME/knowledge|" "$DIRTY_SOURCE/profiles/karpathy-wiki.example.md" > "$DIRTY_HOME/.config/hippocampus/profile.md"
DIRTY_RELEASE="$DIRTY_HOME/.local/share/hippocampus/releases/$VERSION"
mkdir -p "$DIRTY_RELEASE/scripts" "$DIRTY_HOME/.claude/skills" "$DIRTY_HOME/.codex/skills"
# The pre-#6 tar excluded only .build, so the release kept both droppings.
cp -R "$DIRTY_SOURCE/skills" "$DIRTY_RELEASE/skills"
cp -R "$DIRTY_SOURCE/contracts" "$DIRTY_RELEASE/contracts"
cp -R "$DIRTY_SOURCE/profiles" "$DIRTY_RELEASE/profiles"
cp -R "$DIRTY_SOURCE/scripts/." "$DIRTY_RELEASE/scripts"
cp -R "$DIRTY_SOURCE/hooks" "$DIRTY_RELEASE/hooks"
cp -p "$DIRTY_SOURCE/INTERFACE.md" "$DIRTY_RELEASE/INTERFACE.md"
cp -p "$DIRTY_SOURCE/install.sh" "$DIRTY_RELEASE/install.sh"
cp -R "$DIRTY_SOURCE/.claude-plugin" "$DIRTY_RELEASE/.claude-plugin"
release_manifest_legacy "$DIRTY_RELEASE" > "$DIRTY_RELEASE/manifest"
DIRTY_LEGACY_MANIFEST="$(cat "$DIRTY_RELEASE/manifest")"
ln -s "$DIRTY_RELEASE" "$DIRTY_HOME/.local/share/hippocampus/current"
for skill in "$ROOT"/skills/*; do
  test -f "$skill/SKILL.md" || continue
  name="$(basename "$skill")"
  ln -s "$DIRTY_HOME/.local/share/hippocampus/current/skills/$name" "$DIRTY_HOME/.claude/skills/$name"
  ln -s "$DIRTY_HOME/.local/share/hippocampus/current/skills/$name" "$DIRTY_HOME/.codex/skills/$name"
done
HOME="$DIRTY_HOME" CODEX_HOME="$DIRTY_HOME/.codex" bash "$DIRTY_SOURCE/install.sh" --verify
HOME="$DIRTY_HOME" CODEX_HOME="$DIRTY_HOME/.codex" bash "$DIRTY_SOURCE/install.sh"
test "$(cat "$DIRTY_RELEASE/manifest")" != "$DIRTY_LEGACY_MANIFEST"
HOME="$DIRTY_HOME" CODEX_HOME="$DIRTY_HOME/.codex" bash "$DIRTY_SOURCE/install.sh" --verify
rm -rf "$DIRTY_HOME"

# A stored manifest that is neither the current nor the legacy hash must be
# refused even when the release content matches this checkout. There is no
# current pointer and no client link, so the run reaches the same-version
# branch rather than being stopped by the current-pointer check first.
JUNK_HOME="$(mktemp -d)"
JUNK_SOURCE="$JUNK_HOME/source"
cp -R "$SOURCE_ROOT" "$JUNK_SOURCE"
JUNK_RELEASE="$JUNK_HOME/.local/share/hippocampus/releases/$VERSION"
mkdir -p "$JUNK_RELEASE/scripts"
cp -R "$JUNK_SOURCE/skills" "$JUNK_RELEASE/skills"
cp -R "$JUNK_SOURCE/contracts" "$JUNK_RELEASE/contracts"
cp -R "$JUNK_SOURCE/profiles" "$JUNK_RELEASE/profiles"
cp -R "$JUNK_SOURCE/scripts/." "$JUNK_RELEASE/scripts"
cp -R "$JUNK_SOURCE/hooks" "$JUNK_RELEASE/hooks"
cp -p "$JUNK_SOURCE/INTERFACE.md" "$JUNK_RELEASE/INTERFACE.md"
cp -p "$JUNK_SOURCE/install.sh" "$JUNK_RELEASE/install.sh"
cp -R "$JUNK_SOURCE/.claude-plugin" "$JUNK_RELEASE/.claude-plugin"
cp -p "$JUNK_SOURCE/VERSION" "$JUNK_RELEASE/VERSION"
test "$(release_manifest "$JUNK_RELEASE")" = "$(release_manifest "$JUNK_SOURCE")"
printf 'ATTACKER:0\n' > "$JUNK_RELEASE/manifest"
if HOME="$JUNK_HOME" CODEX_HOME="$JUNK_HOME/.codex" bash "$JUNK_SOURCE/install.sh" 2>"$JUNK_HOME/err.log"; then
  exit 1
fi
grep -Fq "release manifest mismatch: $VERSION" "$JUNK_HOME/err.log"
grep -Fq "move or remove $JUNK_RELEASE and re-run install.sh" "$JUNK_HOME/err.log"
test "$(cat "$JUNK_RELEASE/manifest")" = "ATTACKER:0"
rm -rf "$JUNK_HOME"

# Rename migration: use the actual v0.7.0 source tree, not a synthetic legacy
# fixture. It must preserve the profile bytes and legacy release tree while
# atomically moving both clients to the new package root.
RENAME_HOME="$(mktemp -d)"
RENAME_TREE="$RENAME_HOME/v070"
git -C "$ROOT" archive v0.7.0 | tar -x -C "$RENAME_HOME"
mkdir -p "$RENAME_HOME/knowledge/raw" "$RENAME_HOME/knowledge/wiki" "$RENAME_HOME/knowledge/output" "$RENAME_HOME/knowledge/docs" "$RENAME_HOME/.config/research-tools"
touch "$RENAME_HOME/knowledge/wiki/hot.md" "$RENAME_HOME/knowledge/docs/log.md" "$RENAME_HOME/knowledge/docs/DECISIONS.md"
sed "s|/absolute/path/to/knowledge|$RENAME_HOME/knowledge|" "$RENAME_HOME/profiles/karpathy-wiki.example.md" > "$RENAME_HOME/.config/research-tools/profile.md"
PROFILE_SUM="$(shasum -a 256 "$RENAME_HOME/.config/research-tools/profile.md")"
HOME="$RENAME_HOME" CODEX_HOME="$RENAME_HOME/.codex" bash "$RENAME_HOME/install.sh"
# v0.7.0 shipped research-tools-set-up, now on the retired list: verify refuses
# the leftover links, and the install removes them instead of stopping.
test -L "$RENAME_HOME/.claude/skills/research-tools-set-up"
test -L "$RENAME_HOME/.codex/skills/research-tools-set-up"
if HOME="$RENAME_HOME" CODEX_HOME="$RENAME_HOME/.codex" bash "$ROOT/install.sh" --verify; then
  exit 1
fi
HOME="$RENAME_HOME" CODEX_HOME="$RENAME_HOME/.codex" bash "$ROOT/install.sh"
test ! -e "$RENAME_HOME/.claude/skills/research-tools-set-up"
test ! -L "$RENAME_HOME/.claude/skills/research-tools-set-up"
test ! -e "$RENAME_HOME/.codex/skills/research-tools-set-up"
test ! -L "$RENAME_HOME/.codex/skills/research-tools-set-up"
# A user-owned link of a retired name that points outside the package's release
# roots is not the package's to remove: install leaves it and verify accepts it.
mkdir -p "$RENAME_HOME/mine/research-tools-set-up"
printf '%s\n' '---' 'name: research-tools-set-up' 'description: user-owned fixture' '---' > "$RENAME_HOME/mine/research-tools-set-up/SKILL.md"
ln -s "$RENAME_HOME/mine/research-tools-set-up" "$RENAME_HOME/.claude/skills/research-tools-set-up"
ln -s "$RENAME_HOME/mine/research-tools-set-up" "$RENAME_HOME/.codex/skills/research-tools-set-up"
HOME="$RENAME_HOME" CODEX_HOME="$RENAME_HOME/.codex" bash "$ROOT/install.sh"
test "$(readlink "$RENAME_HOME/.claude/skills/research-tools-set-up")" = "$RENAME_HOME/mine/research-tools-set-up"
test "$(readlink "$RENAME_HOME/.codex/skills/research-tools-set-up")" = "$RENAME_HOME/mine/research-tools-set-up"
HOME="$RENAME_HOME" CODEX_HOME="$RENAME_HOME/.codex" bash "$ROOT/install.sh" --verify
rm "$RENAME_HOME/.claude/skills/research-tools-set-up" "$RENAME_HOME/.codex/skills/research-tools-set-up"
cmp "$RENAME_HOME/.config/research-tools/profile.md" "$RENAME_HOME/.config/hippocampus/profile.md"
test "$(shasum -a 256 "$RENAME_HOME/.config/research-tools/profile.md")" = "$PROFILE_SUM"
test -d "$RENAME_HOME/.local/share/research-tools/releases/0.7.0"
HOME="$RENAME_HOME" CODEX_HOME="$RENAME_HOME/.codex" bash "$ROOT/install.sh" --verify
# A completed migration makes the canonical profile authoritative; later setup
# changes must not be compared to the preserved legacy copy on every install.
printf '\nlocal policy update\n' >> "$RENAME_HOME/.config/hippocampus/profile.md"
HOME="$RENAME_HOME" CODEX_HOME="$RENAME_HOME/.codex" bash "$ROOT/install.sh"
grep -Fq 'local policy update' "$RENAME_HOME/.config/hippocampus/profile.md"
rm -rf "$RENAME_HOME"

# First-migration profile ambiguity and nonregular profile targets stop before
# a Hippocampus release or client-link changes are made.
PROFILE_CONFLICT_HOME="$(mktemp -d)"
mkdir -p "$PROFILE_CONFLICT_HOME/.config/research-tools" "$PROFILE_CONFLICT_HOME/.config/hippocampus"
printf 'legacy profile\n' > "$PROFILE_CONFLICT_HOME/.config/research-tools/profile.md"
printf 'canonical profile\n' > "$PROFILE_CONFLICT_HOME/.config/hippocampus/profile.md"
if HOME="$PROFILE_CONFLICT_HOME" CODEX_HOME="$PROFILE_CONFLICT_HOME/.codex" bash "$ROOT/install.sh"; then
  exit 1
fi
test ! -e "$PROFILE_CONFLICT_HOME/.local/share/hippocampus/releases"
rm -rf "$PROFILE_CONFLICT_HOME"

NONREGULAR_PROFILE_HOME="$(mktemp -d)"
mkdir -p "$NONREGULAR_PROFILE_HOME/.config/hippocampus/profile.md"
if HOME="$NONREGULAR_PROFILE_HOME" CODEX_HOME="$NONREGULAR_PROFILE_HOME/.codex" bash "$ROOT/install.sh"; then
  exit 1
fi
test ! -e "$NONREGULAR_PROFILE_HOME/.local/share/hippocampus/releases"
rm -rf "$NONREGULAR_PROFILE_HOME"

# An interruption after package links point through a missing new `current`
# pointer is safe to rerun; the valid release tree remains and activation
# completes on the retry.
INTERRUPTED_HOME="$(mktemp -d)"
mkdir -p "$INTERRUPTED_HOME/knowledge/raw" "$INTERRUPTED_HOME/knowledge/wiki" "$INTERRUPTED_HOME/knowledge/output" "$INTERRUPTED_HOME/knowledge/docs" "$INTERRUPTED_HOME/.config/hippocampus"
touch "$INTERRUPTED_HOME/knowledge/wiki/hot.md" "$INTERRUPTED_HOME/knowledge/docs/log.md" "$INTERRUPTED_HOME/knowledge/docs/DECISIONS.md"
sed "s|/absolute/path/to/knowledge|$INTERRUPTED_HOME/knowledge|" "$ROOT/profiles/karpathy-wiki.example.md" > "$INTERRUPTED_HOME/.config/hippocampus/profile.md"
HOME="$INTERRUPTED_HOME" CODEX_HOME="$INTERRUPTED_HOME/.codex" bash "$ROOT/install.sh"
rm "$INTERRUPTED_HOME/.local/share/hippocampus/current"
HOME="$INTERRUPTED_HOME" CODEX_HOME="$INTERRUPTED_HOME/.codex" bash "$ROOT/install.sh"
HOME="$INTERRUPTED_HOME" CODEX_HOME="$INTERRUPTED_HOME/.codex" bash "$ROOT/install.sh" --verify
rm -rf "$INTERRUPTED_HOME"
