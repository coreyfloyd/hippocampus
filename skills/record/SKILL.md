---
name: record
description: "Run the package record step mid-session or during checklist, filing session items through per-kind record writes. Also use when the user says 'capture decisions'."
---

# Record

Run this package step on its own before compaction or when asked to record
progress, or as checklist's first step. Claude Code uses `/hippocampus:record`;
Codex uses the discovered `record` skill. Both use the same module and contract.
Running it alone never runs knowledge, lessons, persist, or the rest of checklist.

Resolve the user and repository profiles as checklist does. Apply checklist's
ordered filing rules to carried open loops and unrecorded `session_items`.
A commitment is a session item; apply the same rules, with no separate pass.
Preserve each item's original `session_id`, `produced_at`, and complete `context`.
Capture these once when the item is produced; never regenerate them on retry,
wrap, compaction, or resume. Missing identity fields fail the write and keep it.

Choose the rule, read evidence, priority where needed, and destination kind.
`record_kind` on an item or filing row is one of `tickets`, `projects`,
`documents`, `scheduled_jobs`, `decisions`, `logs`; R7 defaults to decisions for a
decision item and to documents otherwise, R2/R5 to tickets.
Commitments with `time`, `scheduled_at`, `due_at`, or `recurrence` use
scheduled_jobs when bound, otherwise tickets. Unclear user decisions go to ask;
R6 drops with a reason. R1 settles lessons, knowledge and decisions with evidence as described below; other R1 items drop with a reason. Knowledge and lessons keep their native capture steps.
Read-dependent rules require a successful record read before any write.
Do not invent a successful read when the binding is unavailable.
An R2 pending row remains eligible for a ticket write; a retention reason does
not suppress lookup or writing. In record, checklist file, or durable checkpoint,
retain an item with a keep row, `{"index": N, "status": "pending", "reason": "..."}`
and no rule, instead. In a durable checkpoint the keep row also needs
`"due": "YYYY-MM-DD"`, at most seven days after the item was first kept; the
pass records it, fails while an item is past its due date or the carry size is over
the carry limit, and exempts a wait on another person from the seven days and from
overdue (see the checkpoint skill). Record and checklist file accept and echo `due`
without requiring it, and write no keep record.
Use a unique in-range integer index and a nonempty string reason. Retention rows
are validated before any binding call and preserve the complete item, producing
identity and decision provenance. They call no binding and create no receipt or
settlement. The filing report keeps the reason; wrap reports them as kept,
never externally saved.
Ticket requests accept an object anchor, an omitted anchor, or null. A non-object
anchor fails before lookup, even with an explicit destination; keep the original
item and identity rather than parsing a string anchor.

```bash
python3 <package>/scripts/lib/checklist.py record --user-profile <profile> \
  --handoff <items.json> --filing <outcomes.json>
```

Use checklist's `file` operation at wrap; it runs the same record writes.
Standalone record keeps the caller's `resume.next_action`; only the wrap sets `Session finished.`.
The module executes commands and returns the updated handoff payload, including
its filing report, on stdout even when a write fails. Preserve that payload
through checkpoint before reporting an error. Never run record-write commands
separately or use numeric `settle` acknowledgements for record items.
With no command for a kind the item stays carried with a warning; it does not
fail the wrap. Bound failures or uncertain writes keep the item and fail wrap.
No store is supplied by the package.

The user profile's optional `record_writes` object maps each kind to
`{"command": ["executable", "argument"]}` or a shell-quoted command string.
Commands are executables, not slash skills; the module parses strings as argv
and never runs a shell. Null or omitted kinds are unbound. Repository profiles
cannot bind record writes. The retired `bindings.record` shape is refused.

Every invocation reads one JSON request on stdin and writes one JSON response
on stdout. A regular filing request contains `operation` (`lookup` or `write`), `kind`, the
`item` as filing judged it (send it unchanged), the chosen `filing` row, and `identity`:
`{"session_id": "producer", "produced_at": "original time", "text": "original context"}`.
Lookup returns exactly `{"status": "not_found"}` or
`{"status": "found", "receipt": {"identity": <same identity>, "destination": "durable location"}}`.
Write returns `{"status": "saved", "receipt": <same receipt shape>}`.
An explicit store rejection returns `{"status": "failed", "error": "reason"}`.
A receipt must match the entire identity and name a non-empty destination.

