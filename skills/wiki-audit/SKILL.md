---
name: wiki-audit
description: Read-only structural audit of a configured Karpathy-wiki knowledge base. Use when asked to audit the wiki or knowledge base; it checks atomicity, missing pages, hub coherence, structural health, source coverage, tensions, and gaps without resolving them.
---

# Wiki Audit

Run `python3` with `../../scripts/validate_profile.py` (resolved relative to this skill), `~/.config/hippocampus/profile.md`, and `--require-wiki`; read the [public Karpathy-wiki contract](../../contracts/karpathy-wiki.md) before auditing. If the profile is missing or invalid, stop and use `hippocampus-set-up`; do not audit another root or choose a fallback report path. If the validator refuses with `--require-wiki` because the wiki is not configured, stop and relay its message verbatim — hippocampus-set-up enables it; this is not a judgment to make by reading the profile yourself. Run only against the configured `knowledge_root`, applying any free-form local policy body only within that root. Write only its ranked report in canonical `output/`; leave the audited knowledge base and workflow records unchanged.

## When to use

- "audit the wiki", "audit the knowledge base", or "atomicity check"
- After a substantial compile pass
- Before a proposed taxonomy change

The audit is opt-in; it never runs merely because a wiki changed.

## Invariants

- **Read-only:** do not change articles, sources, frontmatter, indexes, or logs.
- **Surface, do not resolve:** findings become proposals; the audit does not split, merge, rename, or create pages.
- **Configured scope:** never inspect or report on content outside the configured knowledge root.
- **Local taxonomy:** apply an explicit local policy if one exists. Otherwise report navigation concerns without prescribing folder names or placement rules.
- **More links, not fewer:** graph health is the primary structural signal; length is secondary.

## Procedure

### 1. Structure check

Run `python3 ../../scripts/wiki_check.py` (resolved relative to this skill). It reads the configured knowledge root, writes nothing and prints a JSON report: links (`missing` with a `near_miss` hint, `stale_path`, `ambiguous`, `outside_root`), names, orphans, index completeness (`not_in_index` carries `reachable_via` when a hub the index links reaches the article), the session cache against its cap, and missing or unparseable frontmatter. Exit 1 with `scanned zero wiki articles` is a failed audit: report it and stop. Judge each finding against the wiki's local policy (a missing link may be an allowed forward link; whether `reachable_via` satisfies the index is local policy) and use the report's counts in the scope and structural sections.

### 2. Scope

Read the configured session cache and recent operation history. State the article count and the directories in scope before starting.

### 3. Missing-page lint

Apply the local mode and coverage policy first. Unless it overrides the threshold, find terms mentioned in at least three distinct articles that lack a page. Normalize existing page names, ignore links and code, and distinguish:

- **Wikilink-only candidate:** a stable referent with congruent mentions; backlinks can implicitly define it.
- **Stub candidate:** a stable referent that needs brief disambiguation.
- **Full-page candidate:** conflicting or synthesis-heavy mentions.
- **Verification needed:** an ambiguous phrase or a likely false positive.

Do not create any candidate page.

### 4. Collision and hub checks

Use local collision/hub thresholds when supplied; defaults are three distinct source articles for section fan-in and five inbound links for hub checks. Inspect sections meeting that fan-in threshold. A coherent section with that level of fan-in is a split candidate. For pages meeting the hub threshold, sample inbound contexts and report whether they cohere with the page's stated domain. A long page alone is not a split signal; length matters only when it combines with high, section-targeted fan-in.

### 5. Structural health

Report, besides the judged structure-check findings:

- topic folders with a single ordinary article;
- raw-file wikilinks;
- articles over 200 lines without `length_justified:`;
- compiled articles missing the fields local policy requires;
- bare mentions of existing pages that should be inline wikilinks;
- unannotated trailing link-dump sections;
- session cache (`hot_file`) missing one of the contract's four sections;
- a stale master index block or output catalog: run `python3 ../../scripts/knowledge_index.py all --check` (resolved relative to this skill), which writes nothing, and report each file it names `stale`.

For the session-cache check, apply the contract's session cache rule: report the structure check's word count against its cap and name any missing section among `Last updated`, `Key recent facts`, `Recent changes` and `Active threads`. The audit surfaces the problem; it does not rewrite the cache, which is the next compile's or wrap's job.

Respect local policy for folder taxonomy, entity placement, naming, and atomicity calibration. If none exists, classify these as observations rather than compliance failures.

### 6. Sources, tensions, and gaps

For `raw/research/` and `raw/archive/`, report sources not referenced from wiki `sources:` metadata, excluding derived material and bookmarks. Sample within-folder clusters and hub neighbors for direct contradictions, scope tensions, and term drift. Aggregate existing `## Tensions` and `## Gaps` sections, then identify dependency, source-implied, and structural gaps.

Apply local source-library locations and coverage expectations, including retained meeting transcripts. Document sampling coverage. Do not claim the semantic checks are exhaustive unless every applicable article was evaluated.

### 7. Report

Write `output/YYYY-MM-DD-wiki-audit.md` with:

1. scope and summary counts;
2. missing-page, collision, and hub findings;
3. structural and source-coverage findings;
4. tension and gap findings, including sampling coverage;
5. Must / Should / Can priorities and proposed follow-up actions.

Propose an entry for the configured operation log and route actionable wiki-maintenance findings to `wiki_followup_destination`; do not write either. State every proposed file move, split, or taxonomy change for approval. Record no decision directly because the audit is read-only.

## Does not do

- Modify a knowledge base or its operational records
- Create, move, split, merge, or rename pages
- Resolve tensions or gaps
- Invent taxonomy, folder names, or entity-placement conventions
- Auto-commit audit output
