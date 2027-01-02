# Hippocampus Glossary

Defines the shared knowledge and session-memory vocabulary.

## Language

**Session activity**:
Read-only evidence of the latest substantive work in a provider transcript. The
activity query distinguishes new work strictly after an optional last pass,
unchanged evidence and unknown evidence. First use counts work before enrolment;
maintenance turns and their skill loaders do not count. The caller owns timing.


**Current-state edit**:
A direct correction of a fact about how things are now on the wiki page that owns it, without compile, where the change is authorized and local policy permits. It cites evidence for that exact claim and ends with the same index, session cache and operation log upkeep as a compile. A conclusion drawn from sources is never a current-state edit. The Karpathy-wiki contract holds the rule.
_Avoid_: hand edit, manual compile

**Interactive session**:
A session a person starts and can keep prompting after it begins, or one that another interactive session starts on that person's behalf. Interactive sessions write and read handoffs. A session started by an automated scheduler, and a subagent, are not interactive sessions and never write or read one.
_Avoid_: chat, one-shot session

**Record**:
The durable place a session's work is kept: tickets, project status, documents, and their history. It is the primary persistence, and a handoff only points to it. The package runs the record step and calls the record writes named by the user checklist profile; it provides no record store.
_Avoid_: handoff, session memory

**Record write**:
A user-bound command that writes one kind of record change: tickets, projects, documents, scheduled jobs, decisions, or change logs. Its lookup and write requests, the filing row included, carry the item as filing judged it, without the session's carry bookkeeping (the keep record and the writer's earlier ask), in Claude Code and Codex alike. The package record step looks up an item by its unchanged producing session, time, and text before writing it. Only a matching receipt proves the item was saved. Each kind is optional in the user checklist profile.

**Record read**:
A read of the existing record through a user-bound skill. It reports ticket status, open tickets, waits and the work carried by a resumed session. Ticket status, open-ticket search and waiting status reads are read-only. A commitments read may file asks and name what it filed, dropped or found done in `settlements`, so a caller that must not write skips it with `--no-commitments`. The user checklist profile binds the skill; a repository checklist profile cannot. The package record step calls record writes to save changes.
_Avoid_: tracker

**Agent decision log entry**:
A dated entry for an agent's decision tied to no ticket, filed through the
decisions record write with `entry: "agent_log"`. It needs no approval and is not
a decision record. An agent decision tied to a ticket is a comment on that ticket
instead.

**Change log entry**:
One dated entry in a subject's change log, filed through the `logs` record write.
It needs no approval. It is not a job's output log or an agent decision log entry.

**Decision record**:
A user's decision filed on its own through the `decisions` record write: what was
decided, the options considered, why, its scope, author and source. Checklist,
checkpoint with `durable`, and an on-demand decision capture suggest these; the user's exact words and their source approve the write, attended or unattended.
An unclear statement becomes an ask with its quote, uncertainty and choices. The decisions writer, not the
package, chooses the folder from the scope; a scope it cannot place returns an ask.
The documents record write refuses a decision.
_Avoid_: decision document

**Decision capture**:
The record step's finding and filing step for decision records, run at wrap, at
checkpoint with `durable`, or on demand when the user says "capture decisions". It
is not a separate skill.

**Handoff**:
The thin pointer one interactive session writes for one subject, so the next session can find its way back to the record. A handoff is identified by its subject and its session together, so two sessions on the same subject never overwrite each other. It holds where to find the record, the session's open loops, and the uncommitted files the session changed. It also holds the session's dated history entries and session summary, close outcomes, touched tickets, and touched projects. Checkpoint and wrap both end by writing it.
_Avoid_: record

**History entry**:
One handoff write's account of the work since that session's previous entry, with its producing session identity, time, and text. Every checkpoint and wrap adds one real entry. Entries stay in the session ledger through compaction. An automatic stop handoff is marked as a skeleton and adds no entry, while retaining earlier entries.

**Close outcome**:
One milestone or epic state reported when a ticket closes: kind, title, open or closed state, done of total, triggering ticket, and time. The ticket record write reports it; the package stores it in the session ledger beside history entries. The wrap builds its outcome line only from these stored facts, without rediscovering milestone or epic state.

**Session summary**:
One account the agent writes at wrap from every history entry and close outcome in the resumed chain, including the current session's work. It covers every entry, describes every ticket it names, and names any session that ended with only a skeleton and the time it ended without an account of its work. The final handoff stores it; the report prints it immediately after the outcome line. Record writes never compose it. A projects record write receives it with close outcomes and touched projects.

**Touched ticket**:
A ticket the session read, changed, or closed. Its reference is retained in the session ledger and handoff. At wrap the ticket record write re-reads only touched tickets, including those carried from a resumed chain, and records any closed ticket's missing close outcomes.

**Touched project**:
A project the session worked on, identified by a stable reference in `resume.touched_projects` or an item's `anchor.project`. The ledger and handoff retain its reference through compaction and pickup. A projects record write receives all touched projects alongside the session summary and close outcomes.

**Resumed chain**:
The sessions continued through pickup, native same-session resume, or compaction. A session started from a brief or pasted prompt without pickup starts its own chain. At pickup, the successor's ledger immediately receives the selected handoff's history entries, close outcomes, touched tickets, retained session items, and resumed-chain records. Later commands use only that ledger, never the resumed handoff file.

**Resumed-chain record**:
One session's pickup of a handoff: its path, producing session identity, and resume time. It also retains the handoff's write time and skeleton marker so a successor can identify a session that ended without an account of its work. Records are carried whole through every successor's ledger and handoff.

