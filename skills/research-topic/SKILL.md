---
name: research-topic
description: "Conduct deep, persistent topic-first research with NotebookLM: gather and index sources, resolve evidence gaps, verify claims, and produce a distribution-ready artifact. Use for substantial research or research verification, not quick lookups or supplied-source analysis."
---

# Research Topic

Conduct topic-first research with NotebookLM as the persistent source and synthesis layer. Use `research-sources` instead when the caller already supplies the evidence or asks to improve a named collection.

## Search plan

Before any search, follow [the search-plan procedure](../research-sources/references/search-plan.md).
Write the question and angles, including vendor plugin catalogs, the user's past
decisions, what is already installed, and user complaints; then search every
angle and record coverage or an explicit limitation.

Before choosing sources, a durable output location, or local follow-up policy, run `python3` with `../../scripts/validate_profile.py` (resolved relative to this skill) and `~/.config/hippocampus/profile.md`. If the profile is missing or invalid, stop and use `hippocampus-set-up`; do not choose a fallback output path. Any proposed follow-up task in the artifact uses `artifact_followup_destination`, never the wiki-maintenance route.

## Scope and source set

1. Establish the research question, decision it informs, and material constraints. Ask for caller-held sources before discovery; they take priority. Before external discovery, run `knowledge-lookup` for the question's named references, or reuse its result when this task already ran it for the same question; this skill owns the external research that follows.
2. Check for a related NotebookLM notebook. Ask before adding to an existing notebook; otherwise create one and preserve its ID.
3. Use the built-in `WebSearch` tool for discovery (`allowed_domains` restricts a search to specific sites) and Defuddle's hosted endpoint — `curl https://defuddle.md/<url>`, a runtime-detected optional integration — for complete-page extraction. Use native web tools for sources the endpoint cannot reach and record that fallback.
4. Add user-provided and discovered sources to NotebookLM, retaining original URLs or paths. Invoke `transcribe` for material audio or video; prefer native YouTube indexing when it suffices.
5. Wait until sources are indexed before synthesis.

## Analyze and improve evidence

Before synthesis, apply [source currency](../research-sources/references/source-currency.md), including when reusing a notebook. Preserve useful older material, exclude claims actually superseded, and improve evidence where needed. Before recommending, check [the recommendation's grounds](../research-sources/references/recommendation-grounds.md): quote any prior user decision cited as a reason with its source and check its scope, and cite the user's rule for adopting external tools before any port, install or build recommendation, report installed capabilities that overlap with each recommendation, and weigh each tool by what it would give the user before an adopt or decline verdict, including a verdict reused from an earlier report.

Query the notebook for key findings, source agreement, contradictions and evidence gaps. Draft an answer to the user's actual question first; the separate adversarial reviewer below checks the framing and decisive claims.

When evidence is incomplete, identify the specific gap and add the smallest useful set of sources. Use [the evidence-improvement procedure](../research-sources/references/improve-evidence.md) for source discovery and categorization. Update synthesis after adding sources; resolve decisive claim checks through the adversarial review below.

Prefer primary sources. Distinguish source-grounded findings from reasonable inference, disagreements, and open questions.

## Adversarial review

After drafting and before delivery, run [one separate adversarial reviewer](../research-sources/references/adversarial-review.md).
Give it the original question, user context, search plan, coverage and draft.
Resolve its findings and record the findings, what changed and unresolved limits
in the report as that procedure requires.

## Optional claim vote

After resolving the single adversarial review, follow the shared
[optional claim vote](../research-sources/references/claim-vote.md) before
delivery. Run only on this run's explicit user request, permitted profile policy
and execution authority. If recommending a voting round, flag it with its
rationale in both the user-facing response and report; a recommendation starts
no verifiers. Reconcile the answer and recommendation against the results and
retain evidence, dissent, edits and incomplete checks in the Evidence Record.

## Artifact

Write one durable artifact using [the shared research artifact contract](../absorb/references/artifact-contract.md), which defines the artifact's sections. Record the notebook ID, search plan and coverage, and adversarial review findings, changes and decisive claim checks in the Evidence Record. The contract's Answer subsection answers the user's actual question first. Put the notebook's source agreement, contradictions and evidence gaps in the contract's Agreement, Disagreement and Gaps section, every dissenting source included, and let each absorption item name the side it takes. Preserve the contract's Insights & Highlights: useful specifics, interpretations and their selection should remain visible in the artifact, not only in a chat summary. Link proposed uses to existing absorption items; a thing to try is not automatically an Action.

Optional NotebookLM outputs such as reports, tables, or mind maps support the artifact; do not substitute them for it. Store generated files only in canonical `output/`, not scratch.

After writing the artifact, run `python3 ../../scripts/knowledge_index.py catalog` (resolved relative to this skill) so the output catalog lists it. At completion, report the artifact path and its proposed plan. The caller may invoke `absorb`; do not automatically distribute, promote, or archive the artifact.

## Boundaries

- `quick-research` and `dev-research` remain inline research paths.
- `feature-research` covers competitor UX and established patterns.
- `feedback-research` covers lived community experience.
- This skill does not execute a distribution plan or sweep uncompiled knowledge.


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
