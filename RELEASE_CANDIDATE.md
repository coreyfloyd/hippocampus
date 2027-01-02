# Release candidate: 0.24.0

## Scope

Prepare the additive release after the frozen 0.23.2 candidate at `6185197`.
This release adds read-only session activity, optional proof for early sweep
recovery and sweep protection evidence, so an external session manager can use
memory operations without choosing their timing inside Hippocampus. Nothing is
removed from the user-facing features, and nothing new is scheduled. The later
retirement of agent-management features is outside this release.

The 0.23.2 candidate is prepared and frozen; this document does not claim it has
been published. Its files and approval remain separate. This release does not
announce the Public launch.

## Included

- Read-only `activity` answers for Claude Code and Codex distinguish new work,
  unchanged evidence and unknown evidence. An optional last-pass time is a strict
  boundary: work exactly at it is unchanged. First use includes work before
  enrolment. Maintenance turns and their loaders do not count. Missing or
  unreadable transcripts return unknown with a diagnostic; they never prove
  inactivity. The command writes no state and chooses no timing or dispatch
  ([issue 833](https://github.com/coreyfloyd/hippocampus/issues/833)).
- A sweep can recover a reserved act run before six quiet hours when fresh
  supervisor evidence names that run and its original driver, confirms the
  driver and every descendant ended, and passes the journal, transcript and
  open-session checks. New writes, incomplete proof and conflicting evidence
  refuse early takeover. The proof remains valid across the successor's own
  completion rounds, but later unrelated journal writes invalidate it. Without
  a statement, the existing six-hour quiet rule remains. Intent lookups and
  receipt reconciliation still precede effects
  ([issue 816](https://github.com/coreyfloyd/hippocampus/issues/816)).
- Sweep inspection, act planning, watch-only reports and completion expose
  protection evidence: source and session identities, open and retained
  subjects, activity time, uncommitted work, nested subjects and inspection
  errors. Unknown observations grant no cleanup permission; evidence itself
  never authorizes deletion. Filing completion still requires journal outcomes,
  receipts and verification
  ([issue 834](https://github.com/coreyfloyd/hippocampus/issues/834)).
- Release archives exclude the maintainer's `temporal/` workflow directory; the
  source checkout retains it for its worker. Set-up and the session guide state
  the scheduling rule: recurring work belongs in a Hippocampus skill, and a
  scheduler chooses when to invoke it. The existing after-sweep delivery and
  ledger-pruning commands remain caller responsibilities pending
  [issue 375](https://github.com/coreyfloyd/hippocampus/issues/375)
  ([issue 831](https://github.com/coreyfloyd/hippocampus/issues/831)).

## Compatibility and operation

No required profile or saved-state migration from the 0.23.2 candidate.
No user-facing feature is removed and no new job is scheduled or enabled.
Existing due queries, wrap reminders, cleanup behavior, question handling and
keep-warm remain available. Scheduled saves remain off; this release does not
change an installation's scheduler or registrations. Both providers share the
new commands and sweep engine.

From the installed runtime directory:

```bash
python3 scripts/lib/handoff.py activity --session-id ID --harness claude --last-pass TIME
python3 scripts/lib/handoff.py activity --session-id ID --harness codex
```

`TIME` must include a timezone. Known evidence exits 0, unknown exits 1 and
malformed arguments exit 2. See the
[activity interface](INTERFACE.md#read-only-session-activity).
For optional early recovery, supply fresh `ended_drivers` evidence through the
existing `--open-sessions` interface at inspection and completion; no supervisor
or new binding is required. See the [sweep guide](docs/sweep.md).
The [protection evidence contract](docs/sweep.md#protection-evidence) is an
observation for callers, not authority to remove workspaces.

The archive's only removal is maintainer workflow packaging, not an installed
memory feature. Installations do not need that workflow. Operators running the
maintainer's ticket worker must keep using its source checkout.

`VERSION` supplies the Codex receipt version and generated Claude plugin version.
This preparation updates metadata and documentation. The unsigned build and full
candidate gates follow the clean merged commit under [RELEASING.md](RELEASING.md).
No SIGN approval, signing, publication or installation is claimed here.

## Release notes

Hippocampus 0.24.0 adds interfaces for external session managers while keeping
memory usable on its own in Claude Code and Codex. No user-facing feature is
removed, nothing new is scheduled, and scheduled saves remain off. Existing due
queries, wrap reminders, cleanup, question handling and keep-warm remain.

The new read-only `activity` command reports new work, unchanged evidence or
unknown evidence. It counts substantive work strictly after an optional last
pass, including work before enrolment on first use. Maintenance turns do not
count. Unreadable evidence returns a diagnostic rather than claiming inactivity.
The caller decides when to save or wrap.

An interrupted sweep can continue before six quiet hours with fresh evidence
that its original driver and every descendant ended. The run identity, end time,
open sessions and journal and transcript writes must agree. Invalid or incomplete
proof permits no early takeover. Without it, the existing quiet rule remains.
Retries still look up intents and reconcile receipts before writing.

Sweep results now expose protection evidence for open and retained subjects,
activity, uncommitted work and nested subjects. Unknown evidence grants no cleanup
permission, and the evidence itself authorizes no deletion. Verify filing through
the journal's outcomes and receipts.

Downloads leave out the maintainer's ticket workflow; it remains in the source
checkout and is not needed for installed memory features. The scheduling guide
names recurring skills in both tools: the scheduler supplies their timing.
After-sweep delivery and ledger pruning remain caller responsibilities until
[issue 375](https://github.com/coreyfloyd/hippocampus/issues/375).

No profile or saved-state migration is required from the frozen 0.23.2 candidate.
This release follows that candidate without claiming it is published, and does
not announce the Public launch. Agent-management retirement comes later.
