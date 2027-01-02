---
name: hippocampus-set-up
description: Configure or repair hippocampus knowledge and checklist profiles with the user present. Use after installation or to change the knowledge root, checklist bindings, record-read skill, rules, or memory choices.
---

# Configure Hippocampus

Configure the system through a conversation. The purpose of this skill is not merely to produce a valid file: help the user understand the storage model, make the choices that belong to them, and see how those choices affect later research and knowledge workflows.

The installed, version-matched template is [`profiles/karpathy-wiki.example.md`](../../profiles/karpathy-wiki.example.md). The canonical structural check is [`scripts/validate_profile.py`](../../scripts/validate_profile.py). Resolve both relative to this skill so the configuration matches the active package release; run the validator with `python3`.

## Explain the model first

Before asking for values, explain that the knowledge setup is required and one knowledge root always contains:

- `raw/`: selected source material and provenance;
- `output/`: durable research artifacts and audit reports awaiting review or distribution;
- `docs/`: AI-maintained operating records, including the operation log and decision log;
- `wiki/`: compiled, atomic articles connected by wikilinks, with `wiki/hot.md` as the session cache, the recent-context entry point.

Describe the optional memory layer too: a `memory/` folder for agent memories that span repositories, written by a session in either tool and later compiled into the wiki page that owns each fact or proposed as a rule for each lesson. It is off unless the user chooses it; ask, and pass `--memory on` to `plan` only on a yes (`--memory off` turns it off and keeps `memory/` and its entries). The plan's `memory` shows the current and proposed choice; omitting the option keeps it.

Explain the main flow: research creates an inline answer or an artifact; an approved distribution step moves useful findings to the wiki, named targets or follow-up work. `wiki-compile` and `wiki-audit` compile and audit the wiki. Wikilinks are a portable Markdown convention; no particular editor is required, and Obsidian is one optional client for browsing the result.

