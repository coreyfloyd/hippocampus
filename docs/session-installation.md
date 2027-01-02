# Installation and configuration

hippocampus supports Claude Code and Codex on macOS and Linux. Run both tools
inside the same Linux environment when using WSL; native Windows is not a
supported shell environment. Nothing needs configuring to use shared handoffs.
Profiles separately connect the checklist to your record and persistence policy.

## Prerequisites

The runtime requires Python 3.9 or newer (standard library only; rules set-up in `scripts/rules_setup.py` needs 3.11 or newer for `tomllib`), Bash 3.2 or
newer, and `git`. The Claude Code checklist reminder also requires `jq`.
Install your chosen agent CLI separately: Claude Code with plugin support, or
Codex CLI 0.160.0 or newer with command hooks and `app-server` hook discovery.
The Codex contract uses captured 0.160.0 payloads; installation verifies trusted
hooks against your installed binary.

Cloning a checkout uses `git`. Downloaded signed releases additionally need
`gpg`, `gpgconf`, `shasum`, and `tar`. The commands below install runtime and
route prerequisites; they do not install or authenticate an agent CLI.

macOS includes Bash, `tar`, and `shasum`. With Homebrew:

```bash
brew install git python jq                # checkout route, either tool
brew install git python jq gnupg          # signed-release route, either tool
```

Debian or Ubuntu:

```bash
sudo apt-get update
sudo apt-get install bash git python3 jq                        # checkout route
sudo apt-get install bash git python3 jq tar gnupg libdigest-sha-perl # signed release
```

Fedora:

```bash
sudo dnf install bash git python3 jq                     # checkout route
sudo dnf install bash git python3 jq tar gnupg2 perl-Digest-SHA # signed release
```

For another Linux distribution, install packages providing the same commands.

## Installed layout

### Claude Code

This repository is its own plugin marketplace. Claude Code places a versioned
copy in its plugin cache, normally beneath `~/.claude/plugins/cache/hippocampus/`.
For a local marketplace install, the CLI may read directly from the source
folder (`Read from` in `claude plugin list`); keep that folder available.
The active package contains `skills/<skill>/SKILL.md`, `scripts/`, `hooks/`, and
`hooks/hooks.json`. Claude Code discovers every packaged skill from `skills/` and
registers the six handlers declared in `hooks/hooks.json`, resolving their
commands relative to `CLAUDE_PLUGIN_ROOT`. The commands are namespaced
`/hippocampus:<skill>`; no separate copy in `~/.claude/skills` is required.

### Codex

The installer copies the runtime to `~/.local/share/hippocampus/current` rather
than depending on the download. Codex registrations live in:

```text
${CODEX_HOME:-~/.codex}/
├── skills/<skill>            # links into ~/.local/share/hippocampus/current/skills/
├── hooks.json                # six hippocampus handlers plus the actor guard
├── config.toml               # persisted hook trust; other settings retained
└── hippocampus-install.json   # ownership of registrations and trust entries
```

Existing hooks and settings are retained. Existing release-installer links can
be adopted; ownership of each skill link is recorded alongside hooks and trust.
Uninstall preserves any link the user has subsequently replaced, and restores
the old release pointer when Claude still uses that installer layout. A skill owned by another installer
causes refusal before writes. Installation checks all seven handlers through
`codex app-server` (`hooks/list`); failed trust verification restores the previous
installation. Repeating the install command updates the runtime and owned links.
`--codex-home PATH` selects another home; `--codex PATH` selects the binary used
for verification. Restart the Codex session after installing.

### Rules guard

Set-up, not the installer, registers the rules guard (`hooks/rules-guard.sh`): a
PreToolUse hook that refuses an edit to a rules file the composer generated and
names its source. In a rules file you own that holds a composed block, it refuses
only an edit that changes the block (the text between the composer's block
markers, which the next compose replaces) and names the block's sources; edits
elsewhere in the file pass. For Codex that includes deleting the file, moving it
away, and moving another file onto it unless the result keeps the block. It joins the rules plan for each installed tool, with the exact
resulting file in the preview, and is written only on approval:

