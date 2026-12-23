# Release candidate: 0.21.0

## Scope

Prepare the next minor package for Claude Code and Codex from the complete range since v0.20.0. This is preparation, not publication or an announcement of the Public launch milestone.

## Included

- Durable checkpoints enforce dated keeps, overdue items and the carry limit. Waits on a person and acknowledged delivered asks are exempt from overdue judgment ([PR 626](https://github.com/coreyfloyd/hippocampus/pull/626), [PR 635](https://github.com/coreyfloyd/hippocampus/pull/635)). Failure reports identify overdue items ([PR 628](https://github.com/coreyfloyd/hippocampus/pull/628)). An acknowledged delivered ask is recorded even when a later filing row fails ([PR 645](https://github.com/coreyfloyd/hippocampus/pull/645)).
- Answered asks settle waiting items. Terminal values settle carried items with receipts, including hidden spilled copies in sweep and catch-up; open items remain carried ([PR 586](https://github.com/coreyfloyd/hippocampus/pull/586), [PR 622](https://github.com/coreyfloyd/hippocampus/pull/622), [PR 627](https://github.com/coreyfloyd/hippocampus/pull/627), [PR 639](https://github.com/coreyfloyd/hippocampus/pull/639)). An unfinished act sweep reports incomplete ([PR 642](https://github.com/coreyfloyd/hippocampus/pull/642)).
- A profile browser route supports signed-in page reads ([PR 608](https://github.com/coreyfloyd/hippocampus/pull/608)). Record and wrap receipts, rules guard, absorb source closure, installation checks, test isolation and documentation were repaired; decision records and process maps were updated.

## Migration

Durable checkpoint callers must supply a nonempty reason and `due` calendar date on each no-rule pending keep row. The due date must be at most seven days after the item was first kept; keeping it again does not reset that first date. A wait on a person with exactly one ask or thread anchor still needs a due date but is outside that window and never overdue. An acknowledged delivered ask is also exempt from overdue judgment. See the [durable checkpoint contract](INTERFACE.md#durable-checkpoint-and-file-4h).

Handle exit 1 when any carried item is overdue, the carry size including spilled items exceeds the configured limit, or the limit or mode cannot be read. An item first kept more than seven days ago remains overdue until filed or dropped, unless it has a delivered ask or qualifies as a wait on a person. A due date equal to the pass's UTC date is on time. The handoff is still written and filing receipts are preserved. Check the report's `overdue`, `carry_size` and `errors` rather than assuming a written handoff means a successful pass. `carry_limit: false` disables the size limit.

For waits on a person, read the exact ask or thread sources through the configured `record_read` command and pass its `waiting_status` response to checkpoint. Preserve each item's identity and anchor; an answer settles the wait, not any resulting work. See [waiting-source reads](INTERFACE.md#waiting-source-reads). Scheduled act-sweep callers must also run `sweep.py verify-complete` on the journal to verify completion; a report path alone does not establish it.

## Compatibility and operational boundaries

Claude Code and Codex share these checkpoint rules. Ordinary checkpoint preservation remains separate from durable filing. This change prepares metadata and documentation only; signing, tagging, publication, installation and approval messages are outside its scope. The release owner verifies full CI and freezes the unsigned candidate from the clean merged commit.

## Publication verification

Not published. No release tag, signed assets or publication verification is claimed by this candidate.

## Release notes

Hippocampus 0.21.0 adds dated keep judgments and carry-limit enforcement to durable checkpoints for Claude Code and Codex. Callers must supply a reason and due date for each no-rule pending keep, within seven days of the first keep except for waits on a person. Durable passes return failure for overdue items, an exceeded carry limit or unreadable limit settings while preserving the handoff and filing receipts. Acknowledged delivered asks and qualifying waits on a person are not overdue.

Answered asks settle waiting items; terminal values close carried items with receipts, including hidden spilled copies. Incomplete act sweeps are reported. A profile browser route supports signed-in page reads. This release also repairs record and wrap receipts, rules guard, absorb closure, installation checks and test isolation. This preparation does not announce the Public launch.
