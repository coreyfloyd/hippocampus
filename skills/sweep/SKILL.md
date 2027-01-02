---
name: sweep
description: Sweep abandoned sessions in a directory or across the machine, applying filing rules and writing a sweep report. Safe for unattended runs.
---

# Sweep

Use the same procedure in Claude Code and Codex. Resolve the package root from
this skill's actual directory (`../..`); the shared command is
`scripts/lib/sweep.py`. Configuration defaults to watch-only, whose only write is its report. The user
may enable act mode in hippocampus configuration. The driving agent performs
every binding call through the profile, following each binding's `command` and
`instructions`, the same way the checklist wrap does. The engine journals a
plan in a separate authoritative JSON sweep journal and records your results; it never executes bindings. See
[the plan/results contract](../../INTERFACE.md#12-sweep-plan-and-results-contract).
After results are recorded it removes eligible clean, merged linked worktrees
and their local branches and archives completed handoffs. Never write a handoff
for the sweep itself.

Take the requested directory or `all` as scope. If none is given, use the
working directory. Read the user checklist profile at `$CHECKLIST_USER_PROFILE`,
else `hippocampus/checklist-profile.md` under `$XDG_CONFIG_HOME` (default `~/.config`). Omit
`--user-profile` when absent. The existing profile binds `record_read`, the
per-kind record writes, persist slot, and the one ask command; do not invent bindings. A retired legacy record profile is refused with
the `record_writes` shape; never convert it silently.

## Inspect and decide

Run the command, replacing the package path and scope:

```bash
python3 <package>/scripts/lib/sweep.py inspect --scope <directory-or-all>
```

Unattended runs use idle time alone with no open-session checks configured.
Configured `open_session_checks` commands protect the union of their reported
session ids; any failed check prevents abandonment across the scope. They never
wait for input. With no configured checks, interactive runs first inspect the available session
surfaces read-only, then pass `--interactive --open-sessions <evidence-file>`
to both inspect and run. Evidence is JSON with `session_ids` (possibly empty)
and `method` (how the session surfaces were inspected). Never claim no open
sessions when inspection failed; report that blocker. No process is closed or
wrapped by the sweep. The report's open idle sessions have the choices `wrap it`,
`leave it`, `close it`; present these directly to the user after writing the
interactive report. With configured checks, `--interactive` uses their results;
additional agent evidence is optional. Do not wait before completing the report.
In act mode completion records the activity at which each open-session ask was
raised or presented, and suppresses repeats until a newer handoff or transcript
write. Watch-only proposes asks without recording them as raised. Never read
ask answers or interpret them as permission to wrap or close a session.

## Recover a leftover run first

When a `reservation` is held, `inspect` puts it first in its output: `run_id`,
`mode`, `phase`, `age_seconds`, `pending`, `journal`, `state`, `reason` and
`recovery`. Read it before judging anything; `run` refuses while it is held. This
applies to Claude Code and Codex alike.

A live run is told from a leftover one by an open-session inspection and the
driver session the journal recorded when the run was planned. With no configured
`open_session_checks`, a driver that finds a reservation, unattended ones too,
inspects the session surfaces read-only and repeats `inspect` with
`--open-sessions <evidence-file>`. A planned act run is `leftover` only when the
inspection does not report that session and either both its transcript and the
journal have been quiet for more than 6 hours, or valid `ended_drivers` evidence
proves that driver and all its descendants ended (see [evidence](../../docs/sweep.md)).
Reinspect open sessions and both write times before using that proof. It is `live` when the session is open, either file was written within the
six-hour quiet interval without valid proof, or a driver transcript or unrelated
journal write is newer than the stated end. It is `unknown` when open sessions were not inspected,
a check failed, the journal names no session, no transcript is found, or the
reservation or journal cannot be read. A completed run whose reservation was not
released is `leftover`.

`recovery` is null unless `state` is `leftover`. For `live` or `unknown`, leave
the run and its reservation alone, do not judge or run a sweep, and report the
`reason`. A run this session planned itself is not another driver: finish it
under [Perform an act plan](#perform-an-act-plan). Otherwise only the user, after
confirming the driver has stopped, can direct recovery of it. A planned
user-started undo is never finished by a sweep.

For a `leftover` run, recover first and then sweep in the same session. A run in
`phase: "completed"` has nothing to look up: write `[]` to a results file and run
the command `recovery` names, `complete` for an act run or `complete-undo` for an
undo the user's run already finished. Then continue at step 4. Otherwise:

1. Read the entries with outcome `intent` from `payload.work` in the journal.
2. Perform no write. Look up each intent's identity through its selected record
   write or ask binding. With a real receipt, report `written` when the lookup
   shows this run id wrote it, else `already_written`. Report `failed` with the
   reason only when no write occurred: the lookup found nothing, or the intent is
   a `native_step`, which applies nothing. When a write cannot be ruled out (a
   lookup error, no lookup for the operation, an `apply_lesson` a stopped
   `complete` may have written), report `uncertain` with that reason. For
   `apply_knowledge`, look in the knowledge root for files the stopped driver
   wrote for the item since `payload.started_at`: none, `failed`; a capture
   complete under knowledge-capture's Auto-apply section, `assessed` with those
   files, so `complete` checks them and records the receipt; a partial or
   doubtful one, `uncertain` naming the files. Never invent a receipt.
3. Inspect the open sessions again and run `complete` with that run id, those
   results and `--open-sessions <evidence-file>`; never leave it to the stopped
   driver's saved evidence. Completion can add asks. Nothing has performed an
   intent your own call added: report it `failed` unless a lookup finds its
   receipt, and call `complete` again the same way until `phase` is `completed`.
4. Run `inspect` again. The reservation is gone and the unperformed items are
   kept; continue with the new sweep.

## Judge the batch

Judge only items with `offered: true`. The inspect output's `batch` names the
sweep batch: at most `batch_size` of the oldest distinct items not yet judged.
One copy of each item is offered; its copies in other handoffs carry `copy_of` and
take the offered copy's decision, so give them none. Items with
`judged: true` were judged by an earlier act run; the command plans their
recorded decision, so give them no decision. Items left out stay for a later run
and the report counts them as `items_left`.

A candidate's `terminal_closed` lists a spilled handoff's hidden copies that
their own values settle. Give them no decision: act mode closes each with one
receipt per identity and reports it `closed`; watch-only only lists it. An open
copy of the identity keeps it open, a judgment given for the same identity in
another handoff takes its place, and a handoff that spilled nothing is read as
before, its written copies offered for judgment. Report the count.

The sweep and catch-up check open copies across the entire handoff store, even
when the sweep is scoped to one directory. An unreadable or unparseable handoff
holds back closing hidden copies by their own values; their rows name that handoff
and remain dry run until it can be read. The sweep keeps their handoffs.

Before choosing filing rules for an abandoned session, check each item's
`identity_occurrences`, the number of copies of its identity in that handoff.
A value greater than one is ambiguous: skip filing judgments
for all those copies. The journal retains each copy for manual judgment and
keeps the handoff, even if decisions were supplied. Do not distinguish copies
by position or alter their producing identity. The same identity carried into
a separate successor handoff is valid and does not trigger this check.

Read the [checklist filing rules](../checklist/SKILL.md#5-write-and-validate-the-handoff--fixed)
and apply their ordered table to every unambiguous item in an abandoned session,
including untyped items and schema-version-1 handoffs. Interpret the text and disposition;
do not classify solely by item type or keyword. An observation with no outcome
is R6; a concrete deliverable needing work is R5 only after a successful open
ticket search. Mentioning a ticket is insufficient for R2 unless it is open and
the item belongs on it. A proposed change to an approved spec is R3, not R7.
Knowledge for reuse is R4; information already saved in its named destination is
R1 only with evidence from a successful read. A handoff's own claim that a user
decision was filed is no evidence: for a user decision judged R1 the sweep looks
its identity up in the `decisions` record write itself. A hit keeps R1 with the
record's receipt; no hit routes the clear user's exact words and source to R7, with
the source as approval. An unbound or failed writer keeps the item; a missing words
or source field is named. Ask once with the quote, uncertainty and choices only for
an unclear statement or a question. Never ask merely to confirm recording. With the auto-apply setting off, knowledge and lessons use the package’s native steps in unattended mode: carry
items, apply nothing, and keep their source handoffs. Native proposals do not
become an ask receipt that consumes their source items. With it on, act mode
applies them; see [Apply lessons and knowledge](#apply-lessons-and-knowledge).
At most the configured apply limit of items, lessons and knowledge together, is applied per run; the rest stay
carried with `apply_limited: true` and a later run applies them. Copies of one item in several handoffs use one
slot, and a protected-target proposal whose target is unchanged uses none.
For an untyped legacy item going to a native step under R4, set `destination` to
`"lessons"` or `"knowledge"`. That choice supplies its type for validation;
the original item and identity stay unchanged. Other rules need no added type.

Use the profile's `record_read` skill for R1 already-recorded checks,
R2 ticket status (`ticket_status`), and the `open_ticket_search` request before an R5
decision. Those reads, and `waiting_status`, are read-only; the sweep runs no
`commitments` read, which may file asks (a pickup caller that must not write skips it
with `--no-commitments`). A failed, unbound, unsupported or
malformed read is unknown: supply `read_status: "failed"` and the error. Never
write as part of those reads. For multiple plausible matches, choose R3 with
choices naming the candidates. For R2, explicitly set `destination` to the selected
open ticket's target accepted by the configured tickets record write (its reference
or link from the validated row). Do this both when checking a carried ticket's
status and when selecting one relevant open search match, including a ticket
outside the source repository. Preserve the producing identity, original text
and source context. Do not infer a target from an anchor or leave it implicit in
`matches`; the judgment itself must carry it. Opaque record references are valid;
do not construct a GitHub URL or infer the ticket from the runner's checkout.
Validate status-response coverage against all requested references before selecting:
closed, not-found, unknown and unrelated tickets do not justify R2. Several plausible
destinations require R3 with named choices; an unrelated nonempty result is not
an empty search and cannot authorize R5. Unknown relevance stays unresolved for
an ask rather than a guessed comment or creation. A missing, blank or unusable
R2 destination fails that item, keeps its source, and never falls back to R5;
continue independent valid items. Give R5
`priority` and `priority_reason`. Give R1/R6 a `reason`; only information-only R1
uses `information_only: true`. Give R3 and R4-to-ask concrete `choices`.

After a **successful empty** search, resolve the creation repository before
choosing R5. The search stays exactly `{"kind":"open_ticket_search","text":"carried item text"}`;
it needs no repository. Save an array containing the offered item's `handoff`,
unchanged `identity`, and `search_response` (the complete response as a JSON string):

```bash
python3 <package>/scripts/lib/sweep.py resolve-destination --scope <directory-or-all> \
  --decisions <search-responses-file>
```

Pass the same open-session evidence as for inspection. This read-only command
rechecks the offered batch and validates each response. `read failed` is unknown;
retain the item and supply a failed read, never R5. `matches` requires your R2/R3
judgment. Only validated empty results reach repository resolution. It uses
usable item anchors first, otherwise the source session's stored repository root
and working directory, with `origin` or the sole hosted remote. It never uses the
runner's checkout or a directory basename. Unsupported or conflicting anchors,
missing/unreadable checkouts and conflicting source repositories stay unresolved.
An explicit anchor can name work owned outside the source repository; confirm
semantic ownership yourself even when a repository resolves.

For `resolved`, construct an R5 decision with `destination` equal to `repository`,
`read_status: "ok"`, `priority` and `priority_reason`. For `unresolved`, construct
R3 with `destination: "ask"`, the returned `reason` and concrete `choices` naming
the uncertainty and how to select a repository or leave the item carried. Copy
only `handoff` and `identity` from the result; resolver `outcome` is not a filing
field. Preserve the original text and source context. Deliver this ask through
the configured ask binding and owner, using the existing identity lookup before
writing. Failed/unbound asks keep the handoff. A retry looks up the same identity
and reuses a saved receipt. Never weaken the ticket writer's required repository.
The resolver chooses no filing rule and runs no read or write binding.

When the user profile sets `owed_asks: true`, every R2 and R5 decision also says
`"owed": true` or `"owed": false` (whether someone still has to do the work; a
progress note or finished work is not owed). A decision without it is `failed`.
For an owed item, `complete` returns an `ask` intent after its comment or new ticket
is confirmed: file it like any ask and complete the same run again. The item stays
unfiled until both are confirmed, and a missing ask binding is reported on its row.
Judge an item whose ask failed, or whose comment or new ticket is `uncertain`, R2 or
R5 again, never R1 or R6, though the comment or ticket exists or may exist; an R1 or
R6 decision for it is `failed`.
An item a pickup settled from a read's `settlements` is not carried, so it is not
swept.

Prepare an array of decisions in a caller-owned temporary JSON file. Each row
copies `handoff` from the candidate's `path`, copies the item's `identity`
**unchanged**, and adds `rule`, `destination` when applicable, plus the fields
above. No position identifies an item. Example shape (replace every value):

```json
[{"handoff":"/example/state/source.json","identity":{"session_id":"example-session","produced_at":"2026-10-01T00:00:00Z","text":"Optional observation"},"rule":"R6","reason":"No stated outcome"}]
```

## Write the sweep report

```bash
python3 <package>/scripts/lib/sweep.py run --scope <directory-or-all> \
  --decisions <decisions-file> --user-profile <profile-file>
```

Pass the same interactive evidence when applicable. The command validates
choices through the checklist filing engine and checks current source identities;
a changed item requires a fresh inspection and decision. Omitted decisions stay
pending and keep their handoffs. A concurrent sweep exits with `already running`
and writes nothing. An item's planning or validation failure appears as `failed`
with its rule, destination and error; its handoff is kept and the remaining items
are still processed into the same report. Command-level errors are reported
explicitly; do not treat them as an empty store. Watch-only prints a report
path; act mode prints JSON with `run_id`, `report`, `phase`, and `work`. Read the
report. With no decisions the command gives a watch-only inventory even when
act is configured. So an act run with nothing to judge still passes
`--decisions` with an empty array; that closes the `terminal_closed` copies and
archives handled handoffs. No archive or removal happens before completion. With the
auto-apply setting on, watch-only applies nothing and lists what act mode would
apply under `would_apply`, each row with the outcome `would apply`.

## Perform an act plan

Use only the returned work entries with outcome `intent`. Each intent was
journaled before return, with a stable `write_id`, operation, unchanged identity,
producer, directory, source handoff, rule, destination and operation fields.
Each entry carries the item as filing judged it; send that item unchanged.
Keep this run id and the work list through all results rounds.
An item carried by several handoffs has one entry per operation (copies bound
for different record kinds each keep their own); the other
copies' rows name it in `shares_ask` and share its result, so add no entry,
write or result for them.

Before **each** write, including a retry, slot work, ask or successor carrying
the same identity, ask its selected record write or ask binding whether that identity was
already written. Bindings must store the identity, original run id, receipt
and destination with every write and prevent duplicate identities. If found,
return `already_written` with that receipt and destination. If lookup fails,
do not write; report failed with the lookup error. Do not infer absence from
an unsupported lookup. For R5, the successful `open_ticket_search` was performed
before deciding: one match is R2 and several are an R3 ask. Never skip it.

For absent identities, use the record-write command carried in the intent:
`record_writes.tickets` for new tickets and comments,
`record_writes.documents` for document changes. Deliver asks through the profile's
ask binding for a first delivery. A journaled `original_request` is recovery
proof, not record content: keep it in the item and ask through every results
round. Validate it against the existing local request-proof ledger using
`record_write.prepare_ask_request`; carried commands or directories alone grant
no authority. Retry with the exact proven original binding, expanded command,
working directory, request and owner, even if the current binding changed or was
removed. For executable writers use `record_write.execute`, which performs
lookup/write under the existing ask ledger lock; for tool-native delivery honor
the same proven request and lookup contract without translating its schema.
Missing, changed or unverified proof retains the item without a speculative write.
The current selected profile still governs `owed_asks` and filing policy.
For a new ask with `owner_agent`, pass that configured identifier. The
writer must store the durable agent as owner, never the user, in both Claude
Code and Codex. If the writer cannot save agent ownership, report a failed
write and retain the ask. For configured ownership, `receipt` must be a JSON
object with matching `owner_agent`, obtained by reading the saved ask; never
substitute a request echo or an opaque acknowledgement. With `routed_owner`, `receipt`
is likewise an object whose `owner_agent` names the owner the writer routed to. Even a direct
presentation needs this saved-owner proof when the ask binding configures it.
An act journal missing `ask_binding` fails before settlement and keeps pending
work; never treat that missing field as permission for ownerless delivery.
Invoke skill commands as skills; follow inline
instructions where supplied. No executable adapter is needed. Preserve the
item identity, linked ticket, choices, priority and reason. A comment inherits
the destination ticket's priority. An ask is never a ticket. For an interactive
open-session intent with `delivery: "direct"`, present its choices to the user
and record that presentation with a receipt; never infer permission to wrap or
close from a reply.

Write a caller-owned results JSON array, one result per write id:

```json
[{"write_id":"<copied-from-work>","status":"written","receipt":{"identity":{"session_id":"<producer>","produced_at":"<timestamp>","text":"<item text>"},"destination":"<actual-destination>"},"destination":"<actual-destination>"}]
```

For per-kind record writes, copy the entire receipt object returned by the
command, including any extra fields. Its identity must match the work item and
its destination must match the result. Keep it unchanged through undo. Persist and asks without original-request proof keep their existing receipt
format. An ask with `original_request` requires the complete saved receipt
object with its exact original identity and destination; validate ownership
against the original binding. Agent-owned ask receipts, configured or routed,
are JSON objects naming `owner_agent`.

Use `written` only for confirmed writes, `already_written` for identities found
before writing, `failed` with `error` only when no write occurred, or `uncertain`
when a write may have happened. Lost replies, timeouts and malformed receipts
are uncertain. For a slot leaving work pending without a write, use `failed`,
`pending: true`, and its error; completion journals its ask. Missing results
also become uncertain and keep the source. Never blindly retry an unknown
write; the next attempt first looks up its identity.

```bash
python3 <package>/scripts/lib/sweep.py complete --run-id <run-id> --results <results-file>
```

Before completion, refresh interactive session inspection and pass the updated
`--open-sessions <evidence-file>` when using agent evidence. Configured session
checks rerun automatically. Worktree-retention and open-idle asks are deferred
until these post-filing checks. For those asks in act mode, use only deferred
intents, never inventory proposals.

Keep both returned paths: `report` is concise Markdown; `journal` is complete
JSON recovery state with `format`, `report`, `revision`, `payload`. Act uses
`<run-id>.journal.json`; undo uses `<run-id>.undo.journal.json`. Only the journal
is authoritative. Never extract recovery state from Markdown. Watch-only and
retention write only their human report, no journal. Reports omit unoffered item
rows and empty sections; the journal retains every judged row and discovery candidate.

`complete` and `complete-undo` commit the journal around each effect outside it and
once as the call ends, not once per result. **After an interrupted or failed call,
run the same command with the same results file**; a result you leave out is
recorded as `uncertain` (act) or `failed` (undo).

Every save commits the journal before publishing its report. A publication
failure exits nonzero, names the committed journal and keeps its reservation;
retry the same command before further effects. Completed state releases its
reservation only after the report is published. Completion follows the journal
across report-location changes even if the report is stale or missing. A missing,
corrupt, symlinked or inconsistent journal refuses safely; do not replace or
clear it to make progress. The journal's revision exposes report freshness,
not authenticated rollback detection.

Old embedded-Markdown state is refused without conversion. Finish old pending
act/undo runs with the matching old package before using this writer on the
store, retaining all artifacts, intents and the reservation. Unknown act writes
are uncertain; missing undo reversal results are failed. For old completed-run
undo, point that package's report_location at its original reports and use a
store with no pending new-format operation. Follow
[previous-format recovery](../../docs/sweep.md#previous-format-recovery); do not
try different versions concurrently against a reserved store.

Read the returned JSON and report. If `phase` is `planned`, completion added
asks after a slot, worktree or open-session check: perform only new `intent`
entries, then
complete the **same run** again. Then verify the authoritative journal:

```bash
python3 <package>/scripts/lib/sweep.py verify-complete --journal <journal-path>
```

Both Claude Code and Codex use this check. Scheduled callers must require its
zero exit; a report path or an ended agent turn does not prove completion.
The calling job must wire this gate in its own workflow. Failed,
uncertain, unbound, ambiguous, read-failed and undecided items are retained.
Report those outcomes, parse errors, actual archives/removals, tripwire
excess items, and the report's `batch`: batch size, items left and whether the
apply limit was reached. Never describe proposals as executed work. A run with nothing
to do still writes a report. Scheduling belongs to the user; scheduled act
runs must invoke this skill through an agent driver (see
[usage](../../docs/sweep.md)).


## User-started undo and configured retention

Run undo only when the user explicitly asks to reverse a named act run. Never
start it during an unattended sweep or infer it from an ask answer. Use the
original run id and the same user profile resolution as run:

```bash
python3 <package>/scripts/lib/sweep.py undo --run-id <run-id> --user-started --user-profile <profile-file>
```

Undo prints JSON with the journaled reversal work and proposed archive
restorations; planning changes no destination or archive. For each work entry,
check its target immediately before reversing it through the original per-kind command
whose command is carried in the undo work entry. Send its `reverse` request with the
original run id, receipt, and write operation. A ticket created by the run is closed as not planned; a
comment is edited to a stub; a document or slot edit restores the saved
preimage. The comment stub consists of the line `Removed by sweep undo <run_id>`,
followed by a blank line, then the original record marker, unchanged. Never
delete the comment. A retry recognizes this run's stub by both the run id and
the unchanged original record marker and returns `reversed`. With one shared
token, a manual "not planned" close also reads as `reversed`; the binding cannot
distinguish it from the undo close. Never close
an existing ticket. Later comments or edits on a created ticket, or later
document edits, mean `conflict`: preserve the target. The check is separate
from reversal; a change between them is **not detected**. No atomic reversal
adapter is required.

Record one result per `write_id` with status `reversed`, `conflict` or `failed`,
and an error/reason when needed. An unsupported reversal is failed; do not
invent success. Use the original run id and receipt to recognize an already
completed reversal after a lost reply.

```bash
python3 <package>/scripts/lib/sweep.py complete-undo --run-id <run-id> --results <results-file>
```

Completion records results and restores archives under the existing conflict
rules. Present every reversal, conflict and failure. A newer handoff at the
original path stays untouched. Worktree removal and local branch deletion
cannot be undone; asks remain delivered. Rerunning undo retries only failed
items; conflicts and successful reversals stay unchanged. Never restore an
archive manually.

Optional retention runs separately with `python3 <package>/scripts/lib/sweep.py
retention`. It deletes nothing while `archive_retention_days` is unset. When
configured, it deletes only regular archive JSON handoffs whose modification
age is strictly greater than that number of days. Never run retention implicitly
as part of watch-only or undo. Read its report and report deletions and failures.
See [undo and retention](../../docs/sweep.md#undo-and-retention) for boundaries.

R4 native work is returned as `operation: "native_step"`, with `native_step`,
the package `command`, and `unattended: true`, when the auto-apply setting is off
or the lesson routing's `lesson-policy: propose` covers a lesson (its row's `reason` says so). Run that skill in unattended mode
with the complete original item. Return `carried` (or `nothing`, `not configured`,
`declined`, `failed`, or `uncertain` as appropriate); native `written` and
`already_written` results are rejected. No native item is archived by these
outcomes. Record and ask work retain their existing result contracts.

## Apply lessons and knowledge

With the auto-apply setting on, act mode returns R4 lesson work as
`operation: "apply_lesson"` and R4 knowledge work as `operation: "apply_knowledge"`,
each with `native_step`, the package `command` and the complete original item.
Give these items no `choices` in their decision: a row with choices is an ask
and stays carried. An item any session's ledger already settles gets no work
entry: it is never applied or asked again, and a commit not yet pushed goes to
delivery. The report lists these under `already_settled`, not as this run's work;
watch-only lists them the same way, apart from `would_apply`. A malformed ledger
row, including an unknown status, is named in the report's errors and the rest of
that ledger is still searched; the item it names stays `carried` until the row is
repaired. An always-loaded lesson's ask follows only a delivered commit.
`complete` reads the open-session evidence passed on that call before it applies
anything: pass refreshed `--open-sessions` evidence on every completing call. An
assessed item whose session is open again comes back `carried` with that reason,
nothing is committed or pushed for it, and a commit from an earlier round whose
session is now open stays `not pushed` for a later sweep. Two handoffs carrying one
lesson or fact get one apply intent and at most one ask; each copy shares the result.
An unreadable lesson routing, or a mistyped setting, stops only what it governs: those
items stay `native_step`, and the report's errors name it.

For `apply_lesson`, assess the item as improve-harness's Auto-apply section does,
with the abandoned session's handoff as the evidence, and return one row. Do not
run `apply-lessons`; `complete` writes and commits it:

```json
[{"write_id":"<from-work>","status":"assessed","lesson":{"recommend":"apply","target":"/absolute/path/to/source","change":"One-line change","evidence":"Where the handoff shows it","edits":[{"new":"Added text"}]}}]
```

A `skip` row names its `reason` and is dropped. `dictated` and `always_loaded`
mean what they mean at a wrap. A new-skill lesson's row has `new_skill: true` and
`choices`, as improve-harness's `references/new-skill.md` says; `complete` writes
nothing for it and raises its ask. Once delivered, the lesson comes back for
assessment each run: give its row `answer` exactly as the ask binding has it, every
run; `complete` decides whether it hands off. A `skill_creator` on its result row is
the proposal to hand to the skill creator; a row marked `skill_creator_waiting` is
reported waiting for the skill. Once the skill is written, give its next row `skip`
naming the written skill. A lesson for a protected target (the lesson routing's
`lesson-protected-targets`) gets the ordinary apply row; `complete` writes nothing for
it, raises one ask with the exact change and keeps it carried. New asks offer `applied` and `discard` and take no apply slot while open.
For legacy asks delivered without choices, later runs plan no apply row while
the target file is unchanged; after a target change, assess it again and return
`skip` if the proposal is already in the file.

For `apply_knowledge`, follow knowledge-capture's Auto-apply section for the item
before calling `complete`, and return its row without `index`. Do not run
`apply-knowledge`; `complete` checks it. Every file must be written after this
run started. Pass the knowledge profile:

```json
[{"write_id":"<from-work>","status":"assessed","knowledge":{"capture":"wiki","created":["wiki/topic.md"],"updated":["wiki/index.md"]}}]
```

An approval-needing row returns an assessment with `recommend: "ask"`, an
item-specific `question`, `evidence` describing what was checked, `choices`
containing `apply` and `discard`, a `recommendation` naming one choice, and a
`proposal` object holding the exact native assessment. Do not write before approval.
Use `recommend: "discard"` with a nonempty `reason` to discard knowledge.
Never ask because time ran out or the item was not examined. Different items
must have different questions. `carried`, `nothing`, `declined` and `not configured`
are refused per apply row and recorded as failures; other rows proceed.

A `read_ask` work row with `escalation` takes no apply slot and authorizes no native write. If its ask is undelivered,
return the recorded assessment to retry delivery. Otherwise use the configured
`record_read` waiting_status read for its exact receipt. Return the native
assessment with `waiting_status` (the validated response), `answer` (the exact
owner choice, also present on the matching waiting_status response row), and `reason`. An unreadable or pending answer keeps the ask open.
Apply uses only the stored proposal; discard records the reason. For knowledge,
`complete` plans an `apply_knowledge` intent with `approved_proposal`: perform that
exact capture, then return that proposal as the knowledge assessment for receipt
validation. A failure escalation without an executable proposal offers `reassess`
and `discard`; `reassess` plans a fresh native assessment, without approving a write. Protected
proposals offer `applied` and `discard`; the sweep never writes their files.
The report counts applied, discarded, escalated and failed items, with reasons.
A first failure is retried; a second consecutive failure escalates with its error.
Missing and uncertain results settle nothing and neither count nor reset failure.
With no ask binding an escalation is reported undelivered and kept. A
`user_fact` row returns the same fields it has at a wrap; `complete` adds its
ask. `written` and `already_written` are rejected for both operations: the sweep
records the receipt itself.

```bash
python3 <package>/scripts/lib/sweep.py complete --run-id <run-id> --results <results-file> \
  --knowledge-profile <knowledge-profile>
```

One bad assessment fails its own item. After applying, `complete` returns
`phase: "planned"` with new intents, in this order:

1. `operation: "persist"`, when lessons were committed and persist is bound. Regenerate
   its `surfaces` as in improve-harness, then run its `command` for each of its
   `checkouts`. Return `written` with a receipt and destination, or `failed` with its error.
   Only a confirmed result lets `complete` push what is left, with the same single retry as a
   wrap; anything else leaves the commits unpushed and the report says so.
2. `operation: "ask"`, for each fact about the user and each lesson for an
   always-loaded rules file. A lesson's ask has no choices and names the delivered commit.

Each item's `receipt` names its commit, or its destination when there is none.
A handoff is archived once each item has a receipt, a drop or a delivered ask.
With persist unbound, or a push that still fails, `lessons_not_pushed` names each
commit and why, and the handoff is kept. Report those. A later sweep delivers them
without applying anything again.

Undo leaves this run's applied lessons and captures in place: it prints them as
`applied_left_in_place`, with no reversal work, and never lists `already_settled` items. Present them with each commit;
a lesson commit is reverted through the repository's normal delivery, never by the sweep.

## Catch-up

To drain an old backlog of carried items, use the shared per-node
[catch-up command](../../docs/filing-catchup.md)
for both Claude Code and Codex; enabling periodic durable filing does not require it. Inspect the explicitly supplied store first,
supply identity-bound filing judgments, then run and retain each dated report.
Do not use ordinary sweep abandonment or worktree removal for this pass.
Items needing approval go to the configured durable ask owner with complete
proposals. A writer must return a real identity/destination receipt; asks also
confirm the saved owner. Keep source handoffs untouched. The command never
enables a job. Real cross-node filing requires its
separate coordinated proof; fixture verification does not satisfy that proof.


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

Sweep skips exact typed and untyped identities with settlement receipts, counting them in the handoff report, including spilled items. A written typed copy kept open after an earlier receipt is named and prevents archival. With auto-apply enabled, a settled lesson or knowledge ledger entry is not offered and its delivery is completed through its native apply step.

An owed R5 retry targeting a ticket confirmed by an identity-matched saved receipt
in its owed-ask record uses
zero new-ticket quota. New destinations obey `sweep.new_ticket_limit`, including
zero and non-default limits. Proposed targets and uncertain results reserve capacity,
even if the target looks like a ticket reference. Keep the existing lookup and ask-proof protocol.

### Waiting lesson delivery

When Git metadata is read-only, an accepted lesson in the knowledge root is
**written, waiting for its commit**: the working file keeps existing edits and
normal knowledge-root delivery commits it. Other repositories stay **waiting for
delivery**, with their checkout untouched. Neither waiting state consumes another
apply slot or raises a failure ask. An edit missing from both the working file
and remote branch is offered again with its reason. Only remote confirmation or
an open pull request settles the lesson.
If Git cannot confirm a written lesson and the working and remote files match,
the sweep asks whether to reassess or discard it. Otherwise an uncertain
comparison retains the waiting lesson and its error.

Whoever schedules the sweep must run
`python3 scripts/lib/sweep.py deliver-waiting --report PATH` outside the sandbox,
after the sandboxed agent ends, from the installed runtime directory with the
sweep's configuration and bindings. Installation does not update an external
scheduler. The command confirms knowledge-root commits, delivers
other listed repositories through the lesson pull-request command in an isolated
clone and temporary worktree, retains failed deliveries with their reason, and
refreshes the report and archive eligibility. Repeating it preserves receipts.
The next sweep also confirms knowledge-root lessons. No new setting is needed;
Claude Code and Codex share these states and command.

Both providers expose protection evidence through the shared sweep engine.
Unknown or missing observations grant no cleanup permission. See
[the sweep interface](https://github.com/coreyfloyd/hippocampus/blob/main/docs/sweep.md#protection-evidence).
