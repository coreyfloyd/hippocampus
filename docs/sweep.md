# Sweep command

Sweep finds abandoned sessions and writes a concise sweep report. Act and undo also keep a complete sweep journal for recovery. Invoke
`/hippocampus:sweep <directory-or-all>` in Claude Code, or ask Codex to use the
`sweep` skill with that scope. Both use the same skill and standard-library
command. A directory includes every handoff for its repository, across sibling
worktrees. Outside a repository, only that exact directory matches. `all`
includes the whole local handoff store, including legacy handoffs without a
subject (reported under `unknown directory`). Archives are not scanned. An
existing handoff whose `resume.open_loops` is null is read as carrying no items,
with a warning, as the catch-up pass reads it.

A session is abandoned only when its newest handoff or transcript write is
strictly older than the idle threshold. Both Claude Code transcripts and Codex
active and archived rollouts count. A transcript store that cannot be inspected
prevents filing for that run and is reported. Malformed handoffs are reported
with their paths and reasons and left in place. Discovery executes no binding.

An act plan is incomplete until its completion rounds finish. Run
`python3 scripts/lib/sweep.py verify-complete --journal <journal-path>` as the
final check. Scheduled callers must require its zero exit in their own workflow;
neither a report path nor a finished agent turn proves completion.

## Configuration

Add a `sweep` object to the existing hippocampus configuration file resolved by
`HIPPOCAMPUS_CONFIG`, else `$XDG_CONFIG_HOME/hippocampus/config.json` (default
`~/.config/hippocampus/config.json`). Other configuration is preserved.

```json
{
  "sweep": {
    "mode": "watch-only",
    "idle_days": 2,
    "open_session_checks": [],
    "new_ticket_limit": 10,
    "report_location": "~/sweep-reports",
    "archive_retention_days": null,
    "batch_size": 50,
    "apply_limit": 10
  }
}
```

`mode` defaults to `watch-only`; the user can switch it to `act` to plan
filing for an agent to perform through their bindings, then complete the run
and move handled handoffs to the archive. `idle_days` is a non-negative finite number. `report_location` is a
directory; absent, reports go to `sweep-reports` beside the resolved handoff
store. A report location inside the handoff store is rejected. The handoff
store itself follows `HANDOFF_STATE_DIR`, then `handoff_dir`, then the existing
default. No handoff migration is performed.

`open_session_checks` is a list of command strings, default none. Each command
prints whitespace-separated session ids; the union is open. Commands run as
binding commands (`INTERFACE.md` §6 Binding commands): no shell, with only a leading path prefix expanded, and have the configured binding timeout. Nonzero exits,
timeouts, and commands that cannot start prevent every session in scope from
counting as abandoned; the report names the command and error. Successful checks
and their ids are recorded too. Checks must be read-only, including in watch-only.
For example, replace `REPLACE_WITH_SESSION_COMMAND` with a read-only command
that prints active session identifiers:

```bash
REPLACE_WITH_SESSION_COMMAND
```

Every state the command reports counts as open.

Represent the command as an explicit Python argv list: the executable is the
first string, and each argument is a separate string. Replace
`REPLACE_WITH_SESSION_COMMAND` with the executable path and
`REPLACE_WITH_ARGUMENT` with an argument; add further strings as needed, or
remove the argument string for a command that takes none. A single argument
containing spaces stays in one string. Do not put a whole command line in the
executable string.

Put that argv list in the Python wrapper below. The configuration stores the
wrapper as a JSON string, so its double quotes must be escaped. For example,
an executable `session-tool` invoked with `list` uses
`["session-tool", "list"]` in the wrapper:

```json
{
  "sweep": {
    "open_session_checks": [
      "python3 -c 'import subprocess; subprocess.run([\"REPLACE_WITH_SESSION_COMMAND\", \"REPLACE_WITH_ARGUMENT\"], check=True)'"
    ]
  }
}
```

