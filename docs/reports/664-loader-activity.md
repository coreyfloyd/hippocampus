# Loader activity repair

Refs coreyfloyd/hippocampus#664.
Run-Id: native-664-20261229

Incoming activity now excludes scheduled durable-pass and timer prompts and
skill-loader continuations within those turns. The loader recognition is shared
with last_activity, preserving its established Claude metadata and Codex wording
rules. Ordinary incoming-message readers retain their previous behavior.
(validated: code diff and focused tests)

Changed files: scripts/lib/handoff.py, tests/test_keep_warm.py, INTERFACE.md,
and this report.

## Regression evidence

Command: `UV_CACHE_DIR=/tmp/hipp664-uv uv run --with pytest python -m pytest -q tests/test_keep_warm.py -k loader_only_second_wake`

Before repair: 9 failed, 97 deselected. Each failure was the activity-key equality
assertion after appending a scheduled prompt or its first loader. Fixture setup
was corrected before recording this red result. The system Python lacked pytest;
a temporary uv environment supplied it. (validated: red test output)

After repair, command:
`UV_CACHE_DIR=/tmp/hipp664-uv uv run --with pytest python -m pytest -q tests/test_keep_warm.py tests/test_durable_due.py`

Result: 228 passed, 12 skipped in 17.19 seconds. The nine added cases cover
keep-warm, timed-checkpoint and scheduled durable-pass prompts for Claude,
Codex event messages and Codex user response items. Each case exercises a
productive first wake, every recognized loader form without changing the key,
an empty second wake, real work after the pass and loaders outside the pass.
Existing durable-due tests exercise the shared recognition and pass exclusions.
(validated: pytest output and fixture assertions)

## Required quick checks

All commands exited 0 (validated: individual command results):

- `git diff --check`
- `python3 scripts/generate-release-metadata.py --check`
- `python3 tests/test-fold-names.py`: 5 passed.
- `python3 tests/test-public-docs.py`: 14 run, 1 skipped.
- `python3 scripts/check-skill-surface.py skills`

## Remaining limits

Independent review and acceptance evaluation remain operator stages before merge.
The full suite was not run locally, per repository policy. No live deployment,
scheduler or threshold change was made. No branch push was performed. The
operator owns PR creation, merge and closure. (validated: commands executed)

## Commit blocker

The commit attempt could not stage the new report or create a commit: the
workspace sandbox refused Git's index lock in the parent checkout's metadata
directory. All four files remain uncommitted in the assigned worktree; the
operator must commit them with the required branch assertion, explicit pathspecs,
Run-Id and tool coauthor trailer. No permission widening was attempted.
(validated: Git error and worktree status)

## Operator resolution

The operator committed the four files as f8de4d2 after independently rerunning
the focused suites (228 passed, 12 skipped) and all five required quick checks.
The earlier sandbox block is resolved. (validated: commit and owner-check output)

Independent code review and acceptance evaluation both passed at f8de4d2, with
no actionable findings. Their reports are in ../reviews/664-native-review.md
and ../reviews/664-native-evaluation.md. Only these evidence documents were added
after the frozen code candidate; PR and CI gates still precede merge.
(validated: report readbacks, hashes and unchanged code diff)
