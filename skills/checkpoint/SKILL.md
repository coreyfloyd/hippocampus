---
name: checkpoint
description: Write and lint the current interactive session's handoff, then print a short paste block for resuming it. Use when the user runs /hippocampus:checkpoint or asks to checkpoint a session now.
---

# Checkpoint

Write the handoff for the current subject now. Do not ask which form to produce.

The record is primary. Carry every session item the record does not yet hold; do not
require reconciliation or persistence before checkpointing. Never commit, merge, or push
as part of a checkpoint. Do not carry a live ticket list, project status, runtime posture,
or monitor doctrine.

## Self-started pass after a context nudge

In both providers, this applies after a shown save reminder at 50% context,
once per crossing, rearming below 50%. The reminder gives the percentage and
steps to save durable progress and a handoff. `HIPPOCAMPUS_SAVE_REMINDER=false`
disables the reminder and self-started pass admission without consuming a pass.
Unset or `true` enables it; any other value enables it with one stderr diagnostic.

Before preparation, run `python3 <handoff.py> checkpoint-pass --begin --session-id <session>`.
This starts a persisted monotonic five-minute deadline for the entire pass,
including preparation, record filing, checkpoint writing and lint. It cannot be
renewed. Admission first checks state access and a trusted operating system boot
identity. If `--begin` refuses, no pass is consumed: report the actual denied
operation and path and the required permission. State access needs permission to
create, lock, read and atomically write files in the state directory; use
`HANDOFF_TIMER_DIR` for a permitted writable directory. Boot identity needs
permission to read the reported operating system boot identity source. Do not
bypass the sandbox or run pass operations after refusal. Preserve saved progress
and report the pass as incomplete. This refusal behavior is shared by Claude Code
and Codex. Scheduled checkpoints and pre-compaction are unchanged.

Prepare the continuation and an ordered JSON array of operations, each with a
`label` and string-array `argv`. Pipe that array once to
`python3 <handoff.py> checkpoint-pass --session-id <session>`.
Include every blocking operation in this runner; never run separate filing or
repair commands. Operations must stay in their process group; never detach or
submit background work. An uncancellable provider operation requires its own
timeout within the remaining budget, or must remain incomplete. Do not launch
interactive provider requests during this pass. If preparation reaches the
deadline, submit an empty array to report expiry and stop immediately.

The runner kills the operation's process group at expiry and stops on failure.
Keep its completed/incomplete labels and lint diagnostics. Never retry a failed
or expired pass, repair lint after stopping, or start a replacement session after
expiry. Preserve saved handoffs and records. Report completed and incomplete
steps, whether lint failed, and whether the five-minute limit stopped the pass.
Only successful receipts prove filing. Answer the next message without another
checkpoint attempt. If the calling tool was interrupted, read the saved runner
receipt before reporting the result.

## Checkpoint with `durable`

When explicitly requested with `durable`, or when this session's configured
FILE-4H job requests it, run the checklist's record, knowledge, lessons, and
persist steps and applicable profile steps, preserving normal approval requirements.
Use [checklist](../checklist/SKILL.md) for profiles, planning, native receipts and
filing judgments. Do not remove worktrees, finish the session, cancel its work,
or release its processes. Preserve its next action. Ordinary checkpoint stays carry-only.