The command runs without a shell or pipeline. If inspection fails, it exits
nonzero so sweep prevents sessions from counting as abandoned. Session managers
can implement the same command contract. `new_ticket_limit` (a non-negative
integer, default 10) and `archive_retention_days` (default null, retention off)
control creation capacity and optional archive deletion respectively.
`batch_size` (a positive integer, default 50) is the sweep batch: how many
items a run offers for judgment. `apply_limit` (a non-negative integer, default
10) is the apply limit: how many items, lessons and knowledge together, one run applies. See
[Sweep batch and re-offer record](#sweep-batch-and-re-offer-record).
Retention runs only through the separate `retention` command described below. Watch-only creates no ticket and
deletes nothing, regardless of these values. Act mode never deletes a
handoff; it can remove eligible linked worktrees and their local branches. `binding_timeout_seconds` defaults to 30; it
must be a positive finite number.

## Command and judgment contract

From the package root:

```bash
python3 scripts/lib/sweep.py inspect --scope all
python3 scripts/lib/sweep.py run --scope all --decisions /example/decisions.json
```

`inspect` prints candidates as JSON and writes nothing. Candidates include the
original handoff, directory, session id, latest activity, idle seconds,
abandoned status, and every item's identity. Identity consists of the producing
session, production time and text. Legacy items without provenance use their
source handoff's session and timestamp, falling back to the filename and file
write time. No item is identified by its array position.

Each inspected item has `identity_occurrences`, the number of times its identity
appears within that handoff. More than one occurrence is ambiguous, including
exact copies: fields outside the identity can affect filing, and the sweep
does not guess which copy a judgment meant. For a swept handoff, all copies
remain visible with the outcome `ambiguous identity`, their unchanged identity and source item, the
occurrence count, and a reason requiring manual judgment. No filing rule or
action is proposed for these copies, and their handoff is kept. Zero, one or
multiple supplied decisions for an ambiguous identity all produce that same
retained outcome per copy; none is applied. Discovery repeats this check at
run time. This check is local to a handoff: carrying the same identity into a
separate successor handoff is valid and does not create an ambiguity.

The sweep skill chooses filing rules using the checklist's ordered filing
rules, then supplies an array via `--decisions`. Each row names `handoff` (the
candidate's path), copies `identity` unchanged, and supplies the checklist
filing fields: `rule`, `destination`, `reason`, `choices`, `read_status`,
`information_only`, `priority`, `priority_reason`, and `error` as applicable.
The engine uses the checklist's filing validator and binding resolution,
without executing bindings in any mode. The agent performs the reads and all
binding calls under the [plan/results contract](../INTERFACE.md#12-sweep-plan-and-results-contract). Untyped legacy items use the same fields for
every rule. For R4, `destination: "lessons"` or `"knowledge"` supplies the agent's
classification to the validator using a temporary typed copy; the report keeps
the original item and its identity. R4 with `destination: "ask"` routes pending
slot work to an ask. `--user-profile` accepts the existing JSON or
Markdown checklist profile. Unbound destinations keep their handoffs and are
reported. R1/R2/R5 reads must succeed; failed or unsupported reads remain
`read failed`, never evidence that no ticket exists. Missing decisions stay
`pending judgment`. Stale and unknown decisions fail explicitly, as do multiple
decisions for an identity that occurs only once in its source handoff.
For R2, explicitly put the selected relevant open ticket in `destination`, whether
it came from checking a carried ticket's status or from an open-ticket search.
Use the selected validated row's reference or link accepted by the configured
tickets record write, including opaque references and tickets outside the source
repository. Preserve the original item, identity and source context. Status reads
must cover the requested references; closed, not-found, unknown or unrelated
tickets cannot justify R2. Several plausible matches require an R3 ask with named
choices. An unrelated nonempty search is not permission to create a ticket.
Missing, blank or unusable comment destinations fail with a retained source and
no creation fallback; independent valid items continue. The selected target and
identity travel through the intent, lookup and comment request to the confirmed
receipt. Retries use the saved destination and receipt, without another comment.
A direct run without decisions is a watch-only inventory even with act
configured: it archives no handoff and removes no worktree.

Unattended runs never request input. With no configured checks, interactive runs require `--interactive
--open-sessions /example/open.json` on both commands. This evidence object has
`session_ids` (an array) and `method` (a description of the read-only inspection).
For early recovery, a supervisor may include `ended_drivers` in this same object:

```json
{"session_ids": [], "method": "supervisor inspected the entire process tree",
 "ended_drivers": [{"run_id": "reserved-run", "driver_session_id": "original-driver",
                    "ended_at": "2027-01-02T06:00:00-07:00", "descendants_ended": true}]}
```

This statement confirms the driver process and every descendant ended. It must
name exactly one run, matching the reservation and its original driver. The end
must be between the run start and now; both the journal and every driver
transcript must exist and have no write after it at takeover. On subsequent
completion rounds, only the successor's exact saved recovery revision may have
a newer journal time; a changed journal or later driver transcript invalidates
that exception. Current open-session evidence
must omit the driver and every configured check must succeed. Invalid,
conflicting or incomplete proof grants no recovery. Supply fresh evidence at
inspection and completion; do not reuse a saved statement as a fresh inspection.
Without a statement, the six-hour quiet rule is unchanged. Same-driver
continuation, completed-reservation release and user-only undo are unchanged.
Early recovery uses the same intent lookup and receipt reconciliation before
any write, for Claude Code and Codex in either direction. No supervisor is required.

With configured checks, `--interactive` uses their results and agent evidence
is optional. An empty result is explicit. The journal keeps that evidence; the report lists open
sessions with their idle time. The skill presents the choices `wrap it`,
`leave it`, `close it` directly for open idle sessions. This command neither
waits for those choices nor acts on them. An open or recently active session
also protects a worktree from removal, including when its directory is inside
that worktree. In act mode an idle open session raises one ask, or presents the
choice directly through the driving agent without invoking the ask binding.
The agent returns a receipt for that presentation in completion.
`open-session-asks.json` beside the reports records session ids and the activity
at which asks succeeded or choices were presented. A later run suppresses that
ask until a newer handoff or transcript write. Unbound or failed writes retry;
uncertain writes first query identity existence. Watch-only never updates this
record. The sweep never reads ask answers or wraps or closes a live session.

`run` acquires an exclusive nonblocking lock on the handoff store's directory
inode before discovering candidates. It writes no lock file; when the store
is absent it locks the nearest existing ancestor conservatively. A concurrent
sweep over the same store exits 2 with `already running` and writes nothing.
Other command/configuration failures exit 1. Successful inspect/run exits 0;
a watch-only run prints its report path. An act plan or completion prints JSON
with separate `report` and `journal` paths, run id, phase and work list. Source parse failures appear inside
the report, so they do not prevent reporting the remaining sources. An item's
planning or validation failure also stays in the report: its outcome is `failed`,
with the source item, unchanged identity, chosen rule/destination and error. Its
handoff is kept, and the run continues with other items and handoffs. Exit 0 means
the report was written; read its outcomes to distinguish failures from proposals.

## Sweep batch and re-offer record

A run offers at most `batch_size` distinct items for judgment: items offered fewer times
first, then oldest first by the time each item was produced, so items that keep
failing never crowd out items not yet offered. Only unambiguous items of abandoned sessions count.
`inspect` marks each item `offered` or `judged`, and its `batch` object
names the batch size, the items offered and the items judged in earlier runs.
An item copied into several handoffs (each resumed session carries its predecessor's
items) takes one place: one copy is offered, its other copies name it in `copy_of`,
and the decision for one copy applies to every copy that has none of its own.
Copies that plan the same step share one intent, which uses the first copy's
destination and choices. Copies bound for different record kinds keep separate
intents.
The agent judges only offered items. An item neither offered nor decided has the
outcome `not offered`, and its handoff is kept for a later run.

An act run records each decision it held in the re-offer record,
`judged-items.json` beside the reports, keyed by item identity. A judged item is
never offered again: a later run plans its recorded decision once more, so an
item held back by the new-ticket limit or the apply limit is filed or applied
by a later run without a new judgment, and an identity lookup still precedes
every write. An item whose read failed, whose decision failed validation, or that
was offered and left undecided, is not recorded as judged; the record counts the
offer, and the item is offered again behind items offered fewer times. A recorded
decision that no longer validates is removed, so its item is judged again. An
undo that restores a handoff removes its items from the record, so they are judged
again; a handoff left in the archive by a conflict keeps its records. A record
that cannot be read stops `inspect` and `run` with an error naming the file:
repair it, or delete it to have every item offered again. A run over
`all` with no discovery errors drops identities no handoff carries any more.
Watch-only reads the record and never writes it, so repeated watch-only runs
show the same batch. The same holds whichever scheduler starts the run.

With the auto-apply setting on, at most `apply_limit` items a run would apply,
lessons and knowledge together and oldest first, are planned. Copies of one item in
several handoffs count once, since its shared ledger settles them together. Each item
beyond the limit stays `carried` with `apply_limited: true` and a reason, its handoff
is kept, and a later run applies it. A lesson proposed for a protected target takes no
slot while its target file's content matches the hash recorded with the proposal: it
stays `carried` with `protected_proposal: true`, and its recorded ask is raised again
until delivered. Once the target changes, the lesson is assessed again.

Every run report displays batch counts; the act journal keeps the `batch` object: `batch_size`, `items_offered` (distinct items),
`copies_offered`, `items_judged_earlier`, `items_left` (distinct items still to judge: not offered,
offered and left undecided, or offered again; judged items held by the new-ticket
limit or the apply limit are not counted, as later runs file them without judgment), `decisions_left`
(the decisions among them), `apply_limit`, `apply_limit_reached`,
`items_over_limit` (every kind) and `lessons_over_limit` (lessons only). A store with every item judged reports `items_left: 0`.

## Sweep report

Every run writes a concise Markdown report: `<run-id>.md` for run,
`<run-id>.undo.md` for undo, or `<uuid>.retention.md` for retention, under
`report_location` outside the handoff store. It shows identity, phase, batch
counts, judged actions with receipts, errors and one reason per retained source.
An item appears once even when several recovery views share it. Empty sections,
unoffered item rows, full pending inventories and embedded machine data are omitted.
The number and text size of unoffered items do not add detail rows; numeric counts
use fixed-width fields. Report size still grows with judged work and kept sources.

Act and undo also write `<run-id>.journal.json` and
`<run-id>.undo.journal.json` respectively. These are the authoritative sweep
journals. Each JSON envelope contains `format: "hippocampus-sweep-journal-v1"`,
`report` (the associated absolute Markdown path), `revision` (a positive committed
revision) and `payload` (the entire existing operation state). Read the JSON
journal directly; never parse Markdown for recovery. The report names its journal
and revision. It can be stale or missing without losing recovery state.

The act payload keeps `run_id`, mode, phase, host, times, scope, checks, errors,
`batch`, discovery including unoffered candidates, directory outcome views,
work and undo records. Its directory arrays retain every detailed filing outcome,
including pending, ambiguous, failed, read-failed and unbound items, plus original
identities, commands, bindings, attempts and receipts. Repeated recovery views
remain intact and shared work rows are rehydrated by write identity on completion.
Original discovery candidates retain compact `items` with only `identity`,
`offered` and `judged` marks for joining filing outcomes by source and identity.
These marks survive every completion round; newly discovered sources do not
enter the original batch. Full item bodies are omitted.
Undo preserves original receipts and reversal commands. The journal still incurs
full-state rewrite costs.

Watch-only and retention write only the human report, with no journal, embedded
payload or reservation. Nothing reads these reports for completion or undo; a
watch-only run no longer leaves its full proposal inventory on disk.

At every durable save the journal is atomically replaced before the report is
published, reusing the existing exclusive temporary write, flush, fsync and replace
sequence. This is not a cross-file transaction or a new power-loss guarantee.
The store reservation contains exactly `run_id`, `mode`, `journal`; it follows the
journal across configured report-location changes. Completion and undo validate
that journal's format, identity and observed shared state before effects. Missing,
corrupt, symlinked or inconsistent journals fail without clearing the reservation
or changing sources. Existing journal/report symlinks are refused before publication.

A journal or report save failure exits nonzero before the next effect. After a
journal commit, a report failure names that committed journal and keeps or publishes
the reservation, at planning, each pre-removal/archive/restore save and completion
end. Re-run the same command: a plan retry republishes a missing or stale report
and returns the reserved work without replanning; completion retries refresh the
report before releasing a completed reservation, without repeating confirmed
writes; `run` over a completed act journal releases it too. Otherwise complete
the reserved run as [Act mode](#act-mode) describes. Do not discard reservations or intents. Restoring an
arbitrary older same-run journal copy is not authenticated rollback: no external
revision authority detects every manually substituted old copy.

`dry run` means a proposal; nothing has been filed, dropped, archived, or
removed. An uncommitted-files ask names the session, directory and files and
always keeps its handoff. Proposed archives require every item to be fileable
or droppable and no unbound ask. Proposed worktree removals require a linked
checkout with no changed/untracked files and its branch contained in the
locally observed remote trunk; plain removal is explicitly unattempted.
The main checkout is never proposed for removal. Failed checks raise proposed
asks. Git remote refs are not fetched or changed by watch-only.

The sweep and catch-up check open copies across the entire handoff store, even
when the sweep is scoped to one directory. An unreadable or unparseable handoff
holds back closing hidden copies by their own values; their rows name that handoff
and remain dry run until it can be read. The sweep keeps their handoffs.

A spilled handoff can hold copies the carry step hides because their own values
settle them (`applied`, `applied: committed abc123`, a `done` status). For an
abandoned session, `inspect` and the report list each under `terminal_closed`,
and the handoff row counts them. Watch-only only lists them (`dry run`). Act mode
writes one settlement receipt per identity (`settled_by` `sweep`) and reports
`closed`. An open copy of the identity in any handoff in the store, or in that
session's ledger, keeps it open, a handoff that could not be read included when
its JSON parses. An identity also offered with a judgment in the same run is left
to that judgment: not closed by its own value and not listed. A handoff that
spilled nothing is read as
before: its written copies are offered for judgment. This applies to Claude Code
and Codex.

A run with no work still writes a report with `nothing_to_do: true` and
`Nothing to do.` This is distinct from a run with parse or discovery errors.

## Apply lessons and knowledge

With `auto_apply: true` in the knowledge profile, a sweep stops
carrying lessons and knowledge forever. It uses the same rules as a wrap:

- Watch-only applies nothing. The report's `would_apply` lists what act mode would apply, and
  `already_settled` lists what a ledger already settles, found by the same read-only ledger search.
- In act mode, each lesson the agent recommends is written and committed, one commit
  each, and each recommended skip is dropped. Wiki captures and retained sources and
  outputs under the knowledge root are checked and recorded. A fact about the user
  becomes an ordinary ask and is never saved by the sweep. So does a new-skill lesson: no
  skill is created without the user's yes, and the report lists its ask, not an applied lesson.
  A delivered new-skill ask does not settle the lesson: the ask's row is `written`, the
  lesson's row stays carried, its handoff is kept, and an ask delivered or answered in any
  ledger is not raised again. Each later act run sends the lesson to the agent's
  assessment, whose row carries the user's answer from the ask binding once there is one,
  as at a wrap: `create the skill` hands it off once, with `skill_creator` on its row, the
  proposal to hand to the running tool's skill creator, and the ledger marks it
  `creator_handed_off`. A hand-off is not a receipt: the lesson's row stays carried and its
  handoff kept, and every later run reports it waiting for the skill
  (`skill_creator_waiting`, its reason naming the handoff that keeps the proposal), never
  handing it off again, whatever answer the ask binding repeats, until an assessment
  `skip` reports the skill written. Any other answer drops it; another hand-off takes a
  new lesson, proposed by a later session, with its own ask.
- Each item's receipt names its commit, or its destination when it has none. A handoff
  is archived once every item has a receipt, a drop or a delivered ask, apart from a
  new-skill lesson's.
- Lesson commits go through the persist binding before the run ends, with the wrap's
  single retry, once persist confirms. With persist unbound or unconfirmed, or a push that
  still fails, `lessons_not_pushed` says which commits were not pushed and why, and the
  handoff is kept.
- Each outcome stays in a session ledger, and the sweep searches every ledger, so a later
  sweep skips what landed, delivers what did not, and never repeats a delivered ask. What a
  wrap or an earlier run settled is listed under `already_settled`, not as this run's work.
  A malformed ledger row, including an unknown status, is named in the report's errors and the
  rest of that ledger is still read; the item it names is carried until the row is repaired.
- An always-loaded lesson's ask is raised only after its commit is delivered; while the commit is
  not pushed, the handoff is kept and no ask goes out.
- Completion reads the open-session evidence passed on that call, and current activity, before it
  applies anything: an item whose session is open again is carried, nothing is committed or pushed
  for it, and its handoff is kept. A commit made in an earlier round of the run whose session is
  open by the time persist confirms is left unpushed for a later sweep.
- When several handoffs carry the same lesson or fact, the run plans one intent to apply it and
  raises at most one ask; each copy shares the result, and a failed one keeps every handoff.
- Undo leaves this run's applied lessons and captures in place and lists them, with their
  commits, in the undo report. Revert a lesson commit through the repository's normal delivery.

The lesson routing's `lesson-policy: propose` still wins for lessons: they are carried and
the row's reason says so. An unreadable lesson routing stops only lesson applying and is listed
in the report's errors. With the setting off, a sweep carries both as before. The
[plan/results contract](../INTERFACE.md#12-sweep-plan-and-results-contract) has the fields.

## External scheduling

The package ships no scheduler. For example, a user-owned cron entry can run a
local agent driver daily. Replace the paths with an installed package and your
existing unattended driver; the driver invokes the sweep skill and supplies
its judgments, performs binding calls, and supplies their results to completion:

```cron
0 3 * * * /absolute/path/to/agent-driver 'Use the sweep skill with scope all unattended'
```

For a deterministic inventory without an agent's filing judgments, schedule the
command directly instead:

```cron
0 3 * * * /usr/bin/python3 /absolute/path/to/hippocampus/scripts/lib/sweep.py run --scope all
```

Scheduled act runs require this agent driver; the direct command without
decisions remains a watch-only inventory even when act is configured.

The driver's environment must resolve the same configuration and local handoff
store as interactive use. No session, transcript, handoff, binding destination,
or worktree is modified by either watch-only route. Review real-directory
reports and their rule choices before switching configuration to act mode.

## Act mode

Act mode needs an agent. `inspect` stays read-only; `run --decisions` journals
validated write intents before returning a machine-readable plan. It performs
no binding call, archive or removal. Missing judgments and read failures keep
their handoffs. The driving agent follows the profile's existing `command` and
`instructions` for each binding, as during wrap. No executable adapter or
binding stdin/stdout protocol is required.

```bash
python3 scripts/lib/sweep.py run --scope all --decisions /example/decisions.json --user-profile /example/profile.md
python3 scripts/lib/sweep.py complete --run-id <run-id> --results /example/results.json
```

The plan includes stable write ids, operations, identities, sources and
operation fields. An item carried by several handoffs is one intent per
operation (copies bound for different record kinds keep separate intents): the
other copies' report rows name it in `shares_ask` and take its result, so each handoff is archived or kept as if its copy had received that
result, and an open session's copy stays protected. The agent performs record reads and the open-ticket search
before choosing R5: one match becomes R2, several become an R3 ask. Successful
`read_status` is agent evidence; the engine does not repeat the read or search.
The R5 search uses the read-only `record_read` skill's `open_ticket_search`
request. After a validated empty search, the shared skill calls the read-only
`resolve-destination` command with the same scope/open-session evidence and a
`--decisions` array of `handoff`, unchanged `identity`, and `search_response`
(the complete JSON response as a string). The command accepts only unique,
currently offered items. It validates the response itself: unknown reads return
`read failed`, nonempty results return `matches`, and neither resolves a creation
repository. Empty results resolve usable hosted anchor references first (ticket
URL, `owner/repo#number`, or project `owner/repo`/hosted URL), else the producing
session's repository root and working directory. `origin` wins, else the sole
remote; local remotes and directory names supply no hosted identity. A supported
explicit anchor can own cross-repository work; the agent confirms ownership.
Conflicting/unsupported anchors, missing/unreadable checkouts, ambiguous remotes
and conflicting source repository identities return `unresolved` with a reason
and choices. The runner's checkout is never a fallback.

A `resolved` result supplies `repository` for the agent's R5 `destination`, plus
its recommended priority and reason. An `unresolved` result becomes an explicit
R3 ask naming the item and uncertainty, through the configured ask owner and
identity lookup. Failed/unbound asks retain the source; retries reuse a saved
receipt. The resolver's `outcome` is evidence, not a filing field: build a new
decision with the returned `handoff` and `identity`. This step runs no binding,
chooses no semantic filing rule and does not loosen ticket-writer validation.
Filing uses `record_writes.tickets` for new tickets and comments, and
`record_writes.documents` for document
changes. The plan carries the selected command; undo retains it with the receipt.
Before every write the agent checks the selected record write or ask binding's durable identity
index. Bindings store the identity with each write, covering closed destinations
and successor handoffs, and prevent concurrent or delayed duplicates. Found
identities return `already_written` with their original receipt and destination.
A failed identity lookup blocks writing.

Original-request proof remains in journal items and ask follow-ups, separate
from record payloads. Sweep checks the existing local request-proof ledger before
exposing a retry and before accepting its result. The agent uses the exact proven
original request, command, working directory and owner with the shared ask
lookup/write lock, including when the current ask binding changed or was removed.
The selected profile still governs owed-ask policy. An original ask needs its full
saved receipt with matching identity, destination and original owner; missing,
changed or unverified proof keeps the source without a replacement ask.

Completion takes an array of write ids and results: `written` or
`already_written` (receipt and destination), `failed` (error, no write occurred),
or `uncertain`. Missing results are uncertain. It records the results, rechecks
sources and repository/session protections, attempts worktree removals, and
archives only fully handled sources. Completion commits the journal before and
after each effect outside it (a lesson or knowledge write, an ask ledger or ask
history write, a lesson push, a worktree removal, an archive) and once as the
call ends, not once per result. **After an interrupted call, run `complete` again
with the same results file**: a result that caused no effect may not be in the
journal yet, and a result you leave out is recorded `uncertain`. If a slot leaves work pending, report
`failed` with `pending: true` and its error. Completion journals the follow-up
ask. Worktree-retention and open-idle-session asks are deferred until completion
rechecks eligibility, current open sessions and activity after filing; initial
inventory proposals are never delivered as act intents. Configured session
checks rerun with no inherited command results. Interactive drivers refresh
their inspection and pass `--open-sessions /example/open.json` to `complete`.
When those rechecks require an ask, completion returns `phase: "planned"`:
the agent performs the new `intent` entries and
completes the same run again. `phase: "completed"` ends the run.

Every command takes the store lock. Between act planning and completion a
durable journal pointer beside the store (`.<store-name>.sweep-pending.json`)
reserves that entire store. Later runs, undo and retention exit `already running`
even if report configuration changes. Inspect remains available and names a held
reservation first: run id, phase, age, pending count, whether it is `leftover`,
`live` or `unknown`, why, and for a leftover run the recovery step. No planned
run is `leftover` without an open-session inspection. The skill recovers a
leftover run before sweeping: it writes nothing, completes the run with fresh
open-session evidence, real receipts where a lookup finds them, `failed` where no
write occurred and `uncertain` where one cannot be ruled out, and keeps those
items for a later sweep. A run that may be live is left alone. The rule that tells them apart is in the
[plan/results contract](../INTERFACE.md#store-reservation-and-completion-safeguards).
`run` over a completed act run releases the reservation after publishing its report.
Do not delete intents or the reservation. The reservation is released only after
finalization and successful report publication. This prevents a second run from filing the same planned item or
archiving it before the first run's results arrive.

In the act journal, `new_tickets` is **new this run**, with priority and reason; `comments_added`
names matching tickets. Retained work and errors are the `filing_outcomes` rows
whose outcome is not `written`, `already_written` or `dropped`. A save refuses a
journal another process changed or replaced since this one read it. The
default new-ticket limit is 10 across the entire run. Each planned creation
reserves capacity, except an owed R5 retry whose destination matches a ticket
confirmed by an identity-matched saved receipt in its owed-ask record: that retry reserves zero new tickets.
A proposed target alone, even a valid ticket reference, is not confirmation.
A different destination still spends capacity. This applies at zero and non-default
configured limits, without changing ask proof or settlement requirements.
Other planned creations conservatively include failures, unknown results and
identities later found to exist. One tripwire ask names affected directories
and leaves excess work unfiled. Unknown results keep their source until a later
run's identity lookup resolves them.

Asks carry the original item identity and producer, directory, linked ticket,
and choices. An unbound or failed ask keeps its handoff. Uncommitted-files asks
name the session, directory and files, and always keep their handoff. Archives
are moves, preserve file bytes, and occur only after every item is filed,
dropped or closed by its own values with its receipt written, and all asks
succeeded. A delivered ask does not clear dirty work.
Repository status must be clean both at planning and after bindings finish,
including main checkouts and handoffs naming subdirectories; failed status
reads keep the source. Discovery also snapshots source bytes and file metadata;
formatting-only rewrites, same-byte rewrites and file replacement keep the
source, even when parsed JSON is unchanged. The snapshot is checked again
immediately before the archive move.

Before proposing removal, the sweep gathers protection from every handoff for
the worktree, including subjects in its subdirectories. Recorded uncommitted
files, kept handoffs, and open or recently active sessions protect the whole
worktree. Act mode finishes filing across every directory before gathering
actual retention outcomes and checking all related handoff snapshots. It makes
one removal attempt per worktree, then archives handoffs across all directories;
removing a root does not make its subdirectory handoffs unreadable for archiving.

Act mode rechecks worktree eligibility after filing, verifies the source handoff
is unchanged, and runs plain `git worktree remove` without force. Only after it
succeeds does it compare-and-delete the local branch at its observed commit.
Remote branches are never changed. A failed eligibility or removal check keeps
the worktree and raises an ask naming its path and failed check. The main
checkout, detached worktrees, worktrees with recorded or observed uncommitted
work, and worktrees used by open or recently active sessions are kept. A removal
row records path, branch, commit, all three checks, and whether branch deletion
succeeded; a concurrently moved branch is preserved and reported. Pushed trunk
means the locally observed remote trunk ref; the sweep does not fetch. A check
failure prevents all removals for that run. Open-session evidence protects every
listed session.

## Undo and retention

Act and watch-only reports and journals stay until you prune them:
`python3 scripts/lib/sweep.py prune-reports` shows what is older than seven days and
`--apply` deletes it. A sweep can no longer be undone once its journal is pruned. The
package schedules nothing; see [report pruning](../INTERFACE.md#report-and-sweep-journal).

Only an explicit user request starts undo, in either Claude Code or Codex:

```bash
python3 scripts/lib/sweep.py undo --run-id <act-run-id> --user-started --user-profile /example/profile.json
python3 scripts/lib/sweep.py retention
```

These commands need no scope. Undo is planned separately from completion:

```bash
python3 scripts/lib/sweep.py complete-undo --run-id <act-run-id> --results /example/reversals.json
```

Undo reads the completed act journal and journals a reversal work list plus
archive restorations. Planning performs no reversal or restore. Confirmed record
and slot writes belonging to this run are included; preexisting identities,
failed/uncertain writes and asks are excluded. The agent uses the original
per-kind record write carried in the undo work entry and checks each target
immediately before reversing it:
close a ticket the run created as not planned, edit a comment to a stub, or
restore a document/slot preimage. The comment stub consists of the line
`Removed by sweep undo <run_id>`, followed by a blank line, then the original
record marker, unchanged. Never delete the comment. A retry recognizes this
run's stub by both the run id and the unchanged original record marker and
returns `reversed`. With one shared token, a manual
"not planned" close also reads as `reversed`; the binding cannot distinguish it
from the undo close. A later comment or edit on a created ticket, or a later
document edit, is a conflict and must be preserved. The check and reversal are
separate: a change made **between them is not detected**. An atomic check and
reverse binding is not required.

The agent supplies `write_id` and `status` (`reversed`, `conflict`, `failed`)
plus a reason/error when needed. Missing results are failed. Completion records
the results and restores archives under the conflict rules, committing before and
after each restore; after an interrupted call, run `complete-undo` again with the
same results file. Both commands
acquire the handoff-store lock. Undo also reserves the store between steps,
using the same durable journal pointer as act; repeating an incomplete undo
returns its original work list. Retention remains separate and never runs
implicitly during any sweep or undo operation.

An occupied original handoff path is a conflict; it is never overwritten. An
archive changed since the act run is also preserved. Worktree removal and local
branch deletion cannot be reversed by undo; their commits remain in the pushed
trunk. Undo does not re-create those worktrees. It does not change ask activity
records, delivered asks, remote branches, or unrelated record writes.

Undo writes `<run-id>.undo.md` and `<run-id>.undo.journal.json` beside the original report. The journal payload's `items`
list gives each record write and archive the outcome `reversed`, `conflict`, or
`failed` and a reason when needed. Each commit is atomic; retries
use the same reversal key (run id and receipt), so the binding must acknowledge
`reversed` for an already completed reversal even after a lost response.
Running undo again retries only failed items. Conflicts and successful reversals
are retained without another attempt. A missing archived file, including one
removed by retention, is reported as failed. Original act reports and journals are retained.

Retention defaults to off: `archive_retention_days: null` deletes nothing.
When configured, only regular `*.json` files directly in the resolved handoff
store's `archive` directory are eligible. Age is measured from the archived
file's modification time, preserved by the archive move; it is the handoff's
age, not time since the sweep. Only ages **strictly greater** than the configured
number of days are deleted; an exact age boundary is kept. Symbolic links,
nested directories, non-JSON files and every live handoff are preserved. A
symbolic-link archive is rejected. Each retention command writes one
`<id>.retention.md` report listing kept/deleted/failed files and reasons, with
intent saved before deletion. Retention removes the ability to restore deleted
handoffs; it never deletes reports or changes record destinations.


## Catch-up

To drain an old backlog of carried items, use the separate
[catch-up pass](filing-catchup.md); enabling periodic filing does not require it.

## Previous-format recovery

This release refuses old embedded-Markdown recovery state for completion and
undo, exits nonzero with a link to these instructions, and preserves old reports,
reservations and intents. There is no compatibility reader, alias or automatic
conversion. A report alone cannot recover a new-format operation. Old CLIs refuse
the new reservation with their handled missing-`report` error; that refusal is not
support for cross-version concurrent writers.

Before the new writer uses a store, finish every old pending act or undo run with
the matching old package. Keep that package and all artifacts. Use its original
configuration and handoff store, and set `sweep.report_location` to the original
report directory. Read its old report with that package, recover actual receipts
from destinations, then run:

```bash
python3 <matching-old-package>/scripts/lib/sweep.py complete --run-id <run-id> --results <act-results.json>
python3 <matching-old-package>/scripts/lib/sweep.py complete-undo --run-id <run-id> --results <undo-results.json>
```

Use the command matching the reservation's mode. Unknown act writes are
`uncertain`, never permission to repeat them; missing undo reversal results are
`failed`, never success. Continue any later results rounds with that same package
until it releases its reservation. Never delete a reservation or intents to
unblock an upgrade or switch versions against an unfinished shared store.

For an old completed run, use a matching old package and a store with no pending
new-format operation. Its `sweep.report_location` must point to the directory
holding the original `<run-id>.md` and any `<run-id>.undo.md`, because that package
resolves completed-run undo there. Only on an explicit user request:

```bash
python3 <matching-old-package>/scripts/lib/sweep.py undo --run-id <run-id> --user-started
python3 <matching-old-package>/scripts/lib/sweep.py complete-undo --run-id <run-id> --results <undo-results.json>
```

Keep original receipts and reversal commands; occupied paths and changed archives
remain conflicts. Retention deletes eligible archive handoffs only, never reports
or journals. A new-format reserved run needs its matching new package and journal;
reverting the package alone does not convert state. Do not test recovery commands
against live data.

Sweep skips exact typed and untyped identities with settlement receipts, counting them in the handoff report, including spilled items. A written typed copy kept open after an earlier receipt is named and prevents archival. With auto-apply enabled, a settled lesson or knowledge ledger entry is not offered and its delivery is completed through its native apply step.

### Sweep item endings

Every lesson or knowledge item taken up in an act sweep is applied with a receipt,
discarded with a reason, or escalated with one identity-bound ask. A first failure
is retried; a second consecutive failure escalates with the error. Missing and
uncertain results do not count as failures. Copies share one outcome and ask.
An open escalation takes no apply slot; the oldest remaining items fill the slots.
Without an ask binding the escalation is undelivered and the item is kept.
The next act sweep reads the ask status: apply authorizes exactly the stored
proposal, discard settles it, and an unreadable answer leaves it open. Protected
files are never written by the sweep; their owner chooses applied or discard.
Legacy protected asks without choices keep their existing behavior.
Approved knowledge proposals get a separate native capture intent before receipt
validation. If repeated failures produced no executable proposal, the ask offers
reassess or discard; reassess requests a fresh assessment without authorizing a write.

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

### Protection evidence

Sweep inspection, act planning and completion expose `protection_evidence`.
Watch-only reports include it in prose; act journals retain it beside intents,
outcomes and receipts. Both providers use the shared engine. Each subject keeps
its directory, source handoff and session identity, open-session and retention
outcomes, activity time and idle duration, handoff uncommitted files, live
`archive_worktree_check`, and nested subject identities. Resolve nested identities
against the other subject rows for their protections. Discovery errors and
open-session check results accompany the evidence.

Outcomes are `yes`, `no` or `unknown`. Retention is unknown during inspection,
before filing judgments. Substantive activity is unknown: timestamps cannot
prove meaningful work. Failed or absent inspection, failed Git reads, unreadable
sources and missing fields never establish cleanup eligibility. Evidence grants
no deletion permission. Existing pre-archive vetoes, source rechecks, reservations,
intent reconciliation, verify-complete, archive and undo remain authoritative.
Completion can retain conservative pre-archive observations; verify filing
independently using journal outcomes and receipts.
