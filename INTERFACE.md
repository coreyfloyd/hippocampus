# Interface

What an adapter, a profile author, or another tool may rely on. Anything not listed here is
internal and may change. The vocabulary is defined in `docs/glossary.md`.

### Durable checkpoint and FILE-4H

Both tools share `handoff.py checkpoint --durable`. Ordinary checkpoint remains
carry-only. Durable mode takes explicit `--user-profile`, repeatable
`--repository-profile`, `--filing` (checklist indexed rows), and `--report` paths.
The running interactive agent executes normal checklist steps and native approval
routes, then submits continuation JSON on stdin. The writer restores retained
items, validates before external writes, looks up record and ask identities,
and settles acknowledged items. Decision records require user authorship,
the user's exact words and their source as approval, and file through the decisions record write. A lesson/knowledge
ask stays carried until native capture/application succeeds. Exit 0 means every
requested row succeeded, including already-settled rows. Omitted items and items
awaiting native capture or missing decision evidence may remain carried. Pending asks
count only with an identity-matching receipt acknowledging their owner.
Exit 1 means an error or an unsuccessful requested row, including failed,
uncertain, read-failed, unbound or unresolved filing and Scheduled report failures.
A pending record writer's scope question remains unsuccessful even when its ask
was delivered. The report and handoff retain unfiled items for retry. No session is ended,
worktree removed or timer armed by checkpoint.

For ask-bound rows only, `status: pending` plus `ask_delivery: requested`
explicitly authorizes lookup and delivery while the user's approval is pending.
The request itself is never a receipt. Plain pending, dropped, failed, uncertain
or read-failed judgments do not dispatch an ask. Already-filed asks require an
actual identity-matching receipt and configured owner acknowledgement. Delivered
native asks still retain their item pending capture/application. A deferred ask
stays carried with its original identity and judgment.

The continuation JSON must carry the pass's decision-capture result: each user
decision found as a `type: "decision"` session item, or, when none was found,
`"decision_capture": {"found": 0, "reason": "..."}` with a non-empty reason. Without
either, the pass is refused before the checkpoint is written: `errors` names the
missing decision capture, nothing is filed, and it exits 1. The report records the
accepted result as `decision_capture`; the key is not written to the handoff.

Reports contain `session_id`, `started_at`, `ended_at`, `filed`, `unfiled`, `items`
(when filing ran) and `errors`, preserving identities, destinations and receipts.
Filing rows index the loops as supplied. Rows may cover a subset: an item without a row
is left out of the pass and stays carried unchanged, and `carried_without_row` lists each
such item's identity (`session_id`, `produced_at`, `type`, `text`).
An empty set while the written handoff carries items is refused: `errors` names
`no filing rows for N carried items`, nothing is filed, and the pass exits 1. A row
`{"index": N, "status": "pending", "reason": "...", "due": "YYYY-MM-DD"}` with no
`rule` (a keep row) keeps its item carried as judged; `kept` lists each such item's
identity with its reason, `due` and `first_kept`, and the pass can exit 0. A keep row
without a reason, without a `due` calendar date, with a `due` later than seven days
after the item was first kept, out of range, or sharing an index with another row
refuses the set. The same no-rule pending row is accepted by checklist `record` and
`file` (the wrap) at the shared filing boundary, and by the sweep, which offers the
item again in a later run; these echo `due`, neither require nor check it, and write
no keep record. Indexes must be
unique in-range integers and reasons nonempty strings, validated before any
binding call. Retention preserves the complete item and decision provenance;
it creates no identity, receipt or settlement. Filing `items` retains each
reason and wrap reports these items as kept, never externally saved. R2 pending
rows continue to perform lookup and write.

A durable pass records each kept item's **keep record** on the item as
`keep_record`: `first_kept` (the `started_at` of the pass that first kept it), `due`
and `reason`. The session ledger retains it with the item's identity, so ordinary
checkpoints, the pre-compaction write, the stop skeleton and pickup restore it whether
or not the item is supplied again, and a copy without it, or with a later
`first_kept`, never resets it. A later keep row inside the window replaces `due` and
`reason`. An item with no session-item identity (an artifact included) has the record
on its written copy only.

After filing, a durable pass judges every item it leaves carried, whether or not a row
named it:

- **Overdue:** a `due` before the pass's UTC date. `overdue` lists each such item's
  identity, `due` and `first_kept` (absent when none), the item is left out of
  `carried_without_row`, and the pass exits 1. One `errors` entry, also printed on
  stderr, names the count and then each item on its own line: its text (shortened when
  long) and its past `due`, or its first-kept date when only the seven days ran out.
  A `due` of the pass's date is on time. An item first kept more than seven days ago
  stays overdue until it is filed or dropped, or has a delivered ask (below).
- **Carry size:** written open loops plus spilled items, reported as `carry_size`
  beside `carry_limit`. Over the limit, `errors` names both and the pass exits 1; with
  the limit `false`, nothing fails. An unreadable or invalid `carry_limit` or
  `carry_limit_mode` adds `carry limit not checked: <reason>` and exits 1.

A wait on another person (`status: "waiting"` with exactly one `anchor.ask` or
`anchor.thread`) still needs a `due`, but is outside the seven-day window and never
overdue; it counts toward the carry size. So is an item with a **delivered ask**: one
whose ask a durable pass delivered, or whose `filed` row's receipt it validated, with
the writer's acknowledgement naming the item and its owner. The pass records the ask's
destination on the item even if a later filing row fails, as `delivered_ask`, retained with the item's identity and
restored like the keep record, and shown by `carried-items`; record writes never
receive it. A request, a `filed` status without a valid receipt, or a failed delivery
records nothing and leaves an earlier record. A supplied `delivered_ask` is dropped
unless the ledger retains it for that identity or, for an item with no session-item
identity, the previously written or picked-up handoff has it on that item. The ask route is unchanged: the item stays
carried until a capture receipt, the answer row, a filing or a drop settles it, and it
stays exempt until then, answered or not. A writer's scope question records a delivered
ask too, though its row stays unsuccessful. These failures change nothing about what is
written or filed: the handoff is written, items keep their identities and filed rows
keep their receipts.

The rows present are validated as one set: one invalid row refuses the set
(`filing set refused, nothing filed: <reason>` in `errors`), nothing is filed, and every
item stays carried. Two passes that file the same identity (a pickup's durable checkpoint
and a sweep, say) are guarded by the record writes' lookup before write: the second finds
the first's receipt and writes nothing. The checkpoint reports where each supplied
position landed in the loops it wrote, and each row follows that map; a row whose item
the checkpoint dropped as settled (a retry after it was filed) is skipped and its item
listed under `already_settled`, present (possibly empty) on every report. A row the map
cannot place is skipped and listed under `skipped_rows` with its reason; the pass goes on.
`--scheduled-report COMMAND` invokes the configured adapter as a binding command
(§6 Binding commands), JSON stdin and JSON stdout. The request is
`{"operation":"report","kind":"durable_checkpoint","package_version":"0.23.0","report":{...}}`.
`package_version` is optional and comes from the executing package’s own `VERSION`,
read for this invocation. The example is not a sender constant. An unreadable or
invalid numeric version is omitted; no other installed package supplies it.
Success requires `{"status":"saved","receipt":{"destination":"..."}}`.
A supported response may additionally return root `settlements`, an array of rows
with exactly `identity: {session_id, produced_at, type, text}`, `disposition`
(`filed`, `dropped`, `done`) and a nonempty `destination`. Each row names the original
carried item, not the owed ask’s prefixed identity. A dropped destination is its
reason. Only this `report` / `durable_checkpoint` operation with a known numeric
package version from 0.23.0 supports these rows; the consumer omits the field for
0.22.0, absent, invalid or unknown versions. Commitments-read support proves nothing
about publication support. Invalid arrays fail publication without settling items.

A publication receipt or aggregate counts prove no item was saved. Settlement
requires the exact carried identity and required destination. For an owed ask, or a direct R3 ask
with a saved original request,
the package checks the unchanged original request against its locally saved
original-writer proof before invoking only that writer’s lookup; the found receipt
must confirm the original ask identity (the item’s own identity for a direct ask,
prefixed for owed work), saved owner and exact destination.
A direct R3 item with no saved original request (none was sent through the ask binding)
needs only the required destination. A delivered lesson or knowledge ask stays carried as `delivered_ask`
until its capture receipt exists. Carried command/cwd fields alone authorize no execution. Missing, stale, mismatched
or unsupported evidence leaves work carried, as do explicit keeps and protected
drops. If any filing row explicitly keeps a copy, publication cannot settle that
identity or remove any of its carried copies, regardless of row order. Original requests travel unchanged inside `report.unfiled` items and
`report.items` filing rows; recommendations stay outside the executable request.

Accepted evidence writes settlement receipts, settles the ledger and rewrites every
covered filing row in the handoff and local report before the checkpoint returns.
Accepted drops succeed without a record binding. Only the covered rows' resolved
filing failures are cleared once per row in their actual emitted format; unrelated
failures remain. A retained raw error alone does not prove that a failure was emitted: original
R1 judgments and final row state exclude silent evidence, unbound and delivered-ask rows. Publication evidence cannot override filing policy: invalid record
routes, missing owed judgments and unapproved user facts remain carried with their
failures. The next pickup and a retry see the
same result; a recovered ask is not written twice. A backend must accept the optional
root version before sender rollout. An old receiver’s refusal keeps work and the
local publication error; no alternate publication is attempted. Source delivery
does not authorize installation, release or enabling owed asks.
The adapter publishes filed and unfiled items on Scheduled, including failed
passes. Refused/malformed responses are errors and exit 1; the local report remains.
Without an adapter, local filing can succeed but Scheduled delivery is unproven.
Checkpoint exceptions, lint failures and no-write keep-warm results also produce
a failed report at the explicit writable report path without filing from a stale
handoff. The report preserves supplied and retained unfiled items and `next_action`.
Adapter failures are retained locally; no successful Scheduled write is inferred.

Explicit periodic enablement uses:

```bash
python3 scripts/lib/durable_checkpoint.py --session-id <running-session> \
  --cwd <subject> --adapter '<configured-scheduler-adapter-command>'
```

Enablement needs no catch-up report: the request goes straight to the scheduler
adapter, whose own checks decide. Enablement is never an install, test or
checkpoint side effect.

The optional [catch-up pass](docs/filing-catchup.md) drains an old backlog of carried
items; it is not a prerequisite. Each catch-up report lists under `already_settled` the identities that have a receipt in
the settled-identity store, read from `HANDOFF_LEDGER_DIR`, else from the parent of the
catch-up's `--store`, settled by the carry step's rule (`handoff.settlement_key`) and
re-read before each write; it never files or counts them as unfiled. A line the carry step
skips is counted in one `warnings` entry and settles nothing; only an unreadable store is
an error, and it stops every remaining `run` write ([catch-up pass](docs/filing-catchup.md)).
Catch-up lists open loops with the sweep's reader (`sweep.carried_items`), so every loop,
typed or not, is an item, and both read a null `resume.open_loops` as no items with a
warning. Catch-up reports an inventory error for a typed item without its own `session_id`
and `produced_at`, and any loop whose session or time would come from the file's name or
modification time, or a typed item with no `context`. An empty loop (no `type` and no
`context`) is named by its handoff's session,
`written_at` and position (`open_loops[N]`). Catch-up never files untyped and empty loops, and a run
judgment for one fails: inspect gives each an `identity` and `receipt_identity` with the reserved
type `untyped_loop` or `empty_loop`, and a receipt with a reason (`dropped` for empty loops; `filed`, `done` or `dropped` for untyped loops), recorded through
`settle-identity`, settles it; the report then lists it under `already_settled` with that reason,
and the sweep never files it. Its session and time must be non-blank strings and the time
an ISO time with a timezone, else the loop is a loop error. An empty loop's identity names a slot
(position) in one handoff write; catch-up reads only handoffs written before the cutoff. Where copies of one identity differ only in
anchor or proposal text, the copy from the handoff with the newest `written_at` is filed and
older ones are listed under `superseded_copies`; a difference in type or other filing content,
or an unordered conflict, stays an inventory error. A `progress`, `open_loop` or `artifact`
item may be dropped with a reason, which writes a `dropped` settlement receipt that the store
must then hold; any other type is filed, never dropped. A commitment files only as a comment
on its ticket anchor, under no other rule or binding; without one it stays pending with its reason.

The scheduler adapter receives `operation: ensure_job`, `kind: durable_checkpoint`,
`job_key: FILE-4H:<session>`, `target_session`, `working_directory`,
`interval_seconds: 14400`, `checkpoint_option: durable` and `report_surface: Scheduled`.
It idempotently registers one job per session and returns
`status: saved` with a receipt naming the exact `job_key` and Scheduled
`destination`. It dispatches to the existing running interactive session, which
runs the skill with durable selected, only when `durable-due` answers that a pass is due.
It serializes passes per session; a scheduler worker never writes a handoff as
if it were that session. The scheduler owns dispatch, failure visibility and job
lifetime. The package installs no launchd job or background timer.

A configured external adapter and real running session must separately prove
Scheduled visibility, dispatch on the `durable-due` answer and continued session
operation before live enablement. Fixtures do not establish these live proofs.
Keep the previous filing path until the real durable checkpoint proof passes.

#### Read-only session activity

From the install directory, both providers expose the same I1 evidence operation:

```bash
python3 scripts/lib/handoff.py activity --session-id ID --harness claude --last-pass TIME
python3 scripts/lib/handoff.py activity --session-id ID --harness codex
```

`--last-pass` is optional and must include a timezone. The JSON fields are
`activity` (`new`, `unchanged`, or `unknown`), `changed` (boolean, or null for
unknown), `last_activity_at` (latest substantive timestamp, or null), and `error`
(diagnostic, or null). Exit 0 means known evidence; unknown exits 1 and malformed
arguments exit 2. No work is `unchanged` with a null timestamp. Work exactly at
the last pass is unchanged; only strictly later work is new. Without a last pass,
all work counts, including before enrolment. Re-enrolment never changes the
comparison boundary. Missing or unreadable transcripts are unknown, never proof
of no work. Timestamps retain their precision.

The command reuses the due reader's maintenance and loader filtering described
below, reads the same provider transcript paths, and writes no state. It applies
no unattended exclusions, clock, timing policy, or dispatch. The caller chooses
when to save, file durably or wrap; unknown evidence permits no action. Ordinary,
durable and explicit wrap saves retain their handoff, validation, pending items
and optional publication receipt. The existing `durable-due` command remains
available during the additive cutover; scheduled saves remain off.

#### When a scheduled pass is due

