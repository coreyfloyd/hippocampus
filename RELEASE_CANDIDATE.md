# Release candidate: 0.23.0

## Scope

Prepare Claude Code and Codex metadata and documentation for the complete
`v0.22.1..main` range. This minor release adds optional owed-work asks and pickup
settlements, fixes sweep discovery and finished-handoff reporting, and improves
transcript acquisition and scheduled-prompt recognition. It is separate from the
Public launch milestone.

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

## Compatibility and operational boundaries

Claude Code and Codex share the filing, pickup, sweep and transcript workflow
contracts; the skill-load detection fix uses Claude's transcript fields.
`VERSION` supplies the Codex installation receipt version and the generated Claude
plugin version. This preparation changes only metadata and documentation.

Unsigned package preparation is checked in isolation. Its output is verification
evidence, not a frozen release candidate. The release owner freezes the clean
merged commit only after full pull-request CI passes and repeats the release
checks from [RELEASING.md](RELEASING.md). Signing, tagging, publication,
installation and announcements are outside this ticket. No SIGN approval or
public asset verification is claimed here.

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
[binding and migration details](#migration).

Video transcript acquisition now falls back through captions, temporary
NotebookLM indexing and local transcription. Temporary notebooks are removed
after the attempt. Test setup isolates caller credential variables. Claude skill
loads use transcript metadata to preserve activity boundaries.

Scheduled durable checkpoint prompts pasted inside an opening `pasted_content`
wrapper, optionally containing a relay prefix, no longer rearm activity in either
tool. Repeated scheduled passes preserve prior activity, while subsequent real
work restores it ([PR 726](https://github.com/coreyfloyd/hippocampus/pull/726)).
Linked-worktree snapshot growth and custom-configuration sweep recovery retain
the limits listed [above](#known-limits). This preparation does not announce the
Public launch.
