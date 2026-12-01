# Release candidate: 0.16.6

## Scope

Shared source-currency assessment ([hippocampus#335](https://github.com/coreyfloyd/hippocampus/issues/335), [PR336](https://github.com/coreyfloyd/hippocampus/pull/336)). Also includes the already-merged meeting-capture wording that preserves a speaker's own list or framing verbatim. This patch does not announce the Public launch milestone.

## Included

- All six research skills use one procedure before synthesis to assess dates, versions and supersession at the claim level. A newer date does not by itself displace older evidence. Replaced claims retain their original and replacement provenance; still-applicable older evidence remains usable.
- An insufficient current evidence set prompts targeted evidence improvement or an explicit unresolved gap. Research retains its existing report or inline format and approval, absorption and retention boundaries.
- Meeting capture writes the speaker's own spoken list or framing verbatim rather than replacing it with the capturing agent's synthesis.

## Migration and compatibility

No profile, data or handoff migration. Claude Code and Codex consume the same research procedure. Inline skills remain inline; durable skills retain their existing artifact contracts. No new research service, registry or automatic filing is introduced.

## Verification and publication state

Published [v0.16.6](https://github.com/coreyfloyd/hippocampus/releases/tag/v0.16.6) at 2026-12-01 19:37:54Z after the maintainer’s exact SIGN. The annotated tag resolves to `65ea12818d5a8dc3503fe5ee2c21ab810091fae0` (PR337). The frozen archive was not rebuilt after approval.

- Archive SHA256: `1b22540f2681b98279cf35179a686518680314d5a02ddbff35c729dad36f8974`.
- Checksum-file SHA256: `f29628464ab06df7c67cb921c107e7f72e4d1d5ec4b5389ace27f3d9d81c00c7`.
- Six published assets: `hippocampus-0.16.6.tar.gz`, `hippocampus-0.16.6.tar.gz.sha256`, `hippocampus-0.16.6.tar.gz.asc`, `hippocampus-release.asc`, `install-release.sh`, `verify-release.sh`. The signature signs the checksum file.

The managed signing operation verified the exact public inventory and frozen digests, then the pinned signature and checksum. Its first verification download received HTTP500; the supported retry verified the existing release without replacing assets or tags. Three reachable deployment machines installed the signature-verified release, updated both Claude Code and Codex registration to0.16.6 and passed `install.sh --verify-runtime`. A fourth machine is unavailable and remains pending catch-up; it does not hold publication.

All17 standalone runbook commands passed, including five Swift transcript tests. Exact release-preparation CI passed on macOS and Ubuntu (run46605549571); source-procedure CI also passed on both platforms (run46601312744). The separate local full pytest run was stopped after exact-head CI succeeded; it is not claimed as a completed local full-suite run. Documentation-link checks passed. (validated: CI results, release metadata, frozen digest comparison, signing-operation verification and three installer exit0 receipts)

## Release-note draft

Hippocampus 0.16.6 checks whether research evidence still applies before synthesis. All research skills distinguish claims replaced by newer evidence from useful older material, preserve the source and replacement links, and seek better evidence or state what remains unresolved. A newer publication date alone does not override a source.

Meeting capture also preserves the speaker's own spoken list or framing verbatim. Claude Code and Codex share these instructions. This patch changes no profile, handoff or approval format and does not announce the Public launch.
