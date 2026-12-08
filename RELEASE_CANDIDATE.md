# Release candidate: 0.16.13

## Scope

Package the changes merged since 0.16.12: recommendation value before verdict ([PR416](https://github.com/coreyfloyd/hippocampus/pull/416)), the read-only wiki structure check ([PR417](https://github.com/coreyfloyd/hippocampus/pull/417)), provider-specific durable-pass idle windows ([PR420](https://github.com/coreyfloyd/hippocampus/pull/420)), and research search plans with a separate adversarial reviewer ([PR424](https://github.com/coreyfloyd/hippocampus/pull/424)). Release preparation is tracked by [hippocampus#425](https://github.com/coreyfloyd/hippocampus/issues/425).

This is a patch release. It does not announce the Public launch milestone.

## Included

- Research recommendations state what a tool would give the user before weighing its costs, overlap and verdict. Reused verdicts are checked against the current question.
- `wiki-audit` starts with `scripts/wiki_check.py`, a read-only JSON check for links, names, orphans, index completeness, session cache size and frontmatter. The audit judges findings against local policy; repairs remain a separate step. A scan with no wiki articles fails.
- Scheduled durable passes use a 40-minute idle window for Codex and 50 minutes for Claude Code. Explicit idle-window overrides remain supported. The four-hour active-pass interval is unchanged.
- Quick, developer, feature, feedback and deep research write a search plan before searching. The angles include vendor plugin catalogs, past decisions, installed capabilities and user complaints, with coverage records or explicit limitations.
- Deep, feature and feedback research use one separate adversarial reviewer to challenge question fit, relevance to the user's work, search coverage, past-decision scope and decisive claims. Reports retain findings and resulting changes. Deep research replaces its NotebookLM-only claim check; quick and developer research have no separate reviewer.

## Migration

No data migration or profile changes are required.

## Compatibility and operational boundaries

Claude Code and Codex receive the same shared research instructions and wiki checker. Handoff and ledger formats are unchanged. The provider-specific idle default changes Codex scheduling timing; it does not guarantee a cache hit for every session. Adversarial review requires a separate agent for the three research paths that use it.

## Verification and publication state

Full Linux and macOS pull-request CI passed on the preparation head, whose tree matches release commit `377f4d4d99971ab6fa4480b325427ea188358f2d`. Targeted local tests, release integrity checks and the documentation sweep passed. The preparation PR merged before its queued CI completed; signing was held until both platforms passed, and that timing is recorded on [PR426](https://github.com/coreyfloyd/hippocampus/pull/426).

The managed signer validated the maintainer's approving reaction to the immutable request and published [v0.16.13](https://github.com/coreyfloyd/hippocampus/releases/tag/v0.16.13) at 2026-12-08T22:05:24Z. The annotated tag resolves to `377f4d4d99971ab6fa4480b325427ea188358f2d`. All six assets were downloaded afresh and verified against the approved hashes and pinned signing fingerprint. Archive SHA256: `0ddf2c5a82ece648d5a9c9a554f2df5e8e135629e5a358363f68375fb27bbd93`; checksum-file SHA256: `051190d07334b2c86e6fbcad89a30af5ad408f6b5febe9105993ff971b8435e8`.

The signed release is installed for both clients on all four maintainer nodes. Signed-download verification, both client registration helpers, full package verification and runtime verification passed on each. The persistent installer pin was merged after publication and public-asset verification. The separate live Codex warm-cache idle proof remains tracked by [hippocampus#395](https://github.com/coreyfloyd/hippocampus/issues/395).

## Release-note draft

Hippocampus 0.16.13 adds a read-only wiki structure check, research search plans and one separate adversarial reviewer for deep, feature and feedback research. Recommendations explain a tool's value before giving a verdict. Codex durable passes now use a 40-minute idle window; Claude Code keeps 50 minutes. No profile migration or handoff-format change is required. This patch does not announce the Public launch.
