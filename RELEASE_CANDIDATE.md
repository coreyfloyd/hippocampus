# Release candidate: 0.16.14

## Scope

Package the investigated Codex idle timing correction in [hippocampus#429](https://github.com/coreyfloyd/hippocampus/issues/429), merged through [PR430](https://github.com/coreyfloyd/hippocampus/pull/430). Preparation is tracked by [hippocampus#431](https://github.com/coreyfloyd/hippocampus/issues/431).

This is a patch release. It does not announce the Public launch milestone.

## Included

- The default idle threshold for scheduled Codex durable passes is 20 minutes, leaving margin for a healthy five-minute scheduler tick. Claude Code remains at 50 minutes; explicit idle-threshold overrides still work.
- The helper, contract, glossary and checkpoint instructions describe cache reuse as an aim rather than a guarantee. Retention, prefix matching and scheduler delays can still make a first request cold.
- Keep-warm documentation distinguishes its two-wake budget from cache retention. The explicit activation policy, 55/110-minute wake schedule and two-hour deadline are unchanged; that schedule does not promise warm Codex requests or three hours of cached context.
- The inclusive-threshold test now uses a test-controlled flag value rather than pinning deployed defaults.

## Migration

No profile or data migration. Existing explicit threshold overrides retain their values.

## Compatibility and operational boundaries

Claude Code and Codex share the updated helper and instructions. Handoff and ledger formats are unchanged. Codex sessions may receive an idle pass earlier; the four-hour active trigger, exclusion rules and one-pass-per-quiet-period behavior are unchanged. No provider endpoint or cache-retention option is changed.

## Verification and publication state

The fix passed full Linux and macOS CI before merge. Targeted durable-pass and keep-warm tests passed (126 passed, five skipped), as did repository quick checks and documentation links. Release preparation uses targeted local checks plus full pull-request CI. Publication requires approval of the exact immutable candidate through the managed signer.

The remaining live proof on [hippocampus#395](https://github.com/coreyfloyd/hippocampus/issues/395) will use several scheduled idle-pass first requests with fixed model, effort, client version and endpoint after installation. A warm second request is not evidence that the first request was warm. This record does not claim that proof passed.

## Release-note draft

Hippocampus 0.16.14 moves Codex scheduled idle checkpoints to a 20-minute default while keeping Claude Code at 50 minutes. Cache reuse is an aim, not a guarantee. Keep-warm documentation now separates its wake budget from cache lifetime. No profile migration, endpoint change or handoff-format change is required. This patch does not announce the Public launch.