```text
~/.claude/settings.json       # PreToolUse on Edit|Write|MultiEdit|NotebookEdit
${CODEX_HOME:-~/.codex}/
├── hooks.json                # PreToolUse on apply_patch
└── config.toml               # its trust hash
```

Re-running set-up finds it and proposes nothing. A plan row's `rules_guard: off`
leaves it out. It points at `~/.local/share/hippocampus/current` when that exists,
otherwise at the package set-up ran from.

Codex runs a new hook only once its hash is trusted. Set-up writes that trust
hash only on its own yes: it shows the user the exact hook command from the plan's
`rules guard trust` row, asks whether to trust it, and passes
`--approve-codex-hook-trust` to `apply` only on an explicit yes. Without that
yes, set-up writes the hook but no trust, and Codex asks the user to review it in
`/hooks`; re-running set-up offers the trust again. Only the exact command
`bash <package>/hooks/rules-guard.sh` counts as the guard, so a user's own hook
that merely names the script is never treated as installed or removed.

Uninstalling either tool removes the guard entry set-up wrote, and for Codex its
trust hash; other hooks stay. A guard whose package is gone exits 0 and blocks
nothing.

Known limit: the guard sees only file-edit tools. A shell command that writes a
composed file (`sed -i`, a redirect) is not refused.

## Install from a checkout

Start in a clean checkout's root. To obtain one:

```bash
git clone https://github.com/coreyfloyd/hippocampus.git
cd hippocampus
```

Install the versioned runtime from that checkout, then run the helper for each
tool you use from the runtime, so `install.sh --verify` can check the result:

```bash
bash install.sh
python3 ~/.local/share/hippocampus/current/scripts/install-claude.py   # Claude Code
python3 ~/.local/share/hippocampus/current/scripts/install-codex.py    # Codex
```

The Claude helper wraps the native plugin CLI from either tree. It removes only
links owned by the released installer in the same transaction, preserves foreign
links, and restores links, plugin registry, and settings if the CLI fails. Use
this helper for every Claude Code install, including upgrading an existing
`install.sh` installation; invoking the native plugin command directly does not
perform that cutover. `--claude PATH` selects the executable. Concurrent helper
invocations are refused while a cutover holds the lock.
Installed from a release, the helper also records Claude Code trust for that
release's `skills` folder (`projects.<path>.hasTrustDialogAccepted` in
`.claude.json`, which lives in `CLAUDE_CONFIG_DIR` when that is set and in your
home folder otherwise). Claude Code checks trust on the resolved
`releases/<version>/skills` path, so a session that adds the `current/skills`
folder would otherwise ask again after every upgrade. A malformed account file
is left unchanged with a warning.

Before installation, both helpers check both selected tool homes for the old
standalone package. If found, installation stops before writes and names the
runtime or registration to uninstall/remove. This check never migrates data or
uninstalls the old package. Hippocampus uninstall remains available.

Both routes register every packaged skill. The package itself requires no account
credentials; your agent CLI retains its own authentication requirements.

## Install a downloaded signed release

Download the matching assets into one directory: `hippocampus-0.1.1.tar.gz`,
`hippocampus-0.1.1.tar.gz.sha256`, `hippocampus-0.1.1.tar.gz.asc`,
`hippocampus-release.asc`, and `verify-release.sh`. The signature is over the
checksum file. Verify before extracting:

```bash
bash verify-release.sh hippocampus-0.1.1.tar.gz hippocampus-release.asc \
  09674AFF392661238F4ACBD9F32B3A412CD5EFC5
tar -xzf hippocampus-0.1.1.tar.gz
cd hippocampus
```

