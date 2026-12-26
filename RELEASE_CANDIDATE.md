# Release candidate: 0.22.1

## Scope

Prepare a patch package for Claude Code and Codex from the complete range since v0.22.0, plus the `ledger-prune` command ([issue 680](https://github.com/coreyfloyd/hippocampus/issues/680)). The candidate is frozen only from a commit that holds that command. It is a patch version: callers have nothing to change, and the only additions are two maintenance commands. This is preparation, not publication or an announcement of the Public launch milestone.

## Included

- The session ledger no longer repeats a repository snapshot: the tool hook appends one only when HEAD or the remote tips differ from the latest snapshot for that repository ([PR 677](https://github.com/coreyfloyd/hippocampus/pull/677)). On one machine, 24 hours of activity added about 260 MB of snapshot rows; with this fix the same activity would have written about 15 MB.
- A `ledger-prune` command removes old repository snapshot rows from session ledgers and keeps carried items and all other facts ([issue 680](https://github.com/coreyfloyd/hippocampus/issues/680)). It is a dry run unless given `--apply`, and the default age is seven days. It keeps commit rows and the latest snapshot for each repository, and leaves a ledger modified within that window alone. Hippocampus creates no timer. See the [interface document](INTERFACE.md).
- A `prune-reports` command in `scripts/lib/sweep.py` deletes sweep reports and journals older than seven days ([issue 683](https://github.com/coreyfloyd/hippocampus/issues/683)). It is a dry run unless given `--apply`. It keeps a run that is reserved, unfinished or unreadable. A sweep can no longer be undone once its journal is pruned.
- This repository's own project decision records are no longer in the package. Recording decisions in your own repositories works as before ([PR 693](https://github.com/coreyfloyd/hippocampus/pull/693)).
- Documentation corrections: the README approval statements, the overview image and its descriptions name the exceptions to approval before a change: record filing, clearly stated decisions and `auto_apply` ([issue 668](https://github.com/coreyfloyd/hippocampus/issues/668)), and the 0.22.0 migration notes are corrected below ([issue 667](https://github.com/coreyfloyd/hippocampus/issues/667)).

## Migration

Callers have nothing to migrate from 0.22.0. If you upgrade from an earlier version, read the [0.22.0 migration notes](https://github.com/coreyfloyd/hippocampus/blob/v0.22.0/RELEASE_CANDIDATE.md#migration) with these corrections.

- **A decision you already declined is dropped, not filed.** For a carried decision already answered "decline", drop it under R6 with a reason through the record step or checklist `file`, in a session that carries it. Filing catch-up cannot drop a decision, so give it no catch-up judgment. Never judge it R7, in a wrap, catch-up or sweep: the filing pass sets `answer: "approve"` on a decision bound for the `decisions` record write, whatever answer the row supplied, so it is recorded as approved.
- **Two cases no longer raise an ask when nobody is present.** With no `decisions` record write bound, the decision stays carried with a missing-binding warning. A decision routed to another record kind, such as a ticket comment, still needs `answer: "approve"` and `approval_source`; without them its row fails with `a user decision requires explicit user approval and its source` and stays carried. A durable pass exits 1 in both cases.
- **The scoped-sweep change covers hidden copies only.** A scoped sweep checks open copies in other directories before it closes a hidden copy by its own values.
- **The issue 660 fix is in 0.22.0.** The tagged notes say it was not on `main`; that sentence is out of date.

## Known limit

A session that alternates between linked worktrees of one repository still writes a snapshot row on each switch ([issue 674](https://github.com/coreyfloyd/hippocampus/issues/674)). In the measurement above this was about 8 MB of the 15 MB. Existing ledgers shrink only when you run `ledger-prune`.

## Compatibility and operational boundaries

Claude Code and Codex share these changes. This change prepares metadata and documentation only; signing, tagging, publication, installation and approval messages are outside its scope. The release owner verifies full CI and freezes the unsigned candidate from the clean merged commit.

## Publication status

0.22.1 is not published: it has no tag, signature or release assets.

## Release notes

Hippocampus 0.22.1 slows session ledger growth for Claude Code and Codex. A repository snapshot is now written only when HEAD or the remote tips change. Callers have nothing to migrate from 0.22.0.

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

Known limit: a session that alternates between linked worktrees of one repository still writes a row on each switch ([issue 674](https://github.com/coreyfloyd/hippocampus/issues/674)).

If you upgrade from a version before 0.22.0, read the [0.22.0 migration notes](https://github.com/coreyfloyd/hippocampus/blob/v0.22.0/RELEASE_CANDIDATE.md#migration). Four corrections apply to them:

- Drop a carried decision you already answered "decline" under R6 with a reason, through the record step or checklist `file` in a session that carries it; filing catch-up cannot drop a decision. An R7 judgment from a wrap, catch-up or sweep records it as approved.
- With no `decisions` record write bound, or with a decision routed to another record kind without `answer: "approve"` and `approval_source`, no ask is raised: the decision stays carried and a durable pass exits 1.
- The scoped-sweep check of other directories applies to closing a hidden copy by its own values.
- The issue 660 fix is in 0.22.0.

This preparation does not announce the Public launch.
