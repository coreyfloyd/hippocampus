# User profile: example

A user profile for the checklist tests. It names record writes and binds persist and adds four
steps after the persist step. The shared checklist owns their ordering.

```checklist-profile
{
  "name": "example-user",
  "record_writes": {
    "tickets": {"command": "write-tickets"},
    "projects": {"command": "write-projects"},
    "documents": {"command": "write-documents"},
    "scheduled_jobs": {"command": "write-scheduled-jobs"}
  },
  "bindings": {
    "persist": {
      "command": "/persist-step",
      "consumes": [],
      "section": "Persist"
    }
  },
  "steps": [
    {"id": "cleanup", "after": "persist", "section": "Clean up"},
    {"id": "context-health", "after": "persist", "section": "Context health"},
    {"id": "session-metadata", "after": "persist", "section": "Session metadata"},
    {"id": "whats-next", "after": "persist", "section": "What's next"}
  ]
}
```

## Reconcile the record

Write this session's progress, commitments, decisions, and artifact locations to the record.

## Capture knowledge

Save the knowledge this session produced, asking before anything is written.

## Fold in lessons

Place each lesson in the rules, skills, or memory it belongs to.

## Persist

Commit and push every repository this session touched.

## Clean up

Remove worktrees and stop background agents this session started.

## Context health

Recommend clearing only when context use is high or compaction has happened more than once.

## Session metadata

Record usage metadata for this session, if the tool provides it.

## What's next

Suggest what to pick up next.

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