**Successor**:
The interactive session that resumed another session's handoff through `pickup`. The session whose handoff it resumed is the **resumed session**, which is never used again. Every contract bound to the resumed session's id — claims, pending approvals, pending replies, granted scopes, and any other record keyed by session id — is carried to the successor's id. See [The successor rule](../skills/pickup/SKILL.md#the-successor-rule) for transfer ownership and the fallback when no transfer tool is available.
_Avoid_: resumed session (when referring to the successor)

**Subject**:
What a handoff is about: the working directory of an ordinary session, or the channel of a session that answers one channel.
_Avoid_: session, repository

**Sibling**:
A handoff whose subject is a different worktree of the same repository as the current subject. Resume lists siblings and marks them as such.
_Avoid_: duplicate, related session

**Checkpoint**:
Writing the handoff now, without finishing the session's work. An ordinary checkpoint never commits, merges, or pushes. With explicit `durable`, it runs checklist filing and persistence under their existing authorization, reports filed and unfiled items, and preserves the running session and continuation. It carries every session item the record does not yet hold as an open loop, and restores the session's retained session items it was not given again. When the handoff fails its validity check, a checkpoint still writes it and reports the failure.
_Avoid_: wrap, save

**Keep-warm**:
An explicitly enabled, per-session subscription while waiting on a specific result
or reply that will message the session, expected within about two hours. It is off
by default. It permits at most two wakes, about 55 and 110 minutes from activation,
then turns off. The first wake without new incoming work turns it off and writes
no handoff. Only real work can require a checkpoint. Automatic activity never
moves the activation deadline or replenishes the wake budget.

**Scheduled durable pass**:
A checkpoint with `durable` that a scheduler sends to a running interactive session, its
prompt starting with `Scheduled durable checkpoint`. It is due only when the session has
activity since its last pass: once the session has been quiet for 50 minutes (20 for Codex), or 4 hours
after its last pass while the session was active within that time, aiming to reuse
cached context without guaranteeing a cache hit. Its own turns are never activity. Unattended sessions get none.
_Avoid_: FILE-4H pass
The idle pass is due after 50 quiet minutes (20 for Codex) to run before the
provider prompt cache expires (about an hour after last activity in Claude Code)
and before idle compaction, using cached, uncompacted context.


**Wrap**:
Finishing a session: running the checklist, which is the spine plus any checklist profile steps, and ending by writing and validating the handoff. Unlike a checkpoint, a wrap fails, and says why, when the handoff fails its validity check.
_Avoid_: checkpoint

**Spine**:
The fixed five steps every wrap runs, in this order: reconcile the record, capture knowledge, fold in lessons, persist, write and validate the handoff. A checklist profile can add steps around the spine but cannot remove or skip one of its steps. Only one step runs after the last: `own-worktree`, which removes the session's own worktree once the handoff is written.
_Avoid_: checklist (the checklist is the spine plus checklist profile steps)

**Checklist profile**:
One file that extends the checklist: it binds slots, adds steps before the spine, and adds steps after any of the spine's first four steps, and may add the one step `own-worktree` after the handoff. A user checklist profile applies to every session; a repository checklist profile adds steps for sessions in that repository.
_Avoid_: configuration (shared settings are separate from checklist profiles)

**Knowledge profile**:
The existing `~/.config/hippocampus/profile.md` file that configures the knowledge root and knowledge workflows. Its format and free-form policy body are preserved. It is the one owner of policy: the auto-apply setting and the lesson routing. It also owns research-vote policy and the claim-limit and verifier-count settings, configured through setup. Checklist bindings stay in the checklist profile; shared session runtime settings stay in the configuration.

**Configuration**:
The shared session runtime settings in `~/.config/hippocampus/config.json`.
Knowledge workflows keep policy in the knowledge profile, including research-vote
policy, claim limit and verifier count; checklist bindings stay in checklist profiles.

**Lesson routing**:
The `## Lesson routing` section of the knowledge profile: where lessons go (it replaces the default routing table when present), memory policy, produced surfaces with their regeneration commands or automatic regeneration, `lesson-policy`, lesson pull-request repositories and command, protected targets, and proposal destinations. Set-up moves a retired standalone routing file into it only with the user's approval.
_Avoid_: routing file

**Protected target**:
A path the lesson routing's `lesson-protected-targets` list matches: absolute path globs whose `*`, `?` and `[...]` match within one path segment. A lesson whose target, or the source it traces to, matches one is never written or committed by auto-apply; its exact proposed change goes to one ask (outcome `asked`), and it stays carried until its owner applies the change through that repository's own authorization and a later assessment drops it. New sweep asks offer `applied` and `discard` and take no apply slot until answered. Legacy asks without choices record the target's content hash; a sweep assesses those lessons again only after the target changes. Use it for a repository whose commits need a separate authorization the package cannot give.

**Automatic regeneration**:
An optional declaration on a produced surface in the lesson routing, naming the step that already regenerates it (a hook, a sync job). slim-harness and improve-harness name that step in the review instead of asking about the surface or running a regeneration command; the surface's limits are still checked.

**Slim principles**:
The three rules `harness.py edit` checks before applying a slim change: no new pointer from the target into another repository or package, headings other files cite by name are kept, and extracted material stays inside the target's own directory. A change that breaks one is returned as a finding for the user and never applied.

**Knowledge root**:
The configured root containing retained sources in `raw/`, research artifacts in `output/`, operating records in `docs/`, and a compiled `wiki/`, with the optional memory layer in `memory/` and the rules sources the profile's `rules` section names outside the wiki.

