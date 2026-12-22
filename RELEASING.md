# Releasing Hippocampus

This is the public, version-coupled maintainer runbook for producing a
`Hippocampus` GitHub release. Version-specific scope, evidence, release
notes, and publication results belong in `RELEASE_CANDIDATE.md`.

## Release contract

A release uses the version in `VERSION` and publishes:

```text
tag and title: v<version>

hippocampus-<version>.tar.gz
hippocampus-<version>.tar.gz.sha256
hippocampus-<version>.tar.gz.asc
hippocampus-release.asc
install-release.sh
verify-release.sh
```

`install-release.sh` and `verify-release.sh` are published unmodified from
`scripts/` so that someone holding only the published assets can install and
verify a release without first cloning the repository or extracting the
unverified archive.

The checksum is signed, not the archive directly. The expected public signing
fingerprint is stored in `RELEASE_SIGNING_FINGERPRINT`; the matching public key
is `keys/hippocampus-release.asc`. Never replace that public key as part of a
routine release. Key rotation requires a separately reviewed transition.

## Exact-release approval and operator signing

The maintainer must reply with exact **SIGN** in the candidate's approval thread.
The approval summary freezes the version, commit, tag, archive and checksum
hashes, public key, installer, verifier, and exact upload inventory. A changed
candidate needs a new summary and a new SIGN. No agent interpretation, standing
permission, ticket state or unrelated reply substitutes for that approval.
The maintainer is never asked to run signing commands.
SIGN authorizes signing, publishing, verifying and installing that exact
release on the maintainer's machines; installation needs no second approval.

After approval, the operator signs only the frozen checksum using a dedicated,
expiring, signing-only subkey supplied by the managed-secret service on the
configured signing node. The primary secret key stays off that node. Operators
must never read or relay private-key bytes or the passphrase through the model.
The pinned primary fingerprint and verifier remain unchanged; the public key
must include the authorized signing subkey. Consumers holding an older public
key must update it before verifying new subkey-signed releases.

### Preferred signing operation

Use the managed signing operation once its owner has delivered and documented
it. It must bind the exact SIGN approval to the frozen inputs, sign only the
checksum, verify the pinned primary and authorized subkey, and return a safe
receipt with public identities, hashes, verification and cleanup results.
This runbook does not assert that a preferred command is installed or define
an invocation. Obtain its documented interface and availability receipt from
the operation owner; do not invent a CLI or treat a missing command as absence
of managed credentials.

### Temporary approved fallback

If the normal operation is unavailable, the operator uses the already approved
managed-subkey path on the configured signing node. Obtain the approved procedure
and safe receipt reference from the operation owner before executing it; this
runbook describes its security contract, not replacement command mechanics.

The deterministic process retrieves the signing-only subkey and passphrase
inside the managed-secret boundary, uses a temporary GnuPG home with mode 0700,
and supplies the passphrase through a file descriptor. Key and passphrase bytes
must never enter model output, command arguments, logs or shell tracing. Sign
only the frozen checksum; do not invoke a builder after approval. Verify the
signature against the unchanged pinned primary fingerprint and the authorized,
unexpired signing subkey, and verify that every frozen input is unchanged.
Remove the temporary GnuPG home and terminate its temporary agents on success
and failure; retain only the safe receipt, never credentials.

An unavailable or failing approved path is operator-owned repair. Stop signing
and publication and report the blocked step to the operation owner. Never export
the primary secret, bypass SIGN, rebuild approved bytes, publish extra files,
weaken verifiers, or ask the maintainer to sign. Existing releases and tags stay
unchanged.

## Live activation boundary

While preparing a release, validate candidate installations in temporary test homes. Do not activate a source checkout in the user's live skill directories unless the user explicitly authorizes a development installation. After publication and verification, the operator installs from the downloaded, signature-verified release assets under the same SIGN, with no further approval. A versioned local directory and a successful `install.sh --verify` do not attest a maintainer-signed release.

## Prerequisites

- Prepare from the repository root; signing uses the configured signing node
  and managed-secret service under the approval and credential boundaries above.
- Authenticate the intended GitHub account with `gh`.
- Install Bash, GnuPG, GitHub CLI, Python 3, Swift, and the standard macOS
  `shasum` utility.
