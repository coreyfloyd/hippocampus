# Release candidate: 0.18.0

## Scope

Add reusable installation and repository instruction composition, and package the memory-layer follow-ups merged since 0.17.0 through [PR504](https://github.com/coreyfloyd/hippocampus/pull/504), plus the scheduled-pass, sweep-destination and knowledge-routing fixes merged through [PR510](https://github.com/coreyfloyd/hippocampus/pull/510), [PR512](https://github.com/coreyfloyd/hippocampus/pull/512) and [PR513](https://github.com/coreyfloyd/hippocampus/pull/513), and the durable checkpoint cadence report from [PR514](https://github.com/coreyfloyd/hippocampus/pull/514). This release does not announce the Public launch milestone.

## Included

- Sweep reports are concise derived Markdown. Act and undo preserve full recovery state in separate JSON sweep journals; watch-only and retention write only their report.

- Configured installation composition: explicit source selections and Claude Code/Codex targets, user-text preservation, legacy ownership checks, source-artifact publication and transactional rollback. Installation paths, source choices and reporting integration belong to the caller. See [the composition contract](docs/installation-composition.md).
- Repository project instruction composition: generate the project section from CLAUDE.md, preserve the committed rules block and following text, refuse incomplete markers and oversized output, and support a read-only drift check.
- Memory follow-ups: retirement requires a rules destination or a file containing the lesson; the default rules source is a lesson destination; retirement ordering uses content and written time; disabled memory remains available for lookup; memory filename titles are bounded. These changes shipped together through PR504.
- Producer attribution is populated and checked on session items; an explicit Codex harness selection outranks inherited Claude variables; lessons are committed at delivery rather than on gated branches. These changes also shipped through PR504.
- Scheduled durable passes: a skill load inside a scheduled pass no longer counts as new session activity, so an idle session is not made eligible for another pass by its own pass. Real prompts and manual checkpoint commands still count ([PR510](https://github.com/coreyfloyd/hippocampus/pull/510)).
- Sweep ticket destinations: a new read-only `resolve-destination` step resolves the repository for an offered item that needs a new ticket after an empty open-ticket search, or reports the uncertainty for an ask, instead of emitting a destination the ticket writer refuses ([PR512](https://github.com/coreyfloyd/hippocampus/pull/512)).
- Knowledge capture with malformed lesson routing: wrap now captures knowledge as sweep already did; lessons stay carried with their error reported, and lesson application, delivery and slim keep strict authorization ([PR513](https://github.com/coreyfloyd/hippocampus/pull/513)).
- A report of the observed durable checkpoint cadence, [docs/reports/durable-checkpoint-cadence.md](docs/reports/durable-checkpoint-cadence.md) ([PR514](https://github.com/coreyfloyd/hippocampus/pull/514)).

## Migration

Existing installation and profile formats are unchanged. Sweep completion and undo now refuse old embedded-Markdown state: preserve artifacts and finish pending old runs with the matching previous package and valid results before the new writer uses that store. Never discard a reservation or intents to unblock upgrade. For old completed-run undo, configure the old package with the original report location. See [previous-format recovery](docs/sweep.md#previous-format-recovery). No compatibility reader, aliases, automatic conversion or concurrent mixed-version writers are supported. Installers opting into the new composition modules must supply their own configuration. Existing rules-composer entry points remain available.

## Compatibility and operational boundaries

Claude Code and Codex use the same composition implementation. The new modules do not select a user's source layout or connect to a runtime store. Publication reporting is a caller callback outside the file transaction. The generic publisher reads only explicitly selected source files. `INTERFACE.md` documents the new sweep `resolve-destination` step, the shared wrap and sweep handling of malformed lesson routing, and the scheduled-pass activity boundary.

## Verification and publication state

Each included change passed full Linux and macOS pull-request CI before merge, and main CI passed at the merge of PR514. Release preparation runs the runbook candidate checks and the documentation sweep against the candidate commit, plus full pull-request CI on this preparation change. No release signature or publication is claimed here. The exact immutable unsigned candidate is frozen after this change merges; signing requires approval of that exact candidate through the managed signer.

## Release-note draft

Hippocampus 0.18.0 adds reusable instruction composition for installers: compose configured Claude Code and Codex targets, preserve user text, publish source artifacts and roll back file changes together. A separate command generates repository project instructions while preserving committed rules. Source choices, paths and runtime reporting remain with the caller. The release also includes memory retirement, lesson delivery, session producer attribution and explicit harness-selection fixes; scheduled durable passes no longer wake idle sessions through their own skill loads; sweep resolves the repository for new tickets; and wrap captures knowledge when lesson routing is malformed. Existing installations and profiles need no migration. This release does not announce the Public launch.
