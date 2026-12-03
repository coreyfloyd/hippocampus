# Release candidate: 0.16.7

## Scope

Package the one change merged since 0.16.6: settling inherited items when a session resumes, with a carry-limit warning as backstop ([hippocampus#303](https://github.com/coreyfloyd/hippocampus/issues/303), from the investigation of [hippocampus#302](https://github.com/coreyfloyd/hippocampus/issues/302), through [PR340](https://github.com/coreyfloyd/hippocampus/pull/340)). This preparation changes package version metadata, this release record and one README sentence.

This is a patch release. It does not announce the Public launch milestone.

## Included

- A new setting, `pickup.filing`, default off and independent of the sweep's mode. When it is on, pickup still leaves out inherited items that are settled or recorded, and reports the rest in `inherited_to_file` with their count. The pickup skill, in Claude Code and Codex, then runs the existing durable checkpoint right after the briefing, with filing rows for the items the agent judges.
- `checkpoint --durable` files only items that have a filing row and names the rest in `carried_without_row`. An item without a row, or one that fails to file, stays carried once, unchanged, so a large backlog drains over several pickups and nothing is dropped. With filing on but a missing prerequisite (no valid checklist user profile, no record writes, or no ask owner for ask-bound rows), pickup prints one line naming it and carries everything.
- A carry-limit warning (`carry_limit`, default 300, `false` for off). Checkpoint prints the carry size, own and inherited, when a written handoff carries more open loops than the limit; pickup adds a briefing line with the inherited count and the number of earlier sessions; lint reports one warning and still exits 0. Settled items do not count. The warning reports only; it never drops, files or refuses anything.

## Migration

None. Nothing about filing changes until a deployment turns `pickup.filing` on in its own configuration; with it off, pickup writes the same ledger rows and handoff as 0.16.6. The only new output without it is the carry-limit line, printed when a handoff carries more than 300 unsettled items.

## Compatibility and operational boundaries

Claude Code and Codex use the same code and pickup instructions. Handoff, ledger and profile formats are unchanged; the configuration gains two optional keys, `pickup` and `carry_limit`. There is no second filing path: pickup filing uses the durable checkpoint's record writes, ask binding and settlement. A failing filing pass never blocks pickup or a stop: pickup has already exited 0, and the durable checkpoint writes its handoff and exits 1 with the unfiled items kept.

## Verification and publication state

The change passed CI on Ubuntu and macOS at its exact head before merge. The runbook checks were run against the preparation commit in an isolated home; results are in the release-session evidence.

Not yet signed, tagged or published. The release operation records the exact commit, the immutable unsigned asset digests and the maintainer's SIGN before publication.

## Release-note draft

Hippocampus 0.16.7 lets a resumed session settle the open items it inherited. Turn on `pickup.filing` and pickup lists the inherited items still unsettled; the agent files the ones it judges through a durable checkpoint right after the briefing, and the rest stay carried for a later pickup, so a long resumed chain stops growing without losing anything. Filing is off by default, and with it off pickup behaves as in 0.16.6.

Checkpoint, pickup and lint also report a handoff that carries more open loops than the carry limit (`carry_limit`, default 300). Claude Code and Codex share this behaviour. This patch changes no handoff, ledger or profile format and does not announce the Public launch.