- Review `RELEASE_CANDIDATE.md` and prepare its release-note draft.
- Ensure every intended change is committed. `scripts/build-release.sh` (see
  "Sign the frozen checksum and verify" below) refuses to run against a dirty tracked
  tree and packages only the git tree at `HEAD`, so an uncommitted tracked
  change blocks the build outright, and an uncommitted untracked file is
  simply never packaged rather than shipped by accident.

Check the environment without changing remote state:

```bash
test "$(git branch --show-current)" = main
test -z "$(git status --short)"
git fetch origin main --tags
test "$(git rev-parse HEAD)" = "$(git rev-parse origin/main)"

VERSION_VALUE="$(tr -d '[:space:]' < VERSION)"
TAG="v$VERSION_VALUE"
COMMIT="$(git rev-parse HEAD)"
FINGERPRINT="$(tr -d '[:space:]' < RELEASE_SIGNING_FINGERPRINT)"

test -n "$VERSION_VALUE"
test -n "$FINGERPRINT"
if git rev-parse --verify --quiet "refs/tags/$TAG"; then
  echo "local tag already exists: $TAG" >&2
  exit 1
fi
test -z "$(git ls-remote --tags origin "refs/tags/$TAG" "refs/tags/$TAG^{}")"
gh auth status
printf 'VERSION=%s\nTAG=%s\nCOMMIT=%s\n' "$VERSION_VALUE" "$TAG" "$COMMIT"
```

## Prepare version metadata and unsigned artifacts

Set the next release version in `VERSION`, then generate the Claude metadata:

```bash
python3 scripts/generate-release-metadata.py
python3 scripts/generate-release-metadata.py --check
```

Commit both `VERSION` and the generated `.claude-plugin/plugin.json`. Codex's
installation receipt reads its version directly from `VERSION`; schema versions
and client protocol versions are independent of the package release version.
The release suite and builder reject Claude metadata drift.

Before requesting SIGN, build from a clean committed tree:

```bash
bash scripts/build-release.sh dist --unsigned
```

This builds the archive and checksum without invoking GnuPG and removes any
stale archive signature. These unsigned candidates must not be published. Freeze
them and the remaining upload inputs before requesting SIGN. After approval,
signing adds only the detached checksum signature; never rebuild the candidate.

## Verify the candidate

Run all checks against the exact commit intended for release. The rules set-up
checks need Python 3.11 or newer as the first `python3` on `PATH`; confirm with
`python3 --version`. On an older Python they stop with a one-line message.
The pytest run needs no free space beyond its working set: each test removes
its temporary files when it finishes, pass or fail, and its checkout copies
hold only tracked and unignored files. The 2026-12-22 measurement peaked at
about 40 MB of temporary files, with one worker or with `-n 8`.

```bash
git diff --check
python3 scripts/generate-release-metadata.py --check
python3 tests/test-staged-release.py
python3 tests/test-fold-names.py
python3 scripts/check-skill-surface.py skills
python3 -m pytest -q tests
bash tests/test-pickup-wrapper.sh
bash tests/test-pickup-branch-scan.sh
python3 tests/test-compose-rules.py
python3 tests/test-capture-absorb.py
python3 tests/test-public-docs.py
python3 tests/test-install-engines.py
python3 tests/test-profile-meetings.py
PYTHONDONTWRITEBYTECODE=1 python3 tests/test-rules-setup.py
bash tests/test-contracts.sh
bash tests/test-install.sh
bash tests/test-release.sh
(
  cd skills/transcribe/tools/apple-speech
  swift test
)
```

Capture the commit and results in the release-session evidence. A commit cannot
contain its own SHA, so write the final commit into `RELEASE_CANDIDATE.md` only
in the post-publication follow-up commit. If any tracked content changes before
tagging, commit and push it, then rerun the checks against the new commit.

## Sweep the documentation before tagging

The test suites verify behavior. They verify nothing about whether the prose
still describes it. The `0.5.0` release turned up four documentation defects
with every suite green: a README section list naming sections the contract had
renamed, a compatibility section claiming one break when there were two, a
README that documented one deliverable's structure in full and left two others
to a prose sentence, and a release-note draft contradicting the compatibility
section beside it.

