---
name: dev-research
description: "Quick developer research for implementation or bug diagnosis, with targeted sources, competing explanations, and inline recommendations. Use to research a bug, API behavior, or implementation approach."
---

# Dev Research

Fast, inline research for implementation questions and bug diagnosis. No new notebooks, no knowledge-store writes, no artifact generation — targeted source scraping, synthesis, and solution proposals delivered in the conversation.

## Search plan

Before any search, follow [the search-plan procedure](../research-sources/references/search-plan.md).
Write the question and angles, including vendor plugin catalogs, the user's past
decisions, what is already installed, and user complaints; then search every
angle and record coverage or an explicit limitation.

Do not dispatch a reviewer for this inline research path.

Before external research, run `knowledge-lookup` for the question's named references, or reuse its result when this task already ran it for the same question. A hit is cited local evidence, not current verification; a miss or access error does not stop this skill, which owns the external research that follows. This skill remains an inline response.

For a supplied recording, conference talk, or video demonstration relevant to the diagnosis, invoke `transcribe` to obtain source text before continuing.

Web search uses the runtime's built-in `WebSearch` tool; pass `allowed_domains` to restrict a search to specific sites. Page extraction uses Defuddle's hosted endpoint, a runtime-detected optional integration — `curl https://defuddle.md/<url>` returns Markdown with YAML frontmatter and requires no install or API key. When a source is blocked for either, use native web tools and say so in the report; do not silently reduce source coverage.

## When NOT to Use

- Deep research requiring persistent notebooks and a durable artifact → `research-topic`
- Non-development questions → `quick-research`
- Questions answerable from model knowledge alone (no sources needed)

## Phase 1 — Scope

Ask these questions upfront in a single message. Don't proceed until you have enough to run targeted searches.

1. **Ask for sources first.** "What sites, docs, or repos should I check? Any specific URLs?" User-provided sources are highest signal and are scraped first.

2. **Gather diagnostic context**:
   - The exact error message or stack trace (for bugs)
   - The version of the library/framework/language
   - What has already been tried or ruled out
   - Which library or repo is involved (for GitHub issue searches)

3. **Check local knowledge.** Run `knowledge-lookup` as described above, or reuse its result; report a hit with its files and dates before external research.

4. **Check NotebookLM for existing notebooks when the CLI is installed.** Run `notebooklm list --json` and scan for topic matches. If one exists, query it:
   ```
   notebooklm use <notebook_id>
   notebooklm ask "<research question>"
   ```
   If the notebook already contains a good answer, surface it before running web research. Do not create a notebook for this inline workflow.

## Phase 2 — Web Research

Run searches in parallel where possible.

1. **Extract user-provided sources.** Run `curl https://defuddle.md/<url>` on each URL the user provided. These take priority over anything else you find.

2. **Search GitHub Issues on the relevant repo.** Known bugs and workarounds usually live in the maintainers' issue tracker:
   ```
   WebSearch "<error or symptom> <owner>/<repo>" with allowed_domains: ["github.com"]
   ```
   Or if the repo is known: `gh search issues --repo <owner>/<repo> "<symptom>" --state all --limit 10`

3. **Run targeted dev searches** with 2-3 different angles:
   - Stack Overflow: `"<exact error message>" site:stackoverflow.com`
   - Official docs: `<library> <feature> site:<docs domain>`
   - Blog/implementation posts: `<library> <feature> implementation`

   Use the exact error message text when available; it is far more targeted than a paraphrase.

4. **Check changelog/release notes if version-related.** If the bug may be a regression or fixed in a newer version, scrape the library's CHANGELOG or releases page.

## Phase 3 — Inline Synthesis

Before synthesis, apply [source currency](../research-sources/references/source-currency.md). Tie findings to the relevant versions, preserve applicable older evidence, and replace superseded claims or state the unresolved gap in the inline answer. Before recommending, check [the recommendation's grounds](../research-sources/references/recommendation-grounds.md): quote any prior user decision cited as a reason with its source and check its scope, and cite the user's rule for adopting external tools before any port, install or build recommendation.

Deliver everything inline, structured as:

### Agreement, Disagreement and Gaps

- **Agreement**: where sources agree, and how many
- **Disagreement**: where sources conflict — state every position with its source, marked evidence (a reproduction, a maintainer statement, a changelog) or opinion
- **Gaps**: what the sources don't cover and where to look next

### Diagnoses & Solutions

Present multiple distinct diagnoses with solution proposals unless the sources clearly establish a single root cause. For each:
- **Diagnosis**: what's causing the problem
- **Solution**: concrete fix or workaround
- **Confidence**: high / medium / low, based on source quality and agreement
- **Source**: which URL(s) support this
- **Direction**: the side taken on any disagreement above and why, or none applies

If a single fix is obvious and all sources agree, one entry is fine — don't manufacture false uncertainty.

### Source URLs

List every source scraped with a one-line description of what it contributed. Preserve every URL even if it was not quoted directly.

## Key Principles

- **Error text beats description.** Search with the verbatim error message; paraphrasing misses exact matches.
- **GitHub Issues first for library bugs.**
- **Multiple proposals over false certainty.**
- **No new notebook or knowledge-store output.** This skill produces a conversation response only. If the user or a caller asks to persist the findings to a file, write it where they name and end it with the `## Wiki candidates` section defined in [wiki candidates](../absorb/references/wiki-candidates.md) when its public sources carry reusable knowledge; report the candidates at completion as a proposed distribution. Reading an existing NotebookLM notebook is optional input lookup, not a new notebook or artifact workflow.
