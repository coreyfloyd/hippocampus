---
name: research-sources
description: Investigate supplied sources, improve an insufficient evidence set, or prepare a source-grounded update for an existing artifact. Use when a user provides URLs, documents, audio, video, YouTube, a source collection (including material already in raw/), or a named target to understand, assess applicability, or plan distribution; direct compilation of an already-selected subset goes to wiki-compile, and topic-first research goes to research-topic.
---

# Research Sources

Turn supplied evidence into a durable, source-grounded research artifact. This skill may analyze a fixed evidence set, improve an incomplete one, or prepare a proposal for an existing target. It does not directly promote knowledge or mutate a target without explicit authorization.

Before selecting an output location, run `python3` with `../../scripts/validate_profile.py` (resolved relative to this skill) and `~/.config/hippocampus/profile.md`. If the profile is missing or invalid, stop and use `hippocampus-set-up`; do not choose a fallback output path. Any proposed follow-up task in the artifact uses `artifact_followup_destination`, never the wiki-maintenance route.

Choose by the requested work, not the source location: use this skill to understand retained sources, assess applicability, or plan their distribution; use `wiki-compile` (or its `research-to-wiki` compatibility entry point) for a direct request to compile an already-selected subset. Reuse retained source text and provenance rather than importing them again solely to run this analysis.

## Modes

### Analyze supplied sources

Use when supplied evidence can answer the question. Add it to NotebookLM, inspect it, and synthesize the requested analysis. Preserve original URL or file provenance and the NotebookLM notebook ID.

### Improve evidence

Use when a supplied source, collection, notebook, or target cannot support the question. Identify the unanswered claim or missing perspective, discover the smallest useful additional evidence set, and add it before analysis. Before external discovery, run `knowledge-lookup` for the question's named references, or reuse its result when this task already ran it for the same question; this skill owns the external research that follows. Read the [evidence-improvement procedure](references/improve-evidence.md) for NotebookLM discovery and source categorization.

### Update an existing target

Use when the caller identifies an existing document, wiki article, context file, or other artifact. Analyze the supplied evidence against the target and produce a source-grounded update proposal. Use **Improve evidence** only when the supplied evidence cannot support a safe proposal. Do not edit the target unless the caller explicitly authorizes it.

## Source handling

NotebookLM is the persistent, source-grounded synthesis layer. For supplied web pages, extract with Defuddle's hosted endpoint, a runtime-detected optional integration — `curl https://defuddle.md/<url>` returns Markdown with YAML frontmatter and needs no install or API key — then add the original URL to NotebookLM. Record a native-reader fallback when the endpoint is unavailable or the page is blocked.

For supplied audio or video, invoke `transcribe` to choose the input route. Prefer NotebookLM's native YouTube indexing when sufficient; use a local transcript only when the source or requested output requires one. Keep original media provenance alongside any transcript.

## Research artifact

Before synthesis, apply [source currency](references/source-currency.md) to supplied, retained and newly discovered evidence. Preserve useful older material, exclude claims actually superseded, and improve evidence where needed. Before recommending, check [the recommendation's grounds](references/recommendation-grounds.md): quote any prior user decision cited as a reason with its source and check its scope, and cite the user's rule for adopting external tools before any port, install or build recommendation, report installed capabilities that overlap with each recommendation, and weigh each tool by what it would give the user before an adopt or decline verdict, including a verdict reused from an earlier report.

Write one durable output using [the shared research artifact contract](../absorb/references/artifact-contract.md), which defines the artifact's sections. If evidence was improved, record every added source and the precise gap it closed. Compare the sources with each other in the contract's Agreement, Disagreement and Gaps section, every dissenting source included, and let each absorption item name the side it takes. Preserve the contract's Insights & Highlights: useful specifics, interpretations and their selection should remain visible in the artifact, not only in a chat summary. Link proposed uses to existing absorption items; a thing to try is not automatically an Action.

Before writing How to Absorb, apply the contract's evidence-sufficiency check: when a decision asks whether to adopt or act on supplied third-party work, the supplied source alone cannot answer it — use **Improve evidence** to gather real-world usage, sentiment, and maintenance signals, bounded to what would change the choice. This is not a topic search; it is the smallest evidence set that makes the decision choosable.

When the current runtime is blocked from a channel the evidence needs (a community forum, a login-walled site), first ask whether the **content** is reachable elsewhere rather than whether the channel is. A post on a blocked platform is often the author syndicating something they published on their own site, newsletter, or blog; search by title and author before treating the channel as the blocker, because a first-party copy beats both an alternate route and a third-party summary. Attribute a copy to the source actually read. Only when the content exists nowhere else, follow the [browser route](references/browser-route.md): Claude cannot reliably read Reddit directly, so use the profile's declared route; without one, try a direct read, and when it is blocked offer to declare a route or, from Claude, to run this skill in Codex, before accepting snippet-only coverage. Only content the route returned counts as read. Record the channel, the route taken or skipped, why, and any snippet-only or unread source with its reason in the artifact's Evidence Record.

After evidence improvement and drafting, before delivery, follow the
[optional claim vote](references/claim-vote.md). Run only on this run's explicit
user request, permitted profile policy and execution authority. When recommending
a voting round, flag it with its rationale in both the user-facing response and
report; this starts no verifiers. Reconcile the analysis or update proposal
against the results, retaining evidence, dissent, edits and incomplete checks in
the Evidence Record. This adds no adversarial reviewer or target-edit permission.

After writing the artifact, run `python3 ../../scripts/knowledge_index.py catalog` (resolved relative to this skill) so the output catalog lists it. At completion, report the artifact path and its proposed plan. The caller may then invoke `absorb`; do not invoke it automatically or treat the artifact as raw wiki input.


## Custom proposal classes

Read local policy in the profile body for declarations in the
[shared distribution contract](../absorb/references/distribution-contract.md).
Propose custom classes only when declared; when none is declared, propose none.
Before proposing, search every declared location and record searched/unavailable
coverage and actual matches. Include all declared required fields, selected source
pointers, source-author attribution, privacy/reuse limits, a concrete change and
explicit authorization. A missing writable workflow or destination leaves the
candidate in the record. An explicit no-candidate result with its basis is valid.
`absorb` executes only approved rows through declared routes, with receipts and
read-back. Capture does not authorize first-person drafting or publication.
