---
profile_version: 4
knowledge_root: /absolute/path/to/knowledge
hot_file: wiki/hot.md
operation_log_file: docs/log.md
decision_log_file: docs/DECISIONS.md
wiki_followup_destination: "Describe the backlog or task route for knowledge-base maintenance."
artifact_followup_destination: "Describe the task system and routing rules for source-derived actions, including meeting actions and research follow-ups."
# The wiki is part of the required knowledge setup. A released profile with
# wiki_enabled: false still reads; set-up offers its upgrade and never writes that line.
# Optional output catalog location, relative to the knowledge root (default output/catalog.md).
# output_catalog_file: output/catalog.md
# Optional claim voting, only in research-topic and research-sources.
# Knowledge-profile settings, configured through approved setup; not session configuration.
# research_vote_policy: on-request
# research_vote_claim_limit: 10
# research_vote_verifier_count: 3
# These are the omitted-field defaults. Counts are whole numbers >= 1, with no upper bound.
# disabled refuses requests; on-request still needs an explicit request for each run.
# A recommendation to vote never starts one, and setup does not request a vote.
# Optional meeting inputs; each can independently be disabled. Use unquoted values.
# meeting_transcript_source: Connected meeting provider or supplied transcript
# meeting_event_source: Connected calendar provider
# meeting_note_path: notes/{date}.md
# A fixed local path, absolute path, or HTTPS Google Docs document link also works.
# A note path/link supplied for a specific meeting overrides this optional default.
# Without these fields, transcripts use supplied/available sources and event/note lookups are disabled.
# Optional meeting record settings. Defaults work with existing version-4 profiles.
# meeting_record_folder: meetings
# meeting_record_template: templates/meeting.md
# Templates are Markdown files: relative to the knowledge root, or explicit absolute paths.
# Record folders stay within the root; validation creates no files.
# The optional memory layer, off unless you choose it in set-up, which then creates memory/.
# memory_enabled: true
# Optional rules and memory choices, written by setup. Omit this
# section to use the standard preset. The document locations are relative to
# the knowledge root; each installed tool has one row.
# rules:
#   preset: standard
#   cross_tool_document: context/rules.md
#   development_document: context/development-rules.md
#   development_root: /absolute/path/to/development
#   tools:
#     - tool: claude-code
#       rules_target: none
#       memory: native
#     - tool: codex
#       rules_target: none
#       memory: native
# The auto-apply setting, off by default. With true, a wrap and a sweep in act mode
# apply recommended lessons and knowledge captures without waiting; a lesson-policy of
# propose in the lesson routing still keeps lessons as proposals, and a fact about you
# still waits for your answer. Set up previews this change before writing it.
# auto_apply: false
---

Copy to `~/.config/hippocampus/profile.md` and set `knowledge_root`.

Custom lesson destinations go in an optional `## Lesson routing` section of
this body (headings inside it start at level three). When present it replaces
improve-harness's default routing table; without it the defaults apply. This
example deliberately has none.

## Optional local policy

This body is intentionally free-form and remains outside the public package.
Use it for personal taxonomy, source-library routing, output conventions,
and knowledge-base operation rules. Skills that read the profile read this
free-form local policy body after the validated YAML frontmatter. The required frontmatter fields configure the root, operation log, decision
log, session cache and the two independent destinations: wiki maintenance and
source-derived actions. Use this body to define local entry
formats and routing distinctions. Your own extra search locations for
`knowledge-lookup` go in an optional `## Knowledge lookup` section, which set-up
writes with your approval.

Meeting filing destinations may be overridden in this free-form local policy body,
without changing the three meeting input fields. For example: "Stage imported
meeting transcripts in raw/inbox/; after all authorized capture routes are
complete or declined, retain original transcripts in raw/archive/meetings/."
Choose paths that agree with your local source-library policy. Partial capture
work remains staged; retained transcripts remain primary evidence.


Local policy may also name transcript intake/archive destinations within `raw/`,
custom proposal classes with explicit searches, required fields and workflows
or writable destinations. No custom class is enabled by default. Local compile/audit modes, thresholds and coverage remain policy, not
new frontmatter fields. Missing optional meeting settings use the bundled minimal
template and `meetings/`; set up record defaults only when requested.

New meeting records use a date plus a meaningful meeting title, person or
subject (for example, `2026-10-09-public-contract-review.md`). Provider names
and kind suffixes such as `-transcript` belong in source provenance metadata,
not automatic title decoration. Retained transcripts use a meaningful subject;
a transcript and its record may share a filename in different folders.
Identity lookup reuses existing records and preserves user edits and paths,
even when a title changes on retry. Different meetings with the same title get
a stable identity suffix; filing refuses to overwrite different source content.

## Optional browser route

Some sites, Reddit among them, block the runtime's direct reads but show the
page to your own signed-in browser. To give the research skills a way to read
them, add a section headed `## Browser route` to this body and describe, in
plain language, one route of your choice. Set-up can write it for you with your
approval. This example deliberately has none; each line below is one form:

- Command: "Run `~/.local/share/hippocampus/current/scripts/browser/read-safari.sh '<url>'`
  (or `read-chrome.sh`) and use its output as the page text."
- Runtime tool: "In Claude Code started with `--chrome`, use the Claude in
  Chrome extension's `mcp__claude-in-chrome__*` tools to open the page in a new
  tab, read its text, then close only that tab. No helper script."
- Delegation: "Ask the reader agent on the machine whose browser is signed in
  to open the page and return its text", or a command that reaches that
  machine, such as `ssh reader-node ~/.local/share/hippocampus/current/scripts/browser/read-chrome.sh "$(printf %q '<url>')"`.

The browser does not have to be on the machine running the skill. A route is a
way to try, not proof of access: the skills count a page as read only when the
route returned its content, and otherwise report snippet-only coverage.

## Example custom class: writing opportunities (opt-in)

This is a user-declared example, not a built-in capability. Remove this block
unless you want this class, and replace its locations/workflow with your local
policy. See [the worked example](../docs/examples/capture-writing.md).

```hippocampus-classes
[
  {
    "name": "writing",
    "search_before_proposing": ["ideas", "drafts", "published"],
    "required_fields": ["opportunity", "author", "angle", "addition", "privacy"],
    "workflow": "local-writing"
  }
]
```

For this example only, local policy defines `opportunity` as new, enrich or
published-followup; keep publication stage, intended format and subject separate.
Search configured ideas/drafts/published locations; never claim novelty when
coverage is unavailable. Attribute source ideas and retain reuse limits. A
candidate may be retained without a writable target. The `local-writing` workflow
must be supplied explicitly and must preserve authored prose, deduplicate,
read back and return receipts; drafting and publication require separate authority.
