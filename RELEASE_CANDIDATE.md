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

The included changes passed their pull-request CI before merge. Release preparation runs targeted local checks and the full pull-request CI suite against the preparation commit. Final results and frozen candidate digests are retained in the release-session evidence. Publication and fleet installation require the maintainer's approval of the exact immutable candidate through the managed signer. No signing approval is implied by this record.

## Release-note draft

Hippocampus 0.16.13 adds a read-only wiki structure check, research search plans and one separate adversarial reviewer for deep, feature and feedback research. Recommendations explain a tool's value before giving a verdict. Codex durable passes now use a 40-minute idle window; Claude Code keeps 50 minutes. No profile migration or handoff-format change is required. This patch does not announce the Public launch.
