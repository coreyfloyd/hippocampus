Spec — 2026-12-18, spec review: one independent review run 2026-12-18 (ITERATE); findings applied

Direction and grilling answers: the maintainer, 2026-12-17 ("o1 sounds good to me. I just want to make sure that we don't run into any issues with the pre-compaction time limit. Everything else looks good to me"): check at write, settle with evidence everywhere; a decision missing fields writes the handoff, keeps the item, exits 1 and names the fields; evidence is stated by the agent and read back; coreyfloyd/hippocampus#342 closes as covered, coreyfloyd/hippocampus#341 stays separate; build after coreyfloyd/hippocampus#539 merges. His pre-compaction concern is answered in [Pre-compaction time limit](#pre-compaction-time-limit).

# Settle carried items no filing route accepts

## Problem Statement

A long-running session carries items that no filing step can ever settle, so its carried items never drain. Measured 2026-12-17 on one coordinating session's handoff (480 carried items, catch-up pass): 425 could not be settled by catch-up. That includes 207 decisions missing the fields the decisions record write needs, 145 lessons and 55 knowledge items already in place with no way to say so, and 6 commitments whose ticket is a bare `ticket` field.

The writing agent is never told. A checkpoint accepts a decision with only `author` and `location`, and the item's shape is refused only later, when something tries to file it. A lesson already written to its rule file, or a decision already recorded, can be settled at a wrap or durable checkpoint only as a drop under R1 ("already on the ticket or document it names"), with no evidence recorded. Catch-up refuses even that, because knowledge, lessons, decisions and commitments are filed, never dropped (maintainer decision, 2026-11-23). coreyfloyd/hippocampus#539 holds the handoff's size under the carry limit, but its spilled items still need a way to drain.

## Solution

Every write that takes items from the agent checks each decision it was given and will carry against the fields its filing route needs; a decision supplied as already settled (`recorded: true`, or a terminal disposition or status) is not carried, so it is not checked. A gap fails that write and names the item and the missing fields. The handoff is still written and the item kept, so nothing is lost. Decisions already carried from earlier writes are counted in one line that names the fix. The pre-compaction write and the stop skeleton run neither the check nor the count.

R1 gets one meaning in the wrap, the durable checkpoint, the sweep and catch-up. A lesson, knowledge item or decision that is already in place settles with its evidence (a commit, a rule line or a record) as its destination. Its settlement receipt says `applied`, `captured` or `recorded`, never `dropped`. Catch-up reads a commitment's bare `ticket` as its ticket anchor, as the record writer already does.

Settled direction: check at write, settle with evidence on every filing path. Directions not taken: catch-up only (nothing stops new unfileable decisions); the writer filling in decision fields (it would guess who decided, and could log a user's decision as the agent's without approval).

## User Stories

### <a id="s1"></a>S1 — As an agent writing a handoff, I want a decision I cannot file to fail the write with the fix named, so that I correct it while I still know the facts
### <a id="s2"></a>S2 — As an agent resuming a long chain, I want to see how many carried decisions cannot be filed and how to fix them, so that they do not stay hidden
### <a id="s3"></a>S3 — As an agent or operator filing carried items, I want to settle a lesson, knowledge item or decision already in place with its evidence, so that it stops being carried and the record shows where it went
### <a id="s4"></a>S4 — As an operator running catch-up, I want a commitment that names its ticket in a bare `ticket` field to file as a comment on that ticket, so that it does not stay pending
### <a id="s5"></a>S5 — As a user, I want the pre-compaction write to stay inside its time limit with this change, so that compaction never loses my handoff

## Acceptance criteria

### [S1 — As an agent writing a handoff, I want a decision I cannot file to fail the write with the fix named, so that I correct it while I still know the facts](#s1)
- [ ] A checkpoint given a decision it will carry that lacks a field its filing route needs writes the handoff, keeps the decision carried and retained, exits 1, and prints one line per such decision naming its text and each missing or wrong-valued field. A missing `decision_record` is named as `decision_record`; a `decision_record` present but incomplete has each missing field named as `decision_record.<field>`.
  - Check: a test supplies a decision with only `author` and `location` and asserts the handoff written, the item in it and in the ledger, exit 1, and the line naming `entry`, `author_role` and `decision_record`. A second test supplies a user's decision whose `decision_record` has only `scope` and `text` and asserts the line names `decision_record.title`, `decision_record.options` and `decision_record.why`.
- [ ] A supplied decision that is already settled (`recorded: true`, or a terminal disposition or status) is not checked, whatever fields it lacks.
  - Check: a test supplies a `recorded: true` decision with only `author` and `location`; asserts exit 0 and no failure line.
