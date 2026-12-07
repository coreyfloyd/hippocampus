# Release candidate: 0.16.12

## Scope

Package the changes merged since 0.16.11: the installed-overlap rule for research recommendations ([hippocampus#406](https://github.com/coreyfloyd/hippocampus/issues/406) through [PR407](https://github.com/coreyfloyd/hippocampus/pull/407)), asks for lessons aimed at protected targets ([hippocampus#408](https://github.com/coreyfloyd/hippocampus/issues/408) through [PR409](https://github.com/coreyfloyd/hippocampus/pull/409)), and a sweep apply limit that counts every applied item ([hippocampus#410](https://github.com/coreyfloyd/hippocampus/issues/410) through [PR411](https://github.com/coreyfloyd/hippocampus/pull/411)). This preparation changes package version metadata and this release record.

This is a patch release. It does not announce the Public launch milestone.

## Included

- Research recommendations account for what is already installed. Before recommending, `research-sources` and `research-topic` inventory skills, plugins, scheduled jobs, hooks and rules in both tools that could cover, complement or conflict with a recommendation, and the report gains an **Already installed and how it fits** section, or lists the surfaces searched when nothing overlaps.
- New knowledge-profile routing key `lesson-protected-targets:` (a list of absolute path globs under `## Lesson routing`). A lesson whose target matches is never written or committed: wrap and sweep raise it as an ask through the ask binding and keep the item carried until the owner applies or skips it. Without the key, behaviour is unchanged.
- `sweep.apply_limit` counts every item the sweep would apply, knowledge as well as lessons, oldest first. Items beyond the limit stay carried with `apply_limited: true`. The report's `batch` block adds `items_over_limit`; `lessons_over_limit` keeps its meaning.

## Migration

No data migration. `lesson-protected-targets:` is optional; existing knowledge profiles work unchanged.

## Compatibility and operational boundaries

Claude Code and Codex use the same skills, helpers and hooks. Handoff and ledger formats are unchanged. A sweep with an apply limit may now apply fewer items per run when knowledge items are pending; the rest stay carried for the next run.

## Verification and publication state

Each change passed CI on its pull request before merge. The runbook checks were run against the preparation commit in an isolated home; results are in the release-session evidence.

Signed after the maintainer's SIGN on 2026-12-07 and published at 07:12:01Z as [v0.16.12](https://github.com/coreyfloyd/hippocampus/releases/tag/v0.16.12): annotated tag at commit `ac590c2dfdff2a587e41e71161f7bcea85a2721d`, six assets (the archive, its checksum and detached signature, the public key, `install-release.sh` and `verify-release.sh`). Archive SHA256 `5368c88f4d10221e6be124949b4c4bfc1eb56889055f23dd61e6cb8d1765d834`; checksum-file SHA256 `cdd5fbcef784b1e9180cd103a1875ed80f820a9f1f1f43df49766fa4eae8294c`. A fresh download of the public assets matched the frozen candidate and passed `verify-release.sh` against the pinned fingerprint.

## Release-note draft

Hippocampus 0.16.12 makes research recommendations check what you already have installed before proposing more, lets you name protected files whose lessons arrive as asks instead of edits, and makes the sweep apply limit count knowledge as well as lessons. This patch changes no handoff or ledger format and does not announce the Public launch.
