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

Source procedure checks and isolated installation checks passed before PR336 merged. Release-candidate verification is in progress. The standalone runbook checks, including the Swift transcript tests, passed; the selected system Python lacked pytest, so that suite is running through an isolated uv environment. No claim is made that pending CI or pytest passed. This candidate is unsigned and untagged. Exact commit, asset digests, SIGN and publication receipt are recorded by the release operation; a changed candidate requires a new approval.

## Release-note draft

Hippocampus 0.16.6 checks whether research evidence still applies before synthesis. All research skills distinguish claims replaced by newer evidence from useful older material, preserve the source and replacement links, and seek better evidence or state what remains unresolved. A newer publication date alone does not override a source.

Meeting capture also preserves the speaker's own spoken list or framing verbatim. Claude Code and Codex share these instructions. This patch changes no profile, handoff or approval format and does not announce the Public launch.
