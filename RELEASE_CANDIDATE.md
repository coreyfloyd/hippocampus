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

Signed after the maintainer's SIGN on 2026-12-06 and published at 17:19:45Z as [v0.16.10](https://github.com/coreyfloyd/hippocampus/releases/tag/v0.16.10): annotated tag at commit `62f81c32b7562c1a9aa83c95ab655b55010c272b`, six assets (the archive, its checksum and detached signature, the public key, `install-release.sh` and `verify-release.sh`). Archive SHA256 `b590bbc4fb6ace01aee806897d2715e797bdde2083144ae483750295e3e0fe84`; checksum-file SHA256 `c3202b4dd72f55da8b84eb4687aad23274bf96023e8a7f197e8771e2a0ce8c6a`. A fresh download of the public assets matched the frozen candidate and passed `verify-release.sh` against the pinned fingerprint.

## Release-note draft

Hippocampus 0.16.10 extends the rules guard to composed blocks inside your own rules files: a hand edit inside a block the composer will replace is refused and the block's sources are named, while edits elsewhere in the file pass. Turning on periodic durable filing no longer requires a catch-up pass first; the catch-up command remains available for clearing an old backlog. This patch changes no handoff or ledger format and does not announce the Public launch.
