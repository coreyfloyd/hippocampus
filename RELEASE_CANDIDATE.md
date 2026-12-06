# Release candidate: 0.16.10

## Scope

Package the two changes merged since 0.16.9: the rules guard covers composed blocks inside user-owned rules files ([hippocampus#389](https://github.com/coreyfloyd/hippocampus/issues/389) through [PR391](https://github.com/coreyfloyd/hippocampus/pull/391)), and enabling periodic durable filing no longer requires catch-up reports ([hippocampus#394](https://github.com/coreyfloyd/hippocampus/issues/394) through [PR396](https://github.com/coreyfloyd/hippocampus/pull/396)). This preparation changes package version metadata and this release record.

This is a patch release. It does not announce the Public launch milestone.

## Included

- The rules guard also refuses an edit that changes a composed block inside a user-owned rules file, and names the block's sources. It applies the edit to the file's text in memory (Claude Code Edit, MultiEdit and Write; Codex apply_patch hunks) and compares the text between the composer's block markers before and after. Edits outside the block pass; files without a block behave as before. A file with a malformed marker pair, or more than one pair, is not guarded.
- Enabling periodic durable filing sends the schedule request straight to the configured scheduler adapter, with no catch-up report and no required node. The readiness refusal and the `--required-node` and `--catchup-report` options are removed. The catch-up command stays as an optional tool for working through an unfiled backlog.

## Migration

No data migration. Scripts that passed `--required-node` or `--catchup-report` to enable durable filing must drop them; the options are now refused. A scheduler adapter must accept an enablement request without catch-up reports.

## Compatibility and operational boundaries

Claude Code and Codex use the same skills, helpers and hooks. Handoff and ledger formats are unchanged. The rules guard sees only file-edit tools; a shell command that writes a composed block is not refused. Nothing new runs on a timer.

## Verification and publication state

Each change passed CI on its pull request before merge. The runbook checks were run against the preparation commit in an isolated home; results are in the release-session evidence.

Not yet signed, tagged or published. The release operation records the exact commit, the immutable unsigned asset digests and the maintainer's SIGN before publication.

## Release-note draft

Hippocampus 0.16.10 extends the rules guard to composed blocks inside your own rules files: a hand edit inside a block the composer will replace is refused and the block's sources are named, while edits elsewhere in the file pass. Turning on periodic durable filing no longer requires a catch-up pass first; the catch-up command remains available for clearing an old backlog. This patch changes no handoff or ledger format and does not announce the Public launch.
