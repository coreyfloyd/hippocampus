# Release candidate: 0.22.1

## Scope

Prepare a patch package for Claude Code and Codex from the complete range since v0.22.0. It is a patch version: callers have nothing to change. It fixes session ledger growth and two nightly sweep problems, and adds two maintenance commands. This patch is separate from the Public launch milestone.

## Included

- The session ledger no longer repeats a repository snapshot: the tool hook appends one only when HEAD or the remote tips differ from the latest snapshot for that repository ([PR 677](https://github.com/coreyfloyd/hippocampus/pull/677)). On one machine, 24 hours of activity added about 260 MB of snapshot rows; with this fix the same activity would have written about 15 MB.
- A `ledger-prune` command removes old repository snapshot rows from session ledgers and keeps carried items and all other facts ([PR 704](https://github.com/coreyfloyd/hippocampus/pull/704)). It is a dry run unless given `--apply`, and the default age is seven days. It keeps commit rows and the latest snapshot for each repository, and leaves a ledger modified within that window alone. Every ledger writer now takes the same file lock, so a row added during a prune is kept. Hippocampus creates no timer. See the [interface document](INTERFACE.md).
- A `prune-reports` command in `scripts/lib/sweep.py` deletes sweep reports and journals older than seven days ([issue 683](https://github.com/coreyfloyd/hippocampus/issues/683)). It is a dry run unless given `--apply`. It keeps a run that is reserved, unfinished or unreadable. A sweep can no longer be undone once its journal is pruned.
- This repository's own project decision records are no longer in the package. Recording decisions in your own repositories works as before ([PR 693](https://github.com/coreyfloyd/hippocampus/pull/693)).
- A sweep whose agent stopped after planning no longer blocks every later sweep. `inspect` names the leftover run, and the sweep skill recovers it and then starts a new sweep ([PR 697](https://github.com/coreyfloyd/hippocampus/pull/697)). A run that may still be live is left alone. Recovery writes nothing new and keeps the unperformed items.
- Sweep completion saves its journal around external effects and once at the end of a call, not once per result ([PR 710](https://github.com/coreyfloyd/hippocampus/pull/710)). A 900-row test sweep went from 351.7 to 16.7 seconds, and from 1,119 saves to 37. After an interrupted completion, submit the same results file again.
- Documentation corrections: the README approval statements, the overview image and its descriptions name the exceptions to approval before a change: record filing, clearly stated decisions and `auto_apply` ([issue 668](https://github.com/coreyfloyd/hippocampus/issues/668)), and the 0.22.0 migration notes are corrected below ([issue 667](https://github.com/coreyfloyd/hippocampus/issues/667)).

## Migration

Callers have nothing to migrate from 0.22.0. Sweep journals written by 0.22.0, unfinished ones included, can still be completed and undone. If you upgrade from an earlier version, read the [0.22.0 migration notes](https://github.com/coreyfloyd/hippocampus/blob/v0.22.0/RELEASE_CANDIDATE.md#migration) with these corrections.

- **A decision you already declined is dropped, not filed.** For a carried decision already answered "decline", drop it under R6 with a reason through the record step or checklist `file`, in a session that carries it. Filing catch-up cannot drop a decision, so give it no catch-up judgment. Never judge it R7, in a wrap, catch-up or sweep: the filing pass sets `answer: "approve"` on a decision bound for the `decisions` record write, whatever answer the row supplied, so it is recorded as approved.
- **Two cases no longer raise an ask when nobody is present.** With no `decisions` record write bound, the decision stays carried with a missing-binding warning. A decision routed to another record kind, such as a ticket comment, still needs `answer: "approve"` and `approval_source`; without them its row fails with `a user decision requires explicit user approval and its source` and stays carried. A durable pass exits 1 in both cases.
- **The scoped-sweep change covers hidden copies only.** A scoped sweep checks open copies in other directories before it closes a hidden copy by its own values.
- **The issue 660 fix is in 0.22.0.** The tagged notes say it was not on `main`; that sentence is out of date.

## Known limit

A session that alternates between linked worktrees of one repository still writes a snapshot row on each switch ([issue 674](https://github.com/coreyfloyd/hippocampus/issues/674)). In the measurement above this was about 8 MB of the 15 MB. Existing ledgers shrink only when you run `ledger-prune`.

A sweep started by Claude Code with a custom `CLAUDE_CONFIG_DIR` is never recovered automatically, because its state always reads as unknown ([issue 695](https://github.com/coreyfloyd/hippocampus/issues/695)).

The sweep can offer an item again after it was already settled ([issue 711](https://github.com/coreyfloyd/hippocampus/issues/711)). This is not new in 0.22.1.

## Compatibility and operational boundaries

Claude Code and Codex share these changes. This change prepares metadata and documentation only; signing, tagging, publication, installation and approval messages are outside its scope. The release owner verifies full CI and freezes the unsigned candidate from the clean merged commit.

## Publication verification

[Hippocampus 0.22.1](https://github.com/coreyfloyd/hippocampus/releases/tag/v0.22.1) was published on December 26, 2026 (Mountain time) after [main CI](https://github.com/coreyfloyd/hippocampus/actions/runs/52002203382) passed. The remote annotated tag `v0.22.1` resolves to `be3d47e73c61353ff0e5e22bb289c02b74e9d983`.

All six assets were downloaded from the public release.

- `hippocampus-0.22.1.tar.gz`
- `hippocampus-0.22.1.tar.gz.sha256`
- `hippocampus-0.22.1.tar.gz.asc`
- `hippocampus-release.asc`
- `install-release.sh`
- `verify-release.sh`

The public key and both scripts matched the tagged files byte for byte. The verifier accepted the checksum signature against the pinned fingerprint and verified the archive SHA-256 `03fc114d22e0fb7a692392c7243ee46872a9b399fc408ed41cf8b7164dfc6aaa`.

## Release notes

Hippocampus 0.22.1 slows session ledger growth and fixes two nightly sweep problems, for Claude Code and Codex. Callers have nothing to migrate from 0.22.0.

- A repository snapshot is now written to the session ledger only when HEAD or the remote tips change.
- A sweep whose agent stopped after planning no longer blocks every later sweep. The next sweep recovers it first and keeps its unperformed items.
- Sweep completion is much faster on a large backlog: a 900-row test sweep went from 351.7 to 16.7 seconds. After an interrupted completion, submit the same results file again.

Ledgers you already have shrink only when you run the new `ledger-prune` command. It removes repository snapshot rows older than seven days by default and keeps carried items and all other facts. It only reports what it would remove unless you pass `--apply`:

```bash
python3 ~/.local/share/hippocampus/current/scripts/lib/handoff.py ledger-prune
python3 ~/.local/share/hippocampus/current/scripts/lib/handoff.py ledger-prune --apply
```

A second new command deletes old sweep reports and journals, also seven days by default and also a dry run unless you pass `--apply`. A sweep can no longer be undone once its journal is deleted:

```bash
python3 ~/.local/share/hippocampus/current/scripts/lib/sweep.py prune-reports
python3 ~/.local/share/hippocampus/current/scripts/lib/sweep.py prune-reports --apply
```

Hippocampus creates no timer; run both commands from your own scheduler to keep old records removed.

Known limits:

- A session that alternates between linked worktrees of one repository still writes a row on each switch ([issue 674](https://github.com/coreyfloyd/hippocampus/issues/674)).
- A sweep started by Claude Code with a custom `CLAUDE_CONFIG_DIR` is not recovered automatically ([issue 695](https://github.com/coreyfloyd/hippocampus/issues/695)).
- The sweep can offer an item again after it was already settled ([issue 711](https://github.com/coreyfloyd/hippocampus/issues/711)).

If you upgrade from a version before 0.22.0, read the [0.22.0 migration notes](https://github.com/coreyfloyd/hippocampus/blob/v0.22.0/RELEASE_CANDIDATE.md#migration). Four corrections apply to them:

- Drop a carried decision you already answered "decline" under R6 with a reason, through the record step or checklist `file` in a session that carries it; filing catch-up cannot drop a decision. An R7 judgment from a wrap, catch-up or sweep records it as approved.
- With no `decisions` record write bound, or with a decision routed to another record kind without `answer: "approve"` and `approval_source`, no ask is raised: the decision stays carried and a durable pass exits 1.
- The scoped-sweep check of other directories applies to closing a hidden copy by its own values.
- The issue 660 fix is in 0.22.0.

This preparation does not announce the Public launch.