Only the first was caught before tagging. The structural-parity defect cost a
tag deletion and a second approval and signing round; the other two were
caught late enough to be luck rather than process. Each was findable by reading
the documentation against the diff, which is what this step is.

Run this sweep against the candidate commit, before pushing the tag. It is a
required step, not a courtesy pass.

**Sweep mechanically; do not re-read.** Re-reading a document finds what you
expect it to say. Extract each claim-bearing construct and check it against
the source of truth.

1. **Renamed or removed identifiers.** For every section name, field name, or
   term the release changes, grep the whole tree for the *old* name. A hit
   outside `RELEASE_CANDIDATE.md` is drift; a hit inside it is usually
   deliberate history, so read it rather than assuming either way.

   ```bash
   git diff --stat "$(git describe --tags --abbrev=0 HEAD^)"..HEAD
   grep -rn -E '<old name>|<other old name>' --include='*.md' .
   ```

2. **Counting and absolute claims.** Grep for `never`, `always`, `only`, `all`,
   `cannot`, `unique`, and number words, then check each against what the
   release actually does. "One break" was wrong the moment a second one landed.

   ```bash
   grep -rn -E '\b(one|two|three|only|never|always|all|cannot|unique)\b' \
     README.md RELEASE_CANDIDATE.md
   ```

3. **Internal agreement within `RELEASE_CANDIDATE.md`.** Scope, Included,
   Compatibility, and the release-note draft each restate the same facts for a
   different audience. Read them against each other, not in sequence — the
   draft is published verbatim, so a contradiction there ships.

4. **Structural parity.** When the release changes what a skill produces, check
   that the README documents the new shape at the same depth as the shapes
   already there. A prose sentence beside a full section diagram reads as an
   afterthought and hides the change the release exists to make.

