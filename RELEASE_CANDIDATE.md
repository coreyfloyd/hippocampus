# Release candidate: 0.18.0

## Scope

Add reusable installation and repository instruction composition, and package the memory-layer follow-ups merged since 0.17.0 through [PR504](https://github.com/coreyfloyd/hippocampus/pull/504). This release does not announce the Public launch milestone.

## Included

- Configured installation composition: explicit source selections and Claude Code/Codex targets, user-text preservation, legacy ownership checks, source-artifact publication and transactional rollback. Installation paths, source choices and reporting integration belong to the caller. See [the composition contract](docs/installation-composition.md).
- Repository project instruction composition: generate the project section from CLAUDE.md, preserve the committed rules block and following text, refuse incomplete markers and oversized output, and support a read-only drift check.
- Memory follow-ups: retirement requires a rules destination or a file containing the lesson; the default rules source is a lesson destination; retirement ordering uses content and written time; disabled memory remains available for lookup; memory filename titles are bounded. These changes shipped together through PR504.
- Producer attribution is populated and checked on session items; an explicit Codex harness selection outranks inherited Claude variables; lessons are committed at delivery rather than on gated branches. These changes also shipped through PR504.

## Migration

Existing installations and profile formats need no migration. Installers opting into the new composition modules must supply their own configuration. Existing rules-composer entry points remain available.

## Compatibility and operational boundaries

Claude Code and Codex use the same composition implementation. The new modules do not select a user's source layout or connect to a runtime store. Publication reporting is a caller callback outside the file transaction. The generic publisher reads only explicitly selected source files.

## Verification and publication state

Candidate preparation is in progress. The new behavior is covered by controlled-input tests for ownership, source validation, artifact publication, reporting failure and repository block preservation, plus the existing composer and installer checks. Full pull-request CI and the release runbook's candidate checks are required before publication. No release signature or publication is claimed here. The exact immutable unsigned candidate will be frozen after merge; signing requires the exact SIGN approval in the candidate approval thread.

## Release-note draft

Hippocampus 0.18.0 adds reusable instruction composition for installers: compose configured Claude Code and Codex targets, preserve user text, publish source artifacts and roll back file changes together. A separate command generates repository project instructions while preserving committed rules. Source choices, paths and runtime reporting remain with the caller. The release also includes memory retirement, lesson delivery, session producer attribution and explicit harness-selection fixes. Existing installations and profiles need no migration. This release does not announce the Public launch.
