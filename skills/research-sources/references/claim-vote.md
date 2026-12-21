# Optional claim vote

Only `research-topic` and `research-sources` use this procedure. Quick, developer,
feature and feedback research neither recommend nor run votes, even when asked;
explain that the caller must choose an eligible skill instead. Shared artifact
and search-plan references do not opt another skill in.

## Intent and policy

Read the validated knowledge profile for every run. `research_vote_policy` is
`disabled` or `on-request`; omitted means `on-request`. Omitted
`research_vote_claim_limit` and `research_vote_verifier_count` resolve to 10 and
3. Both counts accept whole numbers at least 1, without an upper bound. Invalid
settings stop this stage and route to setup; they never authorize dispatch.
Setup changes require user approval and do not request a vote.

Record whether the user explicitly requested voting **for this research run**.
Never infer a request from a recommendation, profile counts, earlier runs or a
general desire for reliable research. Disabled policy refuses even an explicit
request; explain that refusal. Otherwise, no request means no vote agents.
Existing execution policy must separately permit each dispatch. This procedure
does not grant execution authority, switch providers or install a transport.

Judge whether independent checks would help the decision. When recommending a
voting round, give the evidence-based rationale in **both** the user-facing
response and the report, including when no vote runs or policy is disabled.
For example: “I recommend a voting round because the recommendation depends on
two conflicting sources.” A recommendation without its reason, or on only one
surface, is incomplete. It launches nothing. Keep the recommendation and run
intent in the Evidence Record; do not persist a per-run request as policy.

## Draft and select

Research Topic first runs its single adversarial reviewer and resolves findings.
Retain an unavailable/incomplete review disclosure; a vote cannot replace it or
make the whole research complete. Research Sources completes applicable currency,
sufficiency and recommendation checks, improves evidence as needed, then drafts
the analysis or update proposal. It adds no adversarial reviewer. In either
case draft before voting, and retain catalog-listing and multi-vendor coverage.

Select distinct factual claims that matter most to the answer or recommendation,
ordered most decisive first. Use fewer than the limit when fewer qualify; do not
pad. Each needs `id`, exact `text`, nonempty `sources` (source pointers), `reason`
for selection, and a boolean `decisive` marking a recommendation premise.
Selection and judgments require inference; identities and counting use the helper.

Run the following command (resolve the script relative to this reference):

```sh
python3 ../../../scripts/research_vote.py plan INPUT --profile ~/.config/hippocampus/profile.md
```

INPUT is a JSON file with the actual run intent and evidence:

```json
{
  "skill": "research-sources",
  "requested": false,
  "recommendation": "The decisive sources disagree on current availability",
  "claims": [{"id": "c1", "text": "Exact factual claim", "sources": ["source URL and passage"],
              "reason": "Changes the recommended choice", "decisive": true}]
}
```

Omit `recommendation` or use null when none is warranted; never invent a reason.
Save the helper's JSON plan in the run's evidence, including no-vote runs. It
supplies the effective settings, threshold, selected claims and verifier roster.
An empty roster means no dispatch. Copy any recommendation from its `response`
into the user-facing response and its `evidence_record` into the report.

## Independent verification

For each roster row, use the current runtime's documented supported agent
dispatch under existing local execution policy. Claude Code uses its supported
agent or terminal mechanism; Codex uses its supported agent or terminal
mechanism. Read the installed dispatch documentation before use. Follow any
required model/role resolution and terminal lifecycle rules. Do not substitute
a provider-specific deep-research workflow. Dispatch one separate verifier for
each row; do not reuse a judgment across claims or identities. Record the actual
agent/session identity beside its roster `verifier_id` in the returned result.
The maximum work is claim limit × verifier count; it is not a cost estimate.

Give each verifier **only** its roster identity, the one exact claim, its source
pointers and enough original question/context to interpret it. No other verifier
results, preliminary tally or desired answer. Use this brief in both clients:

> Independently check this factual claim against the cited evidence and targeted
> primary-source reads as needed. Return claim_id, verifier_id, agent_identity,
> judgment (supported, refuted or unverified), evidence (source pointers and the
> relevant passages), and reason. If evidence cannot be accessed or cannot settle
> the claim, return unverified, explain the limitation and preserve any accessible
> evidence. Do not see peer judgments, rewrite the report, execute recommendations
> or delegate further. Do not invent support from an absence of refutation.

## Account and reconcile

Run `python3 ../../../scripts/research_vote.py tally INPUT`, with a JSON object
containing `plan` (the saved plan) and `results` (all returned rows). A result uses
`claim_id`, `verifier_id`, `agent_identity`, `judgment`, `evidence` (a list of
source/passage strings) and a nonempty `reason`. Preserve source-access limits
as additional fields. A failed dispatch can be recorded as its roster identity
plus `error`; an absent result stays missing. The helper rejects unknown or
duplicate identities, malformed judgments and evidence-free support/refutation.
They count as missing checks, never as votes. Evidence-limited `unverified`
with a reason and empty evidence is a valid completed judgment, not a failure.

The removal threshold is floor(configured verifier count / 2) + 1, regardless of
missing results. A strict majority of evidence-backed refutations removes the
claim from the delivered answer and recommendation, preserving it in evidence.
Fewer refutations never proves support. Any remaining refutation leaves the
claim disputed, including an even split; qualify it and preserve dissent.
No supporting evidence means unverified. Unsupported decisive claims cannot
justify a recommendation: exclude them and say when no recommendation can be
supported. Even a supported disposition requires reasoning about evidence
quality; counts are not a probability that a claim is true.

Reconcile the answer, recommendation and any proposed target changes. Record
each resulting edit (before/after wording or removal), its claim ID and effect
on the recommendation in the Evidence Record alongside the helper output.
Preserve every judgment, evidence, actual verifier identity, dissent, removed
claim and unresolved limit. New claims introduced during reconciliation are
explicitly not voted. A vote grants no permission to edit a target, absorb,
publish or execute a recommendation.

Dispatch unavailable, failed/malformed results or missing checks yield
`vote-incomplete`. Name affected claims and missing roster identities, preserve
available evidence and return useful qualified research. Do not retry
automatically, substitute self-review or claim the requested vote completed.
`vote-complete` with all-unverified judgments means completed checks that found
uncertainty; it is distinct from missing checks. Mark incomplete status in the
Answer and user-facing response as well as the Evidence Record. Record source
access failures in unverified judgments rather than fabricating evidence.