For recurring work, point the user to the session guide’s
[scheduling rule](../../docs/session-guide.md#scheduling).

## Inspect before asking

Run `python3 <package-root>/scripts/knowledge_setup.py plan`, where the package root is two directories above this skill's real directory; Claude Code and Codex run the same command. It reads the configured knowledge profile (`${XDG_CONFIG_HOME:-~/.config}/hippocampus/profile.md`) and the paths it names, writes nothing, and reports `status` (`complete` or `incomplete`), `needs` (values only the user can supply), `conflicts`, and the exact proposed changes. Distinguish among:

- no profile (`profile_exists` false);
- a profile the reader refuses (the command exits 1 with the reader's message: report it and propose the smallest repair; do not replace the profile wholesale);
- an incomplete profile, including a released profile with `wiki_enabled: false`;
- a complete profile and a requested change to it.

Do not assume that an existing directory is disposable or dedicated to this package. The plan preserves existing files, profile lines and the free-form profile body.

## Configure rules and memory after the base profile is valid

When the user is configuring or changing their rules and memory choices, inspect
the available tools before asking them to choose a preset. Run the installed
`scripts/rules_setup.py inspect` helper (with fake homes only in tests). It
reports each supported tool's installation state, user instruction target,
target existence and composer ownership, current memory state and settings
file, and the memory store's location and file count. Report a nonempty store
as content for the user to act on; set-up never deletes a store or any file in
it.

If the profile's optional `rules.development_root` is present, include one
delivery column in the state table from each plan row's `development_delivery`:
the entry file that root receives and how that tool discovers it. Only installed
tools get an entry: Claude Code a `CLAUDE.md` that imports the development
rules, Codex an `AGENTS.md` with their content. The profile may record the
absolute development root; it is not a rules document location.

Offer two editable starting points for installed tools, and state the plan's
`recommendation` with its reason. Ask whether the user wants their rules and
knowledge portable across tools before planning, and pass `--portable` when
they do. Recommend **thin** when more than one tool is installed or the user
wants portability; otherwise recommend **standard**. Never present thin as the
default for a single-tool user who did not ask for portability.

- **standard:** every rules target is `none` and every memory value is
  `native`;
- **thin:** each rules target is its detected default instruction file and
  every memory value is `off`.

The user may change either value in any row before approval. `native` records
the choice while retaining the detected state and proposes no memory setting
change. `off` proposes only an already-documented off setting that differs
from the detected value. Claude Code uses `autoMemoryEnabled: false`; Codex
uses `features.memories = false`. If a memory directory is customized,
describe it, flag an `off` selection for the user, and propose no change.

Use `scripts/rules_setup.py plan --profile <profile>` to prepare the complete proposed mutation
list. It names every target file that will change and every memory setting with
its current and proposed value. For each installed tool it also proposes the rules
guard, a hook refusing edits to composed rules files: `rules guard` (and, for
Codex, `rules guard trust`) rows carry the whole resulting file as
`desired_contents`; show it. A row's `rules_guard: off` override leaves it out.
Codex trust is its own step: show the trust row's exact `command`, ask whether
to trust it in Codex, and add `--approve-codex-hook-trust` to `apply` only on an
explicit yes; otherwise Codex asks the user to review it through its own hook review, and a
later plan offers the trust row again. Also show the four useful context documents —
devices, file locations, people and preferences — as optional guidance only;
do not include them in the mutation list. Record the returned
`approval_fingerprint` with that exact review.

Wait for explicit approval of that exact list. A decline writes nothing and
leaves the profile's existing rules section unchanged. On approval, run
`scripts/rules_setup.py apply --profile <profile> --preset <preset> --approve --approval-fingerprint <approval_fingerprint>`
with any approved per-tool overrides. The helper recomputes the plan before
writing and refuses if its fingerprint differs, so no newly introduced mutation
can be applied without a new review. It applies targets through
`compose_rules.py`, updates only the proposed memory settings, and records the
preset, both context document locations, optional development root, and each
installed tool's final rules target and memory value in the profile. The helper
reads and validates the profile through `validate_profile.py` before replacing
only its rules section.

## Configure knowledge lookup additions

`knowledge-lookup` searches the knowledge root's built-in locations (`wiki/`,
`docs/`, `output/`, `raw/`) for every user. Only the user's own extra
locations are configured here. Every `plan` reports `lookup`: `detected`
(folders in the knowledge root beyond the built-in ones and not yet listed;
`memory/` only while the memory layer is off),
`current` (the additions and search-tool preference in the profile's
`## Knowledge lookup` section) and `proposed`.

Show the detected folders and ask which to add, in what order, with an optional
note on what each holds, and whether the user prefers a search tool. A Markdown
index file inside the root may also be added. With no answer, plan without
lookup options: the section stays exactly as it is.

Plan the answer with one `--lookup-addition <path>[=<note>]` per entry in search
order, an optional `--lookup-tool <tool>`, or `--lookup-clear` to remove the
additions and the tool. Each option changes only its own part of the section:
passing additions replaces the whole list, so pass every entry the user keeps; a
repeated entry is kept once. A path outside the root, a built-in
location, `memory/` while the memory layer is on, or a path that is not a folder or Markdown file is a conflict. Show the
exact `profile_diff`, then `apply` with the same options and the plan's
`approval_fingerprint`. A rerun with the same answer, or with none, changes
nothing.

Offer the lookup prompt reminder. Both tools' prompt hook, installed with the
package, stays silent until it is on. Once on, a prompt that looks for something
already recorded (where is, is there already, did we already, find the note)
gets a short reminder naming the session cache path from the profile and
`knowledge-lookup`; other prompts get nothing. Plan `--lookup-prompt-reminder on`,
show the exact `profile_diff` and apply only on approval. Rerunning it adds
nothing. To remove it, plan and apply `--lookup-prompt-reminder off`.

## Offer an optional browser route

Some sites block the runtime's direct reads but show the page to the user's own
signed-in browser. The research readers look for the user's route to such pages
in the profile's optional `## Browser route` section. Every `plan` reports
`browser_route`: `current` (the section's text) and `proposed`. Offer the route
as optional and describe its three forms without choosing a browser for the
user:

- **Command:** a command that prints a page's rendered text, such as one of the
  package's example readers under `<package-root>/scripts/browser/`, or the
  user's own; it may run on another machine, for example over `ssh` on the
  machine whose browser is signed in.
- **Runtime tool:** browser tools the runtime already has, such as a browser
  extension's page-reading tools; no helper script.
- **Delegation:** hand the read to another agent or runtime that has access,
  including one on another machine.

Write the user's own words as the route. Routes often hold backticks, `$` and
quotes, so pass the text through a quoted heredoc, which the shell leaves
unexpanded and never runs:

```sh
--browser-route "$(cat <<'ROUTE'
<the user's route, verbatim>
ROUTE
)"
```

Plan with it, show the exact `profile_diff` and `browser_route.proposed`, and
apply only on approval with the same option. A
decline or no answer means planning without the option: any existing section
stays exactly as it is. A route containing a level-one or level-two heading is a
conflict.

## Configure policy: auto-apply and lesson routing

The knowledge profile is the one home for policy: its `auto_apply` field and its
`## Lesson routing` body section. The checklist profile keeps record writes and
bindings; the hippocampus configuration keeps runtime settings. Resolve the helper
`scripts/policy_setup.py` relative to this skill's package root; Claude Code and
Codex run the same commands.

Explain the auto-apply setting before asking for it. It is off by default. On, a
wrap, and a sweep in act mode, apply the lessons they recommend and capture
recommended wiki, source and output knowledge under the knowledge root without
waiting for approval. `lesson-policy: propose` in the lesson routing still keeps
lessons as proposals, and a fact about the user still waits for the user's answer.
Preview the choice with `python3 <package-root>/scripts/policy_setup.py plan
--auto-apply <true|false>` and show its `auto_apply` (current and proposed) and
`profile_diff`.

Explain the lesson routing when the user wants custom lesson destinations: the
section, when present, replaces the default routing table in improve-harness; no
default route is merged into it, and without it the defaults apply. Its own
headings start at level three. Relative paths in it resolve from the profile's
directory.

Run `plan` whenever a standalone `routing.md` (or `$HIPPOCAMPUS_ROUTING`) or an
`auto_apply_lessons` value in the hippocampus configuration exists: these are
retired owners, and lessons and auto-apply refuse to run until they move. Show
the complete plan: `moves`, the exact `profile_diff` and `config_diff`, `removals`
(the retired file deleted, the retired key removed), `manual` steps such as
unsetting `HIPPOCAMPUS_ROUTING` or moving a directory named `routing.md` away, and
any `notes`. Planning writes nothing. A symbolic link keeps pointing at its target,
which receives the change.

When `conflicts` is not empty, show both owners' values and ask which to keep.
Rerun `plan` with the answer, `--keep-routing file|profile` or
`--auto-apply true|false`, and show the new plan; `apply` refuses while a conflict
stands. A decline writes nothing and leaves every file byte for byte.

On approval of that exact plan, run `apply` with the same options and
`--approval-fingerprint <approval_fingerprint>`. It recomputes the plan and refuses
if anything changed, writes the profile, then retires the old owners. The move runs
only here, with the user present; nothing migrates at session start. Report setup
complete only when the result's `ready` is true. While `manual` steps remain,
report them as the user's to do, say lesson routing and auto-apply stay refused
until then, and do not rerun `apply` for them.

## Optional research voting

Discuss these user-owned choices: `research_vote_policy` (`disabled` or `on-request`,
   omitted means `on-request`), `research_vote_claim_limit` (default 10) and
   `research_vote_verifier_count` (default 3). These belong in the knowledge
   profile, not the shared session configuration. Each count is a whole number
   at least 1 with no upper bound; zero is invalid. Explain the maximum verifier
   work as claim limit × verifier count, without treating it as a price estimate.
   Only Research Topic and Research Sources offer votes. Every vote needs an
   explicit request for that research run and existing execution permission;
   disabled policy refuses requests. A recommendation never starts one. Omit
   options to preserve existing fields; setup does not activate a live vote.

## Discuss the user-owned choices

Ask only for choices that cannot be inferred safely, and explain each before requesting it:

1. The absolute knowledge-root location.
2. The route for wiki-maintenance follow-ups.
3. The independent task route for source-derived actions, including meeting tasks and research findings that require work in another project.
4. Any local policy the agents should follow: taxonomy, source-library routing, output naming, operation/decision log formats, and local boundaries.
5. Optional meeting inputs: `meeting_transcript_source` (provider or retrieval instructions), `meeting_event_source` (calendar provider or retrieval instructions), and `meeting_note_path` (optional default local path or Google Docs link; `{date}` is optional for local paths). Each independently accepts `disabled`. Explain that notes and events are read-only context, connectors must actually be available, and omitted event/note fields skip those lookups. Do not require meeting configuration for users who do not capture meetings.
6. Whether the user plans to use Obsidian or another wikilink-aware client. This changes the usage guidance, not the profile schema.

The two follow-up routes may be different and must be concrete enough for another agent to execute. The plan lists an unchanged instructional placeholder from the example profile under `needs`; it is not a configured destination. Record integrations, meeting connectors, the editor and tool memory stay independent choices; none of them is needed to complete the knowledge setup.

## Present the complete change before writing

Run `plan` with the user's answers: `--root <absolute path>`, `--wiki-followup <route>` and `--artifact-followup <route>`; omit any option to keep the profile's current value. For requested vote-setting changes, pass `--research-vote-policy disabled|on-request`,
`--research-vote-claim-limit N` and/or `--research-vote-verifier-count N` to the
same plan/apply commands; omit unchanged options. Show the plan's `create_directories`, `create_files`, `profile_fields` and the exact `profile_diff`, and call out everything under `preserved`. Record the returned `approval_fingerprint` with that exact review. Report any `problems` (a lesson routing problem) as the user's to repair through policy set-up; they do not block the knowledge setup. While `needs` or `conflicts` is not empty, ask for the missing value, have the user move the conflicting path, or propose the smallest repair for a proposed profile the validator would refuse, then plan again.

Do not write or change configuration until the user approves that complete proposal. Installation and configuration are separate authorization boundaries; the fact that the package is installed is not approval to create a knowledge root.

## Upgrade a released wiki-disabled profile

A released profile with `wiki_enabled: false` stays readable, but its knowledge setup is incomplete. Say so, then offer the upgrade: the plan removes `wiki_enabled: false`, adds `hot_file` and `wiki_followup_destination`, and creates only a missing `wiki/` and `wiki/hot.md`. Ask only for the wiki-maintenance route and the wikilink-aware client question. A decline writes nothing: report "Knowledge setup incomplete" with the plan's `needs` and proposed changes, and leave the profile and every retained file as they are. Never delete or modify retained content.

## Apply an approved configuration safely

On approval of that exact plan, run `apply` with the same options and `--approval-fingerprint <approval_fingerprint>`. It recomputes the plan and refuses if anything changed, so a changed answer or a path that appeared after the review needs a new plan and approval. It creates only missing directories and empty files, never truncating one, validates the result with `scripts/validate_profile.py --require-wiki`, and writes the profile atomically. If validation fails, it removes what it created, leaves the profile unchanged and exits 1 with the failure: report it and propose the smallest repair.

Rerunning `plan` on a complete setup reports `status` `complete` with no changes. Report the knowledge setup complete only then; summarize the configured root and routes, and teach the user one short first workflow appropriate to their goal.

## Offer the commit-time index hook

The package skills that write the wiki or `output/` regenerate the master index block and the output catalog when they finish. To catch writes made outside them, offer a commit-time Git hook when the knowledge root is inside a Git repository. Run `python3 <package-root>/scripts/knowledge_index.py hook plan`; Claude Code and Codex run the same command. It writes nothing. Its `status` is `not-a-repository` (offer nothing), `installed` (already present; say so and offer nothing) or `proposed`. For `proposed`, show the exact `hook_content` and `hook_path`, and when `chain_path` is set say that the existing hook keeps its bytes, moves to `chain_path` and still runs after the new one. Install only on approval of that preview: run `hook apply --approval-fingerprint <approval_fingerprint>`, which refuses a changed plan. A decline writes nothing. Re-running set-up reports `installed` and never adds a second hook.

Structural validation proves that the required paths and fields exist. It does not prove that the local taxonomy, route descriptions, or operating policy are useful; confirm those meanings conversationally, and propose policy-body edits as their own reviewed change.

## Meeting records and custom proposal policy

Explain optional `meeting_record_folder` (defaults to root-relative `meetings`)
and `meeting_record_template` (defaults to the bundled minimal Markdown template).
A per-capture template can override the default. Template paths can be relative to
the root or explicit absolute paths; record folders must stay within the root.
Custom headings/coaching are optional presentation, while source and approval
semantics remain shared. Show exact requested settings before changing them.
Validation checks template validity and containment without creating records or
folders. Never copy over a user's custom template during install or setup.

Discuss independent transcript intake and retained-source destinations in the local
policy body, within `raw/`, when meeting filing is requested. When custom classes are requested, explain the profile body's optional
`hippocampus-classes` JSON block from the shared distribution contract. Ask for
class names, searches, required fields and workflow or destination, with attribution
and reuse rules. None are enabled by default; absent writable routes leave
candidates in their records. Preserve local compiler/audit modes, thresholds, coverage and delegated
policy files when replacing an owned local wrapper. No automatic backfill,
whole-library sweep, task creation or publication is part of setup.


## Checklist configuration

Offer checklist configuration as its own step, after or alongside the knowledge setup. Configuring the checklist does not complete set-up: while the knowledge setup `plan` reports `incomplete`, report set-up incomplete with its `needs`. A user may decline the knowledge setup; write no knowledge profile in that case. Show the exact checklist changes and obtain approval before applying them. Preserve both existing profile bodies and bindings.


Interview the user, then write their choices. The user need not read or edit
profile JSON. Claude Code and Codex follow this same procedure.

## Require the user present

Before any writes, establish that the user is answering this setup interview.
If started unattended, by a scheduler, or as a subagent, stop and report:
“Setup requires the user present; unattended setup stopped without writes.”
An earlier instruction to execute work unattended is not presence. If presence
is unclear, ask and wait. Never supply answers for the user or pass
`--user-present` until they have answered this interview. If the user leaves,
stop with setup incomplete and the unanswered questions.

Resolve this skill's real directory through any installed symlink. The package
root is two directories above it. Read that root's `INTERFACE.md`, sections 6
(profile format) and 9 (record-read contract), before authoring bindings. The
helper below is `scripts/profile.py` inside this skill's real directory.

## Read what is already configured

Resolve the user profile from `$CHECKLIST_USER_PROFILE`, otherwise
`${XDG_CONFIG_HOME:-~/.config}/hippocampus/checklist-profile.md`. Read the complete existing
file if present, including prose and instruction sections. Retain its name,
steps, sections, notes, and bindings the user does not choose to change. Never
replace an existing profile with the example profile. If it is malformed, stop
and explain the error rather than discarding content. Repository profiles add
steps; setup changes only the user profile.

Legacy `bindings.knowledge` and `bindings.lessons` blocks are invalid: knowledge
and lessons are native steps. Stop and show the validator's file and line numbers
with the instruction to delete those complete binding blocks before retrying.
Do not convert bindings or silently delete configuration. Keep the file unchanged.

## Offer record writes, persist and the ask binding

Explain that the package runs the record step and calls one optional record
write for each kind of change. Offer each independently, including keeping an
existing command or declining it:

| Record write | What it saves |
|---|---|
| `tickets` | Ticket creation, comments and ticket changes. |
| `projects` | Project status and history. |
| `documents` | Document changes and artifact locations. |
| `scheduled_jobs` | Scheduled work and recurring commitments. |
| `decisions` | Approved user decision records and agent decision log entries. |
| `logs` | Change log entries. |

Prepare `record_writes` entries as `{"command": "<actual command>"}` or
`{"command": ["<executable>", "<argument>"]}`, without `consumes`. The package
runs record-write and ask commands without a shell, and only a leading path
prefix expands (`INTERFACE.md` §6 Binding commands): `"$HOME/bin/writer"` works,
but a pipe, glob or redirection does not. Use only
commands the user actually has; explain missing capabilities without inventing
commands. Each kind is optional. An unbound kind keeps its items in the handoff
with a warning. Never offer the retired single `record` binding. If the existing
profile contains `bindings.record`, stop with the validator's `record_writes`
shape; leave the file unchanged and have the user replace the retired block.

Offer `persist`, the only configurable slot. Confirm its consumed types against
the chosen skill and prepare `{"command": "<actual skill invocation>",
"consumes": [<types>]}`. For an explicit decline use JSON `null`. Unbound
persist still runs its spine step and carries unsaved items as open loops.
Declining a replacement means keep the existing value unless the user explicitly
chooses to unbind it. Show the exact per-kind and persist changes and write only
approved choices under the existing approval rule.

Knowledge and lessons always run the package's knowledge-capture and
improve-harness. Configure their destinations through the knowledge profile and
its lesson routing; never offer replacement slot commands.

Offer the separate ask binding for decisions and approvals. It is one discovered
command, `{"command": "<actual skill invocation>", "owner_agent": "<agent identifier>"}`,
with no `consumes` field. Discover the configured durable agent identifier from
the user's chosen writer; never invent an agent or use the user as owner. When
the writer routes each ask to an owner itself, bind `"routed_owner": true` in
place of `owner_agent`. Verify
that the command supports saving this owner before binding it. Keep an existing
command-only path until one real writer ask from each provider has proved the
configured agent owner; setup itself never sends those proof asks.
Explain that it receives `text`, source `session_id`, `directory`, `ticket`
(or null), and `choices`, and returns a write acknowledgement. Ask delivery never
files a ticket and never consumes an unsaved knowledge or lesson item. Preserve
an existing ask unless the user chooses to change or unbind it.

## Write the user's read skill

Ask which tool the user tracks work in, how they access it, and how their tools
identify work carried by a session. Inspect the tools and user-owned skills
already available in this session. Ask about missing access immediately; never
invent results, silently install dependencies, or request secrets in a file.

Agree on a skill name and a user-owned destination outside this package and its
installer-managed directories. Use the running tool's user skill directory or
a shared user-owned skill home with discovery links for both tools when the
user uses both. Preserve any pre-existing skill; ask before replacing it.
Write its `SKILL.md` with the actual read tools available to that user. This is
user configuration, never a package example, adapter, or template. Do not edit
package files or its managed skill links during setup.

The authored skill must implement the requests in interface section 9:

- `waiting_status`: read exact ask/thread references using the waiting-source contract in interface section 9; never infer work completion from a reply.
- `ticket_status`: take the provided references; return one row per distinct
  reference, including an explicit `not_found` row for each unresolvable one.
- `commitments`: take the resumed session's `session_id`, `repository` and full
  `handoff`; use the user's means to find work carried by that session.

Return only the specified JSON response fields. Use the record's actual state
and progress; an empty successful read and an unavailable read differ. Return
`{"kind": "error", "reason": "<actual reason>"}` for access or tool failures.
Require read-only operations: never create, update, transfer, or close work.
The one exception is `commitments`, which may file asks and report them in
`settlements` (interface section 9) if the user wants that.
Writing otherwise belongs to the per-kind record writes. Use the actual discovered skill
invocation in `record_read.command`, with the same behavior in both tools.

## Prove the read before binding it

Run the new skill at least once with a real request agreed with the user. Prefer
one known work reference for `ticket_status`; an empty input cannot prove access.
Before a commitments probe, disclose: “This probe can create real asks for
carried work in your record; it is not read-only.” Obtain explicit permission
for those writes for this request. Setup approval, user presence, and permission
to configure a binding do not grant that permission. If absent or declined,
skip commitments; use an agreed read-only ticket-status probe, or leave this
proof incomplete. Never invoke the commitments skill to find out whether it writes.

Use the actual session identity, repository and handoff; do not manufacture a
resumed session or handoff. For an executable read skill, run it only through
`scripts/probe.py` in this skill, passing the unchanged request on stdin and its
executable invocation after `--`. Add `--allow-ask-writes` only after the above
permission. The helper refuses commitments before starting the command without
that flag and forwards the exact response and exit code. For a tool-native skill,
the agent applies the same permission gate before invoking it; the helper cannot
execute tool-native commands. Both providers follow this gate. For example:

```bash
python3 <this-skill>/scripts/probe.py --allow-ask-writes -- <agreed-executable-read-invocation> < <agreed-request-file>
```

The flag attests to the user's answer; never add it merely to clear a refusal. Preserve the exact response in
a user-approved evidence location outside the package. Run the package validator
with the matching request kind, replacing the angle-bracket paths:

```bash
python3 <package-root>/scripts/lib/record_read.py --expect <request-kind> < <response-file>
```

Show the exact verdict and exit code. `valid` with exit 0 is required. An
`invalid: <reason>` (exit 1), `error: <reason>` (exit 2), or failed skill execution
means setup is incomplete: explain the blocker, correct it with the user and
retry, or stop. Never change the response by hand to obtain a passing verdict.
Also compare returned references with requested references: schema validation
does not prove completeness or accuracy. Do not bind a failed new skill.

## Merge and check the profile

Show the proposed choices in plain language, including the read skill's path
and invocation. Once the user's choices are settled, pass only changed slots and record-write kinds
to the helper. It preserves other bindings and all existing profile content
outside the JSON block, validates the candidate with the composer, and writes
atomically. Before successful replacement, any failure removes its temporary
file and newly created directories, preserving the existing filesystem. A new
profile is created when none exists.

```bash
python3 <setup-directory>/scripts/profile.py --user-present \
  --bindings '<JSON object of accepted bindings and explicit null declines>' \
  --record-writes '<JSON object of approved per-kind commands and explicit null declines>' \
  --ask '<JSON ask command object, or null to unbind>' \
  --record-read '<actual user-owned skill invocation>'
```

`--bindings` accepts only `persist`. `--record-writes` merges only the named
kinds (`tickets`, `projects`, `documents`, `scheduled_jobs`, `decisions`, `logs`); JSON `null` unbinds
one kind. Omit the option to preserve all existing record writes. Omit `--ask` to preserve its
current value; an explicit JSON `null` removes it. Invalid ask objects are refused
without changing the profile. Legacy native binding blocks are refused with
manual deletion instructions, including when changing an unrelated slot.

The helper uses the profile resolution above; `--profile <path>` explicitly
selects the same resolved user profile. Omit `--record-read` if preserving an
existing read binding. If the user declines writing a read skill, do not invent
one: preserve their other choices and leave the record read unbound. List it
under outstanding user choices; it does not block set-up success. A user
without a binding can still use pickup from handoffs alone.

Run the public composer on the written profile with the actual session id:

```bash
python3 <package-root>/scripts/lib/checklist.py plan \
  --user-profile <resolved-user-profile> --session-id <current-session-id>
```

Show its result. Do not run the checklist or any write binding as a setup test.
On any composition error report setup incomplete; keep existing content intact.

## Report

State the knowledge setup `status` from a final `knowledge_setup.py plan`; set-up is complete only when it is `complete`.
Name the user profile; list the record-write choices, persist and the ask binding,
including unbound destinations. Include the composer result and outstanding access
or user decisions. Report success once the final `knowledge_setup.py plan` reports
status `complete` and the written profile passed the composer. When the user chose
to write a new read skill, name it and include the request kind, validator verdict
and exit code; success also needs that skill to have run successfully and its
response to have passed validation. Otherwise report that the record read is
unbound, as an outstanding user choice, or that the existing binding was kept;
neither needs proof. When a tracked setup task requires a
manual clean-home run, retain the actual interview answers, commands and verdicts
outside the package and give the caller the evidence for its ticket.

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

Absorb's closing step uses the optional user-profile `close_source` binding:
`"close_source": {"command": ["/path/to/closer"]}`. Offer it only when the user
has a command that closes a source's own task or intake record and answers with
the receipt protocol in absorb's distribution contract; never invent one. Only
user profiles may bind it. Unbound, absorb skips the step. The profile writer
accepts `--close-source` as a JSON command object, `null` to remove it, or
omission to preserve it.