- [ ] The fields required are those of the filing route the decision's shape implies, as the record write reads it. A decision with `entry` `agent_log` and `author_role` `agent` is the agent's: tied to a ticket it files as a ticket comment and needs nothing more; tied to no ticket it also needs `author` and `decision_record` with `scope`, `text` and `why`. Every other decision, including one that names no route, is checked against the user's route: `entry` `record`, `author_role` `user`, `author`, `location` and `decision_record` with `scope`, `title`, `text`, `options` and `why`. Approval is not checked at write.
  - Check: one test per route: a complete decision passes with exit 0; removing each required field fails with that field named. A decision with `entry` `agent_log` and no `author_role` fails with the user's route fields named.
- [ ] The same check runs on every write that takes items from the agent: checkpoint, durable checkpoint, and the wrap's handoff write.
  - Check: a test per writer with one incomplete supplied decision asserts the failure line and exit 1.
- [ ] Claude Code and Codex write and print the same.
  - Check: the checkpoint test runs through the Codex adapter's entry point with the same result.

### [S2 — As an agent resuming a long chain, I want to see how many carried decisions cannot be filed and how to fix them, so that they do not stay hidden](#s2)
- [ ] When the session carries decisions from earlier writes or inherited sessions that fail the S1 check, written or spilled, the checkpoint, the durable checkpoint, the wrap's handoff write and pickup each print one line with their count, naming the two fixes: supply the decision again with its fields filled in, or settle it with evidence under R1. These decisions alone never fail the write.
  - Check: a test retains 3 incomplete inherited decisions, checkpoints with none supplied; asserts exit 0 and the line with 3. A second test with spill on and a limit below the carried count asserts spilled decisions are counted. A durable checkpoint test, a wrap test and a pickup test assert the same line.
- [ ] Supplying such a decision again with the same identity and its fields filled in replaces the carried copy, and the next durable checkpoint can file it.
  - Check: a test retains an incomplete decision, checkpoints it again completed, runs a durable checkpoint with an R7 row and fixture bindings; asserts the receipt and the identity absent from the next handoff.

### [S3 — As an agent or operator filing carried items, I want to settle a lesson, knowledge item or decision already in place with its evidence, so that it stops being carried and the record shows where it went](#s3)
- [ ] An R1 row for a lesson, knowledge item or decision requires a non-empty `destination` naming the evidence and a successful record read, as R1 requires today. It settles the item with a receipt whose disposition is `applied` for a lesson, `captured` for knowledge and `recorded` for a decision, and whose destination is that evidence.
  - Check: a wrap test files one R1 row of each type; asserts three receipts with those dispositions and destinations, and the items absent from the next handoff.
- [ ] An R1 row for one of those types without a destination fails that row alone, keeps the item carried, and names the missing evidence.
  - Check: a test asserts the failed row, the item still carried, and the other rows filed.
- [ ] The durable checkpoint, the sweep and catch-up's `run` accept the same row with the same result, for written and spilled items, except as the next criterion says for the sweep. Catch-up lists the item under `already_settled` in its next report, and still refuses an R1 or R6 drop of these types.
  - Check: one test per path with fixture stores; the durable checkpoint test includes a spilled item; the catch-up test asserts the receipt, the next report's `already_settled` entry, and that an R6 row for a lesson is still refused.
- [ ] The sweep keeps its decisions-record lookup for a user's decision settled under R1, since it runs with no agent present to state evidence (the maintainer, 2026-12-18). A hit settles it as above, with the record's receipt; no hit turns the row into an R3 ask, as today. Lessons, knowledge items and agent decisions follow the rule above.
  - Check: a sweep test with a fixture decisions binding asserts the `recorded` receipt on a hit and the R3 ask on `not_found`.
- [ ] R1 for progress, open loops and artifacts is unchanged.
  - Check: the existing R1 drop tests pass unchanged.

### [S4 — As an operator running catch-up, I want a commitment that names its ticket in a bare `ticket` field to file as a comment on that ticket, so that it does not stay pending](#s4)
- [ ] Catch-up files a commitment whose ticket is a top-level `ticket` exactly as one whose ticket is `anchor.ticket`: an R2 comment through the tickets record write.
  - Check: a catch-up test with fixture bindings files one commitment of each shape and asserts two receipts on the named tickets.
- [ ] A commitment whose `anchor` is not an object fails its catch-up row with the reason `anchor must be an object`, as the record writer reads it, and stays carried. Today catch-up leaves it pending with no reason.
  - Check: a catch-up test asserts the failed row, its reason, and the item still carried.

