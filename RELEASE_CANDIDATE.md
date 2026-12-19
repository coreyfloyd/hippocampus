# Release candidate: 0.19.1

## Scope

Package the durable report publication fix merged since 0.19.0 in [PR561](https://github.com/coreyfloyd/hippocampus/pull/561), with its documentation and tests. This release does not announce the Public launch milestone.

## Included

- Durable checkpoints load the optional `scheduled_report.command` binding from the selected user profile for Claude Code and Codex. Repository profiles cannot supply or override it; an explicit `--scheduled-report COMMAND` takes precedence ([issue559](https://github.com/coreyfloyd/hippocampus/issues/559), [PR561](https://github.com/coreyfloyd/hippocampus/pull/561)).
- Publication reports `saved` with a destination receipt, `failed` for malformed configuration or adapter failure, or `not_configured` when neither a profile binding nor a CLI command is supplied. Local reports, filing receipts and continuation remain available when publication fails; reporting is attempted even after filing failures.
- Setup accepts the optional report binding, preserves it when omitted and removes it when explicitly set to null. The profile example, interface, skill instructions and checkpoint process map document the binding, precedence and read-only deployment checks ([profile example](docs/examples/profile.md), [interface](INTERFACE.md), [checkpoint map](docs/architecture/mechanisms/checkpoint.html)).
- The [lesson-identity retrospective](docs/reports/2026-12-19-165-retrospective-investigation.md) records the investigation of [issue165](https://github.com/coreyfloyd/hippocampus/issues/165); it is documentation, not a new implementation fix ([PR560](https://github.com/coreyfloyd/hippocampus/pull/560)).

## Migration

Existing profiles need no migration. To configure durable publication, add the optional `scheduled_report` command binding to the user profile. The explicit CLI command remains available and takes precedence. Without either command, local-only success remains valid.

## Compatibility and operational boundaries

Claude Code and Codex share the binding and report protocol. Ordinary checkpoints do not publish. Enrollment remains separate and explicit; a backend refusal fails publication without enrolling a session. This metadata preparation does not change profiles, scheduler jobs or live installations.

## Verification and publication state

Metadata preparation is in progress. Targeted release checks and full pull-request CI are required; no green CI, release signature, publication or deployment is claimed here. The exact immutable unsigned candidate must be built and frozen after the metadata pull request merges. Signing requires fresh approval for that exact 0.19.1 candidate through the normal signing operation; approval for 0.19.0 does not authorize 0.19.1.

## Release-note draft

Hippocampus 0.19.1 lets durable checkpoints in Claude Code and Codex publish through the optional `scheduled_report.command` in the selected user profile. An explicit `--scheduled-report COMMAND` takes precedence; repository profiles cannot bind it. Reports distinguish saved publication with a receipt, failed publication (including malformed configuration), and publication that is not configured, while retaining local reports, filing receipts and continuation after failures. Setup and documentation cover the optional binding and read-only deployment checks. Existing profiles need no migration, ordinary checkpoints do not publish, and session enrollment remains explicit. The package also includes a lesson-identity investigation report, with no new implementation fix from that investigation. This release does not announce the Public launch.
