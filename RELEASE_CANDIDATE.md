# Release candidate: 0.16.8

## Scope

Package the nine changes merged since 0.16.7: a research report format that compares its sources and lays out direction forks ([hippocampus#346](https://github.com/coreyfloyd/hippocampus/issues/346) through [PR347](https://github.com/coreyfloyd/hippocampus/pull/347), [hippocampus#348](https://github.com/coreyfloyd/hippocampus/issues/348) through [PR349](https://github.com/coreyfloyd/hippocampus/pull/349)), a slimmer improve-harness skill ([hippocampus#309](https://github.com/coreyfloyd/hippocampus/issues/309) through [PR345](https://github.com/coreyfloyd/hippocampus/pull/345)), and six fixes to session and slim mechanics ([hippocampus#350](https://github.com/coreyfloyd/hippocampus/issues/350) through [PR352](https://github.com/coreyfloyd/hippocampus/pull/352), [hippocampus#351](https://github.com/coreyfloyd/hippocampus/issues/351) through [PR353](https://github.com/coreyfloyd/hippocampus/pull/353), [hippocampus#354](https://github.com/coreyfloyd/hippocampus/issues/354) through [PR355](https://github.com/coreyfloyd/hippocampus/pull/355), [hippocampus#163](https://github.com/coreyfloyd/hippocampus/issues/163) through [PR356](https://github.com/coreyfloyd/hippocampus/pull/356), [hippocampus#357](https://github.com/coreyfloyd/hippocampus/issues/357) through [PR358](https://github.com/coreyfloyd/hippocampus/pull/358), [hippocampus#359](https://github.com/coreyfloyd/hippocampus/issues/359) through [PR360](https://github.com/coreyfloyd/hippocampus/pull/360)). This preparation changes package version metadata, this release record and two README sentences.

This is a patch release. It does not announce the Public launch milestone.

## Included

- Research reports gain an Agreement, Disagreement and Gaps section before How to Absorb: where the sources agree, each question they split on with every source's position marked evidence or opinion, and what no source answered. The old Evidence Gaps section becomes its Gaps part. Every absorption item names the side it takes in a Direction row; the side not taken stays inline as a rejected direction.
- When a disagreement changes which absorption items are worth doing, How to Absorb opens with Direction forks: each path's stance, its sources, the items it brings and drops, and a recommended path. Choosing a path approves its items and discards the others.
- A wiki addition on a question where the reader holds a side carries that stance; `wiki-compile` records it in an optional `## Position` section, attributed to the reader and dated, beside the other side's sources.
- The absorb helper gains `check-research`, which lists missing or out-of-order sections, items without a Direction row, and misplaced or incomplete forks. Absorb sends findings on an unapproved plan back to its producer; a plan approved before a rule existed runs as approved, with the findings reported.
- The improve-harness skill moves five situational sections (memory policy, produced surfaces, size and duplicate passes, auto-apply, unattended output) into reference files, bringing its body under the 20,000-byte limit. Behaviour is unchanged.
- The shared atomic writer keeps the replaced file's mode, so slim edits, extraction, revert and publish rollback no longer turn a `0644` instruction file into `0600`.
- `slim ask-delivered` accepts only a nonempty JSON object or token string as a command-only receipt; `null`, `false`, numbers, empty text and `{}` are refused and the ask stays undelivered.
- Pickup names Claude Code project folders the way Claude Code does (every character that is not a letter or digit becomes `-`), so `pickup --prune` no longer archives a live handoff from a working directory containing `_` or a space.
- `pickup --prune` never archives a handoff that still holds open loops or uncommitted files; it stays in the live store for the sweep.
- `deliver-lessons` writes the delivered mark only after the pull-request command prints its reference, so a failed command no longer leaves a lesson reported as saved and pushed.
- The ledger hook credits a HEAD move to a session only when that session's command made a commit, so a shared checkout or a move between linked worktrees no longer blocks another session's stop with `HANDOFF STALE`.

## Migration

None required. Research reports written before this release lack the new section and Direction rows; `check-research` lists what they lack, and absorb still runs a plan approved before the rule existed. Wiki pages gain `## Position` only when an approved row carries a stance.

## Compatibility and operational boundaries

Claude Code and Codex use the same skills, helper and hooks. Handoff, ledger and profile formats are unchanged. The research artifact contract adds one required section and one per-item row; the wiki contract adds one optional section. Prune now keeps more handoffs than before (those with open items); nothing it kept before is archived now.

## Verification and publication state

Each change passed CI on its pull request before merge. The runbook checks were run against the preparation commit in an isolated home; results are in the release-session evidence.

Signed after the maintainer's SIGN on 2026-12-05 and published at 17:52:28Z as [v0.16.8](https://github.com/coreyfloyd/hippocampus/releases/tag/v0.16.8): annotated tag at commit `2f6093f412eedeaea67d0743d27491c07fbb30ac`, six assets (the archive, its checksum and detached signature, the public key, `install-release.sh` and `verify-release.sh`). Archive SHA256 `a784a8f95c320aad852d536b38edbb97a6591c9fe49623ad27f470444827211b`; checksum-file SHA256 `7315c10ef759f6574025f1f2acb44c2ce707a8f8ff041adefb2553c04be35139`. A fresh download of the public assets matched the frozen candidate and passed `verify-release.sh` against the pinned fingerprint.

## Release-note draft

Hippocampus 0.16.8 makes research reports compare their sources. A new Agreement, Disagreement and Gaps section, before How to Absorb, shows where sources agree, where they split and on what basis, and what none of them answered. Each proposed outcome names the side it takes. When a disagreement changes which outcomes are worth doing, the report lays out each direction with its outcomes and a recommendation, and the side you choose is recorded, attributed to you, in the wiki page it updates. `absorb`'s helper gains `check-research` to list what a report lacks.

This patch also fixes session and slim mechanics: pickup prune no longer archives live handoffs or handoffs with open items, lesson delivery no longer reports a lesson pushed before its pull request opens, the ledger no longer credits another session's commit, the atomic writer keeps file modes, and slim refuses empty receipts. Claude Code and Codex share these changes. This patch changes no handoff, ledger or profile format and does not announce the Public launch.