**Memory layer**:
The knowledge root's optional `memory/` folder of memory entries: agent memories that span repositories, written by a session in Claude Code or Codex through `memory_store.py write`. It exists only when the user chose it in set-up (`memory_enabled: true`). A fact entry is compiled into the wiki page that owns it and moves to `raw/archive/memory/`, which the page cites; a lesson entry is proposed as a rule and moves there once the rule is written. Nothing leaves the folder before its target is written.
_Avoid_: shared memory, vault memory

**Memory sweep**:
An unattended improve-harness run over the whole memory layer that proposes a destination for every entry through the unattended proposal path and changes no file.

**Knowledge lookup**:
A local-only read of the knowledge root, by the `knowledge-lookup` skill, for what is already recorded about a named reference. It walks the indexes down: the session cache, the master index to pick a topic, that topic's indexes to pick articles (the output catalog for reports), then the pages. Only as a fallback does it search the compiled wiki, operating records, research outputs, retained raw sources and the user's search additions, in that order and bounded. It reports a cited hit, a miss or an access error. It never searches the web, asks for a product decision or writes knowledge; research skills run it first and own any external research. A short reminder at session start and after compaction names it, and once set-up turns it on, so does a reminder on prompts that look for something already recorded.
_Avoid_: knowledge search, vault search

**User search additions**:
Folders or Markdown index files inside the knowledge root that the user approved for the knowledge lookup, in search order, with an optional search-tool preference. They live in the knowledge profile's `## Knowledge lookup` section; set-up writes them only after the user approves the exact change.

**Knowledge setup**:
The required set-up of a knowledge root: `raw/`, `output/`, `docs/` and `wiki/`, the session cache `wiki/hot.md`, the operation and decision logs, and the two independent follow-up destinations (wiki maintenance and source-derived actions), recorded in a valid knowledge profile. A released profile with `wiki_enabled: false` still reads, but its knowledge setup is incomplete until the user approves the upgrade. Configuring only the checklist profile leaves it incomplete.
_Avoid_: launch setup

**Master index**:
`wiki/_master-index.md`, the map of every wiki topic. Its topic lines are a generated block, rewritten on every write: one line per topic folder with its link, article count and hand-written description, or a `description needed` marker. Text outside the block is never changed.

**Output catalog**:
The generated list of research reports, `output/catalog.md` unless the knowledge profile's `output_catalog_file` names another path: reports waiting for absorb or a decision first, then absorbed or closed ones (status `absorbed`, `closed`, `declined` or `superseded`), each with date, title, status and promotion target from its frontmatter. Rewritten on every write; edits to it are replaced.
_Avoid_: report index

**Session cache**:
The knowledge root's recent-context file (`hot_file`, by default `wiki/hot.md`), read first by a session and by wiki operations. The package owns its shape: rewritten whole on each refresh, under 500 words, in four sections (last updated, key recent facts, recent changes, active threads), with dated history in the operation log.
_Avoid_: hot cache

**Knowledge refresh**:
The checklist knowledge step's rewrite of the session cache and one operation log entry, done when the knowledge root changed during the session and no compile already wrote both after the last change. `checklist.py knowledge-refresh` says whether it is needed.
_Avoid_: hot refresh

**Wiki check**:
`scripts/wiki_check.py`, the read-only first step of `wiki-audit`: a JSON report of the wiki's links, names, orphans, index completeness, session cache size and frontmatter. It reports; the audit judges each finding against local policy, and repair is a separate step. A run that finds no wiki article fails.
_Avoid_: wiki lint, linter

**Slot**:
A named spine step that a checklist profile binds to a command. Only `persist` is a slot. Record is a package step that calls per-kind record writes. The ask binding is configurable but is not a spine step. A binding names the session-item types it consumes, including carried open loops of those types. An unbound slot carries its items forward in the handoff.
_Avoid_: hook, plugin

**Binding command**:
A configured command the package runs itself, without a shell: a record write, the ask binding, the ticket read, a durable-checkpoint scheduled-report or scheduler adapter, a sweep open-session check, absorb's source-closure binding, or the lesson pull-request command. Only a leading path prefix in an argument expands (`INTERFACE.md` §6 Binding commands). Persist and record-read bindings are run by the agent instead.
_Avoid_: shell command

**Source closure**:
Absorb's closing step after its last write: the user profile's optional `close_source` binding confirms, once per source, that the source's own task or intake record is closed, and returns a receipt keyed by record and source identity. Absorb reports completion only when every source has one; a record whose sources are all confirmed has status `closed`. Unbound, the step is skipped.
_Avoid_: source cleanup

**Native step**:
A package-owned checklist step: knowledge capture runs knowledge-capture and lessons run improve-harness. They are not configurable slots. Lesson destinations remain configurable through the lesson routing. A carried item is removed only after its step returns a receipt.

**Ledger**:
The per-session list of what one session touched: one entry for each file it changed and each artifact it published, plus its history entries, close outcomes, touched tickets, retained session items, and resumed-chain records. Checkpoint reads the ledger to list uncommitted files and pending artifacts, so neither depends on the session remembering them. A publishing tool records an artifact through the package's one ledger command. It also holds **repository snapshots** (a repository's HEAD and remote tips as a tool call saw them), which `ledger-prune` removes once old.
_Avoid_: log, history

**Open loop**:
One item carried in a handoff, with its text in a non-empty `context` and a disposition saying what should happen to it. A carried item names its session-item type (progress, commitment, decision, knowledge, lesson, artifact, or open loop) and keeps the identity of the session that produced it and when; a decision also keeps who made it and where. A slot that consumes an open loop removes it from the handoff.
_Avoid_: todo, task

