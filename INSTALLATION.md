# Installation and configuration

Installation makes the skills available to Claude Code and Codex. Configuration
is a separate, guided step that chooses where the system stores knowledge and
how agents route follow-up work.

Installation is supported on macOS and Linux. Native Windows is not supported;
Windows users can instead run Hippocampus and their agent client inside the
same WSL Linux distribution.

## Quick start

This takes about five minutes. You need macOS or Linux (or WSL), Python 3.11 or
newer, `git`, `curl`, `gpg` and `shasum`; Claude Code also needs `jq`. On macOS
with Homebrew: `brew install git python jq gnupg`. Other systems:
[Prerequisites](#prerequisites).

1. Download the latest signed release, verify it and install the runtime. The
   command looks up GitHub's latest stable release:

   ```bash
   set -eu
   V=$(python3 -c 'import json, urllib.request; print(json.load(urllib.request.urlopen("https://api.github.com/repos/coreyfloyd/hippocampus/releases/latest", timeout=10))["tag_name"].removeprefix("v"))')
   mkdir -p ~/Downloads/hippocampus-$V && cd ~/Downloads/hippocampus-$V
   base=https://github.com/coreyfloyd/hippocampus/releases/download/v$V
   for f in hippocampus-$V.tar.gz hippocampus-$V.tar.gz.sha256 \
            hippocampus-$V.tar.gz.asc hippocampus-release.asc \
            install-release.sh verify-release.sh; do
     curl -fLO "$base/$f"
   done
   bash install-release.sh hippocampus-$V.tar.gz hippocampus-release.asc \
     09674AFF392661238F4ACBD9F32B3A412CD5EFC5
   ```

   The last argument is the maintainer's signing fingerprint, also in
   [RELEASE_SIGNING_FINGERPRINT](RELEASE_SIGNING_FINGERPRINT). The install
   stops if the signature or checksum does not match.

2. Register each tool you use, then start a new session in it:

   ```bash
   python3 ~/.local/share/hippocampus/current/scripts/install-claude.py   # Claude Code
   python3 ~/.local/share/hippocampus/current/scripts/install-codex.py    # Codex
   ```

3. Run set-up in that session: `/hippocampus:hippocampus-set-up` in Claude
   Code, or `Use hippocampus-set-up` in Codex. It asks where your knowledge
   folder should live, shows every file it will write, and writes only after
   you approve. Then check the install:

   ```bash
   bash ~/.local/share/hippocampus/current/install.sh --verify
   ```

4. Use the session loop:

   | To | Claude Code | Codex |
   |---|---|---|
   | Save where this session stands | `/hippocampus:checkpoint` | `Use checkpoint` |
   | Resume in a new session | `/hippocampus:pickup` | `Use pickup` |
   | Wrap up a finished task | `/hippocampus:checklist` | `Use checklist` |

   Checkpoint and pickup work as soon as step 2 is done; the checklist's
   knowledge and lesson steps need set-up. Both tools read the same handoffs in
   `~/.local/state/hippocampus/handoffs/`, so a session saved in Claude Code can
   be picked up in Codex. The hooks also save the session before it compacts
   and restore it afterward.

Every skill is described in the [session guide](docs/session-guide.md) and the
[knowledge guide](docs/knowledge-guide.md). The rest of this page covers each
install route in detail.

## Combined package with session hooks

First install the versioned package with `install-release.sh` (signed release)
or `bash install.sh` (an intentionally selected checkout). Then run the helpers
from the installed runtime for each tool you use:

```bash
python3 ~/.local/share/hippocampus/current/scripts/install-claude.py
python3 ~/.local/share/hippocampus/current/scripts/install-codex.py
```

The Claude helper is the supported Claude Code installation command for both
routes. It invokes the native plugin CLI and removes installer-owned old skill
links in that transaction.
Foreign links survive; a CLI failure restores the links, plugin directory and
settings. Running Claude Code sessions write into `~/.claude/plugins`, so the
helper never deletes that directory: it copies back only what is missing or
changed, and removes only new `hippocampus` entries. If the restore cannot
finish, the helper keeps the backup under the Claude configuration folder and
prints its path; the next run refuses until that backup is resolved. The Codex
helper does the same under its own home.
The helper registers an installed release through the stable `current` path, so
an upgrade only runs the helper again; the plugin keeps its options and data.
An install registered from an earlier release folder moves to `current` the same
way. A `hippocampus` marketplace from outside the runtime root, such as a
development checkout, stops the Claude helper before it changes anything. Run
`claude plugin marketplace remove hippocampus`, which also uninstalls the plugin
and can delete its saved options and data, then run the helper again.
The Codex installer links all skills, records ownership, and verifies hook trust
with `codex app-server` `hooks/list`; failed verification restores the prior install.
Both installers refuse while the old standalone package remains installed in
either tool, identifying the runtime or registration and what to uninstall.
Detection does not move or delete that package or its data.
Uninstall with the same helper's `--uninstall` flag. Shared handoffs and user
profiles survive removal. See [session installation](docs/session-installation.md)
for prerequisites, the signed-release verification commands, and installed paths.

`install.sh` is the package installer that `install-release.sh` runs. It writes the
versioned package under `~/.local/share/hippocampus/` and links every skill by
its plain name into the Claude and Codex skill folders. It registers no hooks
and does not give Claude Code the `/hippocampus:` names. After it, run the
helper for each tool you use: `install-claude.py` replaces the plain Claude
links with the namespaced plugin, and `install-codex.py` adopts the package and
registers its hooks without replacing the versioned `current` symlink.

## Prerequisites

`install.sh` requires `bash`, `python3`, and `tar` on `PATH`; it refuses to run
without `python3` rather than leaving a partial install behind. The runtime
needs Python 3.9 or newer and `git`; set-up's rules step needs Python 3.11 or
newer. The Claude Code checklist reminder needs `jq`. The signed-release route
(`scripts/install-release.sh`) additionally requires `gpg` and `shasum`, and
the quick start downloads with `curl`.
GnuPG verifies that the checksum file was signed by the expected maintainer
before `shasum` checks the archive and the installer extracts it.

macOS includes `bash`, `curl`, `tar`, and `shasum`. With Homebrew, install the
remaining prerequisites for the route you choose:

```bash
brew install git python jq          # checkout
brew install git python jq gnupg    # signed release
```

On Debian or Ubuntu:

```bash
sudo apt-get update
sudo apt-get install bash git python3 jq tar                                 # checkout
sudo apt-get install bash git python3 jq tar curl gnupg libdigest-sha-perl # signed release
```

On Fedora:

```bash
sudo dnf install bash git python3 jq tar                              # checkout
sudo dnf install bash git python3 jq tar curl gnupg2 perl-Digest-SHA # signed release
```

On another Linux distribution, install packages that provide the commands
required by the route you choose.

## Installed package

A successful installation creates immutable per-version package storage, one
stable pointer to the active version, and skill links for both Claude and
Codex:

```text
~/.local/share/hippocampus/
├── releases/
│   └── <version>/
│       ├── skills/
│       ├── contracts/
│       ├── profiles/
│       ├── scripts/
│       ├── hooks/
│       ├── .claude-plugin/
│       ├── install.sh
│       └── manifest
└── current -> releases/<version>

$HOME/.claude/skills/<skill> -> $HOME/.local/share/hippocampus/current/skills/<skill>
$HOME/.codex/skills/<skill>  -> $HOME/.local/share/hippocampus/current/skills/<skill>
```

The plain Claude links last only until `install-claude.py` runs; it removes
them in the same transaction that installs the `hippocampus` plugin, so each
skill is found once, as `/hippocampus:<skill>`.

The Codex root defaults to `$HOME/.codex` and can be changed with `CODEX_HOME`.

Upgrades activate all package skills together by moving `current`. Older valid
release directories may remain on disk. The installer refuses to overwrite a
foreign skill link, broken package link, tampered release, or same-version
release with different content.

Installation succeeds before a knowledge profile exists so that the
`hippocampus-set-up` skill is available to guide configuration. The package is
installed at that point, but it is not ready for workflows that read or write
the knowledge store. `bash install.sh --verify` remains the combined package
integrity and configuration-readiness check. Run the installed copy:

```bash
bash ~/.local/share/hippocampus/current/install.sh --verify
```

Verification checks the release manifest and profile, then each installed client.
Installing, verifying and each client's install helper also print one warning per
retired lesson setting still in place: `auto_apply_lessons` in the configuration
(replaced by `auto_apply` in the knowledge profile frontmatter) and a standalone
lesson routing file (replaced by its `## Lesson routing` section). Run
`hippocampus-set-up` to move them; while one remains, the install's last line asks for that
instead of reporting the package configured. The warning does not change the exit status.
Claude can have plain skill links or an enabled, registered `hippocampus@hippocampus`
plugin whose `readFromFolder` resolves to the current release and whose
`version` matches that release's `VERSION`. Claude copies directory plugins into
its cache; that cache path alone does not identify the active release. For older
CLI registrations without `readFromFolder`, `installPath` must resolve directly
to the current release. The plugin's effective
`enabled` state is true in `claude plugin list --json`. Verification runs this
read-only CLI command in the directory where you invoke the check, using the
configured Claude directory. Claude resolves its user, project, local and
managed settings; project/local registrations must also belong to that
directory. Run verification from the project directory whose settings you
intend to check. A missing enablement entry or explicit `false` does not count
as an active plugin unless a higher-precedence setting enables it. Disabled
plugins fall back to the plain Claude-link check or an installed Codex client;
verification fails when no client remains. The Claude CLI must be on `PATH`
when checking a registered plugin. Codex uses plain
skill links. Without a Claude plugin, any plain Claude package skill requires
the complete set. Codex requires the complete set whenever any skill link or
ownership receipt is present. A valid Claude plugin leaves foreign plain skills
independent of this verification. A plugin with the wrong
root, a missing or retargeted link, a tampered manifest, or no installed clients
fails verification. Claude-only and Codex-only layouts are supported; the
bootstrap itself creates plain links for both clients.

## Install from this checkout

A source checkout may contain changes beyond the latest signed release. Use the verified signed-release route for normal live upgrades. An agent must obtain explicit authorization before activating a development checkout in the user's live skill directories; candidate tests use temporary homes. If intentionally installing the development checkout:

```bash
bash install.sh
python3 ~/.local/share/hippocampus/current/scripts/install-claude.py   # Claude Code
python3 ~/.local/share/hippocampus/current/scripts/install-codex.py    # Codex
```

Run only the helper for each tool you use. Then ask your agent to configure it
(`/hippocampus:hippocampus-set-up` in Claude Code):

```text
Use hippocampus-set-up to walk me through configuring Hippocampus.
```

The skill explains the storage model and workflow, inspects any existing
configuration, discusses the decisions that belong to you, and shows the exact
proposed changes before writing. After configuration, verify the result:

```bash
bash ~/.local/share/hippocampus/current/install.sh --verify
```

### Helper-only checkout installs

The Codex helper, when run directly from a checkout or extracted archive
without `bash install.sh` first, creates `current` as a directory rather than a symlink to `releases/<version>`.
That is why `install.sh --verify` reports "current pointer" on those installs;
it is not evidence of a bad knowledge profile. A Claude plugin installed
straight from that tree can also point outside the versioned runtime.

To adopt the supported route, uninstall with the original Codex helper's
`--uninstall` flag (preserving profiles and handoffs), install the new signed
release, and rerun the helpers from `current` as shown above. Reinstalling the
Claude plugin from `current` replaces its earlier registration. Do not manually
retarget a runtime that still has active registrations.

The fix also normalizes the release-root comparison when adopting a package
under a symlinked home directory (including macOS temporary-directory aliases).
Previously a valid versioned symlink there could be rejected as "existing
current pointer is not an installer release".

## Configure a knowledge root manually

The guided skill is recommended because a useful configuration includes local
policy and two meaningful follow-up routes, not just valid paths. It runs
`scripts/knowledge_setup.py`, which shows the exact plan and writes only an
approved one. To configure the same contract manually, replace the example path
with the root you want the skills to use:

```bash
HIPPOCAMPUS_KNOWLEDGE_ROOT=/absolute/path/to/knowledge
mkdir -p "$HIPPOCAMPUS_KNOWLEDGE_ROOT"/{raw,output,docs}
touch "$HIPPOCAMPUS_KNOWLEDGE_ROOT/docs/log.md"
touch "$HIPPOCAMPUS_KNOWLEDGE_ROOT/docs/DECISIONS.md"
mkdir -p "$HIPPOCAMPUS_KNOWLEDGE_ROOT/wiki"
touch "$HIPPOCAMPUS_KNOWLEDGE_ROOT/wiki/hot.md"

mkdir -p ~/.config/hippocampus
cp ~/.local/share/hippocampus/current/profiles/karpathy-wiki.example.md \
  ~/.config/hippocampus/profile.md
```

Edit `~/.config/hippocampus/profile.md` and set:

- `knowledge_root` to the existing absolute root;
- `operation_log_file` and `decision_log_file` to existing files relative to
  that root;
- `hot_file` to the session cache, an existing file relative to that root;
- `wiki_followup_destination` to the route for knowledge-base maintenance;
- `artifact_followup_destination` to the task route for source-derived actions,
  including meeting tasks and research follow-ups.

The wiki is part of the required knowledge setup. A released profile with
`wiki_enabled: false` still reads, and `wiki-compile`, its compatibility
commands and `wiki-audit` refuse to run for it; `hippocampus-set-up` reports its
knowledge setup incomplete and offers an upgrade that writes only after your
approval.

The follow-up destinations are intentionally independent. Replace the
instructional placeholders with routes another agent can actually follow. The
profile's free-form Markdown body can define local taxonomy, source-library
routing, output naming, log formats, and other policy for this knowledge root.
The profile is also the one home for lesson policy: the optional `auto_apply`
setting (off by default) and an optional `## Lesson routing` body section that
replaces the default lesson routing. `hippocampus-set-up` explains both and shows
each change before writing it.
The validated frontmatter schema is currently `profile_version: 4`.

## Install a published release

Published GitHub Releases under the current release contract include six matching assets: the versioned
archive, its SHA-256 file, a detached signature for that checksum file, the
maintainer public key, and the `install-release.sh` and `verify-release.sh`
scripts themselves. The scripts are published unmodified so that a release can
be installed and verified using only the published assets, without first
cloning the repository or extracting the unverified archive. Releases through
v0.5.0 predate this contract and carry only the first four assets; neither
script is published there. To install one of those releases, clone the
repository and run `bash scripts/install-release.sh` against the downloaded
assets.

Obtain the expected maintainer fingerprint from an independent,
maintainer-controlled channel before downloading the assets. Then verify and
install from local copies, with all six downloaded assets in the same
directory (`install-release.sh` looks for `verify-release.sh` beside it, and
`verify-release.sh` looks for the archive's `.sha256` and `.asc` files beside
the archive):

```bash
bash install-release.sh \
  hippocampus-<version>.tar.gz \
  hippocampus-release.asc \
  <maintainer-fingerprint>
```

The release installer imports the supplied key into a temporary keyring,
requires its fingerprint to match the independently obtained value, verifies
the detached signature and checksum, extracts the signed payload, and invokes
the package installer. Reinstalling identical content is safe; a same-version,
different-content collision fails.

After the bootstrap, register each tool you use from the persistent installed
release (the bootstrap's temporary extraction has already been removed):

```bash
python3 ~/.local/share/hippocampus/current/scripts/install-claude.py
python3 ~/.local/share/hippocampus/current/scripts/install-codex.py
```

Run `hippocampus-set-up` in your agent to configure the knowledge profile, then:

```bash
bash ~/.local/share/hippocampus/current/install.sh --verify
```

These commands apply to 0.13.2 and later. The published 0.13.0 bootstrap
lacks the marketplace metadata in its installed copy; for that older release,
verify the archive, extract it, and run its helpers from the extracted tree
instead. Its helper-only layout has the verification limitation
described above.

The current release-signing public key is
[`keys/hippocampus-release.asc`](keys/hippocampus-release.asc). Its
fingerprint is `09674AFF392661238F4ACBD9F32B3A412CD5EFC5`.

For published-release upgrades and migration boundaries, see
[MIGRATION.md](MIGRATION.md).

## Verify a checkout

Run the shell contract, installation, and signed-release round-trip suites,
then test the optional Apple Speech package:

```bash
python3 tests/test-profile-meetings.py
PYTHONDONTWRITEBYTECODE=1 python3 tests/test-rules-setup.py
PYTHONDONTWRITEBYTECODE=1 python3 tests/test-capture-absorb.py
bash tests/test-contracts.sh
bash tests/test-install.sh
bash tests/test-release.sh
(cd skills/transcribe/tools/apple-speech && swift test)
```

## Optional meeting inputs

`meeting-capture` shares the knowledge-capture disposition workflow. Profile version 4 accepts three independent optional inputs: `meeting_transcript_source` and `meeting_event_source` name providers or retrieval instructions; `meeting_note_path` is an optional default local path or HTTPS Google Docs document link. A local path may be fixed, absolute (including outside the knowledge root), or knowledge-root-relative; one `{date}` placeholder is optional. Use unquoted values or `disabled`. A note path or Google Doc link supplied for a particular meeting overrides the default, so no shared notes directory is required. Existing published version-4 profiles need no migration; the unreleased `meeting_daily_note_path` field is renamed to `meeting_note_path`. Absent transcript fields use supplied/available sources; absent event fields skip event lookup; absent note fields still allow explicitly supplied notes. These settings select sources; they do not install connectors or guarantee access. Notes and calendar events are read-only context.

Transcript filing destinations are resolved separately from the three inputs.
Set intake and retained-source paths in local knowledge-root policy, or override
them in the profile's free-form policy body. For example, stage new transcripts
in `raw/inbox/` and file completed captures in `raw/archive/meetings/`.
No new frontmatter fields or profile migration are required. Installing an
upgrade does not relocate existing files; a capture or explicitly authorized
filing pass performs the move and source-link repair.


## Meeting records, retention and writing

Optional `meeting_record_folder` defaults to `meetings/` within the knowledge
root; it may name a not-yet-created relative folder but cannot escape via a symlink.
Optional `meeting_record_template` defaults to the packaged
`skills/meeting-capture/assets/meeting.md`. Choose an existing nonempty Markdown
file relative to the knowledge root or by explicit absolute path. Supported
placeholders are `{{title}}`, `{{date}}`, `{{record_id}}`, `{{sources}}`,
`{{coverage}}` and `{{event_url}}`; custom headings need not match the example.
An unknown placeholder or unreadable selected template fails clearly. Profile
validation never creates a meeting folder or record. A per-capture override does
not alter the profile or copy over a custom template.

New meeting records use a date plus a meaningful meeting title, person or
subject (for example, `2026-10-09-public-contract-review.md`). Provider names
and kind suffixes such as `-transcript` belong in source provenance metadata,
not automatic title decoration. Retained transcripts use a meaningful subject;
a transcript and its record may share a filename in different folders.
Identity lookup reuses existing records and preserves user edits and paths,
even when a title changes on retry. Different meetings with the same title get
a stable identity suffix; filing refuses to overwrite different source content.

The profile body can name transcript intake/archive folders within raw, separate
from the meeting-record folder. All approved routes must be terminal before
transcript retention filing; verify repaired references and preserve primary
source metadata. The generated meeting record stays in place. Completed research
reports retain their output-to-raw/derived transition and compilation exclusion.

Writing policy may supply ideas/drafts/published search locations, a writable
destination, local workflow, templates, scoring and privacy rules. With none
configured, candidates stay in their meeting/research records. Setup does not
invent an ideas directory or create tasks, drafts, backfills or publications.
The helper is installed inside `skills/absorb/scripts/`; no persistent service or
separate skills platform is required. Local adapters own destination confirmations,
external permissions, deduplication and read-back.