The published fingerprint is `09674AFF392661238F4ACBD9F32B3A412CD5EFC5`, also
in [RELEASE_SIGNING_FINGERPRINT](../RELEASE_SIGNING_FINGERPRINT). The verifier
requires a signature by that primary key and an archive matching the signed
checksum. Replace the version consistently when installing a later release.

Inside the verified extracted directory, run the Claude Code checkout install
command above or the Codex checkout install command above. Keep the extracted folder available for Claude Code’s local marketplace
route. The Codex installer copies its runtime, so a Codex-only installation
does not need the extracted folder afterward.

Use `python3 scripts/install-claude.py` for Claude Code from either tree.
The helper is the supported installation path; a bare native plugin command or
in-session marketplace action bypasses the required transaction.

An installed release registers through `~/.local/share/hippocampus/current`, so
upgrades need no marketplace change: install the new release, then run the helper
from `current`. A registration from an earlier release folder moves to `current`
and keeps the plugin's options and data. A marketplace from outside that runtime
root stops at a read-only check that names the source. Run
`claude plugin marketplace remove hippocampus`, which also uninstalls the plugin
and can delete its saved options and data, then run the helper again.

No release assets exist until the release is published; their exact route is
checked in the release's verification procedure in [RELEASING.md](../RELEASING.md).

## Shared configuration

Both tools read one JSON object from `$HIPPOCAMPUS_CONFIG`, otherwise
`${XDG_CONFIG_HOME:-~/.config}/hippocampus/config.json`. An absent file means
empty configuration. An unreadable file, non-object value, or wrongly typed
setting is an error, not an empty configuration.