**Untyped loop**:
An open loop with context but no session-item type, written before carried items were typed. Catch-up never files it: it names it by its own session and time, else its handoff's, and its context, and only a settlement receipt with a reason settles it: dropped, or filed or done with destination evidence.
_Avoid_: legacy item, bare loop

**Empty loop**:
An open loop with no type and no context; a typed item without context is an inventory error instead. It is never filed: catch-up names it by its handoff's session, written time and position among the handoff's open loops, never by the file's name or time, and only a dropped settlement receipt with a reason settles it. Its identity names a slot in that one handoff write, not the loop's content. A handoff without a valid session or time leaves it an inventory error.
_Avoid_: blank loop, null loop

**Retained session item**:
A session item, other than an artifact, that a checkpoint received and stored in the session ledger with its original identity: producing session, time, type, and context. Every later checkpoint, pre-compaction write, stop skeleton, and wrap restores it as an open loop, once, until it is settled. The wrap settles an item when it files or drops it, or when a native step returns its receipt; a later item marked recorded, or one whose own disposition and status settle it (see Settled-identity store), settles it too. Every settlement also adds a settlement receipt to the settled-identity store. Another session's items enter the ledger only through pickup, which copies the resumed session's unsettled items to the successor.

**Settled-identity store**:
One file per machine, beside the session ledgers, holding one settlement receipt per settled item: the item's identity (producing session, time, type and text), its terminal disposition, a one-line reason, its destination or none, when it was settled and by which session. No pickup, checkpoint or wrap on that machine carries a session item or artifact whose identity has a receipt, whichever session settled it, nor an untyped loop with a receipt that carries its own session and time; an untyped loop named by its handoff, and any empty loop, are left to the carry step unchanged, and no carry path restores an item whose own values settle it: a terminal status, or a terminal disposition when its status is absent or terminal (a present status that is not terminal keeps it carried); that item gets a receipt saying no filing step settled it, and the checkpoint or pickup reports how many it closed. The sweep's act mode and catch-up `run` do the same, once per identity, for a spilled handoff's hidden copy whose own values settle it, and report it as closed; watch-only and catch-up `inspect` only list it. The terminal words are past-tense statements of fact (captured, dropped, filed, applied, recorded, done); a status may also say completed or closed, whose receipt records done. A disposition or status is terminal when it is one of its words, alone or followed by a colon and detail that holds no negation or open-work word, such as not, pending or blocked; the receipt's disposition is the bare word and its reason keeps the full value. An open copy of the same identity keeps the item carried. Both passes check the whole handoff store, even in a scoped sweep; an unreadable handoff holds closing by value back until it can be read. A supplied item's own terminal value settles it at the write that receives it, whether or not that write's filing report kept it; a kept row (neither filed nor dropped) overrides only an earlier receipt, and not when the write supplies a terminal copy and no open one. The wrap check and the report name a kept row's item that has a receipt and no carried copy as settled, with the receipt's word. A finished item takes a terminal word or no status. An item's author states intent with plan words such as drop, file, keep or pending, which never close it. A wrap gives an artifact no receipt, since it keeps its own ledger status; a catch-up drop is the one receipt that settles an artifact. An untyped or empty loop's receipt names a reserved type (`untyped_loop` or `empty_loop`), requires dropped for an empty loop, or filed/done with destination evidence or dropped for an untyped loop, and is read by catch-up and the sweep. Explicit pending no-rule filing copies remain carried through pickup despite an earlier receipt. `handoff.py settle-identity` records receipts produced elsewhere.
_Avoid_: settled list, drop list, blocklist

**Settlement receipt**:
One row of the settled-identity store: proof that one item identity is settled and how.
_Avoid_: tombstone, drop marker

**Inherited item**:
A retained session item that an earlier session in the resumed chain produced, copied into the successor's ledger at pickup. It keeps its original identity. An item the successor produced itself is its own item.
_Avoid_: foreign item, legacy item

**Keep row**:
The pending filing row with no rule that keeps an item carried as judged, with a reason. In a durable pass it also needs `due`, a calendar date (`YYYY-MM-DD`) no later than seven days after the item was first kept; a wait on another person (`status: "waiting"` with one `anchor.ask` or `anchor.thread`) and an item with a delivered ask are outside the seven days. The record step, the wrap and the sweep accept and echo `due` without requiring or checking it.
_Avoid_: retention row, hold, pending row

**Keep record**:
A kept item's first-kept time, due date and reason, carried on the item as `keep_record` and retained with its identity in the session ledger. Only a durable pass writes it. A later keep row in a durable pass replaces the due date and reason and keeps the first-kept time; a copy supplied without the record, or with a later first-kept time, never resets it. An item with no session-item identity, an artifact included, has the record on its written handoff copy only. A filed or dropped item takes its record with it. A record write or ask delivery request never carries it, in any part. A delivered ask leaves the record unchanged and exempts the item from its dates.
_Avoid_: hold, timer

**Delivered ask**:
A carried item's ask that a durable pass delivered, or whose `filed` row's receipt it validated, with the ask writer's acknowledgement. It is recorded even if a later filing row fails, on the item as `delivered_ask`, the ask's destination, and retained with the item's identity; a supplied copy never adds it. The item is waiting on the user: outside the seven-day window, never overdue, still counted in the carry size, still settled only by its ask route. Distinct from the lesson outcome's `ask_delivered`, which records that a new-skill lesson's ask was raised so it is not raised again.
_Avoid_: handed item, suspended keep, paused clock

**Overdue**:
A carried item whose recorded or supplied due date is before the durable pass's UTC date, or that was first kept more than seven days before it. It fails the pass and stays carried. A wait on another person and an item with a delivered ask are never overdue.
_Avoid_: expired, stale

