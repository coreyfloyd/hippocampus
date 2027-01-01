# Release candidate: 0.23.0

## Scope

Prepare Claude Code and Codex metadata, documentation and two late fixes for the
complete `v0.22.1..main` range. This minor release adds optional owed-work asks and pickup
settlements, fixes sweep discovery and finished-handoff reporting, binds release
checksum verification to the requested archive, refreshes pickup candidates
without a subprocess per handoff, identifies the running tool despite inherited
session variables, and improves transcript acquisition and scheduled-prompt
recognition. It is separate from the Public launch milestone.

## Included

- Optional owed-work asks link work filed as a ticket comment or new ticket to an
  ask, settling it only after both receipts exist. Failed asks keep the item
  carried; retries reuse the record receipt. Ask links survive checkpoints,
  compaction and pickup. The user profile setting `owed_asks` remains off by
  default; repository profiles cannot enable it
  ([PR 700](https://github.com/coreyfloyd/hippocampus/pull/700)).
- Commitments reads can return settlements for matching handoff items, including
  spilled items. Pickup records those receipts and omits settled work from its
  briefing and inherited filing. A ticket-only receipt cannot settle owed work
  whose ask receipt is still missing. See the
  [binding contract](INTERFACE.md#commitments).
- Sweep discovery skips settled typed and untyped identities, including spilled
  items. Written typed copies still kept open prevent archival; settled lessons
  and knowledge with auto-apply enabled finish through their native apply step
  ([PR 719](https://github.com/coreyfloyd/hippocampus/pull/719)).
- Finished-handoff reporting removes settled items from the wrap's unfiled next
  action and record-read requests as well as inherited filing, and reports
  `Session finished.` when nothing remains
  ([PR 720](https://github.com/coreyfloyd/hippocampus/pull/720)).
- Claude skill loads are recognized by transcript metadata rather than their
  instruction wording, preserving the current pass's activity boundary
  ([PR 714](https://github.com/coreyfloyd/hippocampus/pull/714)).
- For video URLs needing separate text, transcribe tries human captions, automatic
  captions, a temporary NotebookLM notebook, then downloaded audio with on-device
  transcription. It advances on route failure and reports every error if none
  succeeds. Quick research permits that temporary notebook and retains no notebook
  after the attempt; research sources retains original media provenance
  ([PR 715](https://github.com/coreyfloyd/hippocampus/pull/715)).
- Test setup strips caller environment variables ending in `_TOKEN`, `_KEY`,
  `_SECRET` or `_PASSWORD` before tests copy their environment
  ([PR 717](https://github.com/coreyfloyd/hippocampus/pull/717)). This is test
  isolation, not a change to installed runtime credentials.
- Scheduled durable checkpoint prompts inside an opening `pasted_content`
  wrapper, with or without the optional relay prefix, no longer count as fresh
  activity in Claude Code or Codex. Consecutive scheduled passes preserve the
  prior activity boundary; subsequent real work still restores activity
  ([PR 726](https://github.com/coreyfloyd/hippocampus/pull/726)).

- The context guard records one warning per session when usage reaches 50% and
  rearms only below 50%. Controller-owned sessions receive the threshold
  warning and leave checkpoint and restart decisions to the controller. In
  ordinary sessions a self-started checkpoint begins one nonrenewable five-
  minute monotonic budget before preparation. Operations run in cancellable
  process groups. Failure or expiry stops the pass without a retry. Its saved
  receipt lists completed and incomplete steps and the stop reason. A changed
  or unavailable boot identity invalidates the deadline.
  ([PR 745](https://github.com/coreyfloyd/hippocampus/pull/745)).
- Keep-warm ignores its own scheduled skill-loader notices when checking for
  new activity. A real follow-up prompt still counts.
  ([PR 757](https://github.com/coreyfloyd/hippocampus/pull/757)).
- Pickup matches a waiting loop by its source namespace and identifier, even
  when the reference already carries its prefix. Settling the wait preserves
  its evidence and the work that follows.
  ([PR 740](https://github.com/coreyfloyd/hippocampus/pull/740)).
- Sweep journals retain the original offered batch and its judgment marks
  across retries, so pending items stay visible and an unfinished sweep reports
  failure.
  ([PR 744](https://github.com/coreyfloyd/hippocampus/pull/744)).
- When a lesson delivery retry hits a merge conflict, the error explains how to
  use lesson-pull-requests. The committed lesson remains available for
  delivery.
  ([PR 750](https://github.com/coreyfloyd/hippocampus/pull/750)).
- An unanswered user fact stays in the handoff with its question and choices. A
  persist receipt for other knowledge cannot settle that fact.
  ([PR 751](https://github.com/coreyfloyd/hippocampus/pull/751)).
- Saved-state checks verify that the configured push destination and branch
  contain the current commit before reporting that changes were pushed.
  ([PR 752](https://github.com/coreyfloyd/hippocampus/pull/752)).
- Checkpoint, pickup and sweep retries preserve locally verified original ask
  requests and confirmed writes. Per-item settlements keep unfinished work
  visible, and retrying a confirmed ticket does not consume new-ticket quota.
  Setup asks for consent before a commitments probe that can create asks.
  ([PR 759](https://github.com/coreyfloyd/hippocampus/pull/759)).
- `verify-release.sh` accepts only a one-line checksum file that names the
  archive being verified, and compares that archive's own hash. A checksum that
  names another file, or a file with more than one line, fails even when the
  named file matches. `install-release.sh` then extracts and runs nothing. An
  unmodified published release still verifies and installs
  ([PR 770](https://github.com/coreyfloyd/hippocampus/pull/770)).
- Pickup refreshes candidate text in process, reading settlements once, and only
  for this directory and its sibling worktrees. Candidates from elsewhere show
  their saved headline and next action, which can still name settled items. A
  null next action shows as empty instead of `record_helper_failed`. `--prune`
  and `--session` skip candidate discovery, so a `--session` report no longer
  lists unreadable handoffs under `skipped`
  ([PR 771](https://github.com/coreyfloyd/hippocampus/pull/771)).
- A Claude Code session that inherited another session's `CODEX_THREAD_ID` is no
  longer judged a factory session: before, its checklist and checkpoint commands
  were refused and session-keyed commands used the other session's id. One
  decision now names the running tool. `HIPPOCAMPUS_HARNESS` (`claude` or
  `codex`) outranks everything; when both tools' variables are present, the
  nearest `claude` or `codex` process above the command decides. See the
  [limit](#known-limits) and [interface](INTERFACE.md)
  ([PR 775](https://github.com/coreyfloyd/hippocampus/pull/775)).
- When session ownership is missing or invalid, the context guard still warns
  once per crossing of 50%, with no checkpoint or restart guidance, and says how
  to get full guidance
  ([PR 778](https://github.com/coreyfloyd/hippocampus/pull/778)).
- `install.sh` no longer fails with `tar: Write error` when the extracting `tar`
  finishes before the writing one. A failed copy on either side still stops the
  install ([PR 778](https://github.com/coreyfloyd/hippocampus/pull/778)).

## Migration

No required profile change from 0.22.1. Leave `owed_asks` absent or false to keep
existing filing behavior. No state migration command is required.

To opt in, set `owed_asks: true` in the user checklist profile and supply the ask
binding. R2 and R5 filing rows must then include boolean `owed`; progress notes and
finished work use false. An owed item without an ask receipt stays carried,
including when its record write succeeded. Durable checkpoint and catch-up asks
also require an agent owner from the item or binding. Review the complete
[owed-work contract](INTERFACE.md#owed-work-asks) before enabling it.

A commitments binding may now file asks and return `settlements`. Existing
responses without that array remain valid. Callers requiring a read without
writes must skip commitments with `--no-commitments`. Implementations returning
settlements must use the exact identity, disposition and destination schema in
the [interface](INTERFACE.md#commitments). A dropped row uses its destination as
the reason; unmatched identities change nothing.

Adapters that set `PICKUP_RECORD_HELPER`: candidate listing now imports that file
as a Python module and calls `settled_identities()` and
`drop_settled(report, store=store)`. A helper without both, or one that is not a
Python file ending `.py`, reports `record_helper_failed` on this directory's and
sibling worktrees' rows. The import has no 30-second timeout. A selected handoff still
runs the helper as a command.

Launchers should identify controller ownership explicitly for the context guard.
Missing or invalid ownership produces a diagnostic and a warning with no
checkpoint or restart guidance. To get full guidance in a session you run
yourself, set `HIPPOCAMPUS_CONTROLLER_OWNED=false` in the environment you start
Claude Code or Codex from.
See the [interface](INTERFACE.md) for the hook field and environment setting.

The transcript routes depend on available tools and sign-in. They do not install
those tools. Only the newly created temporary notebook is deleted, including on
failure; existing notebooks are preserved.

Upgrades from before 0.22.1 should also read the
[0.22.1 migration notes](https://github.com/coreyfloyd/hippocampus/blob/v0.22.1/RELEASE_CANDIDATE.md#migration),
including their corrections to the 0.22.0 notes.

## Known limits

- Switching between linked worktrees still writes a repository snapshot on each
  switch ([issue 674](https://github.com/coreyfloyd/hippocampus/issues/674)). Existing
  ledgers shrink only when `ledger-prune` is run.
- Sweeps started with a custom `CLAUDE_CONFIG_DIR` are not recovered automatically
  ([issue 695](https://github.com/coreyfloyd/hippocampus/issues/695)).
- A Claude Code session with an inherited `CODEX_THREAD_ID` still reads as Codex
  when its shell cannot list processes, or the listing takes more than two
  seconds. Setting `HIPPOCAMPUS_HARNESS=claude` names the tool. Sandboxed Claude
  Code sessions were not tested
  ([issue 774](https://github.com/coreyfloyd/hippocampus/issues/774)).

## Compatibility and operational boundaries

Claude Code and Codex share the filing, pickup, sweep and transcript workflow
contracts; the skill-load detection fix uses Claude's transcript fields.
`VERSION` supplies the Codex installation receipt version and the generated Claude
plugin version. This preparation changes metadata and documentation; PR 778 also
carries the context-warning and installer-copy fixes listed above.

Unsigned package preparation is checked in isolation. Its output is verification
evidence, not a frozen release candidate. The release owner freezes the clean
merged commit only after full pull-request CI passes and repeats the release
checks from [RELEASING.md](RELEASING.md). Signing, tagging, publication,
installation and announcements were outside that preparation. Publication
results are recorded below.

## Publication verification

[Hippocampus 0.23.0](https://github.com/coreyfloyd/hippocampus/releases/tag/v0.23.0)
was published on December 31, 2026 (Mountain time), neither a draft nor a
prerelease, after [main CI](https://github.com/coreyfloyd/hippocampus/actions/runs/53050103396)
passed. The remote annotated tag `v0.23.0` resolves to
`2b6726c4cd0163ffcb1e15264c2518ec27004adc`.

All six assets were downloaded from the public release.

- `hippocampus-0.23.0.tar.gz`
- `hippocampus-0.23.0.tar.gz.sha256`
- `hippocampus-0.23.0.tar.gz.asc`
- `hippocampus-release.asc`
- `install-release.sh`
- `verify-release.sh`

The public key and both scripts matched the tagged files byte for byte. The
verifier accepted the checksum signature against the pinned fingerprint and
verified the archive SHA-256
`3bd99d75576172dc6d88cb780797e8fad23658328594cd6cd59c1bf3812d52d8`. The
archive has 535 entries, all under `hippocampus/`.

The release is installed on five machines. `install.sh --verify` and
`install.sh --verify-runtime` exit 0 on each.

## Release notes

Hippocampus 0.23.0 adds optional owed-work asks for Claude Code and Codex, skips
settled items during sweeps, and corrects finished-handoff reporting.

With `owed_asks` enabled in your user checklist profile, work filed as a ticket
comment or new ticket also becomes an ask. Both receipts are required before the
item stops being carried, and pickup preserves ask links. The setting remains off
by default. To enable it, configure an ask binding and label R2/R5 filing rows
with boolean `owed`; durable checkpoint and catch-up also require an agent owner.

Commitments bindings can return settlements for work filed, dropped or done.
Responses without settlements still work. A commitments read may now file asks;
use `--no-commitments` when writes must be excluded. See the
[binding and migration details](https://github.com/coreyfloyd/hippocampus/blob/v0.23.0/RELEASE_CANDIDATE.md#migration).

Video transcript acquisition now falls back through captions, temporary
NotebookLM indexing and local transcription. Temporary notebooks are removed
after the attempt. Test setup isolates caller credential variables. Claude skill
loads use transcript metadata to preserve activity boundaries.

Scheduled durable checkpoint prompts pasted inside an opening `pasted_content`
wrapper, optionally containing a relay prefix, no longer rearm activity in either
tool. Repeated scheduled passes preserve prior activity, while subsequent real
work restores it ([PR 726](https://github.com/coreyfloyd/hippocampus/pull/726)).
The context guard warns once per crossing of 50% context usage, including across
hook invocations. Controller-owned sessions receive only the threshold warning.
Sessions with no ownership set receive the warning alone; set
`HIPPOCAMPUS_CONTROLLER_OWNED=false` for checkpoint and restart guidance in a
session you run yourself ([PR 778](https://github.com/coreyfloyd/hippocampus/pull/778)).
In ordinary sessions a self-started checkpoint has one nonrenewable five-minute
monotonic budget. Operations run in cancellable groups. Failure, expiry or loss
of the original boot identity stops the pass without retry. The saved receipt
shows what finished, what remains and why the pass stopped.

The installer no longer fails intermittently with `tar: Write error` while
copying release files ([PR 778](https://github.com/coreyfloyd/hippocampus/pull/778)).

Keep-warm ignores its own loader notices on an idle wake. Pickup settles the
matching wait while retaining follow-up work. Sweep journals preserve pending
items across retries. Owed-work retries reuse confirmed writes and preserve the
original ask. Setup requests consent before a probe that can create asks.

Release verification refuses a checksum file that has more than one line or names
a file other than the archive being verified, and installation then extracts and
runs nothing. Pickup refreshes candidates without starting a process per handoff;
candidates outside the current repository show their saved text. Adapters with a
custom record helper should read the
[migration note](https://github.com/coreyfloyd/hippocampus/blob/v0.23.0/RELEASE_CANDIDATE.md#migration).

A Claude Code session started from a shell that carried a Codex thread id can
again run checklist and checkpoint commands under its own session id, within the
[process-listing limit](https://github.com/coreyfloyd/hippocampus/blob/v0.23.0/RELEASE_CANDIDATE.md#known-limits).

Unanswered user facts stay open until answered. Saved-state checks verify the
configured push destination, and a lesson delivery conflict explains how to
use a pull request.

Linked-worktree snapshot growth, custom-configuration sweep recovery and
running-tool detection retain their
[known limits](https://github.com/coreyfloyd/hippocampus/blob/v0.23.0/RELEASE_CANDIDATE.md#known-limits).
This preparation does not announce the Public launch.