### Documentation (S1 to S4)
- [ ] The glossary, the interface document, the catch-up document and the checkpoint, checklist and record skills describe the write-time check and the evidence settlement, in Claude Code and Codex.
  - Check: reviewed by agents at review (repository rule: no wording tests).

### Documentation (scheduled durable pass timing)
- [ ] The glossary's **Scheduled durable pass** entry and the session guide's passage that says "Passes are timed to the prompt cache" record why an idle pass is due after 50 quiet minutes (20 for Codex): the pass runs before the provider's prompt cache expires (about an hour after the last activity in Claude Code) and before the idle session is compacted, so it works from cached, uncompacted context (the maintainer, 2026-12-18). The interface document's "When a scheduled pass is due" states the same reason or links to the glossary entry.
  - Check: reviewed by agents at review (repository rule: no wording tests).

### [S5 — As a user, I want the pre-compaction write to stay inside its time limit with this change, so that compaction never loses my handoff](#s5)
- [ ] The pre-compaction write and the stop skeleton never fail on the decision check and print neither its failure line nor the S2 count line, whatever decisions they carry.
  - Check: a test retains 3 incomplete decisions and runs the pre-compaction hook and the stop skeleton through the Claude and Codex adapters; asserts exit 0, the handoff written with all 3 carried, and neither line in the output.
- [ ] With 2,000 carried items, 900 of them incomplete decisions, the pre-compaction write completes inside its existing budget: exit 0, the handoff written, and no budget-exceeded line.
  - Check: a test seeds that ledger, sets `carry_limit` to `false` in its own configuration so nothing spills, runs the pre-compaction hook, and asserts exit 0, all 2,000 items in the written handoff, and no `8-second budget` line in stderr. The existing bounded-runtime test passes unchanged.

## Pre-compaction time limit

The maintainer's concern (2026-12-17): the new check must not push the pre-compaction write past its time limit.

- The limit: the hook is registered with a 10-second timeout in Claude Code and in the Codex hook registration, and the engine stops its own write at 8 seconds with a timer; on that timer the write is abandoned, the hook exits 0, and the previous handoff stays, since every write is atomic. (validated: read the hook registrations, the Codex installer's registrations and the engine's `pre-compact` command; the bounded-runtime test asserts the 8-second line)
- Today's cost: the pre-compaction write took 0.15 s median (0.16 s max, 7 runs) with 480 carried items (418 KB, the size of the measured coordinating handoff), and 0.28 s median (0.39 s max) with 2,000 items (1.7 MB), on the main branch and on the coreyfloyd/hippocampus#539 branch alike. (validated: timed the engine's `pre-compact` command on a seeded fixture ledger, 2026-12-18, on the inference node)
- The check's cost: a prototype of the field check, built from the record write's own decision rules without approval, took 0.2 ms for 908 decisions, about 0.1% of today's pre-compaction time at 2,000 items. (validated: timed in-process, 100 passes)
- The design adds no work to the pre-compaction write: it runs neither the check nor the count (S5). Even if a later change ran it there, its measured cost is about 1/40,000 of the 8-second budget. (inferred: from the two measurements above)
- No design choice is needed from the maintainer on this point.

## Simplest design

One check at the writer, one rule shared by every filing path, one reader fix.
- **The write-time check** reuses the record write's own field rules, minus approval, so a decision accepted at write is one the decisions or tickets record write can file (S1). It fails the write but still writes and retains, because a checkpoint already writes an invalid handoff and reports it; refusing the write would lose the checkpoint (S1).
- **Supplied items only**: earlier and inherited decisions cannot be fixed by the writer, so they get a count line, not a failure (S2).
- **Agent-driven writes only**: the pre-compaction write and stop skeleton have no agent turn to act on a failure or a count, so they skip both, which also keeps their time unchanged (S5).
- **R1 with evidence**: R1 already means "already in the record", and the wrap, durable checkpoint and sweep share one filing validator. Giving these three types a past-tense disposition and a required destination settles them on every path. It is not a drop, so the 2026-11-23 rule holds and catch-up can accept it (S3).
- **The anchor reader**: the record writer already reads a bare `ticket`; catch-up keeps its own narrower copy. Using the shared one fixes S4 with no writer change.

Simpler alternative: document `handoff.py settle-identity` as the route for items already in place. It already accepts `applied`, `captured` and `recorded` receipts, but it takes no record read, sits outside the filing rules, and leaves no filing report row. It cannot meet S3's second and third criteria. Another: supply the item again with a terminal disposition such as `recorded`, which already settles it at write; it fails S3 for the same reasons. Another: the writer normalizes a bare `ticket` into `anchor.ticket`. That fixes new commitments but not the 6 already carried; the reader fix covers both.