These are every key in [INTERFACE.md section 2](../INTERFACE.md#2-configuration):

| Key | Type | Meaning |
|---|---|---|
| `handoff_dir` | string | Handoff storage directory; expands `~`. `HANDOFF_STATE_DIR` overrides it. |
| `checklist_state_dir` | string | Checklist marker directory; `CHECKLIST_STATE_DIR` overrides it. |
| `harness_enforcement_reference` | string | Optional slim-harness enforcement reference; require an absolute path or a `~/` path (expand `~` to the current user’s home). Ordinary relative paths are configuration errors, never relative to the working directory. If absent, report “no enforcement reference configured” and inspect hooks directly. |
| `pickup` | object | Only `filing` (`true` or `false`, default `false`): the pickup filing setting. When true, pickup lists inherited items to file through a durable checkpoint. |
| `carry_limit` | positive integer or `false` | Carry size above which checkpoint, pickup and lint report it; default 300, `false` turns it off. |
| `carry_limit_mode` | `report` or `spill` | Default `report`. `spill` leaves excess retained items unsettled in the ledger and bounds each written handoff; items the ledger cannot retain always stay written. |
| `prune_days` | positive integer | Transcript age in days for `stale_transcript` prune candidates; default 7, overridden by `PICKUP_PRUNE_DAYS`. |
| `unattended` | object | Optional unattended-mode adapter: `state_module`, `completion_command`, and `completed_by`, described in interface section 6. Absent by default. |
| `sweep` | object | Sweep settings ([sweep usage](sweep.md#configuration)), including `batch_size` (items one run offers for judgment; default 50) and `apply_limit` (items, lessons and knowledge together, one run applies; default 10). |
| `slim_checkouts` | object | Maps a repository (`owner/name`) to its checkout on this machine, for the unattended slim. A repository not named is reported and waits. |

Default shared storage sits outside both tools' data areas:

| What | Default | Override |
|---|---|---|
| Handoffs | `~/.local/state/hippocampus/handoffs/` | `HANDOFF_STATE_DIR`, then `handoff_dir` |
| Ledger | the parent of the handoff directory (`~/.local/state/hippocampus/`) | `HANDOFF_LEDGER_DIR` |
| Pre-compaction backups | `~/.local/state/hippocampus/compact-state/` | `HANDOFF_COMPACT_STATE_DIR` |
| Keep-warm state | `timed-checkpoints/` beside the handoff directory | `HANDOFF_TIMER_DIR` |
| Checklist state | `~/.local/state/hippocampus/checklist/` | `CHECKLIST_STATE_DIR`, then `checklist_state_dir` |

The ledger holds one `session-touched-paths.<session-id>.jsonl` file per session.
Pre-compaction backups hold raw hook input, not a complete transcript archive.
No cross-host synchronization is provided.

A minimal configuration retaining the default handoff location is:

```json
{
  "handoff_dir": "~/.local/state/hippocampus/handoffs/"
}
```

Create the configuration only if you want overrides; no file is needed for the
defaults. Avoid putting shared storage inside a tool's uninstall area.

### Knowledge lookup prompt reminder

The prompt-submit hook both tools install also carries an optional lookup prompt
reminder. It is off until set-up turns it on with your approval
(`knowledge_setup.py plan|apply --lookup-prompt-reminder on`), which writes
`Prompt reminder: on` in the knowledge profile's `## Knowledge lookup` section.
When on, a prompt that looks for something already recorded (where is, is there
already, did we already, find the note) gets a short reminder naming your session
cache path from the profile and the `knowledge-lookup` skill; other prompts get
nothing, and without a profile the hook adds nothing. Turn it off with
`--lookup-prompt-reminder off`.

### Checklist profiles

A profile is separate from the shared configuration. The user profile is
`$CHECKLIST_USER_PROFILE`, otherwise
`${XDG_CONFIG_HOME:-~/.config}/hippocampus/checklist-profile.md`. Repository profiles live
at `.claude/checklist-profile.md` and add steps. JSON or a Markdown
`checklist-profile` fence names per-kind record writes, binds the persist slot,
and adds steps around the spine. Optional `record_writes` entries name executable
commands for tickets, projects, documents, and scheduled_jobs. Each accepts a
lookup or write request and returns an identity-matched receipt; see the
[record skill](../skills/record/SKILL.md). The retired `bindings.record` is refused.
 See [the profile contract](../INTERFACE.md#6-checklist-engine-scriptslibchecklistpy)
and [glossary](glossary.md) for the full shape and allowed anchors.

Without a profile, no record writes are configured and `persist` is unbound; their
items go through the filing rules before wrap; unbound destinations warn and
retain their items. Knowledge and lessons always run the package’s
knowledge-capture and improve-harness, using the knowledge profile and its lesson routing. A user profile may
bind `"ask": {"command": "/ask-step"}` for user decisions and approvals. This
command is separate from the persist slot and never files asks as tickets. A profile
cannot remove a spine step. Only `own-worktree` may follow the handoff.

## Verify the installation

For Claude Code:

```bash
claude plugin list
```

Confirm `hippocampus@hippocampus` is enabled. Start a new interactive session in
the installed tool and request `Use pickup to list what I can resume here`.
Claude Code should expose `/hippocampus:pickup` and the other `/hippocampus:`
skills. An empty candidate list is valid when no prior handoff exists.

For Codex, the installer has already verified seven trusted handlers through
`hooks/list`. Start a new interactive Codex session and request `Use pickup to
list what I can resume here`. Confirm it finds the `pickup` skill. Then request
`Use checkpoint to write a handoff for this session now` and confirm it reports
a handoff path and lint result. With both tools installed, pickup in the other
tool should list that same handoff. A lint failure is reported and requires a
corrected handoff; the existence of a file alone does not prove validity.

From the package root, the handoff engine can also confirm storage resolution:

```bash
python3 scripts/lib/handoff.py state-dir
```

### Record-write activation check

Per-kind record writes in set-up and sweep ship in release 0.14.0 and later.
Install that release by the signed route in [INSTALLATION.md](../INSTALLATION.md),
run the install helper for each tool you use, then run these checks. The checks
are read-only: they install, configure and file nothing.

1. Package: `bash ~/.local/share/hippocampus/current/install.sh --verify`. It
   checks the release manifest and profile, but passes with a single installed
   client, so it is not evidence for the other tool.
2. Each tool: name the tools you use. The command exits 1 when a named tool has
   no enabled Claude plugin or skill links resolving to the current release.

   ```bash
   python3 -B - claude codex <<'PY'
   import json, os, subprocess, sys
   from pathlib import Path
   current = Path.home() / '.local/share/hippocampus/current'
   names = ('hippocampus-set-up', 'sweep')
   def linked(skills):
       return all((skills / n).is_symlink() and os.readlink(skills / n) == str(current / 'skills' / n) for n in names)
   def claude():
       root = Path(os.environ.get('CLAUDE_CONFIG_DIR', Path.home() / '.claude'))
       listed = subprocess.run(['claude', 'plugin', 'list', '--json'], capture_output=True, text=True, check=True).stdout
       for entry in json.loads(listed):
           folder = entry.get('readFromFolder') or entry.get('installPath')
           if entry.get('id') == 'hippocampus@hippocampus' and entry.get('enabled') is True and folder \
                   and Path(folder).resolve() == current.resolve():
               return True
       return linked(root / 'skills')
   def codex():
       return linked(Path(os.environ.get('CODEX_HOME', Path.home() / '.codex')) / 'skills')
   failed = [tool for tool in sys.argv[1:] if not {'claude': claude, 'codex': codex}[tool]()]
   for tool in sys.argv[1:]:
       print(tool, 'missing' if tool in failed else 'runs the current release')
   sys.exit(1 if failed else 0)
   PY
   ```

3. Set-up helper: `python3 -B ~/.local/share/hippocampus/current/skills/hippocampus-set-up/scripts/profile.py --help`
   lists `--record-writes`.
4. Checklist profile: `cat "${CHECKLIST_USER_PROFILE:-${XDG_CONFIG_HOME:-$HOME/.config}/hippocampus/checklist-profile.md}"`
   names `record_writes` and has no `bindings.record`; set-up, sweep and pickup
   refuse that retired binding.
5. Sweep: set `SWEEP_JOURNAL` to the absolute path of an existing act journal
   (`<run-id>.journal.json`) from a sweep that filed through a record write. Do
   not start a sweep or replay a filing write for this check. The command passes
   only when the journal has at least one completed record-write row and every such
   row kept its selected command with its receipt for undo; a journal with no such
   row fails instead of passing.

   ```bash
   python3 -B - ~/.local/share/hippocampus/current "${SWEEP_JOURNAL:?set the absolute act-journal path}" <<'PY'
   import json, sys
   sys.path.insert(0, sys.argv[1] + '/scripts/lib')
   from record_write import KINDS
   work = json.load(open(sys.argv[2]))['payload']['work']
   rows = [w for w in work if w.get('binding') in KINDS and w.get('receipt')]
   if not rows:
       sys.exit('no completed record-write row in this journal; use another act journal')
   missing = [w.get('write_id') for w in rows if not w.get('command')]
   if missing:
       sys.exit('record writes without their command: ' + ', '.join(map(str, missing)))
   print(len(rows), 'record-write rows keep their command with their receipt')
   PY
   ```

## Uninstall

Claude Code:

```bash
python3 scripts/install-claude.py --uninstall
```

Codex, from a checkout or extracted package:

```bash
python3 scripts/install-codex.py --uninstall
```

If only the installed Codex copy remains, use:

```bash
python3 "$HOME/.local/share/hippocampus/current/scripts/install-codex.py" --uninstall
```

Codex removes the runtime, owned skill links, handlers, trust entries, and install
manifest. Foreign hooks and settings survive. Claude Code removes the plugin
registration. Neither removal deletes shared handoffs, ledger, compaction backups,
checklist state, shared configuration, user profiles, or repository profiles.

## Test a checkout

The rules set-up checks need Python 3.11 or newer as the first `python3` on
`PATH`; confirm with `python3 --version`. On an older Python they stop with a
one-line message.

With pytest available:

```bash
python3 -m pip install pytest
python3 -m pytest -q tests
bash tests/test-pickup-wrapper.sh
bash tests/test-pickup-branch-scan.sh
```

Alternatively, if `uv` is installed, run the pytest command with an isolated
dependency environment:

```bash
uv run --with pytest python -m pytest -q tests
```

CLI-backed installation checks use isolated homes and skip if the corresponding
CLI is unavailable locally. When `CI` is set, a missing `codex` command fails
the Codex checks because CI is expected to install it. The architecture ancestor
check skips in extracted archives without git history. The fixtures are captured sessions with identifying values
replaced by neutral stand-ins; their provenance lives beside them.

CLI-independent Codex checks keep running without `codex`, using a queue-only
stub for test timers. Native installation checks still require the installed CLI.

The existing personal-reference check walks the shipped tree, including the new
documents. Its term list stays outside the repository. To run that check:

```bash
REFERENCE_CHECK_TERMS=/path/to/terms.txt python3 -m pytest -q tests/test_shipped_surface.py
python3 scripts/lib/reference_check.py --terms /path/to/terms.txt .
```

Terms are case-insensitive, one per line. Between letters or digits, a separator
(`-`, `_`, `.`, or space) matches any run of separators or none. Lines starting
with `#` are comments; use `\#` for a literal leading `#`. Exit zero is clean.


## Guided setup with the user present

After installation, invoke `/hippocampus:hippocampus-set-up` in Claude Code or `Use hippocampus-set-up` in
Codex. Setup is included among the nine installed skills. It is discovered by the
Claude Code plugin and linked by the Codex installer. Both tools use the same setup
procedure and user profile.

Setup configures the checklist profile and the separate ask binding.
It creates a user profile or extends your existing one, preserving notes,
sections, added steps and unchanged bindings. You can decline either slot or
leave ask unbound. Unbound slots carry unsaved items into the handoff.
Knowledge and lessons are native; their destinations follow the knowledge profile
and its lesson routing. Legacy knowledge/lessons binding blocks are refused with
their line numbers and instructions to delete those blocks manually. Setup does
not convert or remove them automatically.

Setup also asks which tool you track work in. The agent writes your own
record-read skill outside the installed package (read-only, except that its
`commitments` read may file asks if you want that), using tools you
already have. It runs that skill with a real request and shows the package
validator's verdict before binding it, then checks the written profile with
the profile composer. No particular work-tracking tool is required or supplied.
Missing access or invalid output leaves setup incomplete with an explanation.
You can decline the read skill without blocking setup: the record read stays
unbound and pickup works from handoffs alone.

Run setup while present to answer its questions. Unattended setup stops without
writes. Setup changes neither shared configuration nor repository profiles.
The user profile and user-owned read skill remain yours when hippocampus is
updated or uninstalled.

To try setup without touching your real profile, set `XDG_CONFIG_HOME` to an
empty folder, unset `CHECKLIST_USER_PROFILE`, and start Claude Code with
`--setting-sources project --plugin-dir <checkout>`. Keep your own `HOME`: a
fresh one on macOS cannot store the Claude Code login.

Sweep recovery uses the same installed `scripts/lib/sweep.py` and sweep skill
for both tools. Supervisor proof is optional evidence on the existing
`--open-sessions` interface, documented in [Sweep](sweep.md); it requires no
new setting, registration or scheduled job.

The installed shared `scripts/lib/handoff.py activity` command exposes read-only
session activity in Claude Code and Codex without new settings or registration.
See the [activity interface](../INTERFACE.md#read-only-session-activity) for flags,
results and unknown-evidence diagnostics. Existing due queries remain available.