Before every write the module looks up the identity. A found receipt is reused
without writing. A failed or malformed lookup keeps the item and fails wrap.
If a write ends without a usable receipt (including timeout or invalid output),
its outcome is uncertain. Retry with the unchanged item: lookup must succeed
before another write is attempted. Stores must make identity lookup durable and
make their writes idempotent for that identity, including concurrent requests.

Sweep undo sends the same command a `reverse` request instead of a filing
request. It contains the kind, original identity and receipt, original run id,
and original write operation. It returns `{"status":"reversed"}` or
`{"status":"conflict","reason":"..."}`; a conflict preserves the changed
destination. See the full request contract in
[INTERFACE.md](../../INTERFACE.md#record-write-protocol).

At wrap the checklist agent composes the session summary from every history
entry and close outcome in the chain, storing it in `resume.session_summary`.
Record writes never compose or replace it. A standalone record run does not
compose a wrap summary or print a wrap report.

Projects requests additionally receive `session_summary`, `close_outcomes`, and
`touched_projects` from the handoff's resume block. These fields are outside the
item identity and are passed unchanged to both lookup and write. Project items'
`anchor.project` references join the carried `resume.touched_projects`; the ledger
retains these through compaction and pickup. The agent files project session-log
items after the wrap summary is ready, so project history describes the whole
chain. At wrap project writes run after ticket writes and a successful touched-ticket
read. A failed reread makes project items pending without lookup or write. New
close outcomes also block project writes until the agent rewrites the summary;
the returned `resume.summary_rewrite_required` keeps that requirement across
retries. Keep the returned payload and reuse unchanged item identities.


## Owed work

When the plan's record step has `owed_asks: true` (the user profile's setting), every
R2 and R5 row also says `"owed": true` or `"owed": false`. Owed means someone still
has to do the work; a progress note or finished work is not owed. A row without the
field fails and its item stays carried. Name who owes it in the item's `owed_by` when
known.