A FILE-4H job sends its pass into the user's existing running interactive session
([scheduler contract](../../INTERFACE.md#durable-checkpoint-and-file-4h)); it never starts a session of its own.
A headless session (`claude -p`, `codex exec`) or a subagent never runs a durable
checkpoint: it stops and reports instead. Where checklist-actor-guard is registered (the
Codex install registers it; in Claude Code it is an [optional hook](../../INTERFACE.md#5-hooks)),
it refuses such a session; without it nothing else stops the write.

Restore retained items before choosing filing rows. When `carry_limit_mode` is
`spill`, the handoff omits excess retained items and records `spilled_count`.
Run `python3 <handoff.py> carried-items --path <handoff> --session-id <session>`
(`<handoff.py>` is `../../scripts/lib/handoff.py` relative to this skill directory).
It lists written and spilled items with identities. Supply all listed `item`
values in order as `resume.open_loops`; filing rows index that supplied list.
The durable checkpoint files spilled items with the same receipts as written ones,
and bounds its final handoff again. Spilling never settles an item. This applies
in Claude Code and Codex. The mode defaults to `report`, preserving existing behavior;
`carry_limit` sets the bound, and `false` disables it. Do not turn spill on without
the user's direction. Render the writer's spilled count and durable-checkpoint line.

Supply one indexed filing row
for each item you judge, including those restored from earlier checkpoints. An item
without a row stays carried unchanged; one invalid row refuses the whole set and
files nothing.
An empty set while items are carried is refused (exit 1, "no filing rows for N carried items"); to keep an item on purpose, give it a keep row: `{"index": N, "status": "pending", "reason": "...", "due": "YYYY-MM-DD"}` with no rule.

An R2 pending row can execute a ticket write even when its reason says to retain
the item. Use the no-rule form for retention; it preserves the payload without
requiring or fabricating producing identity or a receipt. The same no-rule row
works in the record step and checklist file; keep its index aligned with that
step's supplied items. Use unique in-range integer indexes and nonempty string
reasons. Shared validation runs before bindings; retained items keep their full
content and decision provenance, never settle, and are reported as kept rather
than externally saved.

A keep is a dated judgment. `due` is required and at most seven days after the item was
first kept (`keep_record.first_kept` on a carried item; today for one without it); a
missing or later date refuses the whole set. The pass keeps that record with the item,
so a new row never restarts the seven days. After filing, the pass exits 1, with the
handoff written and nothing lost, when:

- a carried item's due date is before today (UTC), with or without a row; the report
  lists it under `overdue`, and `errors` and stderr name the count and each item (the same
  in Claude Code and Codex); only filing, dropping or a delivered ask clears one past its seven days;
- the carry size (written plus spilled items) is over the carry limit;
- the carry limit or its mode cannot be read.

A wait on another person (`status: "waiting"` with one `anchor.ask` or
`anchor.thread`) takes a `due` too but is outside the seven days and never overdue.
So is an item whose ask a durable pass delivered and the writer acknowledged: the pass
records it on the item as `delivered_ask`, so you need not deliver it again. It still
counts toward the carry size and keeps its ask route until it is settled. The delivery
is recorded even if a later filing row fails. For an item other than a lesson or
knowledge, supply its ask row again to settle it; this raises no second ask.
Report these failures to the user; never drop an item just to make the pass succeed.

With the user profile's `owed_asks: true`, each R2 and R5 row also says `owed`; the
pass files an owed item's ask after its ticket write and links it in the handoff, or
keeps the item carried and names a failed or missing ask binding (see
[record](../record/SKILL.md#owed-work)).

Preserve each returned `original_request`, including inside `writer_ask`, unchanged
through handoff and retry. The module reuses the complete original request and writer;
missing proof stays unresolved. Never rebuild optional fields from visible prose.

For an ask awaiting the user's answer that must be delivered now, use
`status: "pending"` with `ask_delivery: "requested"`. This explicitly requests
lookup and delivery; it is not a receipt. Plain pending, dropped, failed,
uncertain, and read-failed ask judgments never authorize delivery. A row marked
filed must already have an actual receipt for the item's producing identity and
configured owner. Do not mark a deferred item filed to make a writer run.
Run decision capture under the [record](../record/SKILL.md) contract: file a
clear user's exact statement with its source as approval, attended or unattended.
Keep and name missing words or source; ask only what an unclear statement means.
List recorded decisions in the attended reply. The command refuses a pass without a decision-capture result: supply each
decision found as a `type: "decision"` session item, or, when you found none,
`"decision_capture": {"found": 0, "reason": "<what you checked>"}` in the JSON. Promises become asks. Agent decisions tied to no ticket file as agent
decision log entries; one tied to a ticket stays a comment on it.
Run knowledge-capture and improve-harness through their usual approval routes;
keep native items until actual capture/application receipts arrive. An ask receipt
proves delivery, not native capture. Run the persist binding under its existing
authorization; durable mode does not itself authorize git actions. Do not invoke
the wrap's finalization or cleanup.

After those steps, submit the continuation JSON with the shared writer:

```bash
bash <checkpoint.sh> --durable --user-profile <user-profile> \
  --filing <filing-rows.json> --report <pass-report.json> \
  --scheduled-report '<configured-report-adapter-command>' <<'JSON'
<judgment-bearing handoff JSON>
JSON
```

Repeat `--repository-profile` for additive profiles. The command writes and
validates a checkpoint before filing, settles successful items in the ledger
and the machine's settled-identity store,
keeps failed/unbound items, preserves the continuation, and reports actual receipts.
Checkpoint errors, invalid handoffs and no-write keep-warm results still produce
a failed pass report at the supplied writable report path. They never file from
an older handoff. The report retains supplied and ledger-carried unfiled items
and the continuation; a reporting adapter failure also remains explicit locally.
Exit 0 means all requested rows succeeded, even when omitted items or items awaiting
native capture or a decision missing its words or source remain carried.
Exit 1 reports errors or unsuccessful requested filing or reporting, including unbound
destinations and unresolved writer scope; retry by original identity.
The report adapter publishes each pass to Scheduled. Without it, the local report
remains and Scheduled visibility is unproven. See the
[scheduler contract](../../INTERFACE.md#durable-checkpoint-and-file-4h).
Claude Code and Codex use this same command and skill; neither creates a timer.

When the handoff carries more open loops than the carry limit (`carry_limit`,
default 300), checkpoint prints one line with the carry size, own, inherited and spilled.
Tell the user, and offer a checkpoint with `durable` to file them.

Supply the handoff's judgment-bearing fields: a one-line `resume.headline`, concrete
`resume.next_action`, a real one-line `resume.session_summary` describing the work since this session's
previous history entry,
`resume.open_loops` that each carry a non-empty `context` and an anchor or disposition, `spawned_processes`, and `suggested_skills`.
Pass all unrecorded session items in `session_items`. Each needs `type` (progress,
commitment, decision, knowledge, lesson, artifact, or open_loop), `context` (at most
600 characters except asks and lessons, whose complete text has no length limit), `disposition`, and, for an item another session produced, its `session_id` and `produced_at` (ISO
timestamp with timezone). Checkpoint fills a new item's missing `session_id` and `produced_at` with this
session and the write time, records an item whose producer names no known session as this session's, and
prints one line for each such correction; never copy a producer from a path or another source. Decisions need the fields of their filing route: user records need `author`, `location`, `entry: "record"`, `author_role: "user"`, and `decision_record` with `scope`, `title`, `text`, `options` and `why`. An agent decision (`entry: "agent_log"`, `author_role: "agent"`) tied to a ticket needs only that route and anchor; without a ticket it needs `author` and `decision_record` with `scope`, `text` and `why`.
Asks keep their complete `choices` alongside `context`. Lessons carry the full
proposal in `context`: target file and section, proposed text or diff, and evidence,
not a pointer. Preserve all of this through compaction, pickup, and wrap. Only items already saved in
the record may have `recorded: true`; those are omitted. Already-carried items stay in
`resume.open_loops` with their original identity and date until a binding consumes them.
Checkpoint retains each item, other than an artifact, in the session ledger; later
checkpoints, compaction, the stop skeleton and wrap restore it without your supplying it
again, until the wrap files or drops it. Items an earlier checkpoint saved need not be
supplied again; a re-supplied item is held once. Add a lesson as soon as it is learned,
not only at wrap.
Supply new account text on every checkpoint and wrap; never use a placeholder or
fall back to the headline. At wrap, checklist supplies the complete chain's
`resume.session_summary` and a separate one-line `resume.history_entry` for the
work since this session's previous entry. At a checkpoint, the session summary
itself is the one-line account. The module appends one dated history entry under the
calling session ID and keeps earlier entries in its ledger, so compaction does
not require the agent to re-supply them. Carried `resume.session_history` entries
keep their original identities and dates. A missing or blank account fails
validation: checkpoint still writes and reports the failure; wrap fails.
The automatic stop-time handoff is marked `skeleton: true`, adds no history
entry, and retains earlier ledger entries.

Files and published artifacts come from the ledger. Write/Edit hook events record
file paths. After each shell-driven file change, register its path explicitly:

```bash
python3 scripts/lib/handoff.py ledger-file <path> --cwd <checkout> --session-id <session>
```

Do not substitute a checkout-wide dirty-file list. Publishing tools call the single
artifact command:

```bash
python3 scripts/lib/handoff.py ledger-artifact --session-id <producer> \
  --cwd <subject> --location <published-location> --disposition keep
```

Use `remove` to mark an artifact for later removal; checkpoint does not remove it.
Once the record links it, call the same command with `--status recorded`; after actual
removal use `--status removed`. The ledger automatically supplies pending artifacts,
including a resumed session's carried artifacts. Never rebuild that list from memory.

The checkpoint module overwrites `written_at`, `trigger`, the current
subject, and git metadata from the real environment. Its trigger defaults to `checkpoint`;
callers needing another trigger set `HANDOFF_TRIGGER=wrap` or `HANDOFF_TRIGGER=manual`.

Pipe that JSON to the checkpoint module. It resolves the current subject, writes atomically,
lints the result, and prints the required paste block (prior-session banner, handoff location,
and next action):

`<checkpoint.sh>` is `scripts/checkpoint.sh` in this skill's real directory (resolve the
path from where this skill is installed, not from a tool-specific home directory).

```bash
bash <checkpoint.sh> <<'JSON'
<judgment-bearing handoff JSON>
JSON
```

If lint fails, the checkpoint was still written and the command reports the lint failure.
Report that failure; do not imply the handoff is clean.

Close outcomes and touched tickets are also recovered from the session ledger
into `resume.close_outcomes` and `resume.touched_tickets`. Preserve those facts
unchanged; never reconstruct milestone or epic state during checkpoint.

Checkpoint writes never arm or renew a timer. Keep-warm is off by default and
requires the user's explicit `keep-warm on`; see the keep-warm skill. An empty
keep-warm wake writes no handoff, including through context or staleness guards.
The pre-compaction hook preserves real work directly from retained facts and git
state; restore reads that handoff without scheduling anything.

## Enable periodic durable checkpoints

Only when the user explicitly asks to enable periodic durable filing for a running
session, run `<durable_checkpoint.py>`: `../../scripts/lib/durable_checkpoint.py` relative to this
skill's real installed directory:

```bash
python3 <durable_checkpoint.py> --session-id <running-session> --cwd <subject> \
  --adapter '<configured-scheduler-adapter-command>'
```

Report the adapter's receipt (`job_key` and destination), or its refusal as printed.
The scheduler then sends a pass only when `handoff.py durable-due` says one is due: once
the session has been quiet for 50 minutes (20 for Codex), or 4 hours after its last pass while it is still
active, and never when nothing happened since the last pass.
No catch-up report is needed; the [catch-up pass](../../docs/filing-catchup.md) is an
optional tool for draining an old backlog. Never enable as a side effect of a
checkpoint, wrap or catch-up. Claude Code and Codex use the same
command; the [contract](../../INTERFACE.md#durable-checkpoint-and-file-4h) is in INTERFACE.md.

Durable publication uses the optional user-profile `scheduled_report` binding:
`"scheduled_report": {"command": ["/path/to/report-adapter", "report"]}`.
Only user profiles may bind it; repository profiles cannot supply or override it.
The command must be a nonempty string or argv array and runs without a shell,
using the shared binding-command expansion and report request/receipt protocol.
An explicit `--scheduled-report COMMAND` on a durable checkpoint takes precedence.
Ordinary checkpoints do not publish. Without either command, the durable report
records `publication_status: "not_configured"` and local-only success remains valid.
Configured publication records `saved` and `scheduled_receipt`, or `failed` and an
error; failures retain local reports and filing receipts. Reporting is attempted
even after filing failures. Enrollment is separate and explicit: a backend refusal
fails publication and never enrolls the session.

Publication can recover a direct R3 ask or an owed ask before pickup. A direct ask with no saved
original request has nothing to look up and needs only the required destination. Only supported per-item
`settlements` matching the original identity and exact required destination settle
it; for an ask, the original local writer proof and saved ask receipt must agree. Direct asks
use the item’s own identity; owed asks use the prefixed identity. A delivered lesson
or knowledge ask stays carried as `delivered_ask` until its capture receipt exists.
The ledger,
handoff and every covered local filing row are reconciled before returning. Accepted
drops succeed; only each covered row's actual diagnostic is cleared, once. Original
R1 judgments and final row state distinguish emitted failures from silent evidence,
unbound rows and delivered asks; a retained raw error does not prove emission. Unrelated
failures and filing-policy refusals remain; publication evidence grants no user
approval or permission to use an invalid record route. Counts or a publication
receipt alone settle nothing. Any explicit keep blocks publication settlement for
all copies of that identity. Same-text saved asks from another producer do not
confirm legacy debt. Text-only pending markers cannot authorize another producer's
first ask request. Unknown/unsupported versions, missing or mismatched
proof, and backend refusal retain work; never retry on another report surface.
The sender reads its own package version for this invocation; receiving support
must ship before sender rollout. See the [publication contract](../../INTERFACE.md#durable-checkpoint-and-file-4h).

Setup's profile writer accepts `--scheduled-report` as a JSON command object,
`null` to remove the binding, or omission to preserve it.


An agent-supplied checkpoint (including a durable checkpoint or wrap handoff)
checks every decision it will carry against its record-write route, without
checking approval. Missing or wrong-valued fields are named per decision; the
handoff is written and items retained, but the command exits 1. Already settled
decisions are exempt. Inherited incomplete decisions produce one count line:
supply the decision again with its fields filled in, or settle it with evidence
under R1. Pre-compaction and stop skeleton writes skip both checks and counts.

R1 settles an already applied lesson, captured knowledge item or recorded decision
with a non-empty `destination` naming evidence and `read_status: "ok"`. Its
settlement receipt says `applied`, `captured` or `recorded`, with that evidence as
destination; missing evidence fails only that row and keeps its item carried.
This applies to wrap, durable checkpoint, sweep and catch-up, including spilled
items. Sweep still looks up user decisions in the decisions record: no hit files the clear sourced statement under R7. Catch-up never drops these types under R1 or R6. Commitments use
`anchor.ticket` or top-level `ticket`; a non-object anchor fails the row.


A wait on another person is a separate open loop with `status: "waiting"` and
exactly one non-empty `anchor.ask` or `anchor.thread` identifying its source.
At checkpoint, invoke the profile's configured `record_read` command with
`{"kind":"waiting_status","references":["ask:17"]}` for the exact carried
sources (including inherited waits). Pass its JSON response as top-level
`waiting_status` to checkpoint. Never invent an answer from conversation text.
The checkpoint validates the response and writes a settlement receipt only for
an exact answered or resolved source. Missing bindings, unreadable, unresolved,
ambiguous or mismatched records leave waits pending. An answer settles only the
wait: retain any resulting work as a separate item until independently finished.
Preserve original item identity and source anchors through pickup and sweep.
Handoffs, asks and sweep records are primary; reconstruct conversation history
only as a fallback to locate a missing source, then verify it through the reader.

A `commitments` read may file asks and return `settlements`, which pickup applies,
so a caller that must not write skips it with `--no-commitments`. `ticket_status`,
`open_ticket_search` and `waiting_status` stay read-only.