5. **Stale links and paths.** Confirm every relative link still resolves after
   any file moves in this release. Install [uv](https://github.com/astral-sh/uv#installation)
   to run the check with its pinned Markdown parser. Missing files, heading
   anchors or custom anchors produce diagnostics and a nonzero exit status.

   ```bash
   uv run --quiet scripts/check-doc-links.py README.md RELEASE_CANDIDATE.md INSTALLATION.md
   ```

Fix anything the sweep finds, commit, push, and rerun both the suites and this
sweep against the new commit. The sweep is cheap before the tag exists and
expensive afterward: a tag that has been published cannot move, and one that
has not still costs a deletion and another approval and signing round.

## Push and tag the exact commit

Push `main` first and confirm the remote branch resolves to the same commit:

```bash
git push origin main
COMMIT="$(git rev-parse HEAD)"
test "$(git ls-remote origin refs/heads/main | awk '{print $1}')" = "$COMMIT"

VERSION_VALUE="$(tr -d '[:space:]' < VERSION)"
TAG="v$VERSION_VALUE"
git tag -a "$TAG" "$COMMIT" -m "Hippocampus $VERSION_VALUE"
git push origin "$TAG"
```

Annotated tags have both a tag-object identity and a peeled commit identity.
Verify the peeled remote tag rather than comparing the tag-object SHA to the
commit SHA:

```bash
test "$(git rev-list -n 1 "$TAG")" = "$COMMIT"
REMOTE_TAG_COMMIT="$(git ls-remote origin "refs/tags/$TAG^{}" | awk '{print $1}')"
test "$REMOTE_TAG_COMMIT" = "$COMMIT"
```

Do not move or force-push a published release tag. A wrong tag is a
release-integrity incident requiring an explicit maintainer decision.

## Sign the frozen checksum and verify

Before signing, confirm that the clean checkout, pushed commit, remote tag and
frozen candidate agree with the exact SIGN approval. Use the preferred operation
or temporary approved fallback above. Do not run `scripts/build-release.sh` in
signing mode: it rebuilds the archive and checksum. No build may replace approved
bytes, even if a replacement appears equivalent.

Require the safe signing receipt and all three candidate files before proceeding.
Recheck frozen input hashes, the authorized subkey and unchanged pinned primary,
then run the normal verifier:

```bash
VERSION_VALUE="$(tr -d '[:space:]' < VERSION)"
FINGERPRINT="$(tr -d '[:space:]' < RELEASE_SIGNING_FINGERPRINT)"
bash scripts/verify-release.sh \
  "dist/hippocampus-$VERSION_VALUE.tar.gz" \
  keys/hippocampus-release.asc \
  "$FINGERPRINT"
```

Review the six exact upload paths before publication:

```bash
ls -l \
  "dist/hippocampus-$VERSION_VALUE.tar.gz" \
  "dist/hippocampus-$VERSION_VALUE.tar.gz.sha256" \
  "dist/hippocampus-$VERSION_VALUE.tar.gz.asc" \
  keys/hippocampus-release.asc \
  scripts/install-release.sh \
  scripts/verify-release.sh
```

Inspect the archive's contents before publication: list it and assert its
root directory:

```bash
ARCHIVE_LIST="$(tar -tzf "dist/hippocampus-$VERSION_VALUE.tar.gz")"
test -z "$(printf '%s\n' "$ARCHIVE_LIST" | grep -v '^hippocampus/')"
printf '%s\n' "$ARCHIVE_LIST"
```

`scripts/build-release.sh` builds with `git archive` against `HEAD`. It
refuses if any tracked file has been modified, staged, or deleted relative to
`HEAD`; untracked files are ignored and are never packaged, since `git
archive` can only ever include tracked content. It also refuses if a tag
named `v<VERSION>` exists and `HEAD` is not that tag.

The archive is therefore always equal to the tree at `HEAD`: it can contain
only tracked files (minus anything marked `export-ignore` in
`.gitattributes`), rooted at a literal `hippocampus/` prefix, never the
build directory's basename. When the release tag already exists, the gate
above additionally guarantees `HEAD` is that tagged commit, which is what
makes the archive the tagged release's tree rather than merely some
commit's tree; a build run before the tag exists carries no such
attestation.

## Publish on GitHub

Write reviewed release notes to a temporary or ignored file, using the draft in
`RELEASE_CANDIDATE.md` as the source. Create the release only for the
already-pushed tag:

```bash
gh release create "$TAG" \
  "dist/hippocampus-$VERSION_VALUE.tar.gz" \
  "dist/hippocampus-$VERSION_VALUE.tar.gz.sha256" \
  "dist/hippocampus-$VERSION_VALUE.tar.gz.asc" \
  keys/hippocampus-release.asc \
  scripts/install-release.sh \
  scripts/verify-release.sh \
  --title "$TAG" \
  --notes-file /path/to/reviewed-release-notes.md
```

Routine releases are public, not drafts, and not prereleases. If a staged draft
is desired, make that an explicit release decision rather than assuming the
historical releases used one.

## Verify the published release

Download the public assets into a new temporary directory and verify the same
contract consumers receive:

```bash
VERIFY_DIR="$(mktemp -d)"
gh release download "$TAG" --dir "$VERIFY_DIR"

test "$(find "$VERIFY_DIR" -maxdepth 1 -type f | wc -l | tr -d ' ')" = 6
cmp "$VERIFY_DIR/hippocampus-release.asc" keys/hippocampus-release.asc
cmp "$VERIFY_DIR/install-release.sh" scripts/install-release.sh
cmp "$VERIFY_DIR/verify-release.sh" scripts/verify-release.sh
bash scripts/verify-release.sh \
  "$VERIFY_DIR/hippocampus-$VERSION_VALUE.tar.gz" \
  "$VERIFY_DIR/hippocampus-release.asc" \
  "$FINGERPRINT"

gh release view "$TAG" \
  --json tagName,isDraft,isPrerelease,publishedAt,url,assets
```

Record the tag, commit, release URL, asset inventory, and verification result in
`RELEASE_CANDIDATE.md` as a post-publication follow-up commit. The temporary
verification directory may then be removed.

## Failure and recovery

Stop on any mismatch. Inspect the remote tag target, release metadata, asset
names, and checksums before changing remote state.

- Never force-push or silently replace a published tag.
- Do not assume uploading an identically named asset overwrites it.
- Preserve evidence for an incomplete or incorrect release before deciding
  whether to upload a missing asset or delete and recreate the release.
- Never replace `hippocampus-release.asc` without an intentional,
  documented key rotation.
- After recovery, redownload and repeat the complete public-asset verification.

Historical `v0.1.0` and `v0.2.0` tags are lightweight. New releases use the
annotated-tag procedure above; the different historical form does not justify
rewriting old tags.