**Carry size**:
The number of open loops a session carries: those its handoff writes plus spilled items. Settled items are already left out, so they never count. The carry line splits it into the writing session's own items, inherited items and spilled items; a durable pass report gives the same number. Pickup counts the inherited items it copied, before any filing.
_Avoid_: backlog, handoff size

**Carry limit**:
The carry size above which checkpoint, pickup and lint report it and name the durable checkpoint as the way to file the items. Configured as `carry_limit`: a positive integer, `false` for off, default 300. `carry_limit_mode` defaults to `report`; `spill` bounds written open loops by leaving excess retained items in the ledger. Items the ledger cannot retain are always written, even above the limit. A durable pass that leaves the carry size over the limit fails, as does one that cannot read the limit or its mode. The limit never settles, files or refuses anything.
_Avoid_: cap, threshold

**Spilled item**:
A retained session item a handoff write left out to stay under the carry limit. It stays unsettled in the session ledger. Pickup copies it to the successor; the sweep judges it; a durable checkpoint can file it. A copy its own values settle is not offered: the sweep and the catch-up pass close it with a receipt (act mode and `run`) or list it (watch-only and `inspect`). Both check the whole handoff store for an open copy of the identity, even when the sweep is scoped to a directory. An open copy keeps the item carried, and an unreadable handoff holds closing by value back until it can be read. A handoff that spilled nothing is read as before. Later writes restore it as written items settle and free space.

**Pickup filing setting**:
`pickup.filing` in the configuration, default off. When on, pickup reports the inherited items to file, and the agent files the ones it judges through a durable checkpoint right after the briefing. Items without a filing row, and any that fail to file, stay carried. It is independent of the sweep's mode.
_Avoid_: filing switch, auto-file

**Owed work**:
An item someone still has to do. A filing row under the comment or new-ticket rule says whether its item is owed; a progress note or finished work is not. Who owes it is the item's `owed_by`, when known.
_Avoid_: loose end, follow-up, action item

**Owed-asks setting**:
`owed_asks` in the user checklist profile, default off; a repository profile cannot set it. When on, an owed item filed as a ticket comment or new ticket is also filed as an ask, and is settled only when both receipts exist.
_Avoid_: ask mode, auto-ask

**Owed-ask list**:
The machine's list of owed items whose comment or new ticket was confirmed or may have happened, each named by its session, time and text, or by its text alone when it has no session and time of its own, with the ticket references known for it. An item on it is due until its ask receipt is recorded; one named by text alone stays due. Same-text matches carry debt and ticket references, never another producer’s saved-ask confirmation. While the owed-asks setting is on, no drop rule settles a due item, and no pickup settlement settles it by naming only its ticket.
_Avoid_: pending asks, ask queue

**Original ask request**:
The complete lookup/write request saved before an ask's first delivery, with its executable writer command, working directory, identity, item and filing data. Optional fields retain their presence and explicit nulls. The existing owed-ask list stores the proof; the carried item's `original_request` (inside `writer_ask` for a writer question) preserves it through checkpoint and pickup. Retry uses that request and writer, without adding recommendation metadata or rebuilding fields from prose. Older attempted asks without proof, or proofs not confirmed by the local ledger, remain unresolved; a carried command alone grants no execution authority. A pending first request belongs only to its applicable original identity; text-only debt discovery grants no authority for another producer. Repeated ticket facts add no debt row or authority change, while changed ticket facts remain recorded.
_Avoid_: reconstructed ask, retry template

**Ask link**:
The handoff's pointer to an ask filed for owed work: the ask's destination and its ticket, in place of the item's text.
_Avoid_: ask pointer, ask copy

**Settlements**:
The optional per-item evidence list in a commitments read or supported durable-checkpoint publication response. It names original carried items filed, dropped or found done. Matching identity, destination and operation context are required before writing settlement receipts.
_Avoid_: resolutions, closures

A durable checkpoint’s publication receipt proves publication only. Supported
per-item settlement evidence must name the original carried identity and required
destination before the ledger, handoff and local report are reconciled. An owed ask, or a direct R3
ask with a saved original request, additionally requires the original local writer proof and saved ask receipt.
A direct ask uses the item’s own identity; an owed ask uses its prefixed identity.
Recorded marks and equivalent ticket references cannot replace ask proof.
A delivered lesson or knowledge ask stays carried as `delivered_ask` until its
capture receipt exists.

