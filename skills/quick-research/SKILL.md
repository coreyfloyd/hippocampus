---
name: quick-research
description: "Fast inline research on non-development topics—products, places, current events, decisions, health, finance, or travel—with cited findings in conversation. Use for general lookups; no persisted-workspace or artifact workflow."
---

# Quick Research

Inline research for non-dev questions: run the knowledge lookup first, then Reddit plus domain-appropriate authoritative sources, and synthesize in the conversation. No notebooks, no files written.

## Search plan

Before any search, follow [the search-plan procedure](../research-sources/references/search-plan.md).
Write the question and angles, including vendor plugin catalogs, the user's past
decisions, what is already installed, and user complaints; then search every
angle and record coverage or an explicit limitation.

Do not dispatch a reviewer for this inline research path.

Before external research, run `knowledge-lookup` for the question's named references, or reuse its result when this task already ran it for the same question. A hit is cited local evidence, not current verification; a miss or access error does not stop this skill, which owns the external research that follows. This skill remains an inline response.

If a supplied audio or video source is needed as evidence, invoke `transcribe` to acquire its text first. The transcript is input evidence; the response stays inline.

Web search uses the runtime's built-in `WebSearch` tool; pass `allowed_domains` to restrict a search to specific sites. Page extraction uses Defuddle's hosted endpoint, a runtime-detected optional integration — `curl https://defuddle.md/<url>` returns Markdown with YAML frontmatter and requires no install or API key. When a source is blocked for either, use native web tools and say so in the response; do not silently reduce source coverage.

## When NOT to Use

- Code, bugs, library questions → `dev-research`
- Deep research needing persistent notebooks and a durable artifact → `research-topic`
- Community sentiment for an adopt/buy/wait decision → `feedback-research`

## Phase 0 — Check local knowledge

Before web search, run `knowledge-lookup` as described above, or reuse its result. Report a hit with its files and dates; it does not replace current external verification. After a miss or access error, proceed to source planning.

## Phase 1 — Source Planning

### Domain Classification (infer from query, don't ask)

| Domain | Signals in query | Sources to consult |
|--------|-----------------|----------------|
| **Product/gear facts** | "specifications", "dimensions", "compatibility", "how does X work" | Manufacturer documentation, official compatibility lists, independent measurements |
| **Place/travel** | city name, "visit", "trip", "restaurant", "hotel", "neighborhood" | TripAdvisor, Atlas Obscura, local subreddits |
| **Health/wellness** | symptom, medication, diet, supplement, "is X safe" | Mayo Clinic, Examine.com, NIH/PubMed (via search) |
| **Finance/money** | investing, savings, budget, mortgage, tax, crypto | Consumer-finance references and relevant investor communities |
| **Current events** | recent dates, news topics, "what happened with" | Google News, AP, Reuters |
| **Concept/topic** | "what is", "how does", "explain", abstract nouns | Wikipedia, relevant subreddits |
| **Service/company facts** | brand name, app name, subscription features | Official service documentation and published terms |
| **General/unclear** | anything else | Wikipedia + 2 general web searches |

If the domain is genuinely ambiguous and the wrong source set would waste the search, ask one short question up front: "What kind of angle are you looking for — [option A] or [option B]?" Then go.

## Phase 2 — Web Research

Run all searches in parallel.

1. **Reddit** (always): `WebSearch` with `allowed_domains: ["reddit.com"]` — pick the 3 most relevant threads
2. **Domain source 1**: first authoritative source from the table above
3. **Domain source 2** (if warranted): second source or a broader `WebSearch`
4. **Read full Reddit threads** through the user's signed-in browser session:
   Reddit blocks programmatic scrapers but serves the real page to the user's
   own logged-in browser, so the route is: load the thread in that browser,
   extract the rendered text. Use the browser route named in the profile's
   local policy (blocked-channel routes). The bundled helper is the
   **Safari-only reference implementation** of that route — background tab, no
   focus steal, closes its own tab; it requires an interactive macOS session
   with Safari signed into Reddit:
   ```bash
   ./reddit-read.sh "<thread-url>"
   ```
   Other implementations of the same route (a browser-automation tool the
   runtime provides, another browser's scripting interface, delegating the
   read to a compatible runtime with access) are equally valid when local
   policy names them. When no browser route is available, fall back to
   search-result snippets and note the reduced coverage. Scrape non-Reddit
   sources with `curl https://defuddle.md/<url>` as normal.

## Output Format

Before synthesis, apply [source currency](../research-sources/references/source-currency.md). Preserve applicable older evidence, replace claims actually superseded, and state material exclusions or unresolved gaps with the inline answer. Before recommending, check [the recommendation's grounds](../research-sources/references/recommendation-grounds.md): quote any prior user decision cited as a reason with its source and check its scope, and cite the user's rule for adopting external tools before any port, install or build recommendation.

Deliver inline in the conversation. No files, no persisted workspace.

```
**[Topic]** — [2-sentence synthesis of the overall picture]

**What people say (Reddit)**
- [Finding] — [r/subreddit thread title](url)
- [Finding] — [r/subreddit thread title](url)

**Key findings**
- [Point] ([Source](url))
- [Conflicting view or caveat if any] ([Source](url))

**Bottom line**: [1-sentence recommendation or verdict, if the question calls for one]
```

If sources agree, consolidate rather than repeating the same finding with multiple URLs. If they conflict, surface the conflict explicitly. Skip sections that don't apply.

Persistence is a separate caller decision; this inline workflow writes nothing.