The module files each owed item's ask itself, after the ticket write, through the ask
binding run as an executable command. Never deliver these asks yourself. The item
settles only with both receipts, and the handoff's `resume.ask_links` then links the
ask. If the ask fails or no ask binding is set, the item stays carried: give it the
same R2 or R5 row, with `owed: true`, next time, and only the ask is filed. Until its
ask has a receipt, an R1 or R6 row for an item whose comment or ticket was written, or
may have been (`uncertain`), is refused: that write is no reason to drop it. Recorded marks and equivalent short ticket references, ticket URLs or comment URLs
likewise cannot replace an unconfirmed ask while owed asks is enabled. Text-only
legacy entries and identity-bearing copies receive the same protection; disabling
the setting permits valid ticket-only settlement. See
[INTERFACE.md](../../INTERFACE.md#owed-work-asks). Claude Code and Codex behave the same.

Keep the returned `original_request` unchanged, including one inside `writer_ask`.
It is the complete request and original writer proof, not a prompt to rewrite.
Retry through the module with the returned item; preserve nulls and omitted fields,
and keep recommendations outside the request. An older attempted ask without proof
stays carried with its refusal; never rebuild missing fields from prose.

A `commitments` read may file asks and return `settlements`, which pickup applies,
so a caller that must not write skips it with `--no-commitments`. `ticket_status`,
`open_ticket_search` and `waiting_status` stay read-only.

## Ticket reads and close outcomes

Record every ticket read, changed, or closed as touched as it happens, including
reads through the record-read binding. Both tools use the shared ledger command:

```bash
python3 <package>/scripts/lib/handoff.py ledger-ticket --session-id <current-session> \
  --ticket <durable-ticket-reference>
```

The shared tool hook also records a string `ticket` or a `touched_tickets`
array of references from structured tool input or output. For tools without
these fields, call the ledger command for every ticket read, changed, or closed.
Keep one stable reference per ticket. Ticket items' `anchor.ticket` is recorded
automatically when the package files them. No provider-specific command parsing
or ticket discovery runs in the package.

A ticket write or found lookup may additionally return `tickets`, an array of
states for every ticket it read, changed, or closed. Each state has `ticket`
(the same stable reference) and `state` (`open` or `closed`). A closed state
must include `close_outcomes`, empty when it has no milestone or epic:

```json
{"ticket": "https://github.com/example/project/issues/7", "state": "closed",
 "close_outcomes": [
   {"kind": "milestone", "title": "Launch", "state": "closed", "done": 4, "total": 4},
   {"kind": "epic", "title": "Session records", "state": "open", "done": 3, "total": 5}
 ]}
```

The package adds `triggering_ticket` and `produced_at` to each close outcome,
using the optional state's `closed_at` timestamp or the current time, and writes
it to the session ledger immediately. Lookup must return the ticket facts with
a reused receipt too. Checkpoint retains ledger facts in `resume.close_outcomes`
and `resume.touched_tickets`, so compaction needs no agent-supplied copy.

At wrap, `file` also sends the ticket record write exactly
`{"operation": "read", "kind": "tickets", "tickets": [<touched references>]}`.
It must return `{"status": "read", "tickets": [<one state per requested ticket>]}`.
It re-reads only those tickets, including any references carried in the handoff.
Return the milestone and epic state already reported with each ticket; do not
query any other ticket, milestone, or epic. A failed or malformed read fails
wrap and retains the handoff. `record` alone does not do this wrap re-read.
Every closed-ticket response must supply a valid `close_outcomes` array, even
when that ticket already has stored outcomes. Both a reported close and a wrap
re-read validate all returned outcomes before adding any of them. Individual
outcomes matching the same triggering ticket, kind, title, state, done, and total
are reused with their original time; distinct outcomes are added, including for
an already-recorded ticket. With no touched tickets no read is made.

The report's first field, `outcome_line`, is composed only from stored close
outcomes. With none it is exactly: "No milestone or epic closed or moved this
session." The agent-authored summary stored in the final handoff follows in the
next field.

## Decision records

Decision capture finds every user decision in the conversation and carried items
and suggests one decision record per decision. Checklist always runs it; checkpoint
runs it with `durable`. When the user says "capture decisions", run this record
step for decision items only: the same finding and filing, then `record`, now.

A user decision item keeps `type: "decision"`, its unchanged identity, `entry: "record"`,
`author`, `author_role: "user"`, `user_statement` (the user's exact words), and
`location` (a link or message reference to those words). Its `decision_record` holds
`scope` (exactly one of area, repository or project), `title`, `text`, `options`
(an array, possibly empty), and `why`; optional fields are `date`, `rule_link`, and
`supersedes`. Never substitute an agent's paraphrase, relay or inferred preference
for the user's words. An unclear statement, question or request for options gets
one R3 ask with `ask_text` quoting the statement and explaining what is unclear,
and give choices. Never ask only whether it may be recorded.

File a clear statement under R7 through the `decisions` record write, whether or not
the user is present. The statement is the approval; the filing row's
`approval_source` is its `location`. List recorded decisions in the attended reply
so the user can correct them. Missing words or source keep the item carried and
name the missing field. The writer looks up the identity first; an existing record
settles it without another write or ask. A failed write keeps the item and its error,
without a confirmation ask. If the writer cannot place a scope and returns an ask,
carry and deliver that specific ask as `writer_ask`. The documents record write
refuses every decision and names the decisions kind.

An agent decision tied to no ticket is an agent decision log entry: `entry:
"agent_log"`, `author` (the agent), `author_role: "agent"`, and `decision_record` with `scope`, `text` and
`why`. File it under R7 without approval. An agent decision tied to a ticket stays
an R2 comment on that ticket through the tickets record write; the decisions kind
refuses an item with `anchor.ticket` or a top-level `ticket`. Any decision not marked as the agent's is the
user's; other record kinds still require their own explicit approval.

A change log entry has `record_kind: "logs"`, `author`, and `change_log` with
`scope`, `subject` and `text` (optional `date`, `links`, `subject_link`). It files
under R7 through the `logs` record write without approval.
The entry holds the dated history. When a wiki page owns the current fact, correct
it by the contract's [current-state edit](../../contracts/karpathy-wiki.md#current-state-edits);
filing the entry does not authorize that edit.

This contract is identical in Claude Code and Codex.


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
