# Over-limit files and duplicate rules

Read from `../SKILL.md` (improve-harness); paths below are relative to this file.

## Over-limit files — independent size pass

During this pass, compare every covered file in context this session with its
running-tool limit. Read `../../slim-harness/references/claude.md` in Claude Code or
`../../slim-harness/references/codex.md` in Codex for units and scope. In context means
auto-loaded rules/output style, or skills and dispatched agent definitions read
in full. A skill only listed gets description checks only. Check no other-tool
loaded files. The parent resolves and measures each role path the definition
instructs its agent to read; report unresolved paths without a measurement.

Use `../../slim-harness/scripts/harness.py measure <manifest.json>`; the manifest
schema is in `../../slim-harness/SKILL.md` under Measurement manifest. Include Codex's
actual root-to-session-start project chain, alongside its per-file checks and
separate user file. Words and bytes accompany line limits. A file under or equal
to its limit gets no row. Several exceeded limits on one file share one row.

Present a separate **Over-limit files** block, outside the grounded lesson table:

| File | Measured size | Limit | Action |
|---|---|---|---|
| <loaded source path> | <lines, words, bytes; description characters when relevant> | <unit and threshold> | run /hippocampus:slim-harness on `<file>` |

A combined Codex chain over 32 KiB gets a chain row listing its members and their
sizes even if no individual file exceeds 200 lines; ask the user which single
member to run `/hippocampus:slim-harness` on. Size rows are **exempt** from the grounding rule:
the measurement is their evidence. The user chooses; improve-harness **runs nothing**
on its own. No prior-review log is kept; repeat flags until files are under limit.
Codex listing truncation notices get the budget/largest-descriptions report from
its reference, with no automatic trigger.

In an unattended run, use the configured proposal destination; otherwise emit
each row as a `lesson` item through `afk-output.md`. Preserve the file,
measurement, limit and suggested command; no conversation incident or proposed
diff is required for this measurement-only row. Do not invoke slim-harness.

With `plan` returning `auto_apply.lessons: apply`, record instead, attended or
unattended; see Over-limit records below. With `propose`, the blocks stay as above.

## Duplicate rules — independent detection pass

In both Claude Code and Codex, run
`../../slim-harness/scripts/harness.py duplicates <manifest.json>` with the same
running-session manifest used for measurement. Do not discover extra files or
compare the other tool's loaded set. Read
`../../slim-harness/references/duplicates.md` for the deterministic threshold,
exclusions, output schema, and limitations. Report unresolved paths explicitly.

Present `duplicates` as a separate **Duplicate rules** block beside **Over-limit
files**, outside the grounded lesson table. Each `duplicate-rule` row names both
files and inclusive line ranges, the matching text, exact/near classification,
and similarity. Its action is: “rule repeated in A:lines and B:lines; run
/hippocampus:slim-harness on the file that does not own it.” Ownership requires user judgment;
near matches are candidates, not proof that either rule can be removed.

Detection edits nothing and invokes no trimming or generators. Like size rows,
duplicate rows are exempt from conversation grounding: the spans are the evidence.
In unattended runs, carry every row through the configured proposal destination
or the AFK `lesson` path in `afk-output.md`, retaining row type, both spans, match,
score, and action. No proposed diff is needed; do not invoke slim-harness. With no
matches, report no duplicate rules found in the supplied loaded set. Repeat
findings on future runs until resolved; retain no suppression history.
With the auto-apply setting on, record duplicate rows with the size rows below.

## Over-limit records — auto-apply setting on

With `plan` returning `auto_apply.lessons: apply`, do not present the two blocks,
ask the user to run the slim review, carry the rows as `lesson` items, or slim.
Pass both outputs to the checklist module:

```bash
python3 <checklist-module> record-over-limit --user-profile <user-profile> \
  --measure <measure-output.json> --duplicates <duplicates-output.json>
```

Print each `recorded[].line`: one line per file or duplicate rule, kept as an
over-limit record for a later unattended slim. A measurement replaces only what it
measured: this tool's limits (a skill only listed, its description limits alone),
and a duplicate rule only when this wrap loaded every file it names.
Rows in `reported` (outside git, not tracked by git, no hosted remote, git
unreadable, or a Codex chain) get today's blocks with their `action` and `reason`;
they are never recorded or slimmed unattended. Report `unresolved` paths. With the
setting off or `lesson-policy: propose`, the module refuses; use the blocks above.
If it fails for any other reason, such as a damaged store, print its error and
present the blocks above, so no finding is lost.