## What stops working

- A checkpoint, durable checkpoint or wrap given a decision without the fields its route needs now exits 1. The handoff is still written and the item kept.
- An R1 row for a lesson, knowledge item or decision without a `destination` now fails that row, and the item stays carried. Today it drops the item with only a reason.
- Such an R1 settlement's receipt now says `applied`, `captured` or `recorded`, where today it says `dropped`.

## Guardrails

- Knowledge, lessons, decisions and commitments are never dropped by catch-up (maintainer decision, 2026-11-23).
- No write is refused or lost because of the check; every supplied item stays carried and retained.
- No decision field is filled in by the package; only the agent supplies them.
- Approval of a user's decision is still checked only when it is filed.
- The pre-compaction write gains no work from this change (the maintainer's pre-compaction concern, 2026-12-17).

## Data Model

No new store or setting. A settlement receipt for an R1-settled lesson, knowledge item or decision carries its past-tense disposition and its evidence as destination. One receipt is one settled item identity, as today.

## Documentation consulted

None. The design uses only this package's checkpoint, pre-compaction hook, filing rules, record writes, catch-up and settled-identity store.

## Testing Decisions

Test through the public commands (`handoff.py checkpoint`, `checkpoint --durable`, `pre-compact`, the stop skeleton, `pickup`, the checklist `file` step, the sweep, `filing_catchup.py run`) in temporary handoff, ledger and settled-identity directories, with test-owned configuration and fixture record-write bindings that return receipts, as the existing handoff, compaction preservation, spill, durable checkpoint and catch-up tests do. Assert printed lines, exit status, receipts, report rows and the next handoff's open loops. Never read a user's configuration. No test asserts a wall-clock time below the existing bounded-runtime test's.

## Checks

### Checked at delivery
- Every acceptance criterion's check above passes in CI on the pull request, in Claude Code and Codex.
- The repository's quick checks (AGENTS.md, Verify before handing off) pass.

### Measured later
- None gating. One observation after deploy, not a check: a durable checkpoint on the coordinating session shows the S2 count and R1 receipts with evidence.

## Live check

None.

## Migration strategy and cutover criteria

No data migration and no setting: the check and the R1 rule apply on release. Session features are unreleased, so old shapes are replaced outright (repository rule). Carried decisions in the old shape are not rewritten; the S2 line names them, and they drain by being supplied again completed, settled under R1 with evidence, or through coreyfloyd/hippocampus#341 once built. The after-deploy observation is under Measured later. Build after coreyfloyd/hippocampus#539 merges, since both change the checkpoint writer.

## Out of Scope

- Filing never-recorded decisions in the older shape from a filing row that supplies the missing fields (coreyfloyd/hippocampus#341).
- The carry limit and spill (coreyfloyd/hippocampus#539).
- Mis-cased or invalid item types (coreyfloyd/hippocampus#490).
- Settling untyped loops: `handoff.py settle-identity` already does this.

## Evaluator Rubric

runtime-rubric.

## Open questions

- [x] Direction — Answer: check at write, settle with evidence everywhere (the maintainer, 2026-12-17)
- [x] A decision missing fields — Answer: write the handoff, keep the item, exit 1, name the fields (the maintainer, 2026-12-17)
- [x] How evidence is checked — Answer: the agent states it and a record read confirms it; not code-verified (the maintainer, 2026-12-17); the sweep's existing lookup for user decisions stays (see below)
- [x] Overlapping tickets — Answer: coreyfloyd/hippocampus#342 closes as covered; coreyfloyd/hippocampus#341 stays separate at P2 (the maintainer, 2026-12-17)
- [x] Order — Answer: build after coreyfloyd/hippocampus#539 merges (the maintainer, 2026-12-17)
- [x] Sweep lookup for user decisions settled under R1 — Answer: the sweep keeps its decisions-record lookup; the checkpoint, durable checkpoint, wrap and catch-up use the agent's stated evidence read back (the maintainer, 2026-12-18)
- [x] Pre-compaction time limit — Answer: no choice needed; the pre-compaction write runs no new work, measured above (planner, 2026-12-18, for the maintainer's confirmation at approval)

## Further Notes

- Covers coreyfloyd/hippocampus#342 (catch-up capture path for knowledge and lessons), which closes as covered on approval.
- Glossary: the **Settlement receipt** and **Settled-identity store** entries gain the R1 evidence case, where an item already in place settles as applied, captured or recorded with its evidence as destination. It is distinct from **Applied lesson** and **Applied capture**, which the auto-apply setting produces. No new term.
- Fits one ticket: approval in chat; the durable spec is the ticket body, with this file on the plan branch.
