# Release candidate: 0.16.9

## Scope

Package the ten changes merged since 0.16.8: knowledge-root findability, the package owning what outside pieces used to supply, and session fixes. The session cache rule ([hippocampus#376](https://github.com/coreyfloyd/hippocampus/issues/376) through [PR377](https://github.com/coreyfloyd/hippocampus/pull/377)), a generated master index and output catalog ([hippocampus#379](https://github.com/coreyfloyd/hippocampus/issues/379) through [PR385](https://github.com/coreyfloyd/hippocampus/pull/385)), a local knowledge lookup with a session reminder ([hippocampus#207](https://github.com/coreyfloyd/hippocampus/issues/207) through [PR378](https://github.com/coreyfloyd/hippocampus/pull/378)), a checklist step that refreshes the session cache and operation log ([hippocampus#384](https://github.com/coreyfloyd/hippocampus/issues/384) through [PR390](https://github.com/coreyfloyd/hippocampus/pull/390)), a rules guard installed by set-up ([hippocampus#382](https://github.com/coreyfloyd/hippocampus/issues/382) through [PR387](https://github.com/coreyfloyd/hippocampus/pull/387)), a bounded sweep batch with a re-offer record and apply limit ([hippocampus#383](https://github.com/coreyfloyd/hippocampus/issues/383) through [PR386](https://github.com/coreyfloyd/hippocampus/pull/386)), research that checks a cited decision's scope and adoption rules ([hippocampus#372](https://github.com/coreyfloyd/hippocampus/issues/372) through [PR374](https://github.com/coreyfloyd/hippocampus/pull/374)), automatic regeneration declarations for produced surfaces ([hippocampus#101](https://github.com/coreyfloyd/hippocampus/issues/101) through [PR368](https://github.com/coreyfloyd/hippocampus/pull/368)), deletion of dead session-feature code ([PR362](https://github.com/coreyfloyd/hippocampus/pull/362)), and the maintainer's ticket workflow module ([PR367](https://github.com/coreyfloyd/hippocampus/pull/367), not imported by the package). This preparation changes package version metadata and this release record.

This is a patch release. It does not announce the Public launch milestone; the README rewrite ships with a later release.

## Included

- The package owns the session cache's shape: `wiki/hot.md` is rewritten whole on each refresh, under 500 words, in four sections (Last updated, Key recent facts, Recent changes, Active threads). Set-up creates a missing cache from the package template and never changes an existing one; `wiki-compile` follows the rule and `wiki-audit` reports a cache over 500 words or missing a section.
- `scripts/knowledge_index.py` regenerates the master index's topic lines (link, article count, kept description) and writes the output catalog (`output/catalog.md`, or the profile's `output_catalog_file`) from each report's frontmatter, waiting reports first. Skills that write the wiki or `output/` run it when they finish; set-up offers a commit-time Git hook, chaining any existing hook, for other writes; `wiki-audit` runs it in check mode.
- A new `knowledge-lookup` skill searches only local files: the session cache, then the master index, topic indexes and the pages they name (the output catalog for reports), and only then a fallback search. A hit is cited; a miss names what was searched. Session start and compaction remind each session to use it, and an optional prompt reminder (`Prompt reminder: on` in the knowledge profile, off by default) names it when a prompt looks for something already recorded.
- The checklist gains `checklist.py knowledge-refresh`: when the knowledge root changed during the session and no compile already refreshed them, the agent rewrites the session cache by the rule and appends one operation-log entry. Interactive sessions only.
- Set-up registers a rules guard (`hooks/rules-guard.sh`) on approval: a PreToolUse hook in Claude Code and Codex that refuses an edit to a rules file the composer generated and names its source. Codex trust is written only on the user's explicit yes and re-offered when declined. Uninstall removes it.
- Sweep offers at most `batch_size` items per run (default 50) and applies at most `apply_limit` lessons (default 10). A re-offer record (`judged-items.json`) keeps judged decisions so held-back items are filed or applied later without a new judgment; items that keep failing sort behind items not yet offered; undo clears restored items from the record.
- Research skills check a cited prior user decision's scope and search the user's rules files for tool-adoption rules before recommending, quoting the rule and the branch that applies.
- A routing contract entry can declare that a produced surface regenerates automatically; slim-harness and improve-harness then edit its source without asking about produced surfaces.
- Removed dead session-feature code: the checklist surfaces script and its settings, session-cycling commands and the `cycle_sessions` setting, `handoff.py migrate`, and `handoff.py write` (use `checkpoint`).

## Migration

No data migration. A knowledge root gains the generated master-index block and output catalog the first time a skill or `knowledge_index.py all` runs; hand-written text outside the block is kept and existing topic descriptions are carried in. An existing session cache is not rewritten until the next refresh. The rules guard, the commit-time hook and the prompt reminder are installed only through set-up with approval; re-run set-up to be offered them. Configurations that still set `checklist_surfaces`, `checklist_suite_baselines_dir` or `cycle_sessions` have them ignored; scripts calling `handoff.py write` or `migrate` must use `checkpoint`.

## Compatibility and operational boundaries

Claude Code and Codex use the same skills, helpers and hooks. Handoff and ledger formats are unchanged. The knowledge profile gains optional `output_catalog_file` and `## Knowledge lookup` entries; the sweep configuration gains optional `batch_size` and `apply_limit`. The rules guard sees only file-edit tools; a shell command that writes a composed file is not refused. Nothing runs on a timer.

## Verification and publication state

Each change passed CI on its pull request before merge. The runbook checks were run against the preparation commit in an isolated home; results are in the release-session evidence.

Not yet signed, tagged or published. The release operation records the exact commit, the immutable unsigned asset digests and the maintainer's SIGN before publication.

## Release-note draft

Hippocampus 0.16.9 makes a knowledge root findable. The master index's topic list and a catalog of every report are generated whenever the wiki or `output/` changes, the session cache follows one package rule (four sections, rewritten whole, under 500 words), and the checklist refreshes the cache and operation log when a session changed the knowledge root. A new `knowledge-lookup` skill searches your local files in that order before any web research and names what it searched when it finds nothing.

Set-up can now install a rules guard that refuses hand edits to generated rules files in Claude Code and Codex. Sweep judges a bounded batch per run and remembers its decisions, research checks the scope of a cited decision before relying on it, and dead session-cycling and handoff-write code is removed. This patch changes no handoff or ledger format and does not announce the Public launch.