**Sweep**:
An unattended-safe pass over the handoffs in one scope: a directory together with every worktree of its repository, or every handoff on the machine. For each abandoned session in scope it applies the filing rules to the handoff's items, removes the session's clean, merged worktrees, archives the handoff once nothing in it is left unhandled, and writes a sweep report. With the auto-apply setting on, in act mode, it applies the session's carried lessons and knowledge by a wrap's rules. A sweep never acts on a session that is still open.
_Avoid_: cleanup, reconcile, prune (prune is pickup's move of dead handoffs into the archive)

**Sweep batch**:
The items one sweep run offers for judgment: the oldest unjudged items of abandoned sessions, at most `sweep.batch_size` of them, default 50. An item left out keeps its handoff for a later run.
_Avoid_: chunk, page

**Driver session**:
The agent session that planned an act run and performs its bindings. The sweep journal records its session id as `driver_session_id`.
_Avoid_: owner, runner

**Leftover run**:
A run that still holds the store reservation although its driver has stopped: an act run whose driver session an open-session inspection does not report and, with its journal, has been quiet for more than 6 hours (or matching supervisor evidence confirms the driver and all descendants ended, with no later driver transcript or unrelated journal writes; the successor's exact saved recovery revision may have a newer journal time), or a completed run whose reservation was not released. A run that may be live, or whose state is unknown, is not a leftover run.
_Avoid_: stale run, orphan, stuck run

**Re-offer record**:
The file beside the sweep reports that keeps each judged item's decision by item identity. A judged item is never offered for judgment again; later runs plan its recorded decision until its handoff is archived. Only act mode writes it.
_Avoid_: cursor, checkpoint (a checkpoint is a session's handoff write)

**Apply limit**:
`sweep.apply_limit`, default 10: the most items, lessons and knowledge together, one sweep run applies with the auto-apply setting on. Copies of one item in several handoffs count once; a protected-target proposal whose target is unchanged does not count. Items beyond it stay carried, are reported, and a later run applies them.
_Avoid_: cap, quota

**Filing rules**:
The fixed, ordered table that decides what each carried item becomes: dropped with a reason, a comment on the ticket it names, an ask, a lesson or knowledge item for its native step, a document change, a decision record, agent decision log entry or change log entry, or a new ticket. A wrap and a sweep apply the same rules.
_Avoid_: disposition (an open loop's own instruction), triage

**Ask**:
An item only the user can resolve: a decision, an approval, a destructive action, or a session left open. With the owed-asks setting on, owed work is also filed as an ask. An ask is text: it reports what happened and how to undo or stop it, and carries no choice that runs anything. Choices an ordinary ask lists are words for the user's answer: picking one runs nothing, and a later session acts on the answer. The driving agent hands each ask to the user's ask binding, one configured command that is not a spine step. With nothing bound, an ask stays in the sweep report and its handoff is kept. Its complete text and choices have no length limit through checkpoint, compaction, pickup, and wrap. Every checklist report ends with all filed or carried asks in full, with lesson asks first, including their target file and section, proposed text, and evidence. Failed or incomplete wraps still show the asks alongside their errors. An ask about an applied lesson or a slim has no choices, no default and no deadline: it says what was already done and how to undo it. An ask about a fact about the user is an ordinary ask: it keeps its choices, has no default, and never resolves on its own.
_Avoid_: question, needs-you item

**Auto-apply setting**:
The `auto_apply` value in the knowledge profile, off by default. With it on, a wrap applies the lessons it recommends and captures the knowledge it recommends for the wiki or for retention under the knowledge root, instead of waiting for approval, in every interactive session, attended or unattended, and in a sweep's act mode. The setting decides, not whether the user is present. The lesson routing's `lesson-policy: propose` overrides it for lessons only.
_Avoid_: auto mode, autopilot

**Ask owner**:
The durable agent named by `owner_agent` in the user's ask binding, or, when the binding declares `routed_owner: true`, the durable agent the ask writer chooses for each ask and names in its receipt. The ask writer stores that agent as owner, while the source session and item identity remain unchanged. The user still answers decisions and approvals. A command-only binding keeps its existing delivery until ownership is configured and proven.

**Applied lesson**:
A lesson a wrap or a sweep wrote to its source under the auto-apply setting, as one commit of its own in the repository holding that source, so reverting the commit removes exactly that lesson. The commit is made at delivery: on the checkout's branch only when that branch's push is accepted or fails for a reason other than a refused direct push, and otherwise only on a lesson branch, so a repository that needs a pull request never holds a lesson commit on its checkout's branch. Until delivery commits it, the lesson is not in the file. A target outside git, an existing untracked file, or an ignored path in its repository, is written at once with no commit; a new file the repository would track gets its own commit. The session ledger keeps each lesson's outcome (applied, dropped, failed, or asked for a new-skill lesson) and its delivery. A repository that refuses a direct push, or that the lesson routing names, gets the wrap's lessons for that checkout on one lesson branch, one commit each, with one pull request opened by the user's command; the lessons stack there, so two for one file do not conflict when they merge. An applied lesson is settled, except one for an always-loaded rules file: that one stays until its ask is delivered, and it carries no choices.

**Applied capture**:
A knowledge item a wrap or a sweep captured under the auto-apply setting without an approval: compiled into the wiki, or retained as a source under `raw/` or an output under `output/`, all inside the knowledge root. The session ledger keeps each item's outcome (captured, asked or failed) with the files created and updated, relative to the knowledge root. A captured item is settled. Every file a capture names is under its kind's folders (a wiki capture's under `wiki/` or `raw/`, with at least one article in `wiki/`, plus the profile's session cache and operation log that a compile writes) and was written after the wrap's checklist or the sweep's run started; otherwise the capture fails and the item keeps its approval. A fact about the user is never an applied capture until the user has answered its ask; the row that settles it records that answer.
_Avoid_: auto-capture, applied knowledge

**Fact about the user**:
A knowledge item that states something about the user: a preference, habit, or circumstance. Under the auto-apply setting it is never captured without the user; it becomes an ordinary ask naming the proposed text, its destination, its source and which choice approves the save. Only that answer saves it; any other answer settles it with nothing written.
_Avoid_: personal fact, user memory

**Over-limit record**:
One file a wrap found over its size limit, or named in a duplicate rule, kept under the auto-apply setting for a later unattended slim instead of being put in front of the user. It names the file by repository (the repository's path on its host, such as `owner/name`, from the checkout's `origin` remote, else its only remote) and path inside that repository, never by a local path, and holds each exceeded limit by tool and unit with its measured size, every duplicate rule naming the file, and the sessions that recorded it. A file recorded by several sessions is one record. A measurement replaces only what it measured: this tool's limits, every unit for a file loaded in full and the description units for a skill only listed, and a duplicate rule only when the wrap loaded every file it names. A file left with no finding under any key has no record. With the lesson routing's `lesson-policy: propose` nothing is recorded. Records live in the machine's store beside the session ledgers, so they outlive the session whether it wraps or is abandoned. A file outside git, one git does not track, or one in a repository without a hosted remote (none, two without `origin`, or a local, `file://`, absolute or `~user` path), gets no record: the wrap reports it with the attended slim command.
_Avoid_: slim queue, backlog

**Unattended slim**:
The slim review run without the user, under the auto-apply setting, on the over-limit records it is given. It is separate from the sweep and shares no run or commit with it. One run analyzes at most three recorded files, largest overage first (the excess over a file's worst limit, as a share of that limit), one after another. It makes the edits the review recommends, choosing the owner of a duplicate and the winner of a contradiction itself. It reads and edits temporary clones of each repository's hosted default branch, never a checkout, leaves the result on one slim branch per repository, and raises one ask per slimmed file. A file it cannot verify a generated surface for gets no branch and an ordinary ask. The package never merges a slim branch and schedules nothing.
_Avoid_: auto-slim, nightly slim

**Slim branch**:
The branch one unattended slim pushes to one repository, built from its hosted default branch and holding only that slim's edits. It awaits its decision until it is settled, once: merged, or rejected when its pull request closes without merging. The user's automation reports that with `decide`; a branch gone from its remote is settled at the next run: merged when its diff reverses cleanly on the default branch, rejected only when its diff still applies there. When neither check is conclusive it stays awaiting its decision with a warning. While a branch awaits its decision no other slim edits a file it changed, and such a file is deferred to a later run; a recorded file deferred by a branch from an earlier run gets one ask per branch saying it is left as it is. A branch the helper pushed but could not record is recorded from its remote at the next run. A `pending-unverified` finish means publication is unconfirmed and its files stay frozen until a later plan reconciles the push. The newest slim's settlement decides the recorded file's eligibility, even if an older slim still has another repository's branch awaiting its decision. A rejected file is skipped and reported as "over limit, slim rejected" until a session measures it larger than it was at rejection or records a new duplicate rule naming it.
_Avoid_: slim PR, slim proposal

**Stalled file**:
A recorded file that produced no slim branch in two runs of the unattended slim in a row, whether the slim failed, could not verify a generated surface, or found nothing to change. Its ask says so. Later runs report it as "over limit, slim stalled" and skip it, so it stops taking one of the run's three places. It returns when a session measures it larger or records a new duplicate rule naming it, or when the user runs `retry`.
_Avoid_: stuck file, blocked file

**Always-loaded rules file**:
A user-level rules file, a file it imports, a repository's instruction file (`CLAUDE.md` or `AGENTS.md`), or a source composed into one of them. An applied lesson for one also raises an ask.

**Rules guard**:
A PreToolUse hook, in Claude Code and Codex, that refuses a file edit to a composer-owned rules file (one whose first line is the composer's ownership header) and names the source to edit instead. In a user-owned file holding a composed block, it refuses only an edit that changes the block, markers included, including a Codex delete of the file, a move away from it, or a move onto it that changes the block, and names the block's sources; the rest of the file is the user's. Set-up registers it for each installed tool on approval of its rules plan.
_Avoid_: rules lock, edit blocker

**Abandoned session**:
An interactive session idle for longer than the configured threshold that no open-session check reports as open. Only an abandoned session's handoff is swept.
_Avoid_: dead session, stale session

**Sweep report**:
The concise human-readable view of a sweep run: identity, progress, judged actions and receipts, errors and retained-source reasons. Act and undo reports identify their authoritative sweep journal and its committed revision; the report is never a recovery input. Watch-only and retention write only this report. It gives status and asks for nothing; asks go through the ask binding.
_Avoid_: digest, summary

**Sweep journal**:
The complete authoritative JSON recovery state of one act or undo sweep run, including discovery, intents, results, receipts and undo records. It is committed atomically before its derived sweep report. Scoped to sweep, distinct from the slim-harness edit journal; watch-only and retention have no sweep journal.
_Avoid_: recovery report, embedded state

**Report pruning**:
`sweep.py prune-reports`: deletion of the sweep reports and sweep journals of runs older than a window, when the user or their scheduler runs it. A reserved, unfinished or unreadable run is kept. A run whose journal is pruned can no longer be undone. Distinct from retention, which deletes archived handoffs.
_Avoid_: retention, cleanup, report rotation

## Touched repository

A checkout in the current session's ledger, recorded from a tool call's working directory or an edit tool's changed file, plus checkouts the agent names during checklist. The shared checked-checkout list is additive: the agent can add, never remove. Each checkout is checked for uncommitted changes and HEAD ancestry against the configured push remote and destination branch. Remote selection follows branch pushRemote, remote.pushDefault, branch remote, then Git’s default remote. Another remote or branch does not count; missing destinations and detached HEAD remain unpushed. The saved line names each checkout and branch; its claim covers only that list. Shell-only targets not named by the agent, other local branches, other worktrees, and predecessor-only checkouts are accepted limits.

## Harness placement

**Implementation ladder**:
The ordered choices for where knowledge, a rule, or a solution should live. Improve-harness owns the ladder; a user's lesson routing maps its rungs to local surfaces.

**New-skill lesson**:
A lesson whose placement is a new skill (the skills rung of the implementation ladder): a process the session carried out by hand, in three or more ordered steps likely to recur, that no available skill covers. It names the process, the steps observed, why it recurs, the proposed skill's name and trigger, and the nearest existing skill and why it is not that one; it holds no draft skill text. Its row and its carried item say `new_skill: true`. No new skill is created without the user's yes, even with the auto-apply setting on: the lesson stays carried and becomes an ordinary ask with its choices. A delivered ask is not raised again, and in a sweep the lesson stays carried in its handoff. The agent reads the user's answer from the ask binding into the lesson's row: `create the skill` records the yes in the ledger as `approved: true`, so it is not asked again; only that recorded yes approves it. The proposal is then handed to the skill creator once, and stays carried, reported as waiting for the skill, until a skip reports the skill written; no answer hands it off again; another hand-off takes a new lesson with its own ask. Any other answer, or a skip, drops it. An answer counts only for an ask that was raised. After the yes, the running tool's own skill creator writes and tests the skill. Work an existing skill covers is a description or trigger edit to that skill instead.
_Avoid_: skill idea, extracted skill

**Decision service**:
A service an agent sends facts to and receives a decision from before acting, for an important rule that instructions alone have not made reliable.


**Start-up budget**:
The maximum estimated tokens for the explicit whole start-up loaded by an agent
in one launch directory: loaded files, role files, skill discovery fields, and
injected non-file inputs. A default applies to every directory without an exact
resolved-directory override. Slim-harness reports the estimate and every file's
contribution using the same four UTF-8 bytes per token policy in both tools.

Start-up demotion uses a complete, ordered window of consecutive sessions, ten by
default and configurable. A section needs observable markers and no match in the
latest required loaded sessions. Preambles and prose-only sections stay loaded;
each removal awaits its own chief-owned ask and the user's answer before merge.

**Catch-up pass**:
An optional per-node filing of carried handoff items strictly older than a fixed
cutoff, for draining an old backlog; periodic durable filing does not require it. It preserves source handoffs,
deduplicates by producing session, time and text, and reports each destination
with its receipt. An item the settled-identity store already settles, read as the
carry step reads it, is reported as already settled, never filed or counted as
unfiled. Like the sweep, it counts every open loop, typed or not, as an item. An
item's identity is its own session and time, else its handoff's; a typed item needs
its own, an empty loop is named by its handoff and position, and a loop with no
such identity is an inventory error. Catch-up never files untyped or empty loops. An
empty loop is settled only by a dropped receipt with a reason; an untyped loop also
by a filed or done receipt with destination evidence. The report keeps the reason.
Warnings never block: store lines the carry step skips, and a null `open_loops`.
Only an unreadable store stops its writes. Knowledge, lessons, decisions and
commitments are filed, never dropped; a progress, open loop or artifact item may
be dropped with a reason, which writes a settlement receipt and keeps the item in
the report. Where copies of one identity differ only in anchor or proposal text,
the copy from the handoff written last wins and the older ones are kept in the
report as superseded copies; copies that differ in type or other filing content
stay an error. Decisions use the record step's routes: user-approved records and
unanchored agent decision log entries file through the decisions record write;
ticket-anchored agent decisions file as ticket comments. A missing binding keeps
the item unfiled with a reason naming that binding. A commitment files only as a
comment on its ticket anchor; without one it stays unfiled. A recount with any unfiled item or
inventory error blocks cutover. Every node must provide its own successful report
for the same cutoff.

## Search plan

The researcher's written question, decision context, and angles to search before
searching. It always includes vendor plugin catalogs, the user's past decisions,
what is already installed, and user complaints. Coverage records show what each
search found or why an angle could not be checked. A claim that something does
not exist names the catalog listings read, and a question naming several
vendors or tools is answered for each.

## Browser route

The user's plain-language description, in the knowledge profile's optional
`## Browser route` section, of how a reader gets a page the runtime cannot fetch
directly: a command, a runtime tool or delegation to another agent or machine.
Set-up writes it only with approval. A route is a way to try, not proof of
access: only page content actually returned counts as a read; otherwise the
reader reports snippet-only coverage or an unread source.
_Avoid_: blocked-channel route, scraper

## Adversarial review

One separate agent's challenge to a research draft's framing, fit to the user's
work, search coverage, use of past decisions, and decisive claims. The researcher
records the findings and what changed; it is not a vote among agents.

## Claim vote

Optional independent evidence judgments on decisive factual claims, available
only in Research Topic and Research Sources on an explicit request for that run.
Knowledge-profile policy can disable voting; a recommendation with a rationale
in both the agent response and report never starts it. The knowledge profile
also configures the positive claim limit and verifier count. A strict majority
of the configured verifier count refuting a claim with evidence removes it from
the answer and recommendation; ties remain disputed, missing checks never lower
the threshold, and absent refutations do not prove support. The Evidence Record
retains judgments, dissent, edits and incomplete checks. It follows Research
Topic's single adversarial review; Research Sources adds no such review.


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

### Waiting loop

An open loop with `status: "waiting"` and a source in `anchor.ask` or
`anchor.thread`. An authoritative answer settles the wait, not the resulting
work. Checkpoint reads that exact source through the configured record reader;
pickup and sweep preserve its identity and source.

## Self-started checkpoint pass

A checkpoint a session starts in response to a context save reminder that was shown. `HIPPOCAMPUS_SAVE_REMINDER=false` disables
the reminder and pass admission; unset or `true` enables it, and invalid values
enable it with one stderr diagnostic. The reminder rearms below 50%. Its
five-minute monotonic budget includes preparation, writes, lint and filing. Expiry
stops work and preserves saved progress; scheduled and pre-compaction checkpoints
are separate.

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

Public sweep observations of open and retained subjects, activity, uncommitted work and nested subjects, including unknown outcomes. Evidence grants no cleanup authority. See [sweep](sweep.md#protection-evidence).
