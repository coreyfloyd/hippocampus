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

## Publication receipt

- Published [v0.16.14](https://github.com/coreyfloyd/hippocampus/releases/tag/v0.16.14) at 2026-12-09T05:23:52Z after the managed signer validated the maintainer's thumbs-up on its exact request.
- Annotated tag peels remotely to approved commit `eee6263a8910f286e4a745e91022ecd49b089433`. Release preparation passed full Linux and macOS CI on its tested, tree-identical head before merge.
- Archive SHA256: `88aecd04ec61c7d6b4c2640f39a8d6fa1616eb4bccc15f2feb00f504c0ff62a9`.
- Checksum-file SHA256: `2be350eab78d23ab71df76c763fb161a46b8d69443f13a189a703106b8484a67`.
- Detached checksum-signature SHA256: `78ace4d7901fc4e4af6bc947757cf2d0524f96739151218673011e57ca8092e3`.
- Exactly six approved assets were published. Fresh public downloads passed the downloaded verifier against pinned fingerprint `09674AFF392661238F4ACBD9F32B3A412CD5EFC5`; all five frozen inputs matched byte-for-byte. The candidate was not rebuilt after approval.
- The persistent installer pin merged after publication and fresh verification. All four fleet nodes installed the signed package for Claude Code and Codex and passed full package and runtime verification; the development laptop received only the package installation.
- The controlled live Codex first-request cache proof remains pending on [hippocampus#395](https://github.com/coreyfloyd/hippocampus/issues/395). Installation does not establish that cache reuse passed.

## Release-note draft

Hippocampus 0.16.14 moves Codex scheduled idle checkpoints to a 20-minute default while keeping Claude Code at 50 minutes. Cache reuse is an aim, not a guarantee. Keep-warm documentation now separates its wake budget from cache lifetime. No profile migration, endpoint change or handoff-format change is required. This patch does not announce the Public launch.
