# Auto-apply

Read from `../SKILL.md` (improve-harness).

The auto-apply setting, `auto_apply` in the knowledge profile, is off by default. With
it on, a wrap does not show the lesson table and wait; `apply-lessons` writes the lessons.
The setting decides, not whether the user is present. Over-limit and duplicate
rows are not lessons to apply: record them as in `size-and-duplicates.md` §Over-limit records. A new-skill
lesson is never applied: its row has `new_skill: true` and `choices`, and it comes
back `asked`, still carried, with its ask in `new_skill_asks` (`new-skill.md`).

The lesson routing can forbid this with the line `lesson-policy: propose`; it wins, and the
report says lessons were carried because the knowledge profile sets it. The module reads
only these keys, each on an unindented line outside fenced code blocks, so prose and fenced
examples never set them; a trailing ` # comment` is allowed, and a malformed value is an
error. `lesson-pull-requests:` followed by `- owner/name` list lines, indented or not, one per
line directly below it, names repositories whose lessons always go through a pull request; the
list ends at the first blank line or non-entry line, and a line in it that starts like an entry
but cannot be read is an error.
`lesson-pull-request-command: <command>` names the user's command that opens one
(see `INTERFACE.md`); the package opens none itself and never merges.
`lesson-protected-targets:` followed by `- /absolute/path/glob` list lines, in the same form,
names protected targets: a lesson for one is never written or committed; it comes back `asked`,
still carried, with its exact change in `protected_asks` for the ask binding.

Run Procedure steps 1 to 4 of `../SKILL.md` and assess each lesson as in its step 5: grounding, impact and the
recommendation are unchanged. Add any new lesson to `session_items` in `<remaining-items>`,
then write one row per lesson. `index` counts `resume.open_loops`, then unrecorded `session_items`:

```json
[{"index": 0, "recommend": "apply", "target": "/absolute/path/to/source", "change": "One-line change",
  "evidence": "The moment in this conversation", "edits": [{"old": "exact text", "new": "replacement"}]},
 {"index": 1, "recommend": "skip", "reason": "Future impact is noise"}]
```

Copies of one lesson (one session item identity at several indices) are one lesson: the row with
the lowest index decides for every copy, and the change is written and committed once.

An edit with `old` replaces text that must appear exactly once; an edit without it appends
`new`. Set `dictated: true` on a rule the user dictated: it is applied whatever its
recommendation, so give it the apply fields. Set `always_loaded: true` when the target is
always loaded and the module cannot know it, such as a source of a rules composition.
The module detects user-level rules files, their imports, repository `CLAUDE.md` and `AGENTS.md`
files and lesson-routing sources composed into either.

```bash
python3 <checklist-module> apply-lessons --user-profile <user-profile> \
  --repository-profile <repository-profile> --handoff <remaining-items> --lessons <rows>
```

Keep its output as `<remaining-items>`; `lesson_outcomes` says what happened to each row.
Each applied lesson is one commit, `lesson: <change>`, on the branch checked out where the
target's source lives, holding only its own lines even in a file with other changes. A
target outside git, an existing untracked file, or an ignored path in its repository, is written without a commit; a new file the repository would track gets its own commit. A `skip` is dropped: not carried and never
an ask. A produced path is traced to its source, and a generated copy is never edited;
regenerate each outcome's `surfaces` as in `produced-surfaces.md`. A lesson that cannot be
written or committed is `failed` with its error and stays carried. Applying the same lesson
twice does nothing. The persist step delivers the commits, so `../SKILL.md` step 7 does not apply.

A rerun or resumed lesson marked `applied: true` already holds its commit: give it no
row, and let the checklist deliver its ask.

A sweep in act mode assesses a carried lesson the same way, from its handoff, and returns the
row to `complete`; see the sweep skill's Apply lessons and knowledge section.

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
