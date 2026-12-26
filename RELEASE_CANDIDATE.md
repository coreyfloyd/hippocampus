# Release candidate: 0.22.0

## Scope

Prepare the next minor package for Claude Code and Codex from the complete range since v0.21.0, plus the fix for [issue 660](https://github.com/coreyfloyd/hippocampus/issues/660). It is a minor version because decision capture behaves differently for callers. This is preparation, not publication or an announcement of the Public launch milestone.

## Included

- An idle session no longer gets repeat durable checkpoints after a compaction: the skill-load notice Claude Code writes after compaction no longer counts as activity inside a scheduled pass ([issue 660](https://github.com/coreyfloyd/hippocampus/issues/660)).
- A user's clearly stated decision files with its source as the approval, attended or unattended, without a confirmation ask. Attended replies list what was recorded, and pickup filing no longer needs an ask owner for inherited decisions ([PR 658](https://github.com/coreyfloyd/hippocampus/pull/658)).
- An untyped item keeps its delivered ask through pickup ([PR 654](https://github.com/coreyfloyd/hippocampus/pull/654)).
- A scoped sweep checks open copies in other directories before it settles an item. An unreadable handoff holds back settling hidden copies by their own values, in both the sweep and catch-up ([PR 651](https://github.com/coreyfloyd/hippocampus/pull/651), [PR 652](https://github.com/coreyfloyd/hippocampus/pull/652)).
- A failed durable pass names its unsuccessful filing rows ([PR 649](https://github.com/coreyfloyd/hippocampus/pull/649), [PR 653](https://github.com/coreyfloyd/hippocampus/pull/653)).
- Sweep work entries leave out the keep record, delivered ask and earlier writer ask ([PR 650](https://github.com/coreyfloyd/hippocampus/pull/650)).
- [Decision records](docs/decisions/index.md) 0028 to 0031: deterministic filing before compaction, avoiding unnecessary agent wakes, settling linked handoff items on ask answers, and advancing ready work during an outage.

## Migration

Callers of decision capture, the sweep and the durable checkpoint must adopt these changes.

- **Supply the user's words and their source.** A user decision item needs `user_statement` (the user's exact words) and `location` (a link or message reference to them). A paraphrase, relay or inference does not count. This includes decision items carried from 0.21.0, such as one waiting on an approve or decline ask. An item missing either field fails its filing row, which names the field, and stays carried; a durable pass then exits 1.
- **Stop asking for approval of a clear statement.** File it under R7 through the `decisions` record write. The filing pass sets `answer: "approve"` and sets `approval_source` to `location`, replacing any supplied value. A `decisions` record write adapter must accept the statement's source as the approval.
- **Do not rely on unattended mode to hold a user decision back.** A clear, sourced decision is written with or without the user. Filing no longer raises approve or decline asks, and reports no longer carry `ask_source: "unattended"`. For an unclear statement or a question, the agent files one R3 ask whose `ask_text` quotes it, says what is unclear and gives choices.
- **Expect a sweep to file a decision that has no record.** When a user decision judged R1 is not found in the decision records, the sweep routes it to the `decisions` record write instead of raising a "file the decision record" or "drop it" ask.
- **Send each sweep work entry's item unchanged.** It no longer holds `keep_record`, `delivered_ask` or `writer_ask`, in the item or in its prepared ask.
- **Do not treat a listed hidden copy as closed.** Under `terminal_closed`, a sweep in act mode and a catch-up `run` can leave a row `dry run` with a `reason` naming an unreadable handoff. Repair that handoff and run again; the sweep keeps the row's handoff until then.
- **Expect one more entry in a failed durable pass's `errors`.** It gives the number of unsuccessful filing rows and each row's item text and status. Update anything that counts or matches `errors` exactly.

See the [record step contract](skills/record/SKILL.md#decision-records) and the [interface document](INTERFACE.md).

**Upgrading from 0.20.0:** the 0.21.0 keep-row `due` date rule also applies. Each no-rule pending keep row in a durable checkpoint needs a nonempty reason and a `due` calendar date at most seven days after the item was first kept; keeping it again does not reset that first date. A wait on a person with exactly one ask or thread anchor still needs a date but is outside that window and never overdue, and an acknowledged delivered ask is exempt from overdue judgment. A durable pass exits 1 when a carried item is overdue. See the [durable checkpoint contract](INTERFACE.md#durable-checkpoint-and-file-4h) and the rest of the [0.21.0 migration notes](https://github.com/coreyfloyd/hippocampus/blob/v0.21.0/RELEASE_CANDIDATE.md#migration).

## Compatibility and operational boundaries

Claude Code and Codex share these changes. This change prepares metadata and documentation only; signing, tagging, publication, installation and approval messages are outside its scope. The release owner verifies full CI and freezes the unsigned candidate from the clean merged commit.

## Publication verification

[Hippocampus 0.22.0](https://github.com/coreyfloyd/hippocampus/releases/tag/v0.22.0) was published on 2026-12-26 after [main CI](https://github.com/coreyfloyd/hippocampus/actions/runs/51907786944) passed. The remote annotated tag `v0.22.0` resolves to `25e10e4c58af7eaf5cfd88b895f572f8c23b7748`.

All six assets were downloaded from the public release.

- `hippocampus-0.22.0.tar.gz`
- `hippocampus-0.22.0.tar.gz.sha256`
- `hippocampus-0.22.0.tar.gz.asc`
- `hippocampus-release.asc`
- `install-release.sh`
- `verify-release.sh`

The downloaded key and both scripts matched the tagged files byte for byte. The verifier accepted the checksum signature against the pinned fingerprint and verified the archive SHA-256 `53a7af95031df153e113153c5cd9f3ffa339b1e54bc8601c46af78e606941f91`. Installed-client checks are tracked separately.

## Release notes

Hippocampus 0.22.0 changes how decision capture behaves for Claude Code and Codex. A decision you state clearly now files with its source as the approval, whether or not you are present, without a confirmation ask. Callers must supply your exact words and their source on each user decision, including decisions carried from earlier versions; an item missing either stays carried and the pass names the missing field. A custom `decisions` record write adapter must accept the statement's source as the approval.

An idle session no longer gets repeat durable checkpoints after a compaction. An untyped item keeps its delivered ask through pickup. A scoped sweep checks open copies in other directories before it settles an item, and an unreadable handoff holds back settling hidden copies. A failed durable pass names its unsuccessful filing rows, and sweep work entries no longer include carry bookkeeping.

If you upgrade from 0.20.0, the 0.21.0 rule also applies: each no-rule pending keep row in a durable checkpoint needs a reason and a `due` date within seven days of the first keep, except for waits on a person. The [0.21.0 migration notes](https://github.com/coreyfloyd/hippocampus/blob/v0.21.0/RELEASE_CANDIDATE.md#migration) list the other caller requirements from that version.

This preparation does not announce the Public launch.