The scheduler checks each enrolled session on its own tick (every five minutes keeps an
idle pass intended to reuse the provider's prompt cache) by running, from the install path:

```bash
python3 scripts/lib/handoff.py durable-due --session-id ID --harness claude|codex \
  --enrolled TIME [--last-pass TIME] [--idle-minutes M] [--active-hours 4]
```

It prints `{"due": "idle"|"active"|null, "excluded": "unattended"|null, "last_activity_at": TIME|null}`
and the scheduler sends a pass only when `due` is not null. Times are ISO times with a
timezone. Activity is the newest entry in the session's transcript outside pass and timer
turns: a turn whose prompt starts with `Scheduled durable checkpoint` (also inside one
`<hc …>` relay wrapper), `Keep-warm wake:` or `Timed checkpoint:` lasts until the next
substantive prompt. Loader-generated skill instructions (`Base directory for this skill:`
and the checkpoint skill's already-loaded and loaded-earlier notices) stay inside an
existing pass; they never start a new work turn. This text fallback applies only during a pass. A genuine
user request, including a manually invoked checkpoint command, starts work again.
So the scheduler's prompt must start with `Scheduled durable checkpoint`.
A pass is due only with activity: before the first pass (no `--last-pass`), any activity
in the session counts, even before `--enrolled`; after a pass, only activity after
`--last-pass` counts. It is
`idle` once the session has been quiet for `--idle-minutes` (default 50 for Claude Code and 20 for Codex); `active` once
`--active-hours` have passed since the later of `--enrolled` and `--last-pass` while the session was active within
`--idle-minutes`. These thresholds aim to reuse cached context, but retention, prefix matching and scheduler delays can still produce a cold first request. A session with nothing new gets no pass.
An unattended session answers `excluded: "unattended"` and is never enrolled. A transcript
that cannot be found or read prints `due: null` with an `error` and exits 1: report it,
never send. A malformed time exits 2. Claude Code and Codex transcripts are both read; the
command is the same. In durable mode the pre-compaction save is unchanged: it writes the
handoff and files nothing; scheduled passes do the filing.

Paths below are relative to the repository root. An adapter locates the package by the
directory it installs it into, never by importing it: every entry point is a command.

## 1. Storage

| What | Default | Override |
|---|---|---|
| Handoffs | `~/.local/state/hippocampus/handoffs/` | `HANDOFF_STATE_DIR`, else `handoff_dir` in the configuration |
| Ledger (one file per session) | the parent of the handoff directory | `HANDOFF_LEDGER_DIR` |
| Settled-identity store (`settled-identities.jsonl`, one per machine) | beside the ledgers | `HANDOFF_LEDGER_DIR` |
| Owed-ask list (`owed-asks.jsonl`, one per machine; [owed work](#owed-work-asks)) | beside the ledgers | `HANDOFF_LEDGER_DIR` |
| Keep-warm state | `timed-checkpoints/` beside the handoff directory | `HANDOFF_TIMER_DIR` |
| Pre-compaction backups | `~/.local/state/hippocampus/compact-state/` | `HANDOFF_COMPACT_STATE_DIR` |
| Checklist state (the unattended-wrap marker) | `~/.local/state/hippocampus/checklist/` | `CHECKLIST_STATE_DIR`, else `checklist_state_dir` in the configuration |

None of these is inside a tool's own data area (`~/.claude`, `~/.codex`, a plugin's data
directory), so removing an adapter never removes a handoff. Both tools read and write the
same directory, so a handoff written under one is listed by the other.

A handoff is one JSON file, `schema_version` 2, named
`<readable-subject>-<12-hex-subject-hash>-<session-id>.json`. The subject and the session
together identify it, so two sessions on one subject never overwrite each other. The
`subject.working_directory` is a canonical path, and `git.repository_root` is the parent of
`git rev-parse --git-common-dir`, so every worktree of a repository shares one root.

The session id comes from `--session-id`, else the running tool's own: `CODEX_THREAD_ID`
in Codex, `CLAUDE_SESSION_ID` then `CLAUDE_CODE_SESSION_ID` in Claude Code.

A tool started from the other inherits its variables, so one decision names the running
tool. `HIPPOCAMPUS_HARNESS` (`claude` or `codex`) outranks everything. Without it, no
`CODEX_THREAD_ID` means Claude Code, and `CODEX_THREAD_ID` with none of `CLAUDECODE`,
`CLAUDE_PROJECT_DIR`, `CLAUDE_SESSION_ID` or `CLAUDE_CODE_SESSION_ID` means Codex. With
both, the nearest `claude` or `codex` process above the command decides. Where neither is
found or processes cannot be listed, as in a sandbox, the answer is Codex.

## 2. Configuration

One JSON object, read from `$HIPPOCAMPUS_CONFIG`, else
`${XDG_CONFIG_HOME:-~/.config}/hippocampus/config.json`. The same file serves both tools. An
absent file is an empty configuration. A file that is unreadable, not an object, or holds a
wrongly typed value is an error, reported by the command that read it. It is never read as
an empty configuration.

| Key | Type | Meaning |
|---|---|---|
| `handoff_dir` | string | Where handoffs are stored. `~` is expanded. |
| `checklist_state_dir` | string | Where the checklist keeps its marker. |
| `harness_enforcement_reference` | string | Optional slim-harness enforcement reference; require an absolute path or a `~/` path (expand `~` to the current user’s home). Ordinary relative paths are configuration errors, never relative to the working directory. If absent, report “no enforcement reference configured” and inspect hooks directly. |
| `pickup` | object | Only `filing`: `true` or `false`, default `false`. The pickup filing setting: when true, pickup reports `inherited_to_file` (section 3, Pickup filing). Independent of `sweep.mode`. |
| `carry_limit` | positive integer or `false` | The carry limit: checkpoint, pickup and lint report a carry size above it. `false` turns the report off; absent or null means 300. |
| `carry_limit_mode` | `report` or `spill` | Absent means `report` (existing behavior). `spill` bounds written open loops at `carry_limit`, except items not retained in the ledger. Invalid or unreadable configuration preserves all items and prints `Carry limit not checked: <reason>`. |
| `prune_days` | positive integer | Age in days at which a handoff becomes a `stale_transcript` prune candidate. Shared by Claude and Codex; `PICKUP_PRUNE_DAYS` overrides it. Default: 7. |
| `unattended` | object | Optional unattended mode, section 6. |
| `sweep` | object | Sweep settings, including `batch_size` (positive integer, default 50: items one run offers for judgment) and `apply_limit` (non-negative integer, default 10: lessons one run applies); every key is in [sweep usage](docs/sweep.md#configuration). |
| `slim_checkouts` | object | Maps a repository (`owner/name`) to its checkout on this machine, for the unattended slim. The step reads the checkout's remote and matches the lesson routing's produced surfaces through it, and never changes it. |

`python3 scripts/lib/handoff.py config-get <key>` follows the executable contract
below. Each row supplies a key (or keys sharing a case), a configured JSON value,
and the exact stdout as a JSON string, including newlines. `absent` means the key
is omitted from an otherwise empty configuration. “Other key” includes unknown
keys: the command reads strings and lists generically, rather than limiting them
to the settings listed above. Refused values exit 2 with a reason on stderr and
no stdout; successful reads exit 0 without stderr. An unreadable configuration
also exits 2 with a reason on stderr and no stdout.

<!-- config-get-contract -->
| Class | Key(s), JSON | Configured input | Stdout, JSON | Exit |
|---|---|---|---|---|
| Positive integer | `"prune_days"` | `17` | `"17\n"` | 0 |
| Non-positive integer | `"prune_days"` | `0` | `""` | 2 |
| Mistyped integer | `"prune_days"` | `true` | `""` | 2 |
| Fractional integer | `"prune_days"` | `1.5` | `""` | 2 |
| Integer string | `"prune_days"` | `"17"` | `""` | 2 |
| Scalar without a default | `"prune_days"` | `absent` | `""` | 0 |
| Optional scalar null | `"prune_days"` | `null` | `""` | 0 |
| Other key, string | `["handoff_dir", "example_key"]` | `"~/example"` | `"~/example\n"` | 0 |
| Other key, absent | `["handoff_dir", "example_key", "example_list", "slim_checkouts"]` | `absent` | `""` | 0 |
| Other key, null | `["handoff_dir", "example_key", "example_list", "slim_checkouts"]` | `null` | `""` | 0 |
| Other key, list | `["example_list", "example_key"]` | `["first", "second"]` | `"first\nsecond\n"` | 0 |
| Other key, empty list | `"example_key"` | `[]` | `"\n"` | 0 |
| Object | `["unattended", "slim_checkouts", "example_key"]` | `{}` | `""` | 2 |
| Mistyped string | `"example_key"` | `1` | `""` | 2 |
| Empty string | `"example_key"` | `""` | `""` | 2 |
| Blank string | `"example_key"` | `"   "` | `""` | 2 |
| Mistyped list | `"example_key"` | `["valid", 1]` | `""` | 2 |
| Reference path | `"harness_enforcement_reference"` | `"~/example"` | `"~/example\n"` | 0 |
| Absolute reference path | `"harness_enforcement_reference"` | `"/example"` | `"/example\n"` | 0 |
| Absent reference path | `"harness_enforcement_reference"` | `absent` | `""` | 0 |
| Null reference path | `"harness_enforcement_reference"` | `null` | `""` | 0 |
| Relative reference path | `"harness_enforcement_reference"` | `"relative/path"` | `""` | 2 |
| List reference path | `"harness_enforcement_reference"` | `["/example"]` | `""` | 2 |
<!-- /config-get-contract -->

### Knowledge setup

`python3 scripts/knowledge_setup.py plan [--root R] [--wiki-followup W] [--artifact-followup A] [--memory on|off]`
plans the knowledge setup for the configured knowledge profile and writes nothing. An
omitted option keeps the profile's value. It prints `status` (`complete` when the
profile and every path it names already form the knowledge setup and pass
`validate_profile.py --require-wiki`, otherwise `incomplete`), `ready` (no `needs` and no
`conflicts`), `needs` (values only the user supplies: the root and each follow-up route;
the example profile's instructional text is not a route), `conflicts` (a path of the wrong
kind, a root without a parent directory, or a proposed profile `validate_profile.py
--require-wiki` would refuse once the planned paths exist), `create_directories`, `create_files`,
`preserved` (existing paths and an unchanged profile), `profile_fields` (each field's
`current` and `proposed` value; a released `wiki_enabled: false` is proposed for removal),
`profile_diff`, `profile_exists`, `problems` (a lesson routing problem, reported without
blocking the knowledge setup), `memory` (the memory layer's `current` and `proposed` choice),
`file_states` and `approval_fingerprint`. Only `--memory on` proposes `memory_enabled: true`
and a missing `memory/`; `--memory off` removes the field and keeps `memory/`. A profile
the reader refuses exits 1 with its message. `apply` with the same options and
`--approval-fingerprint F` recomputes the plan and refuses (exit 1) a changed plan or one
that is not `ready`; otherwise it creates only the missing directories and empty files,
validates the candidate profile, and writes it atomically, keeping every other line and
the body. A failed validation removes what it created and leaves the profile unchanged.

### Memory layer

`python3 scripts/memory_store.py [--profile P] write|list|retire` works on the knowledge
root's `memory/` for the configured knowledge profile, and refuses (exit 1) while the
profile lacks `memory_enabled: true` or `memory/` is missing. `write --kind fact|lesson --title T [--subject S]`
reads the body from standard input and creates `memory/<date>-<title>.md` (the title part cut to at most 80 characters) with `kind`,
`title`, `subject`, `written`, `written_by` (`claude-code` or `codex`, the running tool of
section 1) and `session_id`, never overwriting an entry. `list` writes nothing
and prints `memory`, `problems` (malformed entries) and `entries`, each with its fields and a
`proposal`: a fact's `destination` `wiki page`, a `target` when exactly one wiki page's name
matches its subject (a page path matches by its name) or title, its `candidates` and the `citation` path in
`raw/archive/memory/`; a lesson's `destination` `rules` and the profile's
`rules.cross_tool_document` as `target` (the package default `context/rules.md` when the profile has no `rules` section). `retire --entry E --target T` refuses unless the
target file exists outside `memory/` and `raw/archive/memory/`. A fact's target must be a
wiki page citing the entry. A lesson's target must hold the lesson's text, or be a rules
source (the profile's or the package default) or a tool's composed rules file changed since
the entry's `written` time. The entry then moves to
its path in `raw/archive/memory/`, the citation for a fact.

### Master index and output catalog

`python3 scripts/knowledge_index.py index|catalog|all [--check] [--stage] [--profile P]`
regenerates, for the configured knowledge profile, the generated topic block in
`wiki/_master-index.md` (`index`; skipped when the wiki is not enabled), the output catalog
at the profile's `output_catalog_file` (default `output/catalog.md`) (`catalog`), or both
(`all`). It prints one line per file: `updated`, `current` or, with `--check`, `stale`.
A file whose content would not change is not rewritten. `--check` writes nothing and exits
1 when a file is stale. `--stage` runs `git add` on the files it changed. Text outside the
block's markers is kept byte for byte; a broken marker pair exits 1 with nothing written. On
the first run, a topic's description is seeded from a line outside the block that links its
`_index.md`. A catalog report with status `absorbed`, `declined` or `superseded` is done; hidden
or `_`-prefixed paths and README, AGENTS and CLAUDE files are skipped. `--stage` leaves a file
the repository ignores unstaged.
`hook plan` prints `status` (`not-a-repository`, `installed` or `proposed`), `hook_path`,
`hook_content`, `chain_path` (where an existing pre-commit hook moves, to run after the
new one) and `approval_fingerprint`, and writes nothing. `hook apply --approval-fingerprint F`
refuses (exit 1) a changed plan; otherwise it installs exactly the previewed hook. An
installed hook makes `apply` a no-op.

### Wiki check

`python3 scripts/wiki_check.py` checks the configured wiki read-only and prints a JSON
report: `scanned` counts; `links` from wiki pages, each with `source`, `line` and `target`,
sorted into `missing` (with up to three `near_miss` wiki pages), `stale_path` (a path link that
resolves only by basename, with `resolves_to`), `ambiguous` (with `candidates`) and
`outside_root` (`file:`, absolute and escaping Markdown links); `names`
(`duplicate_basenames` in the wiki except index and agent-instruction files,
`alias_collisions`, `normalization_collisions`); `orphans` (articles no note links);
`index` (`topics_without_index`, `topics_missing_from_master`, `missing_entries` from index
files, `not_in_index` with `reachable_via`); `session_cache` (`words` against a `cap` of 500);
and `frontmatter` (`missing`, `unparseable`). Links in code are skipped, `\|` in tables is
unescaped and percent-encoding is decoded before splitting. Names compare in NFC form,
case-folded. Resolution tries the path from the root, the path relative to the page, a unique
path suffix, then the basename; among several candidates it drops `raw/` and the editor's
ignored folders, then prefers a single wiki page. A run that finds no wiki article exits 1 with
`error`.

### Policy in the knowledge profile

The knowledge profile (`${XDG_CONFIG_HOME:-~/.config}/hippocampus/profile.md`) is the one
owner of policy. The checklist profile owns record writes and workflow bindings; this
configuration owns shared session runtime, state and checkpoint settings. Research-vote policy and counts belong to the knowledge profile, as described below.

| Where | Meaning |
|---|---|
| `auto_apply` (frontmatter) | The auto-apply setting, `true` or `false`; absent is false, and any other value is an error. On, a wrap, and a sweep in act mode, apply the lessons they recommend and the wiki captures and retained sources and outputs under the knowledge root. `lesson-policy: propose` still carries lessons, and a fact about the user still needs the user's answer. |
| `## Lesson routing` (body) | The lesson routing: destination table, `memory-policy`, `lesson-policy`, `lesson-pull-requests`, `lesson-pull-request-command`, `lesson-protected-targets` (`- /absolute/path/glob` list lines, in the same list form as `lesson-pull-requests`; `*`, `?` and `[...]` match within one path segment; a relative entry is an error), the Produced surfaces block and proposal destinations, in the forms improve-harness documents. Present, it replaces the default routing table; no default route is merged into it. Absent, the defaults apply. It ends at the next level-one or level-two heading outside a fenced block; its own headings start at level three. Relative paths resolve from the profile's directory. A heading outside it that reads as Lesson routing without being exactly `## Lesson routing` (another case, spacing or level, or a punctuated suffix such as `(mine)`) is an error, not an absent section; a heading that continues with another word, such as `Lesson routing history`, is ordinary text. `auto_apply` is read only as an unindented frontmatter field; an indented one is an error. A fence opens with at most three leading spaces; four or more is indented code. |

A standalone `hippocampus/routing.md`, `HIPPOCAMPUS_ROUTING`, and `auto_apply_lessons` in
this configuration are retired owners. No reader reads them; while one remains, what it
governed refuses with an error naming `hippocampus-set-up`. Nothing migrates at session start.

`python3 scripts/policy_setup.py plan [--auto-apply true|false] [--keep-routing file|profile]`
plans for the configured knowledge profile, the one the readers read, and writes nothing. It prints `moves`, `profile_diff` (the exact profile change),
`removals` (the retired file to delete, the retired key to remove), `manual` steps,
`notes`, `conflicts` (both owners' values when they disagree, or headings too deep to
move two levels), `auto_apply` (`current` and `proposed`), `config_diff` (the exact
configuration change: only the retired key's bytes go; a retired value that is not
`true` or `false` is removed, not moved, with a note), `ready` (no conflict and no
manual step left), `file_states` and `approval_fingerprint`. A routing section counts
as the same as the routing file when its text matches apart from Produced surfaces
paths and those resolve to the same destinations. `apply` with the
same options and `--approval-fingerprint F` recomputes the plan, refuses (exit 1) a
changed plan or a standing conflict (and `--keep-routing profile` when the profile has no
routing section to keep), writes the profile atomically (through a symbolic
link to its target, keeping its line endings), then deletes the retired file and removes
the retired key; its result's `ready` stays false while a manual step remains. Moved routing keeps its effective destinations:
headings move two levels down, and relative Produced surfaces paths become absolute when
the profile is in another directory.

## 3. Handoff engine: `scripts/lib/handoff.py`

Standard library only. Every command reads plain arguments, the environment, and stdin, and
writes stdout. Exit status: 0 done, 1 for a negative answer (`repository-root`,
`is-interactive`), 2 for a refused or failed operation. The hook adapters exit 0 whatever their command
returned, so a broken hook never blocks a session.

| Command | Purpose |
|---|---|
| `resolve [cwd] [--subject] [--session-id ID]` | Print the handoff path for a directory and session. |
| `repository-root [cwd]`, `count [cwd]` | The shared repository root, and how many handoffs exist for it. |
| `checkpoint [--cwd D] [--session-id ID] [--trigger T]` | Read continuation JSON on stdin, append a dated history entry from `resume.history_entry` (the authored one-line `resume.session_summary` at checkpoints), retain earlier ledger entries, compose subject and git, write atomically, lint, and print the resume paste block. A wrap stores the complete chain's `resume.session_summary` separately. Writes even when the lint fails and reports the failure. `T` is `checkpoint`, `wrap`, or `manual`; the pre-compaction hook uses `pre-compact`. |
| `lint [PATH] [--session-id ID]` | Validate a handoff. `scripts/lint-handoff.sh` is a thin adapter over this command. |
| `ledger-ticket --ticket T --session-id ID` | Record a ticket the session read, changed, or closed. |
| `ledger-file PATH --cwd D --session-id ID` | Record a file a shell-driven edit changed. |
| `ledger-artifact --location L --disposition keep\|remove [--status pending\|recorded\|removed] --session-id ID --cwd D` | Record, link, or retire a published artifact. The one command any publishing tool calls. |
| `ledger-prune [--days N] [--apply]` | Remove old repository snapshots from the session ledgers ([ledger pruning](#ledger-pruning)). |
| `settle-identity --receipts FILE` | Record settlement receipts, one JSON object per line: `identity` (`session_id`, `produced_at`, `type`, a session-item type, and `text`, the item's `context`; or a catch-up `receipt_identity` with type `untyped_loop` or `empty_loop`), `disposition` (`captured`, `dropped`, `filed`, `applied`, `recorded` or `done`; `filed`, `done` or `dropped` for `untyped_loop`; only `dropped` for `empty_loop`), a one-line `reason`, `destination` (a string or `null`), `settled_at` (with timezone) and `settled_by` (a session id); no other fields. Validates every row, then appends the valid rows whose identity has no receipt yet under an exclusive lock, in one write that is synced to disk and starts on a new line even after a torn last row, so a retry adds nothing twice. Prints `{"written": N, "skipped": N, "invalid": [{"line": L, "error": E}]}`; exit 1 when any row is invalid, which is never written. |
| `is-interactive [JSON]` | Exit 0 for an interactive session, 1 for a headless entry point or a subagent (`agent_id` in the payload). |
| `state-dir`, `config-get KEY` | Where handoffs are stored, and one configured value. |
| `keep-warm on&#124;off [--cwd D] [--session-id ID]` | Explicit activation/cancellation. Off by default; only while waiting for a specific result/reply that will message this session, expected within about two hours. Repeated on never renews the activation. |
| `timer-cancel --session-id ID` | Supported locked cancellation, including orphan/invalid old Codex pending records; retain a receipt and return native CronDelete instructions for Claude jobs. |
| `keep-warm-wake --session-id ID --activation A --wake N` | Consume the matching due wake once. Empty/unknown/expired wakes switch off with no handoff; productive wakes authorize a checkpoint and at most the second fixed wake. |
| `keep-warm-job --session-id ID --activation A --wake N --job-id J` | Register a native one-shot job only for the current activation and wake; stale registration returns CronDelete instructions. |
| `keep-warm-job-deleted --session-id ID (--job-id J or --record HASH)` | Acknowledge successful native deletion; forget only the matching job id or exact malformed-record snapshot. |
| `keep-warm-wait PATH` | Internal Codex worker; schedule and worker locks serialize cancellation, replacement and delivery. |
| `activity --session-id ID --harness claude\|codex [--last-pass TIME]` | Read-only substantive activity evidence ([contract](#read-only-session-activity)). |
| `durable-due --session-id ID --harness claude\|codex --enrolled TIME [--last-pass TIME] [--idle-minutes M] [--active-hours H]` | Whether a scheduled durable pass is due now ([when a scheduled pass is due](#when-a-scheduled-pass-is-due)). |
| `post-compact`, `pre-compact`, `context-guard`, `ledger-record`, `guard-decide` | Hook decisions, section 5. |

`scripts/lib/handoff.sh` is a sourceable shell library over the same commands:
`handoff_checkpoint`, `resolve_handoff_path`, `handoff_repository_root`, and the rest.

A checkpoint's input is the continuation JSON described in `skills/checkpoint/SKILL.md`:
`resume.headline`, `resume.next_action`, `resume.session_summary`, `resume.open_loops[]` (each
loop has a non-empty `context` and an anchor or a disposition), `spawned_processes`, and `session_items[]`. Each session item has a `type` (progress,
commitment, decision, knowledge, lesson, artifact, or open_loop), `context` (at most 600
characters), `disposition`, the producing `session_id`, and `produced_at`. Checkpoint fills a missing
`session_id` and `produced_at` with the calling session and the write time; a producer that is
neither the caller, a session in its resumed chain, nor a session with a ledger on the machine is
replaced by the caller, with one printed line per correction. An untyped open loop with the same
`context` as a typed supplied item is dropped, so the loop is written once. A decision also
uses the fields of its decision filing route (see Decision and change log record writes); an artifact has `location` and a `keep` or `remove`
disposition. An item carried in a handoff keeps its producer's identity and date until a
slot binding consumes it. Checkpoint retains every session item other than an artifact
in the session ledger; it is restored into `resume.open_loops`
by each later checkpoint, pre-compaction write, stop skeleton and wrap, once per
`session_id`, `produced_at`, `type` and `context`, until the wrap files or drops it.
Pickup copies the resumed session's unsettled items into the successor's ledger. Every
settlement also writes a settlement receipt to the settled-identity store, keyed by the
item's `session_id`, `produced_at`, `type` and `context` (the receipt's `text`), so a
receipt closes only an item of its own type; no pickup, checkpoint, pre-compaction
write, stop skeleton or wrap on the machine carries a session item or artifact with a
receipt, an untyped loop with a receipt that carries its own `session_id` and
`produced_at` (an untyped loop named by its handoff, and any empty loop, are left to the
carry step unchanged), or an item
whose own values settle it, whichever session supplies or retains it.

A terminal `disposition` settles an item only when its `status` is absent or terminal: a
present `status` that is not terminal keeps the item carried. A terminal `status` settles
the item whatever its `disposition` says. A `status` that is missing, `null` or blank
counts as absent; any other value that is not terminal is open.

A `disposition` is terminal when it is `captured`, `dropped`, `filed`, `applied`,
`recorded` or `done`. A `status` is terminal when it is one of those words, `completed` or
`closed`; the receipt for a `completed` or `closed` status records `done`, and neither is a
`disposition` or receipt word. Each word counts ignoring case and surrounding space, alone
or followed by a colon and detail (`applied: committed abc123`). When both fields are
terminal, the receipt's word and reason come from `disposition`. A finished item takes a
terminal word or no `status`; a wait on another person (`status: "waiting"`) therefore
stays carried until its ask or thread is answered.
A value with a terminal word is not terminal when the detail is empty or holds a negation or
open-work word: `not`, `no`, `never`, `none`, `nothing`, `neither`, `nor`, `cannot`, a
contraction ending in `n't`, `pending`, `await`, `wait`, `remain`, `todo`, `to do`, `until`,
`unless`, `partial`, `incomplete`, `unfinished`, `except`, `still`, `yet`, `need`, `blocked`
or `failed`, or an inflected form of one; an underscore separates words (`pending_review`).
The words alone do not catch all open work (`applied: 2 of 3 nodes` closes), so the
receipt's `reason` keeps the full original value while its `disposition` is the bare word.
Any other separator makes a value not terminal (`recorded on ticket`, `done when CI
passes`). A retained ledger copy, spilled or not, closes with its receipt even when the
write does not supply it, unless a copy of the same identity is still open.

A wrap gives an artifact no receipt:
it keeps its own ledger status. Only a catch-up drop settles an artifact by receipt, and
then no checkpoint restores it, even from a pending ledger row. Pickup and checkpoint record a receipt for such a terminal
item whose reason says no filing step settled it, and report how many they closed:
checkpoint prints a `Closed N carried item(s) ...` line and pickup's report has
`terminal_closed`. Both passes check open copies throughout the handoff store,
including outside a sweep scope. An unreadable or unparseable handoff holds
back closing by value; the dry-run row names it and the sweep keeps the source
handoff until the store can be read. The sweep and the catch-up pass record the same receipt for a
spilled handoff's hidden copy (see **Spilled items**).

**Carry size.** When a written handoff carries more open loops than the carry limit
(`carry_limit`, section 2), `checkpoint` prints one line with the carry size (spilled
items included), split into own, inherited and spilled items, naming `checkpoint --durable`; `lint` adds one warning naming the
count and the limit and still exits 0 (an unreadable limit adds the warning
`Carry limit not checked: <reason>` instead, and lint exits as it would without it); pickup adds a briefing line (`source: "carry_limit"`)
with the inherited count and how many earlier sessions produced it. Written loops already
leave out settled items; lint counts the loops as written and reads no store. The report
never blocks a write, a pickup or a stop: an unreadable limit is printed as
`Carry limit not checked: <reason>`. A durable pass also fails on it; see
[Durable checkpoint](#durable-checkpoint-and-file-4h).

**Spilled items.** With `carry_limit_mode: "spill"`, checkpoint, pre-compaction,
stop skeleton, wrap and durable checkpoint writes keep at most the carry limit's
number of open loops. Only copies saved in the session ledger may be spilled;
untyped loops, artifacts and items the write's own filing report kept despite an
earlier receipt always stay written and use space first. The remaining
space holds the writing session's own items first, then inherited items, newest
first by producing time in each group. Copies of one identity are kept or spilled
together; filling stops at the first identity that does not fit. The handoff's top-level `spilled_count`
records how many copies were omitted (zero in spill mode when none were omitted;
absent in report mode). No item is settled by spilling. Writes print
`Spilled N items at carry limit L; ... checkpoint --durable ...` (Stop uses stderr
to preserve the hook's decision protocol). Pickup reports this count with
`source: "spilled_items"` and copies every retained identity into the successor.
The sweep offers spilled items for judgment and keeps the handoff until they settle;
pickup's prune never archives a handoff with spilled items. The checklist report
lists the asks of spilled items with those of written loops.

The carry step's listing hides a copy that its own values settle. The sweep and
the catch-up pass read a spilled handoff's hidden copies, written or spilled,
apart from the offered items, and close each with one receipt per identity:
`disposition` the bare word, `reason` the full value and that no filing step
settled it, `destination` null, `settled_by` `sweep` or `filing-catchup:<node>`.
Only an act run (of an abandoned session) and catch-up `run` write; watch-only
and `inspect` only list the copy. An open copy of the identity in any handoff the
pass reads (one it could not read included, when its JSON parses), or in that
session's ledger, keeps it open and nothing is closed. An identity also offered
with a judgment in the same run is left to that judgment: not closed by its own
value and not listed. A
hidden copy the store already settles is never closed again. Artifacts and
untyped or empty loops never close on their own values, and a handoff that
spilled nothing is read as before: its written copies are offered for judgment.
This applies to Claude Code and Codex.

`python3 scripts/lib/handoff.py carried-items --path <handoff> --session-id <session>`
lists all unsettled carried copies as JSON rows with `identity` (producer, producing
time, type, context), `item`, and `spilled` (boolean). Unretained loops use their
settlement identity. The session must match the handoff. To file spilled items,
supply the listing's items in that order as `resume.open_loops` to
`checkpoint --durable`; filing-row indices address that complete supplied list,
before the writer applies the carry limit. Without re-supplied items, rows index
the supplied loops followed by restored ledger items, as before. The durable
report includes all unfiled items; its final handoff is bounded again.

**Pickup filing.** With `pickup.filing` true, a selected handoff's pickup report has
`inherited_to_file`: `{"count": N, "items": [...]}`, the successor's unsettled inherited
items after the copy, with their original identities. `items` holds every copy of an
identity (supply all of them, or the copies left out are replaced); `count` counts
identities, as the carry line does. With nothing inherited, `count` is 0 and `items` empty. With the
setting false or absent the field is absent. When filing is on but the checklist user
profile is missing or invalid, binds no record write, or has no `ask.owner_agent` or `ask.routed_owner` while an
non-decision item with `choices` may need an ask, the report has no field and one
briefing line (`source: "pickup_filing"`) names the missing prerequisite; everything stays
carried. That check covers only non-decision items with `choices`: any item becomes
ask-bound if its row uses R3, or R4 with `destination: ask`, and without an ask owner such a
row refuses the whole filing set (nothing filed, nothing lost). Pickup itself never files:
the agent runs `checkpoint --durable` afterwards (see
[Durable checkpoint](#durable-checkpoint-and-file-4h)). An identity also supplied as an unsettled copy in the same write stays
open, and an identity the store already settled is neither closed nor counted again. A
supplied item's own terminal value settles it at the write that receives it, whether or
not the payload's own wrap `filing` report kept it (a row neither filed nor dropped). The
values that count are those of the supplied open loops and session items, never the
filing row's copy. A kept row overrides only an earlier receipt, since that filing is this
write's judgment, and not when the write supplies a terminal copy of the identity and no
open one. A kept row likewise overrides a `settled_items` receipt when an open copy of the
identity is supplied beside it. For a kept row whose identity has a receipt and no carried copy, `wrap-check`
and `report` warn `<text>: settled as <word>; not carried` instead of reporting the item
missing or kept; a failed, uncertain or read-failed row still fails the wrap.
These past-tense values state a fact: on a carried item they mean it is settled and close
it machine-wide (except a terminal `disposition` beside an open `status`), so a writer states intent with plan words (`drop`, `file`, `keep`,
`pending`), which are never terminal. A write's own receipts already apply to the
handoff it writes, and are saved as soon as that file is written, before its lint;
pickup saves them before it copies the chain, so a retry after a failed store write
redoes both; checklist `settle` returns its receipts in `settled_items`,
which the checkpoint saving the payload records (`lessons` as applied, `knowledge` as
captured, other slots as filed). The
stale-handoff guard and the context-usage warning ask for new lessons, decisions and
knowledge in `session_items`.

Checkpoint also retains `resume.close_outcomes[]` and `resume.touched_tickets[]`
from the session ledger, beside `resume.session_history[]` and
`resume.touched_projects[]`. At wrap the agent supplies `resume.history_entry`
for the current write and the complete `resume.session_summary` for the report.
Projects lookups and writes receive `session_summary`, `close_outcomes`, and
`touched_projects` as additional request fields outside the item identity.
Project items remain pending without a lookup or write when the session summary
is missing, null, or blank; the agent must write a nonempty summary and retry.
At wrap, when a tickets record write is bound and touched tickets exist, their
reread must succeed before project lookup or write. A failed or malformed reread
keeps project items pending. With no tickets record write bound, no reread runs:
stored close outcomes are the complete known set, and a projects-only profile
proceeds with those outcomes and the supplied summary. The filing result records
`ticket_read.status` as `unbound` for that case, `not_needed` when there are no
touched tickets, or `read` after a successful reread.
A close outcome holds
`kind` (milestone or epic), `title`, `state` (open or closed), integer `done` and
`total`, `triggering_ticket`, and timezone-qualified `produced_at`. A touched
ticket is a stable reference string. The shared ticket record-write contract,
including the wrap-only read of exactly these tickets, is defined in
[record](skills/record/SKILL.md#ticket-reads-and-close-outcomes).
Checklist report emits `outcome_line` first, built only from these stored facts.

`resume.ask_links[]` holds one `{"ask": <ask receipt destination>, "ticket": <ticket>}`
for each ask filed for [owed work](#owed-work-asks). The filing pass records each link in
the session ledger, and every later checkpoint of that session restores it.

`resume.resumed_chain[]` retains each selected `handoff` path, its producing
`session_id`, and timezone-qualified `resumed_at`, plus `written_at` and `skeleton`.
Pickup copies history entries, close outcomes, touched tickets, ask links, and these
records into the successor ledger immediately. Checkpoint restores them from that ledger
through compaction; `wrap-check` names every missing history entry or close outcome
in the final handoff. Only pickup, native same-session resume, and compaction
continue the chain. A brief or pasted prompt alone starts a new chain.

### Ledger pruning

`ledger-prune` covers every ledger in the ledger directory, from both tools. Without
`--apply` it is a dry run and writes nothing. The package creates no timer; run it from
your own scheduler to keep old snapshots removed.

A row is removed only when all of these hold: it is a repository snapshot (`repo_root`,
`head`, `remote_heads`) older than `--days` (default 7, at least 1) by its `ts`; it records
no `commit`; it is not the last snapshot for its repository in that ledger; and the ledger
was not modified within the same window. One such row also stays when nothing else kept
holds a time as early, so the ledger's earliest time never changes. Every other line,
unparseable ones included, stays byte for byte and in order.

A pruned ledger is replaced atomically and keeps its permissions and modification time.
The prune and every ledger writer take the same file lock, so a row appended during a run
is kept. It prints one JSON object: `applied`, `days`, `ledgers_read` (every ledger opened,
recent ones included), `ledgers_to_change`, `rows`, `bytes` (with `--apply`, what was
removed) and `errors` (`path`, `reason`). A ledger that cannot be read, or with `--apply`
written, is listed in `errors`, the others are still handled, and the exit status is 1.

## 4. Pickup: `scripts/pickup.sh`

Prints one JSON object. With no arguments it lists handoff candidates for the current
directory (siblings marked), falling back to recent sessions from the tool's own history.

| Option | Effect |
|---|---|
| `--handoff PATH` | A briefing for one handoff. |
| `--session ID` | A specific transcript, from either tool. |
| `--json` | Accepted for compatibility; JSON is always emitted. |
| `--no-commitments` | Skip the binding's commitments request and label it skipped; preserve handoff commitments. |
| `--prune` | Archive handoffs whose transcript is missing or at least the configured prune age. Never deletes. |

Every failure prints the same object shape, `{"version": 2, "error": CODE, "message": TEXT,
...}`. Normal absence (`no_transcript_directory` or `no_other_session`) exits zero;
other errors exit non-zero. Codes include `usage`, `handoff_config_error` (the configuration
is unreadable or mistyped), `engine_not_found`, `engine_failed`, `engine_bad_output`,
and `record_helper_failed` (the record-read helper could not run or produce a JSON
object). Helper failures exit non-zero, retain handoff-derived sections, and name
the helper path and actual failure in `message`; they are not record outages.
`PICKUP_ENGINE` names the engine (`skills/pickup/scripts/pickup.py`) when an
adapter installs it away from the scripts. The wrapper resolves its own real
location, including when invoked through a symlink, and supplies its package's
`scripts/lib/pickup_record.py` independently of the engine location.
`PICKUP_RECORD_HELPER` overrides that helper path for an adapter that installs
helpers elsewhere. The override must be a Python file ending `.py`. Listing
candidates imports it and calls `settled_identities()` and
`drop_settled(report, store=store)` for this directory's and sibling worktrees'
rows, so it defines both and does no work on import; a helper that cannot be
imported that way reports `record_helper_failed` on those rows. A selected
handoff runs the same file as a command. Both paths may be absolute or relative
to the invoking working directory. A direct engine invocation uses
`PICKUP_RECORD_HELPER` when set; otherwise it resolves the helper from the engine's real package location.
A standalone engine outside the package therefore needs the helper override.
The helper's accompanying library modules must remain available alongside it.

Prune discovery checks Claude's `~/.claude/projects/<cwd-slug>/<session-id>.jsonl`
(`/` and `.` in the stored working directory become `-`) and Codex rollouts in
`${CODEX_HOME:-~/.codex}/sessions/` and `archived_sessions/`. Codex rollouts match the
session's thread id, including window files; age is measured from the newest matching
file's modification time. A missing transcript is a `missing_transcript` candidate;
a transcript at least `prune_days` old is a `stale_transcript` candidate. A handoff
with any `open_loops` or `uncommitted_files` is never a candidate; the sweep files
its open items. Listing
reports candidates without moving them; only `--prune` archives them. An unavailable
Codex store returns `session_store_unavailable` before archiving.

Other settings: `PICKUP_TRUNK` selects the comparison branch and
`PICKUP_PRUNE_DAYS` sets the archive age threshold. A selected handoff preserves
record pointers and carried commitments labeled "from handoff", and shows each
`resume.ask_links` entry as "Ask from handoff". An item with a settlement receipt
is left out of the briefing, the handoff's open loops, filing rows and the wrap's
`Unfiled items:` next action, both record-read requests and `inherited_to_file`
(the next action reads `Session finished.` when no item is left in it). With no user
binding it states that no record read is bound. With a binding it adds
`record_read.command` and `record_read.requests` for the agent to run; it never
executes the skill. Requests use the resumed session identity and full handoff.
Ticket references come from handoff open-loop `anchor.ticket` pointers, spilled
items included, without
service-specific parsing. Profile resolution matches the checklist user profile;
an invalid or unreadable profile is a record-read failure.

The agent saves this report and the raw skill responses, then runs:

```sh
python3 scripts/lib/pickup_record.py --complete --ticket-status ticket-response.json \
  --commitments commitments-response.json < pickup-report.json
```

Omit a response argument when its skill failed to run or commitments were
skipped. `--complete` treats missing requested responses as failures. The helper
validates each response with the record-read validator, checks exact ticket
reference coverage, and appends only passing rows to `briefing`, retaining all
handoff-derived sections. Successful rows also appear in `record_read.results`;
failed requests have no results entry and say `record read unavailable: <reason>`.
Only a validated empty response renders as none. Commitments from the binding
are labeled "from record". This helper reads stdin, profiles and response files;
it performs no record writes and never starts a checklist. It also accepts
`--no-commitments` when preparing a report directly.

A validated `commitments` response may carry [`settlements`](#commitments). For each
row whose identity matches an item of the handoff that was read, spilled items
included, the helper writes a settlement receipt under the current session id, marks
the item settled in that session's ledger and leaves it out of the report. A `filed`
or `done` receipt keeps `destination`; a `dropped` receipt keeps the reason in
`reason`. A row that matches nothing is reported and changes nothing. A failed or
invalid response, or no current session id, settles nothing. An untyped loop settles as `filed`, `done` or `dropped` with matching identity and destination evidence. Empty loops still require `dropped`. Decisions, lessons, knowledge and commitments cannot be dropped by this read. Explicit pending no-rule filing judgments preserve their kept copies despite another copy’s receipt.

With owed asks enabled in the current user profile, one row does not settle: a `filed` row for an [owed item](#owed-work-asks) whose ask
has no receipt, when its `destination` is a ticket reference the owed-ask list holds
for the item (the item's own ticket, the filing row's destination or the write's
receipt destination, including equivalent short references, ticket URLs and comment URLs). The item stays carried, the row is reported,
and the next filing attempt files the ask. When the setting is off, valid ticket-only
settlements work. Recorded marks cannot bypass an unconfirmed owed ask while enabled;
legacy text-only copies and identity-bearing copies use the same guard. On another
machine with no local owed-ask entry, a carried unconfirmed owed `original_request`
also keeps the item carried and supplies its ticket reference for this guard.
The carried request alone never authorizes a writer command. Text
matches carry outstanding debt and ticket references, but a saved-ask confirmation
counts only for its original producer identity; text-only debt remains unresolved. A `filed` row with any other destination,
taken as naming an ask, or a `done` row, settles it.

## 5. Hooks

Six hook moments, each a bash adapter that pipes the hook payload on stdin to an engine
command and exits 0. An adapter registers each in its tool's own format.

| Moment | Adapter | Engine command |
|---|---|---|
| Session start | `scripts/post-compact-restore.sh` | `handoff.py post-compact` |
| Before compaction | `scripts/pre-compact.sh` | `handoff.py pre-compact` |
| Prompt submit (context guard and lookup prompt reminder) | `scripts/context-guard.sh` | `handoff.py context-guard` |
| After a tool call | `hooks/handoff-ledger.sh` | `handoff.py ledger-record` |
| Stop | `hooks/handoff-staleness-guard.sh` | `handoff.py guard-decide` |
| After a tool call (shell) | `hooks/checklist-nudge.sh` | `checklist.py wrap-cadence` |

The payload fields the engine reads: `session_id`, `cwd`, `source` (session start;
`compact` after a compaction), `transcript_path` and `prompt` (prompt submit), `tool_input` and
`tool_response` (after a tool call), `stop_hook_active` (stop), and `agent_id` (present only
for a subagent). Hooks act only for an interactive session: a payload with `agent_id`, or an
entry point in `sdk-cli`, `sdk-py`, `sdk-ts`, `sdk`, `mcp`, or `headless`
(`CLAUDE_CODE_ENTRYPOINT`), gets no output.

`hooks/checklist-actor-guard.sh` is an optional seventh adapter. Registered before a shell
tool call, it denies a subagent or headless session the checklist and the checkpoint
writers, using `checklist.py actor-guard`.

`hooks/rules-guard.sh` is the rules guard. Registered before file edits (Claude Code
`Edit|Write|MultiEdit|NotebookEdit`, Codex `apply_patch`), it denies an edit to a file whose
first line is the composer's ownership header and names the sources from that header or the
file's import lines, using `scripts/lib/rules_guard.py`. In a user-owned file it also denies
an edit that would change the composed block between the composer's block markers, markers
included, and names the sources the block names: an Edit or MultiEdit replacement that
reaches into the block, a Write whose content changes it, an apply_patch Add File or
Update File hunk that changes it, a Delete File of the file, a Move to away from it, or a
Move to onto it whose result changes the block. The guard applies the edit to the file's text in memory and
compares the block before and after; an edit it cannot apply passes, as the tool would refuse
it too. A file with a malformed marker pair, or more than one pair, passes: compose refuses
such a file with nothing written, so no hand edit is lost. Edits outside the block, sources and other files pass. Set-up registers it (`rules_setup.py`, mutation kind
`rules guard`, plus `rules guard trust` for Codex's hook trust, written only with
`--approve-codex-hook-trust`); the plugin does not. Both uninstallers remove it. Shell
commands that write a composed file are not refused.

Checkpoint writes, context guards, pre-compaction and restore
never arm or renew timers. Explicit keep-warm allows at most two wakes, at about
55 and 110 minutes from activation. The first empty wake switches off and writes
no handoff; a productive wake permits a checkpoint and at most one more wake.
Keep-warm activity excludes keep-warm, timed-checkpoint and scheduled durable-pass
prompts and their skill-loader continuations. The same loader outside those turns
and a new substantive prompt after them remain activity.
Unknown activity and invalid/expired state switch off. No automatic turn renews
this activation. Codex uses the documented `codex queue --thread ID --message TEXT`
command (see `codex queue --help`); Claude Code uses native session-only one-shot
CronCreate and CronDelete with job-id registration. Off retains a receipt;
a local unlink never claims native cancellation. Scheduling locks serialize
cancellation and queueing without killing PIDs. State lives in `timed-checkpoints/`
beside handoffs, overridden by `HANDOFF_TIMER_DIR`, so supported cancellation can
also find old pending records.

The context guard persists one warning per exact session ID at or above 50%,
rearming below 50%. Its locked atomic record lives beside timer records as
`<encoded-session>.context-guard.json`. Invalid or unavailable state fails closed
through hook stderr without repeating checkpoint instructions.

At 50% context, both providers remind the session once to save durable progress
and write a checkpoint, rearming below 50%. A self-started pass requires that
reminder and has a nonrenewable five-minute budget, including preparation.
`HIPPOCAMPUS_SAVE_REMINDER=false` disables the context message and refuses pass
admission without consuming a pass. Unset or `true` enables the reminder; any
other value enables it with one stderr diagnostic naming the setting.

For self-started checkpoints only, `handoff.py checkpoint-pass --begin --session-id ID`
starts the nonrenewable monotonic five-minute budget before preparation. It first
checks state access and the operating system boot identity; when either is
unavailable it exits nonzero, names what it could not access and leaves the pass
unused. Without
`--begin`, it reads an array of `{label, argv}` operations from stdin, runs each
in a cancellable process group within the remaining budget, and prints and saves
completed/incomplete steps and the stop reason. Failure stops without retries;
exit 124 means expiry or an untrusted deadline after boot identity changes or
becomes unavailable. Persisted monotonic deadlines are bound to the operating
system boot identity; a reboot stops the pass instead of renewing its budget.
Operation validation and launch failures save their exception as the stop reason.
Saved writes are retained. The receipt is
`<encoded-session>.checkpoint-pass.json` beside guard state. Operations must not
detach; uncancellable provider calls need their own timeout within the budget.
Scheduled and pre-compaction checkpoint policy is unchanged.

The pre-compaction hook writes one itself from
ledger history, touched tickets and projects, and git state; it preserves any
agent-written continuation and appends a factual history entry. It keeps the
five raw-input backups as well. The command has an eight-second budget inside
the hook's ten-second timeout. Post-compaction restore and pickup read the
updated handoff without scheduling another wake.

Post-compaction restore leaves a small handoff context unchanged. A larger
handoff emits a shared, 2,000-byte bounded projection through both adapters:
the complete current continuation, the canonical handoff path, and a
requirement to read relevant omitted fields before acting. If the current
continuation cannot fit whole, it emits no partial continuation; it requires a
targeted read of `resume.headline`, `resume.next_action`, and
`resume.open_loops`. The canonical handoff and ledger are never changed by
rendering. If the full path itself makes the targeted message too large, the
reference uses the complete `HANDOFF_PATH` environment value when overridden,
or the complete shell-quoted filename in the directory returned by
`handoff.py state-dir`. Resolve these using the same working directory and
handoff configuration/environment. Filenames are never truncated, and the
read-before-act and unresolved-gate warnings remain in the bounded message.

An automatic stop handoff is marked `skeleton: true`, carries earlier history
entries from the ledger, and adds no entry. Every handoff, including a skeleton,
requires a timezone-qualified ISO `written_at`; a schema-v2 subject requires a non-empty `session_id`. The stop
writer supplies the timestamp through the shared checkpoint composer. Pickup
refuses invalid copy metadata with `chain_copy_failed` and names the invalid
field, preserving that diagnostic across its helper boundary. A valid skeleton
passes handoff lint but cannot complete a wrap. Checkpoint and wrap never fill a
missing account from a headline or placeholder; a missing real history entry fails validation.

The ledger attributes a commit to the session only after a shell call that succeeded: the
payload's `exit_code` (or `exitCode`) is 0, or, with no exit code, the event is
`PostToolUse` and `tool_response.interrupted` is `false`. Claude Code reports no exit code
and sends a failed call to `PostToolUseFailure` instead.

`hooks/checklist-nudge.sh` names the checklist command `$CHECKLIST_COMMAND`, default
`/checklist`. An adapter whose tool namespaces the package's skills sets it.

**The Claude Code plugin** is this repository: `.claude-plugin/plugin.json` is its manifest,
`.claude-plugin/marketplace.json` lists it, and `hooks/hooks.json` registers the six hooks
above with `${CLAUDE_PLUGIN_ROOT}` paths. The plugin sets `CHECKLIST_COMMAND` to
`/hippocampus:checklist`. It registers no `PreToolUse` hook.

Hook output is JSON in the tool's hook format or plain text context. At stop, an interactive
session with no handoff gets a skeleton handoff written for it (subject, git state, and the
files it wrote, with an empty headline); the hook never overwrites an existing handoff and does
not block. Once a handoff exists, the stop hook prints a block decision only for the session's
own work since it: a commit the session made after the handoff's baseline, or a file the
session wrote that is still uncommitted and newer than the handoff. Another session's changes
in the same checkout never block.

## 6. Checklist engine: `scripts/lib/checklist.py`

Standard library only. The skill (`skills/checklist/SKILL.md`) runs the plan; the engine
composes and checks it and executes record-write commands. It writes no handoff and runs no skill.

| Operation | Purpose |
|---|---|
| `plan [--user-profile P] [--repository-profile P ...] [--handoff H] [--unattended] [--session-id ID]` | Compose the spine and route carried items from the session ledger snapshot. Returns its `handoff` payload. An optional handoff path must match pickup’s recorded selection; its source file is never reopened. After pickup of another session's handoff, its `resume.headline` is empty: the resumed one describes that session. Writes a start marker to the session’s ledger. |
| `settle ... --handoff H --receipts R` | Remove the loops a binding acknowledged. Never rewrites the source handoff. |
| `apply-lessons ... --handoff H --lessons L` | With the auto-apply setting on: check each lesson row (its edits apply to the committed, staged and working copies, and the repository's pre-commit and commit-msg hooks accept its commit) and record it for delivery, which makes its one commit; a target outside git, untracked or ignored is written here, with no commit; drop `skip` rows; keep each outcome in the session ledger; return the payload without settled items, plus `lesson_outcomes`. A failed lesson stays carried and exits 0. A new-skill lesson (its row or its item has `new_skill: true`, or its recorded outcome is `asked`) is never written or committed. A row recommending `apply` makes its outcome `asked` (recorded with its `choices`), and the item stays carried with `new_skill: true` and `choices` (the row's, else the item's; non-empty, or the call fails, exit 1, before anything is recorded); `new_skill_asks` holds one ordinary ask per lesson this call asked about, with the whole proposal and its choices, and `new_skill_ask_errors` names any ask that could not be built, exit 0. Only a ledger-recorded `create the skill` answer approves a lesson; `approved: true` on the item alone does not. An ask `file` delivered is recorded beside the outcome (`ask_delivered`); a later row without an answer leaves the lesson unchanged and does not ask again. A row's `answer` is the user's answer to that ask, read from the ask binding by the agent. It fails the call, exit 1, unless some session's ledger records the ask as raised (`asked`), the answer is one of the choices it recorded (else the row's or the item's), and `recommend` is `apply` for `create the skill` and `skip` for any other answer. `create the skill` records `approved: true` and carries the item with `approved: true` and no `choices`; any other answer drops it with that reason. An approved lesson is listed in `skill_creator_handoffs` once, and its outcome then records `creator_handed_off`: hand each proposal, unchanged, to the running tool's skill creator. It stays carried, and every later call with an `apply` row for it lists it in `skill_creator_waiting` (`proposal`, and `kept_in`: `resume.open_loops` or `session_items`) instead, until a `skip` row reports the skill written; no answer row hands off a lesson any ledger marks `creator_handed_off`. Another hand-off takes a new ask: the user declines (a `skip` drops the lesson) and a later session proposes a new lesson. `file` drops `skill_creator_handoffs` and `skill_creator_waiting` from what it returns. A `skip` row, `dictated` or not, drops a new-skill lesson with its reason. A lesson whose target, or the source it traces to, matches the lesson routing's `lesson-protected-targets` is never written or committed: its outcome is `asked` with `protected: true`, its `target` and `edits`; the item stays carried with `proposed` (identity, target, change, edits, evidence) and an `ask_text` saying the change was proposed, not applied; and `protected_asks` holds one ask per lesson this call proposed, with no choices (`protected_ask_errors` names any that could not be built). A later call reuses the recorded ask: a delivered one is not raised again, an undelivered one is raised again with no new outcome row, and a `skip` row drops the lesson once its owner has applied the change. With the setting off it refuses, exit 1. |
| `deliver-lessons ... --handoff H` | After the persist binding: commit and deliver each undelivered lesson. Its commit is built on the branch's tip without moving the branch, and pushed; only an accepted push moves the branch and brings the lesson into the index and working file, leaving the user's other staged and unstaged changes as they were. When the remote moved, the retry pushes a merge of the lessons with the remote's commits, built the same way, once. A push that fails for any other reason, or persist unbound, or no remote, commits the lesson on the branch, `committed, not pushed`. A repository that refuses the direct push, or that the lesson routing's `lesson-pull-requests` names, never gets a lesson commit on the checkout's branch: the checkout's lessons are applied on one lesson branch (`lesson/<session id>-<digest>`, distinct per session, one commit each, cut from the remote's base branch or continuing the session's branch), push it, and run the lesson routing's `lesson-pull-request-command` once. That command reads one JSON object on stdin (`checkout`, `remote`, `base`, `branch`, `title`, `body`, and `lessons`: one `title`, `path` and `commit` per lesson), opens the pull request, owns how it merges, and prints the pull request's reference as its last line. The package never merges. Each delivered row names the delivered `commit`, `lesson_branch` and `pull_request` (and `local_commit` for a lesson committed on the branch by an earlier delivery). A lesson the pull request did not reach, or a listed repository's lesson with persist unbound, is `carried, not pushed` with its error and no commit, and the saved line counts it as not saved; a retry in the same session reuses the pushed lesson commit. Adds `lesson_outcomes` and `lesson_asks`, one ask per applied lesson in `resume.open_loops` or unrecorded `session_items`, each with `choices: []`. Pushes nothing with persist unbound; a listed repository's lesson then stays uncommitted. |
| `apply-knowledge ... --handoff H --knowledge K [--knowledge-profile P]` | With the auto-apply setting on: check each captured row (`wiki`, `source`, `output`) against the knowledge profile (default `~/.config/hippocampus/profile.md`): every named file written since this session's `plan` start marker, inside its kind's files (`wiki` under `wiki/` or `raw/` with at least one under `wiki/`, plus the profile's `hot_file` and `operation_log_file` that a compile writes; `source` under `raw/`; `output` under `output/`), and a `wiki` capture only with the wiki enabled. A row naming the knowledge root itself fails. A captured item is settled; a failed one stays carried with its approval and exits 0. A `user_fact` row (`text`, `destination`, `source`, `choices`, `approve` naming the choice that approves the save, never `default`) marks its item `user_fact` and keeps it carried; a later capture row for that item settles it only with `answer` equal to `approve`, recorded in the outcome. A compile file the profile places outside the root fails only a row that names a file outside the folders, naming the key. Written-during-this-wrap is measured from the wrap's first `plan` start marker. Keeps each outcome in the session ledger; returns the payload plus `knowledge_outcomes` and `knowledge_asks`, one ordinary ask per carried fact about the user. Items with no row are unchanged. With the setting off it refuses, exit 1. A `--knowledge-profile` other than the configured one only chooses where knowledge goes; one holding `auto_apply` or a `## Lesson routing` section is refused, exit 1. |
| `knowledge-refresh [--knowledge-profile P] [--session-id ID]` | After knowledge capture: say whether the knowledge step must rewrite the session cache and append one operation log entry. Changes are files under the knowledge root that the session ledger records, plus, from the session's first ledger row on, the root's Git commits and uncommitted files written since (a Git root) or files written since (any other root). A committed file that still exists is timed by its file time, a deleted one by its commit. Hidden files and folders, editor temporary files (`name~`, `~$name`) and the profile's `hot_file` and `operation_log_file` never count; generated indexes change only with the write that caused them. Returns `refresh` (`needed` when either file is older than the latest change, `done` when both are newer, `none` with no change or no file to refresh, `not configured` with no knowledge profile), `changed` and `files` relative to the knowledge root, and `stale` (the profile keys to write). Writes nothing. Only an interactive session runs it; any other is refused, exit 1. |
| `record-over-limit ... --measure M --duplicates D [--session-id ID]` | With the auto-apply setting on and lessons applying: merge the slim helper's `measure` and `duplicates` output into the over-limit records. Each tracked file in a git repository with a hosted remote is one record keyed by `repository` (the `origin` remote's, else the only remote's, whole repository path, such as `owner/name` or `group/sub/name`, with no host; local-path, `file://`, scp-absolute and `~user` remotes name none) and `path` inside it, holding `size`, `limits` (each with `tool`, `unit`, `measured`, `limit`), `duplicates` (each with `match`, `similarity` and its `spans` by repository and path), `sessions`, `first_recorded` and `last_recorded`. A measurement replaces only what it measured: the running tool's limits, every unit for a file loaded in full and the description units for a skill only listed, and a duplicate rule only when every file it names was loaded in full in this call; new findings merge with kept ones. A record is removed only when nothing remains. Returns `recorded` (one `line` each), `reported` (rows outside git, not tracked by git, without a hosted remote, where git could not be read, or a Codex chain, with their attended `action` and a `reason`; never recorded) and `unresolved`. The store is `over-limit-records.json` in the session ledger directory. With the setting off, or the lesson routing's `lesson-policy: propose`, it refuses, exit 1. A damaged store (not valid JSON, not a records file, or a malformed row) or a malformed payload row is a clear error, exit 1, and the store is left as it is. |
| `over-limit-records` | Print `{"records": [...]}` from the store, in any session kind; read-only. |
| `file ... --handoff H --filing F` | Apply explicit filing outcomes to remaining loops and unrecorded session items (an applied lesson's row must be R3; a `user_fact` item is `filed` outside its ask only with `answer` equal to its `approve` choice and `dropped` only with another answer; any other row fails alone); execute per-kind record writes with lookup before write; return a handoff payload with receipts and a filing report. A failed or uncertain write returns exit 1 and retains the payload on stdout. |
| `record ... --handoff H --filing F` | Run the same filing and record writes mid-session without the rest of checklist. |
| `wrap-check ... --written-handoff H [--record-at T] [--unattended]` | Fail, with the reason, when the handoff is invalid or its `resume.headline` is empty, a bound item is still carried, a read/write failed, or `record` is bound and its latest write is older than the session's last change. |
| `report ... --results R --handoff H [--unattended]` | Require a valid written handoff containing the agent-authored `resume.session_summary` and check its filing outcomes and the run's step results; the report starts with the stored outcome line followed by that summary. |
| `wrap-cadence` | Read a hook payload on stdin and print `none`, `checkpoint`, `unattended-checklist`, or `checklist`. |
| `actor-guard`, `is-completion-command` | Hook helpers. The first prints a deny decision; the second exits 0 when the command completes an unattended slate. |

An operation that cannot run prints `checklist: <reason>` on stderr and nothing on stdout, exit 1.
A mistyped or unreadable `auto_apply` setting, unreadable configuration/profile, or a retired
policy owner still in place (a standalone `routing.md`, `HIPPOCAMPUS_ROUTING`, or
`auto_apply_lessons` in this configuration) refuses every operation that applies.
Retired-owner errors name `hippocampus-set-up` for the move and, while
`HIPPOCAMPUS_ROUTING` is exported, the step of unsetting it, saying when its file does not exist.
`plan` succeeds without `auto_apply` and names the refusal in `auto_apply_refused`;
`report` adds `lessons.auto_apply_refused` without failing. A sweep reports the same
refusal and applies neither lessons nor knowledge.

The auto-apply setting is the knowledge profile's `auto_apply` (section 2, Policy in the knowledge profile).
With it on, `plan` adds `auto_apply` (`{"lessons": "apply", "knowledge": "apply"}`,
or `{"lessons": "propose", "reason": ..., "knowledge": "apply"}` when the lesson routing's
`lesson-policy: propose` forbids applying lessons). A malformed non-retired lesson routing
(including duplicate sections, a near-miss heading or an invalid delivery value) instead
returns `{"lessons": "failed", "reason": ..., "knowledge": "apply"}` when the setting is
readable and on. Knowledge capture continues through its normal profile, file and user-fact
checks; lesson application, delivery, over-limit recording and slim still refuse.
`report` retains captured knowledge receipts and adds `lessons.auto_apply_refused` and
`lessons.carried`. Sweep uses the same partial state, reports the lesson error and keeps lessons carried.
`file` adds `filing.lessons` and `filing.knowledge` (`captured`, `asked` and `failed` rows;
a captured row lists `created` and `updated` paths relative to the knowledge root), and
`report` adds `lessons` and `knowledge`. With the setting off, none of these appear and
`record-over-limit` refuses.

**The spine** has five steps in this order: `record`, `knowledge`, `lessons`, `persist`,
`handoff`. Only `persist` is a slot. Record is the package step calling per-kind record writes. Knowledge and lessons are native
steps running `/hippocampus:knowledge-capture` and `/hippocampus:improve-harness`
(plain skill names in Codex), consuming `knowledge` and `lesson` respectively.
Their destinations follow the knowledge profile and its lesson routing.
Profiles cannot replace or disable either native step. Unbound slots are carried: the items they would consume stay in the handoff
until the filing pass. Missing destinations warn and retain their items;
bound write failures fail wrap. `handoff` is not a slot and is the last spine step; only a profile step
`own-worktree` may follow it.

**A profile** is JSON, or Markdown with one fenced block tagged `checklist-profile`:

```json
{
  "name": "example",
  "record_read": {"command": "/read-work"},
  "ask": {"command": "/ask-step"},
  "record_writes": {"tickets": {"command": ["write-tickets"]}, "projects": {"command": ["write-projects"]}, "documents": {"command": ["write-documents"]}, "scheduled_jobs": {"command": ["write-jobs"]}},
  "bindings": {"persist": {"command": "/persist-step", "consumes": []}},
  "steps": [{"id": "tidy", "after": "persist", "instructions": "..."}]
}
```

A binding names a `command` and the item types it `consumes`. A user slot may
explicitly bind `persist` to JSON `null` to leave it unbound. This keeps the spine step and carries
its unsaved items; it does not remove or skip the step. A step has a unique `id`, an
`after` anchor (`before-spine`, `record`, `knowledge`, `lessons`, or `persist`; `handoff`
only for the step `own-worktree`, which must use it), and
`instructions`, or a `section` naming a level-two heading in the same Markdown file. A user
profile applies to every session; a repository profile only adds steps. A profile that
removes, skips, or replaces a spine step, or adds any step but `own-worktree` after `handoff`, is rejected with a
message naming the step. User profile: `$CHECKLIST_USER_PROFILE`, else
`${XDG_CONFIG_HOME:-~/.config}/hippocampus/checklist-profile.md`.

**Record-read binding.** A user profile may also declare
`"record_read": {"command": "/read-work"}`. This object has exactly one field,
`command`, a non-empty string naming the user's skill. Omit `record_read` to leave
it unbound; `null` is not a binding. A repository profile cannot declare
`record_read`, even if no user profile binds it. The composer rejects it with an
error naming `record_read`. The `plan` result includes `record_read` as that object,
or `null` when unbound; it adds no spine step. The composer never executes it.

**Source-closure binding.** A user profile may declare
`"close_source": {"command": ["/path/to/closer"]}`: exactly one field, `command`,
a non-empty string or argv array. A repository profile cannot declare it, and a
malformed one is refused with an error naming `close_source`. Only absorb's
`distribution.py close` runs it, once per source, with the request and receipt
protocol in the absorb distribution contract's helper interface; the checklist
never does. Unbound, absorb's closing step is skipped.
The binding and validator contract below is identical for Claude Code and Codex.

### Record-write protocol

**Binding commands.** The package itself runs these commands, each without a shell:
per-kind record writes, the ask binding (durable checkpoint and catch-up deliver
requested asks, and the filing pass and catch-up file [owed work](#owed-work-asks)), the ticket read, `--scheduled-report`, `--adapter`, sweep
`open_session_checks`, absorb's `close_source`, and the knowledge profile's
`lesson-pull-request-command`.
A string is split with shell quoting. Then, in each argument, only a leading
`$NAME`, `${NAME}` or `~` followed by `/` or ending the argument is replaced, once,
from the running environment; its replacement is not expanded again. Everything else
reaches the process unchanged: a `$` or `~` elsewhere in an argument, `~user`, pipes,
globs, redirection and command substitution. An unset leading variable stays literal,
so the command fails with an error naming that argument. Compatibility: before 0.16.5
nothing expanded; now only that leading path prefix does.

A per-kind record-write command receives one JSON
request on stdin and returns one JSON response on stdout. `lookup` and `write`
carry the item as filing judged it and the filing row with the unchanged identity:
neither the `item` nor an item copy inside the filing row holds the item's
`keep_record`, `delivered_ask`, `original_request` or the writer's earlier ask (`writer_ask`). Claude Code and Codex send
the same requests, asks included. Before any
write, lookup returns either `{"status":"not_found"}` or
`{"status":"found","receipt":{"identity":<same identity>,"destination":"durable location"}}`.
A write returns `{"status":"saved","receipt":<same receipt shape>}`.

Before an ask writer is invoked, the existing `owed-asks.jsonl` ledger saves an
`original_request` object: `binding` holds the expanded executable command and
working directory; `request` holds the complete `lookup` request. A write changes
only `operation` to `write`. Failed delivery carries the proof on the item;
a writer question carries it inside `writer_ask`. Record, checkpoint, pickup
and sweep journal intents/follow-ups preserve it unchanged, including explicit nulls and omitted optional fields.
Recommendation metadata stays outside the request. Retry looks up with the same
request and writer under the existing ledger lock, then validates the receipt
against that original owner. A carried proof alone does not authorize a command:
the existing local request-proof ledger must confirm the exact original writer
and request before replay. Unverified proof stays unresolved. For a new owed ask,
identity text and payload context both have the `Owed work: ` prefix; display text
and the carried source item's identity remain unchanged. A mismatched saved proof
is refused before lookup, never rewritten to another identity. A saved success with a lost reply therefore needs
no second write. A carried writer question or previously attempted owed ask
without proof stays unresolved; the package does not reconstruct it from prose.

Ticket requests validate `item.anchor` before invoking the binding: an object,
omission or null is supported; any other shape produces a structured failure
and preserves the item and producing identity without lookup or write. An explicit
destination does not bypass this check. String anchors are not parsed.

Sweep undo uses `reverse` with `kind`, the original `identity` and `receipt`,
the original `run_id`, and `write_operation`. It returns exactly
`{"status":"reversed"}`, or `{"status":"conflict","reason":"..."}` when
the destination changed and must be preserved. A store rejection returns
`{"status":"failed","error":"reason"}`. Reverse requests never create a
new receipt: they use the receipt from the confirmed write being reversed.

**Ask binding and filing outcomes.** A user profile may declare
`"ask": {"command": "/ask-step", "owner_agent": "example-agent"}`: one non-empty command and an optional non-empty agent identifier, or `"routed_owner": true` in its place, separate
from slots and steps. Repository profiles cannot bind it. `plan` returns `ask`
(or null) and `rerun_all_steps: true`; an attended run after an unattended run
executes every step again and asks the user, without reusing pending results.

The agent applies the filing rules in order R1, R3, R4, R7, R2, R5, R6 (see
`skills/checklist/SKILL.md`). It runs bindings, then supplies `file` an array of
outcomes with `index`, `rule`, `status`. Indexes refer to remaining open loops
followed by unrecorded `session_items`. Status is `filed`, `dropped`, `pending`,
`failed`, or `read failed`. Filed outcomes require `destination`; dropped
outcomes require `reason`. Failed outcomes carry `error`. Read-dependent R1,
R2 and R5 require `read_status: "ok"`, otherwise the item is retained as
`read failed`. Information-only R1 uses `information_only: true`. R5 also
requires `priority` and `priority_reason`. R4 native rows retain unsaved items with `pending`, `failed`, `declined`,
`nothing`, or `not configured`; only a capture disposition or applied/proposal
receipt removes the item. Failed, declined, and pending native results make
`report: "incomplete"`, listing each step and reason, without failing handoff
validation. Nothing and not configured do not make wrap incomplete. Every ask requires non-empty `choices`. R4 `destination: "ask"` retains its
payload in `filing.asks` for invocation by the driving skill. After a successful
ask acknowledgement its row keeps `binding: "ask"`, `ask_status: "filed"`,
`native_step` and `status: "pending"`; its original item stays carried. Ask
delivery does not substitute for a capture receipt.

The ask command receives `text`, source `session_id`, `directory`, linked
`ticket` or null, and `choices`. With `owner_agent` configured in the binding,
its value sets the owner before the first delivery. A retry uses the saved original
request and its original owner binding. The writer
must store this durable agent as owner, never substitute the user or source
session, and acknowledge only after ownership is saved. For configured ownership the
acknowledgement is a JSON object in `receipt` with `owner_agent` equal to the
configured identifier, read back from the saved ask. A request echo before
saving is not a receipt. With `routed_owner` the binding passes no owner: the writer
chooses the durable agent for each ask, and the receipt's `owner_agent` must be a
non-empty identifier read back from the saved ask; this satisfies durable checkpoint's
owner requirement. Missing or mismatched proof fails delivery and keeps
the item pending; checklist filing/reporting, sweep completion and slim
`ask-delivered` all enforce this check. Command-only bindings keep their
existing receipt format. This contract applies
to Claude Code and Codex, including native asks, deferred sweep asks and slim
asks. Command-only bindings retain their existing path until the configured
writer has been proven with one real ask from each provider; do not cut over
or declare migration complete from fixture tests alone. Asks never become tickets. `file` returns the
payload with a `filing` object holding `items`, `warnings`, `failures`, and
`asks` grouped by directory. Each item includes the original item, its rule,
its binding and outcome; asks include their command payload. Keep this report
in the checkpoint payload and pass the written handoff to `report --handoff H`.
Without an ask binding, retain the handoff and list its asks under their
directory for the sweep report. Failed writes also retain items and report
errors. The filing report's `operation` is `wrap` for `file` and `record`
otherwise. Only the wrap sets `resume.next_action`: `Session finished.` when
complete, otherwise the retained items are named there; `record` keeps the
caller's `resume.next_action`. The wrap check fails on bound carried items
and, with nothing carried, on any other `resume.next_action` than `Session finished.`
whatever the report's `operation`, but warns and passes for unbound destinations. Checkpoint behavior is unchanged.

#### Owed-work asks

The user profile's optional `owed_asks` (`true` or `false`, default `false`) makes
each owed item also an ask. Repository profiles cannot set it. With it off, filing is
unchanged and no row needs `owed`. With it on, the `record` step in `plan` has
`owed_asks: true`, and:

- A row under R2 or R5 that would be written (status `pending` or `filed`) must say
  `owed: true` or `owed: false`. Without a boolean the row fails, naming the field,
  and its item stays carried. `owed: false` (a progress note, or finished work)
  files no ask.
- After the record write of an owed item returns its receipt, the pass files an ask
  through the ask binding, run as a binding command with the record-write protocol
  (`kind: "asks"`: `lookup`, then `write` only when not found). The ask holds the
  item as filed, so its `session_id`, `produced_at` and full `context`, `text` equal
  to that context, `owed: true`, the linked `ticket`, and `choices` (the item's,
  else `done` and `drop`). `owed_by`, when the item names who owes it, goes with it.
  The ticket is the commented one for R2 and the new one for R5. A GitHub issue
  or issue comment URL is carried as `owner/repo#N`; other references pass through
  unchanged. Owner rules are
  those of the ask binding; a durable checkpoint and catch-up also require an agent
  owner (the item's or the binding's `owner_agent`, or `routed_owner`), as for their
  other asks, and keep the item carried without one.
- The `identity` of this ask's lookup and write has `text` set to `Owed work: ` plus
  the item's context, so a receipt for another ask about the item, such as a
  writer's scope ask, never counts as this one.
- The item is settled only with both receipts. The row then has `ask_status: "filed"`
  and `ask_receipt`, the item leaves `resume.open_loops`, and `resume.ask_links`
  links the ask. A failed or uncertain ask keeps the item carried and fails wrap; the
  next attempt finds the record receipt and files only the ask.
- Once the record write of an owed item is confirmed or may have happened (an
  `uncertain` write), the machine's owed-ask list names the item and the ticket
  references known for it. Until its ask receipt exists, and while the setting is on,
  an R1 or R6 row for it fails: a record that is or may be there is no reason to drop
  it. Judge it R2 or R5 again with `owed` (`false` when the work is no longer owed).
  The list names an item by its `session_id`, `produced_at` and `context`; one
  without its own session and time, only by its `context`, and such an item stays
  refused after its ask, since another may share the text.
- A row keeps the linked ticket in `ask_ticket`, so a retry that resubmits the
  returned row links the same ticket.
- With no ask binding the record write still runs, the row is `unbound` with
  `missing_binding: "ask"`, and the item stays carried with a warning.

The wrap (`file`), the `record` step, the durable checkpoint, catch-up and the sweep
apply the same rule. The sweep's agent files the ask (§12).

**Unattended mode** is optional and absent by default. A user who launches sessions and
leaves them to execute approved work describes that mode in the `unattended` section:

| Key | Meaning |
|---|---|
| `state_module` | A Python file exposing `state_path(session_id)` and `read_state(path, session_id)`. The state is a mapping with `mode` (`"afk"` while the slate is running), `updated_by`, and `updated_at`. |
| `completion_command` | A regular expression matching the command that completes a slate. |
| `completed_by` | The `updated_by` values that command leaves in the state. |

While the state module reports `afk`, `wrap-cadence` answers `checkpoint`. After the
completion command succeeds it answers `unattended-checklist` until a passing
`wrap-check --unattended`, or an explicit attended `plan` starts all steps
afresh after an unfinished unattended wrap. Without the section every interactive session is `checklist`.

### Unattended slim: `scripts/lib/slim.py`

Runs in any session kind. `plan`, `begin`, `workspace` and `finish` refuse, exit 1, with the auto-apply setting off or the lesson routing's `lesson-policy: propose`. State is `slim-state.json` beside the over-limit records, so one machine runs the step; it is given every machine's records. Every path is keyed by its canonical spelling. Clones are shallow, run no hooks, never happen under the state lock, and a plan clones each repository at most once. Remote commands time out after 120 seconds (clones 600), or `HIPPOCAMPUS_SLIM_REMOTE_TIMEOUT` seconds; a remote that cannot be read is a warning for that repository, never a failed command. All output is JSON.

| Command | Result |
|---|---|
| `plan --records F [--records F ...]` | Start a run over the given `{"records": [...]}` files, records of one file merged (the newest measurement per tool and unit; duplicate rules and sessions joined). First settles a slim whose helper stopped mid-push from its remotes (a branch found there is recorded and gets its ask; one not found is a failure), then closes a run that stopped early, composing its asks. Settles each awaiting branch gone from its remote: merged if its diff reverses cleanly on the default branch, rejected only if its diff still applies there. When neither check is conclusive, or a git error occurs, it stays awaiting its decision with a warning. The newest slim's settlement decides the recorded file's eligibility, even if an older slim has another repository's branch awaiting its decision. Returns `run_id`, `queued`, `skipped` (awaiting a decision, `over limit, slim rejected` or `over limit, slim stalled`), `deferred` (a file a waiting branch changed; one frozen by an earlier run's branch gets one ask per branch when the run closes), `unreachable` (the file's repository, or one holding a duplicate of its rule, is not in `slim_checkouts` or cannot be read), `warnings` and `undelivered_asks`. |
| `begin --run R` | With `done: false`, the open slim: `slim_id`, `repository`, `path`, `file`, `workspaces`, `limits`, `duplicates`, `frozen` and `surfaces`, plus `surfaces_error` when the lesson routing cannot be read (surfaces unknown, not none). It repeats the open slim until `finish`. A file an earlier slim froze goes to `deferred` and does not count toward the three. With `done: true`, the closed run: `analyzed`, `asks`, `results`, `waiting`, `skipped`, `deferred`, `unreachable`, `failed`. |
| `workspace --run R --repository owner/name` | Clone another repository's default branch for the open slim. |
| `finish --run R --result F` | Apply the result (schema in the `slim-unattended` skill): reduce each path to its one spelling, drop edits to a frozen file with their `group` and move the contradiction, duplicate and rule rows naming that file to "not done", commit one branch per repository (`slim/<run>-<path>-<digest>`), record the branches, then push them; a push that errors after the remote took the branch counts as pushed. Returns `status`: `slimmed`, `pending-unverified` (publication unconfirmed after a push error; its ask says so and its files stay frozen until a later plan reconciles the push), `unchanged`, `unverified` (no branch, an ordinary ask) or `failed`, with `sizes` and `branches`. A result that is malformed, names a path inside `.git`, a directory or a path through a link, has an `old` that does not appear exactly once, has an edit that leaves its file as it is, or leaves the file over a limit with no `left`, is refused, exit 1, before any push: it changes nothing and the slim stays open. While a stopped push is unsettled, `begin` and `finish` refuse until `plan`. |
| `decide --repository owner/name --branch B --decision merged\|rejected` | Settle a branch. `rejected` keeps the file's size on the default branch at that moment. A settled branch refuses, exit 1. |
| `retry --repository owner/name --path P` | Let a stalled file back into later runs. |
| `ask-delivered --ask ID --receipt T` | Settle a delivered ask (`T` is a JSON receipt with matching `owner_agent` when configured), which `plan` otherwise lists again. |

Slim reads the ask binding from `CHECKLIST_USER_PROFILE`, or the default user
checklist profile under `XDG_CONFIG_HOME` (otherwise `~/.config`). An explicit
missing or invalid profile fails without settling pending asks. New, retained
and repeated closed-run asks all receive the configured owner; their producing
identity remains unchanged. Sweep act plans pin the actual ask binding; a
reserved plan missing that field fails before delivery or settlement, preserving
its pending work rather than inferring an ownerless binding.

A slim's ask has `choices: []`, `applied: true` and no default or deadline. Its text lists, in order: contradictions, duplicates, rules removed or rewritten, sizes, branches, then branches not pushed, choices not done because their file is deferred, what was deferred, what is left, surfaces to regenerate, and how to undo or stop it. The package never merges a slim branch and schedules nothing.

## 7. Skills

29 skills, each a directory with a `SKILL.md`. An adapter installs them where its tool
looks for skills. Each resolves its scripts from its own real directory, never from a
tool-specific home directory.

| Skill | Role |
|---|---|
| `hippocampus-set-up` | Create or extend the user profile and write and validate the user-owned record-read skill, with the user present. |
| `keep-warm` | Explicit on/off for a bounded two-wake subscription. |
| `checkpoint` | Checkpoint the current session. `scripts/checkpoint.sh` is the entry point the checklist also calls. |
| `pickup` | Resume after a cold start. Its engine is `scripts/pickup.py`. |
| `checklist` | Wrap through the spine plus profile steps. |
| `record` | Run per-kind record writes mid-session or as checklist’s first step. |
| `handoff-prompt` | A copy-pasteable prompt that hands a slice of work to another session. |
| `sweep` | Sweep report and configured filing for abandoned sessions; see [sweep contract](docs/sweep.md). |
| `wip` | In-flight work, blockers, and pending approvals for the current session. |
| `improve-harness` | Route a lesson to the user's rules, skills, agent definitions, or memory. |
| `slim-harness` | Review one instruction source with the user, resolve conflicts, and leave edits uncommitted. |
| `slim-unattended` | Slim recorded over-limit files without the user, leaving each result on a branch with an ask. |
| `absorb` | `/hippocampus:absorb` | See the absorb skill. |
| `dev-research` | `/hippocampus:dev-research` | See the dev-research skill. |
| `feature-research` | `/hippocampus:feature-research` | See the feature-research skill. |
| `feedback-research` | `/hippocampus:feedback-research` | See the feedback-research skill. |
| `knowledge-capture` | `/hippocampus:knowledge-capture` | See the knowledge-capture skill. |
| `knowledge-lookup` | `/hippocampus:knowledge-lookup` | See the knowledge-lookup skill. |
| `meeting-capture` | `/hippocampus:meeting-capture` | See the meeting-capture skill. |
| `quick-research` | `/hippocampus:quick-research` | See the quick-research skill. |
| `research-absorb` | `/hippocampus:research-absorb` | See the research-absorb skill. |
| `research-sources` | `/hippocampus:research-sources` | See the research-sources skill. |
| `research-to-wiki` | `/hippocampus:research-to-wiki` | See the research-to-wiki skill. |
| `research-topic` | `/hippocampus:research-topic` | See the research-topic skill. |
| `transcribe` | `/hippocampus:transcribe` | See the transcribe skill. |
| `vault-audit` | `/hippocampus:vault-audit` | See the vault-audit skill. |
| `vault-compile` | `/hippocampus:vault-compile` | See the vault-compile skill. |
| `wiki-audit` | `/hippocampus:wiki-audit` | See the wiki-audit skill. |
| `wiki-compile` | `/hippocampus:wiki-compile` | See the wiki-compile skill. |

## 9. Checking for personal references

`scripts/lib/reference_check.py --terms FILE PATH...` reports every occurrence of a listed
term, case-insensitively, as `path:line:column: term: text`. Exit status 0 is clean, 1 has
findings, 2 is a usage error. The term list is supplied by the caller and is not part of this
repository. `tests/test_shipped_surface.py` runs the check over the whole tree when
`REFERENCE_CHECK_TERMS` names a list.

## 10. Codex installation and normalization

`python3 scripts/install-codex.py [--codex-home PATH] [--codex PATH]` installs a
runtime copy, the 29 skill links, six hippocampus hooks and the optional actor
guard. The installer owns only the registrations and links recorded in
`hippocampus-install.json`; other hooks and configuration survive. Its seven
handlers must match `hooks/list` with `trustStatus: trusted`, or it restores the
previous install. `--uninstall` removes the adapter, retaining shared state.

`scripts/codex-hook.py OPERATION` reads one captured-shape Codex payload on stdin,
normalizes string tool responses and calls the shared engines through commands.
Advisory errors exit zero. `HIPPOCAMPUS_HARNESS=codex` selects the Codex transcript
context parser and actor classification for these calls. When Codex is the running tool
(section 1), command-line checklist operations also read that session's `session_meta`
from `CODEX_HOME/sessions`. Source `exec`, subagents, unknown sources, mismatched
identity, and unreadable metadata are refused; interactive CLI, desktop and
app-server sources ignore a parent's `CLAUDE_CODE_ENTRYPOINT`. No caller-provided
model or tool name establishes interactive authority.

## 9. Record read: `scripts/lib/record_read.py`

A record read is defined in [the glossary](docs/glossary.md#language). The agent
runs the skill named by the user profile's `record_read.command`, gives it one
request below, then validates its JSON response before rendering it. The pickup
script does not execute this binding; the agent owns this read. The `ticket_status`,
`open_ticket_search` and [`waiting_status`](#waiting-source-reads) reads are read-only.
A `commitments` read may file asks, and says what it filed or found finished in
`settlements`; a caller that must not write skips it with `--no-commitments`. Record
changes otherwise run through per-kind record writes in the package record step. The
package supplies no record service. During setup, disclose that a commitments
probe can create real asks and obtain explicit permission before invoking it.
Without permission skip that probe; a read-only ticket-status probe can prove
read access instead. The setup skill's executable `scripts/probe.py` gate refuses
a commitments command without `--allow-ask-writes`; the agent sets that flag only
for the agreed request after permission. Tool-native invocations use the same
agent permission gate. This attended setup helper is separate from pickup and
sweep, which never execute record-read bindings.

Requests and responses have fixed fields. No additional, free-form, or
tracker-specific fields are permitted. Skill authors put additional context in
`title` or `latest_progress` text. Reference and link strings belong to the user's
record; the package imposes no service-specific reference or URL format.

### Ticket status

Input: `{"kind": "ticket_status", "references": ["work:17", "work:missing"]}`.
`references` is the list of ticket references the handoff points to. Output has
exactly `kind` and `rows`, with exactly one row per distinct input reference;
unresolvable references must appear, never be omitted:

```json
{
  "kind": "ticket_status",
  "rows": [
    {
      "reference": "work:17",
      "title": "Carry the work",
      "state": "active",
      "link": "https://example.org/work/17",
      "latest_progress": "Contract approved"
    },
    {
      "reference": "work:missing",
      "title": "",
      "state": "not_found",
      "link": "",
      "latest_progress": ""
    }
  ]
}
```

Every row has exactly the five fields shown, all strings. `reference` and `state`
are non-empty. `title` and `link` are non-empty except for a `not_found` row.
`latest_progress` may be empty when no progress is recorded. `not_found` is the
reserved state for an unresolvable reference; other non-empty state strings come
from the record. References cannot repeat within a response.

### Open-ticket search

Input: `{"kind": "open_ticket_search", "text": "carried item text"}`. The
text is the unchanged item text that needs a possible ticket destination. Output
has exactly `kind` and `rows`; each row has exactly `reference`, `title`,
`state`, and `link`, all non-empty strings. `state` is exactly `open`, so a
response cannot use a closed ticket as a filing destination. References cannot
repeat. An empty `rows` array is a successful search with no match.

### Commitments

Input: `{"kind": "commitments", "session_id": "resumed-session-id",
"repository": "/path/to/repository", "handoff": {}}`. `session_id` is the resumed
session's id, `repository` is its repository path, and `handoff` is its full handoff
JSON object (the empty object here only abbreviates that value).
Output has exactly `kind` and `rows`; one row represents one piece of work the
record holds as carried by that session:

```json
{
  "kind": "commitments",
  "rows": [
    {
      "reference": "work:17",
      "title": "Carry the work",
      "state": "active",
      "link": "https://example.org/work/17"
    }
  ]
}
```

Each row has exactly these four fields, all non-empty strings. References cannot
repeat within a response. The state is text from the record, with no
service-specific enumeration. The handoff is input context, not a response field.

A `commitments` response may also carry `settlements`, an array naming items of the
handoff that the read filed or found finished:

```json
{"kind": "commitments", "rows": [], "settlements": [
  {"identity": {"session_id": "resumed-session-id", "produced_at": "2026-11-03T12:00:00Z",
                "type": "progress", "text": "the item's context"},
   "disposition": "filed", "destination": "ask:17"}
]}
```

Each row has exactly `identity` (with exactly `session_id`, `produced_at`, `type` and
`text`, the item's `context`), `disposition` (`filed`, `dropped` or `done`) and
`destination` (the ask or ticket reference; for `dropped`, the reason), every string
non-empty. Identities cannot repeat. A response without the array stays valid, and no
other response kind takes it. Pickup applies it (§4).

### Empty results, errors, and validation

Successful responses with no work use `{"kind": "ticket_status", "rows": []}`,
`{"kind": "commitments", "rows": []}`, or
`{"kind": "open_ticket_search", "rows": []}`. For ticket status, an empty list is
appropriate only when no references were requested. Any request may instead return exactly
`{"kind": "error", "reason": "record unavailable"}` with a non-empty reason. An
error is never interpreted as an empty list or reported as `valid`.

Pass a response on stdin to either command:

```sh
python3 scripts/lib/record_read.py --expect ticket_status < response.json
python3 scripts/lib/record_read.py --expect commitments < response.json
python3 scripts/lib/record_read.py --expect open_ticket_search < response.json
```

| Stdout (one line) | Exit status | Meaning |
|---|---|---|
| `valid` | 0 | A structurally valid success response. |
| `invalid: <reason>` | 1 | Malformed JSON, missing or extra fields, wrong types, duplicate fields or references, unknown shape, or unexpected response kind. |
| `error: <reason>` | 2 | An explicit failure reported by the binding. Whitespace in its reason is collapsed to keep the verdict on one line. |

Without `--expect`, any success kind is accepted. An error is accepted as a
failure for either expected kind. Validation uses only the Python standard library,
reads stdin, prints a deterministic verdict, and never executes a skill or contacts
the record. It validates response structure; the calling agent must also check
that the response covers the requested references and reflects the requested
session. A structural verdict cannot establish record accuracy or completeness.

## 12. Sweep plan and results contract

The shared command defaults to watch-only. `sweep.mode: "act"` enables planning
when `run` receives `--decisions`. Without decisions it writes a watch-only
inventory, even with act configured. The agent performs every profile binding
call, following its `command` and `instructions` as during a checklist wrap.
The agent executes record writes as described in `skills/record/SKILL.md`; the package never executes record-read or persist bindings.
An owed R5 retry whose destination matches a ticket confirmed by an identity-matched
saved receipt in its owed-ask record consumes zero new-ticket quota; every genuinely new destination remains subject
to the configured `sweep.new_ticket_limit`. Lookup, original-request proof and
both receipt requirements still apply. Proposed targets, including valid-looking ticket
references without a confirmed receipt, still reserve capacity.
With `owed_asks` on, an R2 or R5 decision says `owed`; one that does not is `failed`,
naming the field. When `complete` confirms the comment or new ticket of an owed item,
it returns `phase: "planned"` with an `ask` intent carrying the [owed-work ask](#owed-work-asks).
Look that ask up and write it under the intent's `identity`, whose `text` starts `Owed work: `.
With `ask.routed_owner`, every ask result's `receipt` is an object naming `owner_agent`.
The agent files it as any ask and completes the same run again. Only a confirmed ask
leaves the item `written` or `already_written` with `ask_status: "filed"`; otherwise
the handoff is kept, and a later run finds the record write and files only the ask.
With no ask binding the row is `unbound` with `missing_binding: "ask"`.
Durable checkpoint and catch-up execute the ask binding themselves for an ask whose
delivery is requested, as a binding command (§6 Binding commands). Skill
commands need no executable adapter or JSON stdin/stdout protocol.
`--user-profile` overrides `CHECKLIST_USER_PROFILE`, then
`$XDG_CONFIG_HOME/hippocampus/checklist-profile.md` (default `~/.config/hippocampus/checklist-profile.md`).
Only the user profile supplies bindings.

### Report and sweep journal

Act and undo JSON expose separate `report` and `journal` paths. Act writes
`<run-id>.md` and `<run-id>.journal.json`; undo writes `<run-id>.undo.md` and
`<run-id>.undo.journal.json`. The journal envelope has `format`, `report`,
`revision` and `payload`; format is `hippocampus-sweep-journal-v1` and payload
is the complete operation state. Reports show judged outcomes once, counts,
receipts, errors, retained-source reasons and their committed journal revision;
they omit unoffered rows, empty sections and embedded machine data. Watch-only
and retention have reports only, with no journal or recovery reader.

Every save commits the journal atomically before publishing the report, and
refuses a journal another process changed or replaced since this one read it. After
commit, a report failure exits nonzero before another effect, names the journal
and retains or publishes the reservation. Retry the same command to publish the
committed report and resume; even completed state retains its reservation until
publication succeeds. Completion follows the reserved journal despite a changed
report location or missing/stale report. Invalid, missing, symlinked or mismatched
journals refuse without source changes or clearing the reservation; either
artifact being a symlink refuses publication. No cross-file transaction or
arbitrary older-copy rollback detection is promised.

**Closed by their own values.** `inspect` lists each candidate's hidden copies
(see **Spilled items**) under `terminal_closed`, apart from `items`, with
`identity`, `item`, `type`, `field`, `word` and `value`; they take no batch slot
and accept no decision. A run's report lists each under a `terminal_closed`
section with `source_handoff` and `outcome`: `dry run`, or in act mode `closed`
with its `receipt`, written at planning even with an empty decisions array. A
kept or archived handoff row carries the number as `terminal_closed`, beside
`settled_loops`. A failed receipt write is an error in the report; the row stays
`dry run` and the handoff is kept. Undo leaves these receipts in place.

The new CLI refuses old embedded-Markdown state without changing its artifacts.
Finish old reservations using the matching previous package before upgrade;
never discard intents/reservations. See [previous-format recovery](docs/sweep.md#previous-format-recovery)
for old completion and completed-run undo, including the original report location.
The old CLI handles a new reservation as a missing `report` key and exits nonzero;
concurrent mixed-version writers are unsupported.

**Report pruning.** `python3 scripts/lib/sweep.py prune-reports [--days N] [--apply]`
deletes old sweep reports and journals, for runs from either tool. Without `--apply`
it is a dry run and deletes nothing. The package creates no timer; run it from your
own scheduler. **A sweep can no longer be undone once its journal is pruned.**

It deletes only regular files (never symbolic links) directly inside the configured
`sweep.report_location`, named `<run-id>` (32 hexadecimal characters) plus `.md`,
`.md.gz`, `.journal.json`, `.undo.md` or `.undo.journal.json`. A run's files are
deleted or kept together: all must have been modified more than `--days` (default 7,
at least 1) ago, the run must not be the one the store reservation names, and each of
its journals must be a readable, completed act or undo journal. Retention reports, the
judged-items and open-session ask stores and every other file stay.

It prints one JSON object: `applied`, `days`, `files`, `bytes` (with `--apply`, what
was deleted), `kept` (`path`, `reason`: each old run held back by the reservation, an
unfinished or unreadable journal, or a file that is not regular) and `errors` (`path`,
`reason`). A file that cannot be deleted is listed in `errors`, other runs are still
handled, and the exit status is 1. A run's reports are deleted before its journals
and it stops at the first failure, so a stuck report keeps its journal; a stuck
journal can be left without its report. A missing report
directory or nothing old exits 0. An invalid reservation deletes nothing and exits 1.
The command holds the store lock: a sweep started while it runs exits 2 as already
running, and so does the prune while a sweep holds the lock.

### Plan, perform, complete

```bash
python3 scripts/lib/sweep.py run --scope all --decisions /example/decisions.json --user-profile /example/profile.md
python3 scripts/lib/sweep.py complete --run-id <run-id> --results /example/results.json
python3 scripts/lib/sweep.py verify-complete --journal /example/<run-id>.journal.json
```

Planning exits successfully while work is pending. The read-only final check
exits zero only for a completed act journal; otherwise it identifies the run,
phase, pending count and recovery step. Both drivers and scheduled callers must
use it; a report path or a finished agent turn is not completion evidence.
Scheduled jobs must wire the check in their own workflow.

Act `run` validates the agent's decisions, journals every planned write with
outcome `intent`, and returns JSON containing `run_id`, `report`, `journal`, `phase` and
`work`. No archive or worktree removal happens at this step. Each work entry
contains a stable `write_id`, `operation`, unchanged `identity`, producing
`session_id`, `directory`, `source_handoff`, `text`, `rule` and `destination`.
Each work entry carries the item as filing judged it; the agent sends that item unchanged.
Record-write work also carries the selected `command`, retained with its receipt
for undo through the same record write. Identity consists of the producing session, production time and text, never
position. A successor keeps the original identity.

The run plans one intent per operation and item identity, however many handoffs carry the item
(an owed record write or ask never stands in for one that owes nothing, and copies bound for
different record kinds each keep their own write). A shared ask is the one from the copy carrying an
`original_request` proof, when one does. The shared intent uses the first
copy's destination and choices. Only the first copy is in
`work`; every other copy's row carries `shares_ask`, the shared intent's write id, whatever the
operation, and takes its result from that intent: the agent performs nothing for it and supplies no
result. Completion gives each copy the shared outcome, receipt, destination and error, a `written`
record write as `already_written`, so reports and undo name the write once; `apply_lesson` and
`apply_knowledge` copies are each applied from the shared assessment, under their own open-session
protection, and one whose session is open stays `carried`. Each source handoff is then archived or
kept by its own rows: a failed, uncertain or carried result keeps them all. A run planned with one
intent per copy completes unchanged. Per-operation fields are:

| Operation | Agent uses | Additional fields |
|---|---|---|
| `create_ticket` | `record_writes.tickets` | `priority`, `priority_reason` |
| `comment` | `record_writes.tickets` | destination ticket; inherits its priority |
| `edit_document` | `record_writes.documents` | destination document |
| `native_step` | package skill in unattended mode | `native_step`: `lessons` or `knowledge`; `command`; `unattended: true` |
| `apply_lesson` | agent's assessment; `complete` writes and commits it | `native_step`: `lessons`; `command`; `ledger_session` |
| `apply_knowledge` | package skill's Auto-apply section; `complete` checks the capture | `native_step`: `knowledge`; `command`; `ledger_session` |
| `persist` | persist binding, after lessons are committed | `command`; `checkouts`; `surfaces` |
| `ask` | ask binding, or direct presentation for interactive open sessions | `ticket` (possibly null), `choices`; open sessions also carry `activity_at` |

R1/R2 reads use the profile's `record_read`; R5 uses its `open_ticket_search`
request before choosing a new ticket. One relevant open match becomes R2 and its
`destination` explicitly names that selected ticket. This also applies to a
carried ticket selected after a status read covering all requested references.
Use the selected row's reference or link accepted by the configured tickets
record write, including opaque references and cross-repository targets; preserve
item text, producing identity and source context. Closed, not-found, unrelated
or unknown tickets do not justify R2. Several plausible matches become R3 with
choices listing the candidates; unresolved relevance requires an ask, not a
guessed target. A nonempty unrelated search does not permit creation. Missing,
blank or unusable R2 destinations fail that item and retain its source, without
a creation fallback or blocking independent valid rows. The target travels
through the intent and identity lookup to the comment request and receipt;
a retry reuses the saved destination and receipt without adding a comment.
The engine treats `read_status: "ok"` as agent evidence, without
performing a read or search. Missing, failed, unsupported or malformed reads
remain `read failed`, never absence. Information-only R1 needs no read.

After a successful empty `open_ticket_search`, the shared sweep procedure uses:

```bash
python3 scripts/lib/sweep.py resolve-destination --scope all --decisions /example/search-responses.json
```

Use the same scope and open-session evidence as inspection. Input is an array of
`{"handoff":"<inspected path>","identity":<unchanged identity>,"search_response":"<complete JSON response>"}`.
Only unique offered items are eligible; ambiguous identities yield no resolution,
and non-offered/unknown identities are refused. Each output row retains `handoff`
and `identity`, and adds `repository` (usable `owner/repo` or null), `outcome` and
`reason`. Unknown/invalid responses yield `read failed`; valid nonempty searches
yield `matches` for agent judgment. Neither reads repository evidence. Only a
validated empty response yields `resolved` or `unresolved`.

Repository evidence comes from supported item anchors first (`anchor.ticket`,
`anchor.project`, or top-level `ticket`: hosted repository/issue URL,
`owner/repo#number`, or `owner/repo`), otherwise the source handoff's
`git.repository_root` and source working directory. Hosted URLs reuse the package's
remote parser; destinations require two path segments. Source repositories use
`origin`, else their sole remote. Missing/unreadable checkouts, local/unsupported
remotes, ambiguous remotes and conflicting source identities remain unresolved.
Unsupported or conflicting explicit anchors do not fall through to the source.
Explicit anchors can identify cross-repository work; the agent confirms semantic
ownership. The resolver never uses the sweep runner's checkout.

The agent constructs R5 with the resolved repository as `destination`, a successful
read, priority and priority reason; resolver `outcome` is not a filing field.
Unresolved results include concrete `choices` naming the uncertainty and become
R3 through the configured ask binding/owner, preserving text and identity. An
unbound/failed ask retains its source. Before delivery the normal identity lookup
reuses any saved ask; the resolver delivers nothing. The resolver neither chooses
a filing rule nor executes bindings, and ticket-writer destination refusals stay
unchanged. Claude Code and Codex use this same command and shared procedure.

The agent supplies one result per `write_id` in a JSON array:

```json
[{"write_id":"<from-work>","status":"written","receipt":{"identity":{"session_id":"<producer>","produced_at":"<timestamp>","text":"<item text>"},"destination":"<actual-destination>"},"destination":"<actual-destination>"}]
```

| Status | Meaning and required fields |
|---|---|
| `written` | Confirmed write by this run; nonempty `receipt` and `destination` |
| `already_written` | Identity found before writing; original `receipt` and `destination` |
| `failed` | No write occurred; `error` |
| `uncertain` | Write may have occurred; optional `error` |
| `assessed` | `apply_lesson` or `apply_knowledge` only: a `lesson` or `knowledge` object, the wrap's row without `index` |

For per-kind record writes, `receipt` is the complete object returned by the
record-write command: its `identity` must match the planned item and its
`destination` must match the result's destination. Preserve any additional
receipt fields unchanged in results, reports, and undo requests. Ask and persist
receipts without preserved request proof retain their existing format. An ask
with `original_request` requires the complete saved receipt object, matching
the original identity, destination and owner. Sweep verifies carried proof
against the local request ledger before exposing an executable ask intent and
again before accepting its result. Current profile policy still applies; a
changed or removed ask binding cannot replace the proven original writer.
The driving agent uses the shared ask lookup/write lock and exact saved request;
the sweep engine executes no ask binding. Missing or unverified proof stays unresolved.

A missing result is `uncertain`. Missing or malformed acknowledgements and
lost replies must never be reported as failed. `complete` commits the sweep journal
before and after each effect outside it and once as the call ends, so after an
interrupted call submit the same results file again. Failed and uncertain items keep their
handoffs. Results cannot overwrite already recorded outcomes. A later run
resolves uncertain writes through identity lookup. `already_written` does not
count as new this run and does not belong to this run's undo journal.

A `native_step` carries its item and applies nothing. Return `carried`;
`nothing`, `not configured`, `declined`, `failed`, and `uncertain` also retain
the item. Native `written` and `already_written` are rejected.

With the auto-apply setting on, `run` adds `auto_apply`, as `plan` does at a wrap, and
act mode plans `apply_lesson` and `apply_knowledge` in place of `native_step`, except a
lesson under `lesson-policy: propose`, which stays a `native_step` whose `reason` says so.
Each section adds `would_apply` (watch-only, outcome `would apply`), `lessons_applied`,
`lessons_not_pushed`, `knowledge_captured` and `already_settled`. Watch-only runs the same ledger
search as act mode, read-only: an item a ledger already settles is listed under `already_settled`,
never under `would_apply`. With the setting off none of these appear. An unreadable lesson routing or a mistyped setting adds an `auto-apply` row to `errors` and sets what it governs to `failed` in `auto_apply`; those items stay `native_step` and the run continues.

Those two operations also accept the `native_step` statuses except `written` and
`already_written`, which are rejected. `complete --knowledge-profile P` (default
`~/.config/hippocampus/profile.md`) applies each `assessed` result through the wrap's
modules, measuring a capture's files from the run's `started_at`; one that cannot apply
is `failed` alone, whatever it raises; work already in the ledger stands, with a `warning`,
and goes on to delivery. Before it applies anything, `complete` reads the open-session evidence
given on that same call (or the configured checks) and the current activity of every handoff: an
`assessed` item whose handoff's or producing session is open, active again, or of unknown
abandonment is `carried` with that reason and nothing is written, committed or pushed for it; an
`applied` commit whose session is open is `not pushed` until a later sweep delivers it, and its
ask is not raised. New outcomes go to the ledger of the item's producing session, and every
session's ledger is searched by the item's identity (`ledger_session` names the one used); a
malformed ledger row, including one whose status is not a known terminal status (`applied`,
`dropped`, `failed`, `asked`; `captured`, `asked`, `failed`), fails only itself, named in `errors`, and the
rest of that ledger is still searched; the item such a row names stays `carried`, with the reason,
until the row is repaired. A
settled item (a lesson applied or dropped, a capture, or a fact whose ask was delivered) gets no work
entry and is reported under `already_settled` with outcome `already_written`, or `dropped`;
those rows are this run's work in no list, and undo never names them. A row's `receipt` is its commit, its target with no commit,
or a capture's files; a lesson row also keeps `target`, `change`, `commit`, `branch`,
`delivery` and any `pull_request`. A commit is `applied` until delivered, then `written`, or
`not pushed` with `error`, which keeps its handoff. With commits to deliver and persist bound,
`complete` journals one `persist` intent, returns `planned`, and on the next call delivers
as `deliver-lessons` does, only when that result is `written` or `already_written`; any other
result leaves the commits `not pushed` with the reason, including `uncertain` with a null `error`. With persist unbound it delivers at once. Asks for facts about the user, for new-skill lessons (`asked`, never written, with the item's choices; one already `asked` but not delivered is raised again from its recorded outcome, with no new assessment; one delivered or answered in any ledger is never raised again; a delivered one keeps its ask row `written`, while the lesson's row stays `carried` and its handoff kept, and is assessed again in every later act run without a new ask: the row's `answer` is read as at `apply-lessons`, and `create the skill` hands the lesson off once, in one run at most, its row `carried` with `skill_creator`, the proposal for the running tool's skill creator, and its handoff kept; an outcome with `creator_handed_off` is not handed off again: every later act run keeps the handoff and marks the row `carried` with `skill_creator_waiting: true`, its reason naming the handoff that keeps the proposal, until an assessment `skip` reports the skill written, whatever answer later runs read; another hand-off takes a new lesson with its own ask) and for always-loaded lessons follow in the
same way, the latter only once its commit is delivered, with `choices: []`; a commit `not pushed` raises no ask yet; a delivered ask settles its item, apart from a new-skill lesson's, and its ledger records that, so no later run raises it again.
An ask raised during completion is shared the same way: when two handoffs carry the same item, the
second's ask row carries `shares_ask` (the first ask's write id) and takes that ask's outcome,
receipt and error instead of journaling a second intent.

If an older slot leaves work pending without writing, return `failed` with `pending:
true` and an error. Completion journals an ask for that item. If worktree
checks fail after filing, completion journals an ask from that recheck, never
from the initial inventory's retention proposal. Open-idle-session asks likewise
wait for refreshed session checks and activity during completion. Configured
checks rerun without inheriting their earlier session ids; `complete` accepts
`--open-sessions` to replace agent inspection evidence. These deferred asks and
slot-pending asks return `phase: "planned"` with the expanded work list: perform
only new `intent` entries and call `complete` again. Archive waits for those results.
`inspect` and `run` offer at most `sweep.batch_size` (default 50) distinct unambiguous
items of abandoned sessions for judgment, fewest earlier offers first, then oldest
by production time; each inspected item has `offered` and `judged`, and an
unjudged one `offer_attempts`. One copy of an identity carried by several handoffs is
offered; the others name it in `copy_of`, and a decision for one copy applies to every
copy without its own. An item neither offered nor decided
is `not offered` and keeps its handoff. An act run stores every decision whose
outcome is not `pending judgment`, `read failed` or `failed` in the re-offer
record, `judged-items.json` beside the reports, keyed by item identity; later runs
never offer those items again and plan their recorded decision, with supplied
decisions taking precedence. A recorded decision whose outcome is one of those
three is removed, and an offered item ending in one of them has its offer counted.
`complete-undo` removes the items of every handoff it restores. A malformed record
fails `inspect` and `run` with exit 1 and names the file. Watch-only never writes
the record. At most
`sweep.apply_limit` (default 10) items, lessons and knowledge together and oldest
first, are planned for applying per run; the rest stay `carried` with
`apply_limited: true` and keep their handoffs. Each
`run` report has `batch`: `batch_size`, `items_offered`, `copies_offered`, `items_judged_earlier`,
`items_left` and `decisions_left` (distinct identities), `apply_limit`, `apply_limit_reached`, `items_over_limit` (every kind)
and `lessons_over_limit` (lessons only).

The global new-ticket limit (default 10) reserves a place for each planned
creation across all directories. Excess items stay unfiled and one ask names
the affected directories. This conservatively counts failed or preexisting
creations against that plan's capacity too.

### Binding identity obligation

Record writes and ask bindings store the unchanged item identity with every write,
with its original receipt, destination and originating run id. The agent asks
the appropriate binding whether that identity exists **before every write**,
including retries, slots, asks and successor handoffs. An existing identity
becomes `already_written`; a failed lookup blocks the write. The identity
index covers all writes, including closed destinations, and must prevent
concurrent or delayed writes with the same identity. Never change an existing
write's ownership to the current run. Keep preimages needed for document or
slot reversal under the receipt. These obligations name no record service.

### Store reservation and completion safeguards

Each command acquires the exclusive nonblocking lock on the handoff store's
directory inode (or nearest existing ancestor). Before an act plan returns,
it also saves a store-scoped reservation journal pointer beside the store,
`.<store-name>.sweep-pending.json`. This survives the command exiting and a
change of configured report location. A later `run`, undo or retention exits
with `already running` until the reserved run completes; `inspect` remains
read-only. `complete` follows that pointer and accepts only its owning run id.
After recording all results, finalizing the run and publishing its report it releases the reservation. The reservation keys are exactly `run_id`, `mode`, `journal`.
`run` over a completed act journal publishes its report and releases the
reservation; a publication failure keeps it.
To recover an interrupted plan, complete that run with known receipts. For a
leftover run every other intent is `failed` with the reason where no write
occurred and `uncertain` where one cannot be ruled out, and each completing call
passes fresh `--open-sessions` evidence. Do not discard its reservation or
intents.

While a reservation is held, `inspect` output starts with `reservation`:
`run_id`, `mode`, `phase`, `age_seconds`, `pending`, `journal`, `state`
(`leftover`, `live` or `unknown`), `reason` and `recovery` (the recovery step,
null unless `leftover`). An unreadable reservation or journal gives only
`state: "unknown"`, `reason` and `recovery: null`. An act plan records the
planning tool's session id as `driver_session_id` in the journal payload. A
planned act run is `leftover` only when an open-session inspection (configured
checks or `--open-sessions` evidence) does not report that session and either
its transcript and journal have both been quiet for more than 6 hours, or valid
`ended_drivers` evidence confirms the reserved run's original driver and every
descendant ended, with no later driver transcript or unrelated journal writes.
The successor's exact saved recovery revision may have a newer journal time;
other writes invalidate that exception. See [early recovery evidence](docs/sweep.md).
The run is `live` when the driver is open or the relevant write-time check fails;
it is `unknown` without a recorded session, transcript or inspection, when an
open-session check failed, or when supplied proof is invalid or incomplete. A planned undo is `unknown`:
only the user finishes it. A completed run still reserved is `leftover`. `inspect` changes
nothing and runs no record write or ask binding.

Completion rechecks handoff byte/file snapshots, current repository status,
open-session checks, and newly discovered sibling handoffs. Recorded dirty
files, retained items or asks, changed sources, active or open sessions veto
worktree removal. Each worktree gets at most one plain removal attempt;
successful removal precedes compare-and-delete of its local branch at its
observed commit. Remote refs are never changed. Archives are byte-preserving
moves, after every item is filed or dropped and every ask confirmed, with no
recorded or observed uncommitted files. Name collisions preserve existing
archives. See [sweep usage](docs/sweep.md) for the full worktree safeguards.

### Reversing a sweep run

```bash
python3 scripts/lib/sweep.py undo --run-id <act-run-id> --user-started
python3 scripts/lib/sweep.py complete-undo --run-id <act-run-id> --results /example/reversals.json
```

Only an explicit user request starts undo. Planning returns a journaled work
list of confirmed reversible writes belonging to that run, plus
`archive_restorations`; it performs no reversal or restoration. Asks and
preexisting identities are excluded. The agent checks each target immediately
before reversing it through the per-kind command carried by the undo work entry.
It sends the contract's `reverse` request with the original run id, receipt, and
write operation. For an unchanged target,
close a ticket this run created as not planned, edit its comment to a stub, or
restore its document/slot preimage. The comment stub consists of the line
`Removed by sweep undo <run_id>`, followed by a blank line, then the original
record marker, unchanged. Never delete the comment. A retry recognizes this
run's stub by both the run id and the unchanged original record marker and
returns `reversed`. With one shared token, a manual
"not planned" close also reads as `reversed`; the binding cannot distinguish it
from the undo close. Never close an existing ticket. A later comment or
edit on a created ticket, or a later document edit, is a `conflict` and must
remain unchanged. A change made **between the check and the reversal is not
detected**. Bindings need not check and reverse atomically.

Reversal results are an array of `write_id`, `status` (`reversed`, `conflict`
or `failed`), and a reason/error when needed. Missing results are failed.
Undo also reserves the store between plan and completion; repeating a pending
undo returns that same work list. Completion records results and exclusively
restores archive snapshots, never
overwriting a newer handoff or a changed archive. The undo report is
`<run-id>.undo.md` and its sweep journal is `<run-id>.undo.journal.json`; rerunning undo retries only failed items. Reversals use
the original run id and receipt so an already completed reversal can be
acknowledged after a lost reply. Worktree removal and local branch deletion
cannot be undone. Asks and their activity history remain delivered. Lessons and captures
this run applied stay in place: undo plans no reversal for them, and `undo` and the undo report
list them as `applied_left_in_place`, each with its `commit` or files. Optional
retention remains a separate operation, off by default; see
[usage](docs/sweep.md#undo-and-retention).

Checklist setup's `skills/hippocampus-set-up/scripts/profile.py` accepts only
`persist` in `--bindings`. `--record-writes` accepts an object of changed
`tickets`, `projects`, `documents`, `scheduled_jobs`, `decisions` and `logs` commands, with JSON
`null` unbinding an individual kind. Omission preserves existing record writes.
Retired legacy record profiles are refused with the `record_writes` shape. `--ask` accepts the JSON command object or
JSON `null` to unbind; omission preserves the existing ask. Legacy knowledge or
lessons binding blocks are refused, with the source file's line numbers and the
instruction to delete those blocks manually; no configuration is converted.

### Decision and change log record writes

The `decisions` record write files a decision item (`type: "decision"`) through
the record-write protocol. The item names `entry`, `author`, `author_role`, and
`decision_record`:

- `entry: "record"` with `author_role: "user"`: the user's decision. It also has `location` (its source), and
  `decision_record` holds `scope`, `title`, `text`, `options` (an array of text,
  possibly empty), and `why`, with optional `date`, `rule_link` and `supersedes`.
  The item requires `user_statement` containing the user's exact words. R7 sets `answer: "approve"` and `approval_source` to `location`, the statement source. A paraphrase, relay or inference is not a statement. Missing words or source stay carried with the field named.
- `entry: "agent_log"` with `author_role: "agent"`: an agent decision tied to no ticket. `decision_record`
  holds `scope`, `text` and `why`; no approval is needed. An item with
  `anchor.ticket` is refused: it files under R2 through the tickets record write.

`scope` names exactly one of `{"area": "..."}`, `{"repository": "owner/repo"}` or
`{"project": "slug"}`. The writer chooses the folder from the scope; the package
supplies none. A writer that cannot place the scope answers `failed` with an `ask`
(`text`, `choices`, the request's `identity` and `item`, plus any supplied optional fields).
The module preserves all supplied fields and keeps the item
and adds the ask, owned as configured, to the filing report's `asks`; the agent
files it through the ask binding; durable checkpoint and catch-up deliver it through
the ask writer. The carried item keeps it as `writer_ask`, so a later wrap does not
raise it again. Attended and unattended passes file clear sourced statements alike.
An unclear statement or question gets one ask quoting it, naming the uncertainty and
choices; no confirmation-only ask is raised. A lookup hit settles without another
record or ask; a failed write stays carried with its error. Attended replies list
what was recorded for correction.
The documents record write refuses every decision item and names the decisions kind.
Any other decision item is the user's: routed to another kind, such as an R2 ticket
comment, it still needs `answer: "approve"` and `approval_source`. A profile's retired
`decision_records` field is ignored with a warning.

The `logs` record write files one change log entry: an item with
`record_kind: "logs"`, `author`, and `change_log` holding `scope`, `subject` and
`text`, with optional `date`, `links` and `subject_link`. It needs no approval; R7
defaults to `logs` for an item with `change_log`, and no other kind accepts one.
Both kinds answer `lookup`, `write` and `reverse` with the shapes above.

Catch-up uses these same decision requests and routes: sourced user decisions
and unanchored agent decision log entries use R7 through `decisions`, while
ticket-anchored agent decisions use R2 through `tickets`. An unbound kind leaves
the item pending and unfiled, with a report reason naming the missing binding.
The package supplies no decisions writer; the deployment's writer numbers and
indexes only user-approved records, never agent decision log entries.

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
Setup's profile writer accepts `--scheduled-report` as a JSON command object,
`null` to remove the binding, or omission to preserve it.

## Optional research vote

The knowledge profile's optional `research_vote_policy` accepts `disabled` or
`on-request` (also the omitted-field behavior). `research_vote_claim_limit`
defaults to 10 and `research_vote_verifier_count` to 3; each accepts whole numbers
at least 1 without an upper bound. They are configured through knowledge setup,
not the shared session configuration. Valid released profiles need no edit.
Only Research Topic and Research Sources offer a vote, and neither launches
verifiers without an explicit request for that run and execution permission.

`python3 scripts/research_vote.py plan INPUT --profile PROFILE` validates the
profile and emits effective policy, counts, selected claims and distinct
verifier identities. INPUT contains `skill`, boolean `requested`, ordered
`claims` and optional `recommendation` rationale. `tally INPUT` accepts
`{"plan": ..., "results": [...]}` and emits dispositions, missing/invalid checks,
retained evidence and rendering for the response and Evidence Record. Both
commands read inputs and print JSON; neither dispatches, retries or writes files.
See the [shared procedure](skills/research-sources/references/claim-vote.md) for
claim/result shapes, independent dispatch and reconciliation requirements.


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

The idle pass is due after 50 quiet minutes (20 for Codex) to run before the
provider prompt cache expires (about an hour after last activity in Claude Code)
and before idle compaction, using cached, uncompacted context.

### Waiting-source reads

The configured `record_read` skill accepts
`{"kind":"waiting_status","references":["ask:17","thread:22"]}`.
Return `{"kind":"waiting_status","rows":[{"reference":"ask:17","title":"Approval","state":"answered","link":"https://example.org/asks/17"}]}`.
Return one row per exact requested source; states are `pending`, `answered`,
`resolved`, `ambiguous`, or `not_found`. Only authoritative answers or resolutions
use the corresponding terminal state. A reply alone is not work completion.
Access failures return the existing `error` shape. Validate with
`python3 scripts/lib/record_read.py --expect waiting_status`.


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

### Context save reminder and self-started checkpoint budget

At 50% context, both providers remind the session once to save durable progress
and write a checkpoint, rearming below 50%. A self-started pass requires that
reminder and has a nonrenewable five-minute budget, including preparation.
`HIPPOCAMPUS_SAVE_REMINDER=false` disables the context message and refuses pass
admission without consuming a pass. Unset or `true` enables the reminder; any
other value enables it with one stderr diagnostic naming the setting.

The guard stores a locked, atomically replaced warning flag beside timer records,
keyed by the exact session ID. Invalid state fails closed with diagnostics.
The shared `scripts/lib/context_checkpoint.py` begin/run/status command owns its
monotonic deadline and bounded subprocess groups; it never retries failed steps or
renews an existing pass. Saved progress is retained on failure or expiry.


### Pickup continuation reconciliation

Pickup reconstructs the wrap’s `Unfiled items:` continuation from exact remaining
identities and whole contexts, including spilled ledger items. It never removes
substrings from another context. Candidate lists apply the same local receipt filter
to this directory's and sibling worktrees' candidates; candidates from elsewhere show
their saved text. Neither copies a chain or invokes a record binding.

Ask links request read-only `waiting_status` for exactly their references. Supply
its validated output to `pickup_record.py --waiting-status FILE`. Only answered or
resolved references are pruned from displayed links and the successor ledger;
unanswered, unavailable, ambiguous and unverified links remain. No commitments
write is needed for this check.

With pickup filing enabled and owed asks on, missing ask binding or owner prevents
filing preparation before any ticket comment. Successful ticket receipts remain
available if the following ask fails: `ask_status` names the ask outcome and the
failure line says `ask write`, while retry reuses the original request and existing
ticket receipt. Publication recovery clears only that emitted diagnostic.

Deliberate pending no-rule keeps preserve the original carry/receipt identity through
successor checkpoints, including artifacts and untyped loops, until explicit completion.
Candidate refresh failures retain the readable original continuation and expose
`record_helper_failed` with a helper diagnostic on that candidate.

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

A `waiting_status` response row may include `answer`, a nonempty string naming
the owner's exact choice. Sweep answer assessments include this response and
match the recorded receipt reference and choice; a status without an answer
keeps the escalation open.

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
