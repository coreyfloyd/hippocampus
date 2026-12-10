---
name: feature-research
description: "Research competitor UX and established patterns before feature design, producing a design input document filed with the project. Use for 'how do other apps handle X?' or standard-pattern research."
---

# Feature Research

Investigate how other products solve the same problem the feature being designed aims to address. Given a set of requirements, research how established products and competitors handle similar features. Identify common patterns, novel approaches, and user expectations.

## Search plan

Before any search, follow [the search-plan procedure](../research-sources/references/search-plan.md).
Write the question and angles, including vendor plugin catalogs, the user's past
decisions, what is already installed, and user complaints; then search every
angle and record coverage or an explicit limitation.

When a supplied demo, talk, or video is material evidence, invoke `transcribe` to obtain it in the appropriate form before comparing patterns. Do not create a separate media-research workflow.

Web search uses the runtime's built-in `WebSearch` tool; pass `allowed_domains` to restrict a search to specific sites. Page extraction uses Defuddle's hosted endpoint, a runtime-detected optional integration — `curl https://defuddle.md/<url>` returns Markdown with YAML frontmatter and requires no install or API key. If a source is blocked for either, use native web tools and state that fallback in the report.

Before writing the document, run `python3` with `../../scripts/validate_profile.py` (resolved relative to this skill) and `~/.config/hippocampus/profile.md`. If the profile is missing or invalid, stop and use `hippocampus-set-up`; do not choose a fallback output path. This skill is read-only except for its required research artifact. Any proposed follow-up task uses `artifact_followup_destination`, never the wiki-maintenance route. Before external discovery, run `knowledge-lookup` for the question's named references, or reuse its result when this task already ran it for the same question; this skill owns the external research that follows.

## Execution Modes

- **Current session** — create the durable artifact after research.
- **Dispatched** — when an orchestrator needs the work off its context, pass the requirements and the destination path. The worker must still create the same artifact rather than leaving search dumps in scratch.

## What to Investigate

- **Established products** that solve the same or similar problem
- **UX patterns** — how do users interact with this feature in other products?
- **Common approaches** — what do most products do? Is there a de facto standard?
- **Novel approaches** — any products doing something unusual that works well?
- **User complaints** — what do users dislike about existing implementations?
- **Accessibility and edge cases** — how do products handle error states, empty states, loading states?

## How to Research

1. Read the requirements to understand what the feature does and who it's for
2. Use `WebSearch` to find how 3-5 established products handle this — search for "[feature] UX pattern", "[product] [feature] design" — and `curl https://defuddle.md/<url>` to extract the pages worth reading in full. Note any source the endpoint cannot reach.
3. Check product review sites, Reddit discussions, and design case studies for user feedback
4. Look for Apple Human Interface Guidelines or platform-specific patterns if building for iOS/macOS
5. Identify what works, what frustrates users, and what's table stakes vs. differentiating

## Research artifact

Before synthesis, apply [source currency](../research-sources/references/source-currency.md). Compare the applicable product versions, retain useful older patterns, and record replaced claims or unresolved gaps alongside the document's Sources and Implications. Before recommending, check [the recommendation's grounds](../research-sources/references/recommendation-grounds.md): quote any prior user decision cited as a reason with its source and check its scope, and cite the user's rule for adopting external tools before any port, install or build recommendation.

Write a design input document. It feeds the feature's design and spec and stays
with the project: write it into the project repo at the path the caller names,
beside the requirements it answers. When no project path is named, write it to
`output/YYYY-MM-DD-feature-research-<subject>.md` under the validated knowledge root and say so. A profile-body output naming policy may refine the filename within `output/`. After writing it there, run `python3 ../../scripts/knowledge_index.py catalog` (resolved relative to this skill) so the output catalog lists it. The document itself is not absorbed into a knowledge
base; `research-absorb` does not apply to it. When its public sources carry knowledge reusable outside the project, end it with the `## Wiki candidates` section defined in [wiki candidates](../absorb/references/wiki-candidates.md). Report the path, and any Wiki candidates as a proposed distribution, at completion.

## Adversarial review

After drafting and before delivery, run [one separate adversarial reviewer](../research-sources/references/adversarial-review.md).
Give it the original question, user context, search plan, coverage and draft.
Resolve its findings and record the findings, what changed and unresolved limits
in the report as that procedure requires.

## Artifact body

```markdown
# Feature research: [Feature name]
Requirements: [link or path]   Platform: [iOS / macOS / web]   Researched: [date]

## Answer
[Answer the user's actual question first, tied to the requirements and setup.]

## Search plan and coverage
[Planned angles, queries or locations, results and limitations.]

## Comparison

**[Product A]** (S1)
- How it works: [description]
- What works well: [strengths]
- User complaints: [weaknesses]

**[Product B]** (S2)
- ...

| Requirement | Product A | Product B | Product C |
|---|---|---|---|
| [requirement] | [short value] | [short value] | [short value] |

## Common patterns
- [Pattern]: used by [products]. [Why it works.] (S1, S2)

## Novel approaches
- [Approach]: [Product] does [X]. [Why it's interesting.] (S3)

## Table stakes
- [Feature users expect based on market norms] (S1, S4)

## Platform conventions
- [HIG / Material / platform guideline] ([link](url))

## Agreement, disagreement and gaps
- Agreement: [pattern or judgment the sources share] — [how many, which] (S1, S2)
- Disagreement X1: [question] — [Product A / source]: [position] [evidence/opinion] (S1); [Product B / source]: [position] [evidence/opinion] (S3)
- Gap: [what no source showed or measured] — [follow-up that would close it, or none and why]

## Implications
[What this suggests for our design; the text the spec draws on. Each implication that touches a disagreement names the side it takes and why (X1: ...).]

## Adversarial review
[Reviewer, findings, what changed and unresolved limits.]

## Sources
| ID | Product | Type | Link | Date | Version observed |
|----|---------|------|------|------|------------------|
| S1 | [Product A] | official docs / review / user thread / hands-on / HIG | [label](url) | [date] | [version] |

## Wiki candidates (optional; see ../absorb/references/wiki-candidates.md)
| ID | Source | Reusable finding | Proposed wiki target |
|----|--------|------------------|----------------------|
| W1 | S1 | [claim true outside this project] | [article] |
```

Include the requirement × product matrix when three or more products are
compared; keep cell values short. Agreement, disagreement and gaps comes before
Implications and keeps every dissenting product or source; an implication never
settles a disagreement silently. Every claim in Comparison, Common patterns,
Novel approaches, and Table stakes cites a Sources row by ID.

## Constraints

- **Read-only research.** Do not edit or create project files; the only write is the required durable artifact.
- **Evidence-based.** Cite specific products and specific behaviors. Don't generalize without examples.
- **User perspective.** Focus on what works for users, not what's technically clever.
- **Include negative signals.** What users complain about is as valuable as what they like.
- **Placement:** the document lives with the project it serves and is never moved or compiled; only approved Wiki candidates' sources are distributed, through `absorb`.

## When NOT to Use

- General non-dev research → `quick-research`
- Implementation/bug research (libraries, APIs, diagnosis) → `dev-research`
- Deep topic research with persistent notebooks → `research-topic`
