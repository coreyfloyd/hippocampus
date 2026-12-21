# Optional per-claim research vote

Approval: The maintainer approved the 2026-12-20 revision covering Research Topic and Research Sources for construction through the repository pipeline on 2026-12-21 at 04:47 UTC. Approval does not change live settings or run a vote.

Independent spec review: The earlier Topic-only draft returned ITERATE. The author applied both Significant findings. The maintainer skipped a second review on 2026-12-20.

Origin: [hippocampus#370 — Research misses obvious first-party catalogs](https://github.com/coreyfloyd/hippocampus/issues/370). This spec covers the remaining optional per-claim vote. The catalog-listing and multi-vendor fixes already merged in [PR 523](https://github.com/coreyfloyd/hippocampus/pull/523); they are preserved, not rebuilt.

## Problem Statement

Research Topic starts with a question and has a separate adversarial reviewer. Research Sources starts with supplied evidence or an existing target and produces a report or proposal without that reviewer. A user may also want independent evidence checks on individual claims before relying on the answer. The current workflow cannot offer that optional vote in both clients.

The earlier research baseline excluded multi-agent voting. On December 13 the maintainer chose integration of the portable vote into Hippocampus for both clients. That integration route is settled. Request-only voting initially came from planning; on December 20 the maintainer explicitly selected it and added that both the agent and report should flag a recommended voting round with a rationale. (validated: approved [hippocampus#422](https://github.com/coreyfloyd/hippocampus/issues/422), subsequent comments on hippocampus#370 and the maintainer answer relayed on 2026-12-20)

## Solution

Add a portable, optional claim vote to `research-topic` and `research-sources`, running only on an explicit user request for that run. When the agent recommends a voting round, both the agent's user-facing response and the research report flag that recommendation and explain why. A recommendation never authorizes or starts a vote. When authorized and requested, select decisive factual claims up to the configured claim limit, give each to the configured number of independent verifier agents, and retain their evidence and disagreements. Both counts are configurable through setup in the knowledge profile; their accepted defaults are recorded in Further Notes. An evidence-backed strict majority of the configured verifier count removes a claim from the answer and recommendation. Missing refutations do not establish support. Useful research can still be delivered with an explicitly incomplete vote and unsupported decisive claims excluded.

Settled direction: portable per-claim voting inside Hippocampus in both clients, only on explicit request; both the agent and report explain a recommendation to request voting. Directions not taken: no vote capability, automatic voting on every eligible run, replacing the separate adversarial reviewer, and delegating all research to another provider.

## User Stories

### <a id="s1"></a>S1 — As a research user, I want control over extra claim checks so ordinary research keeps its current behavior.

### <a id="s2"></a>S2 — As a research user, I want independent evidence checks and visible uncertainty so I can judge the answer's factual basis.

### <a id="s3"></a>S3 — As a research user, I want useful partial findings and the same contract in both clients so unavailable checks do not silently weaken the report.

## Acceptance criteria

### [S1 — Control over extra claim checks](#s1)

- [ ] AC1 — In either eligible skill, voting runs only on an explicit user request for that research run, never automatically. When recommending a voting round, both the agent's user-facing response and the research report flag the recommendation and explain its rationale. A recommendation is not a user request and launches no verifiers. Explicitly disabled policy prevents voting even when requested; explain that refusal. With on-request policy, including when unset, ordinary research performs no vote, while an explicit request permits the configured checks subject to existing execution policy. The selected behavior does not itself authorize construction or current live activation.
  - Check: caller-controlled absent, disabled and on-request policy/request cases launch verifiers only with an explicit user request and permitted policy. A controlled recommendation-with-rationale example appears in both the agent response and report, with no verifier dispatch until the user requests the vote; a recommendation without a rationale or present in only one surface fails. Invalid policy cannot authorize voting. Review instruction/report behavior without pinning exact wording or shipped configuration values.
- [ ] AC2 — Only `research-topic` and `research-sources` offer voting. Research Topic keeps its single adversarial review before voting. Research Sources can vote on a draft analysis or update proposal after any evidence improvement, without adding an adversarial reviewer or granting permission to edit the target. Quick, dev, feature and feedback research neither recommend nor run votes and keep their existing review behavior. Catalog-listing and multi-vendor requirements remain applicable. Public vocabulary and setup documentation identify research-vote policy and its two counts as knowledge-profile settings, reconciling the glossary's broad runtime-setting wording with that accepted placement.
  - Check: trace both clients with a permitted request through a topic draft, supplied-source analysis, improved evidence and an update proposal. Verify one Topic review precedes verification, Sources adds no reviewer and the target stays unchanged without edit permission. Check all four excluded paths with a vote request and verify no vote recommendation or dispatch. Compare reviewer and catalog behavior with hippocampus#422 and PR 523. Check packaged reference resolution for both clients. Compare the Knowledge profile and Configuration glossary entries, setup guidance, profile documentation and research instructions: all must assign research-vote policy and counts to the knowledge profile, while keeping shared session settings in their existing configuration; contradictory blanket wording fails this check.

### [S2 — Independent evidence checks and visible uncertainty](#s2)

- [ ] AC3 — The claim limit and verifier count are configurable through setup in the knowledge profile; each accepts whole numbers of at least 1 without an upper bound. An authorized vote selects the distinct factual claims that matter most to the answer or recommendation, up to the effective claim limit and using fewer when fewer qualify. Record each claim's exact wording, source pointers and reason for selection. Each selected claim receives the effective configured number of independent verifier judgments; verifiers do not see one another's results, rewrite the report, execute recommendations or delegate further.
  - Check: use caller-controlled non-default claim limits and verifier counts, with fewer eligible claims than the limit and more than the limit. Selection respects that supplied limit; dispatch receipts identify exactly the supplied number of independent judgments per selected claim, without padding or peer-result inputs. Verify setup and profile validation accept positive integers, including 1 and a large value, reject zero, negatives, fractions and non-integers, and resolve omitted counts using the documented defaults. Review default wording as configuration; do not pin shipped values in tests.
- [ ] AC4 — Each verifier returns supported, refuted or unverified with evidence and a reason. An evidence-backed strict majority of the configured verifier count removes the claim from the delivered answer and recommendation while preserving it in the evidence record. The threshold is floor(configured verifier count / 2) + 1. An even split keeps the claim qualified as disputed; missing or failed results never lower the threshold. Fewer refutations than the threshold never proves support; unsupported claims are qualified or excluded, and unsupported decisive claims cannot support the recommendation. Sources and dissent remain visible.
  - Check: controlled verdict combinations use supplied verifier counts 1, 3, 4 and 5, with majority thresholds 1, 2, 3 and 3. Cover an even split, mixed support/refutation/uncertainty, no refutations but no supporting evidence, missing results and missing evidence. A single refutation with one configured verifier removes the claim; two of four refutations leave it disputed; two of five with missing results never reach a majority. Inspect claim disposition and the resulting recommendation; unknown or malformed results never count as support or refutation.
- [ ] AC5 — The research artifact's Evidence Record identifies vote policy/request, effective claim limit and verifier count, removal threshold, whether voting ran, selected claims, verifier identities and evidence, individual judgments, resulting claim dispositions, changes to the answer, removed claims, dissent and unresolved limits. It distinguishes supported, refuted and unverified claims and distinguishes an incomplete vote from a completed vote that found uncertainty.
  - Check: compare the delivered artifact to controlled verifier results, including a removed claim and a completed all-unverified claim. Every recorded result and resulting edit is traceable; no-vote runs acquire no claim-check agents.

### [S3 — Useful partial findings and client parity](#s3)

- [ ] AC6 — If dispatch, source access or verifier completion prevents requested checks from finishing, return useful research marked `vote-incomplete`, naming affected claims and missing checks. Preserve available results, exclude unsupported decisive claims, and state when no recommendation can be supported. Do not auto-retry, substitute self-review, silently skip checks, or claim the requested vote completed. Research Topic must still disclose an incomplete adversarial review and cannot claim full completion. Research Sources has no such review prerequisite.
  - Check: supply unavailable dispatch, failed verifier, inaccessible evidence and malformed-result cases. The report names the limitation and affected claims, retains useful evidence and performs no automatic repeat or self-review. An evidence-limited returned judgment is recorded unverified rather than invented support.
- [ ] AC7 — Claude Code and Codex receive the same activation, verification and reporting contract through their supported dispatch mechanisms and existing execution policy. No dependency on Claude's built-in deep-research workflow, provider switching, standing service or new external dependency is introduced. Both packaged clients perform no vote without an explicit request and expose the same recommendation-with-rationale behavior.
  - Check: run relevant installer/reference checks and controlled activation/result checks for both clients. Compare the installed references, setup/profile settings and default behavior; verify non-default counts have the same effect in both clients. Run the repository's required quick checks; full-suite verification remains in CI.

## Simplest design

Both eligible skills share one optional vote stage and reuse their draft, sources and Evidence Record. Research Topic resolves its single adversarial review first, including framing, context, coverage, prior decisions and decisive claims. Research Sources completes applicable currency, sufficiency and recommendation checks and drafts its analysis or proposed update. It goes directly from that draft to any requested vote. In either skill, reconcile the answer, recommendations and proposed changes against the vote evidence before delivery. New claims introduced during reconciliation are not presented as voted claims.

One activation policy is sufficient: disabled or on-request, with on-request as the effective behavior when unset. Neither dispatches a vote without an explicit request; disabled additionally refuses requests. Automatic voting is outside the selected behavior. The per-run request records current user intent and does not persist into later runs. Whether to recommend a voting round is the research agent's evidence-based judgment; the agent response and report preserve the recommendation and its rationale. No numeric recommendation threshold or new review stage is required. The recommendation is separate from user authorization. The policy and both counts live in the knowledge profile, through its existing validation and setup path. Each count accepts a whole number of at least 1 with no upper bound. Missing counts resolve to their documented defaults; zero is invalid rather than a disabling mechanism. Preserve valid released profiles, and do not create a second configuration file or a fleet-only setting in this public package. The implementation chooses the smallest compatible representation; the behaviors in AC1 are binding.

Claim selection and evidence judgments need inference. Policy resolution, claim/result identity validation, counting distinct verifier results, the strict-majority threshold and completion accounting are deterministic mechanics, checked against supplied inputs. They do not need additional model calls. Maximum verifier work is effective claim limit × effective verifier count. Counts have no upper bound, so this product is not a fixed work ceiling. This arithmetic is not a token, price or latency estimate.

The only added records are run intent/policy, any voting recommendation and its rationale, selected claims, individual judgments and claim dispositions in the existing Evidence Record, required by AC1 and AC3–AC6. No new database, daemon, scheduler, retry system or review panel is required. Fixed counts are simpler but cannot meet the request to vary both counts. A fixed threshold of two breaks majority semantics when the verifier count changes. A third threshold setting is unnecessary for the accepted strict-majority rule. A single spot-checking reviewer is simpler but cannot supply AC3's configured independent judgments; replacing it with voting would lose AC2's framing and coverage checks. Binary majority alone fails AC4 by concealing uncertainty. Blocking all research on an unavailable vote rejects AC6's useful partial delivery.

## What stops working

Ordinary Research Topic and Research Sources without a requested vote keep working and can now recommend a voting round with reasons. A recommendation cannot start verifier work. For the new vote path, a per-run request cannot bypass disabled policy. A claim refuted by a strict majority of its configured verifiers cannot remain asserted in the answer or recommendation. An unsupported decisive claim cannot justify a recommendation. An incomplete requested vote cannot be described as completed. These are restrictions on the new capability, not changes to source retention or distribution authority.

## Guardrails

- Preserve the reviewer assignments approved in hippocampus#422. A vote cannot authorize a target edit, absorption or publication. Preserve the explicit-request boundary: an agent recommendation never authorizes a vote.
- Preserve PR 523's catalog-listing and multi-vendor requirements.
- The maintainer approved construction with request-only behavior. Make no live configuration changes under this planning assignment.
- Keep existing source, artifact, privacy, execution-policy and absorption boundaries. A verifier does not gain authority to execute a recommendation or distribute an artifact.
- Ship the same feature behavior in Claude Code and Codex. Keep public artifacts free of private infrastructure identifiers.

## Data Model

The research report records any recommendation for a voting round and its rationale, whether or not voting is requested or run. One vote run records the effective policy, explicit request, effective claim limit and verifier count, majority threshold, selected claim identities and completion state. One selected claim records its exact text, source pointers and selection reason. One verifier result belongs to one claim and one independent verifier; it records identity, judgment, evidence, reason and any inability to complete. One claim disposition links those results to the resulting retained, qualified or removed wording and its effect on the recommendation. These are research evidence, not a probability that the claim is true.

## Documentation consulted

No new external API, library or provider-specific technique is required. The installed dispatch contract supplies the runtime integration; this spec relies on supported agent dispatch and existing execution policy, not an undocumented provider workflow. Read the installed dispatch documentation again at implementation time for the actual runtime in each client. The local `hc --skill` manual read on 2026-12-17 documents persistent terminals and explicit delegation; no new agent transport is proposed.

## Existing systems

The addition is one optional per-claim verification stage, not a separate research service.

| Existing system and evidence | Reuse decision |
|---|---|
| Research Topic: `skills/research-topic/SKILL.md` | Reuse scope, NotebookLM source/synthesis, drafting and artifact delivery. It currently has no independent per-claim vote. |
| Separate reviewer: `skills/research-sources/references/adversarial-review.md` | Retain independently. Its five ordered checks and explicit single-reviewer contract does not supply the configured independent per-claim judgments. |
| Search plan: `skills/research-sources/references/search-plan.md` | Retain catalog evidence and multi-vendor scope; a vote does not replace search coverage. |
| Artifact: `skills/absorb/references/artifact-contract.md` | Reuse Evidence Record and existing retention/distribution contract; add vote evidence within it. |
| User profile and setup: `scripts/validate_profile.py`, `skills/hippocampus-set-up/SKILL.md` | Reuse validation and user-owned policy setup; released valid profiles must continue to load and perform no vote without explicit request; explicit disabled policy refuses requests. |
| Client delivery: `scripts/install-codex.py`, `scripts/install-release.sh` | Reuse shared skill/reference packaging; no provider-specific replacement workflow. |
| Research Sources: `skills/research-sources/SKILL.md` | Reuse supplied evidence, evidence improvement, proposal drafting and the shared artifact. Preserve provenance and target permissions. |
| Excluded entry points: `skills/feature-research/SKILL.md`, `skills/feedback-research/SKILL.md`, `skills/quick-research/SKILL.md`, `skills/dev-research/SKILL.md` | Keep feature and feedback review and the inline quick and developer paths unchanged. Shared references must not opt them in. |

## Testing Decisions

Check activation and result accounting at the smallest deterministic input/output boundary, using policies, requests, claim identities and judgments controlled by the test. Check reporting through a controlled artifact example and validate client installation/reference resolution through the existing installer checks. Review the instruction flow against the settled decisions; do not add tests that assert skill wording, configured role names or configuration values. Existing configuration-pinning research tests encountered during implementation must be handled under the repository's test policy rather than extended.

For each eligible skill in each client, demonstrate no dispatch without explicit request, disabled-policy refusal, recommendation-with-rationale on both user-facing surfaces, and the same supplied-result semantics. No paid research benchmark, model-quality claim or live vote at the configured work limit is required to approve this spec or prove deterministic accounting. Current checks are `git diff --check`, release-metadata validation, fold-name checks, public-doc checks and skill-surface validation, plus checks covering implementation changes.

## Checks

### Checked at delivery

- AC1: controlled policy/request cases prove that recommendations launch no verifiers, explicit requests respect policy, and a recommended voting round has a rationale in both the agent response and research report. Missing either surface or the rationale fails.
- AC2: trace both eligible flows and all four exclusions in both packages. Verify reviewer order and count, catalog coverage and target protection as specified above. Confirm glossary, setup, profile and research documentation all assign vote settings to the knowledge profile.
- AC3: caller-controlled profile values change selection and verifier work; fewer eligible claims are not padded, invalid counts are refused, and verifier identities remain independent.
- AC4–AC6: supplied results demonstrate strict-majority removal, disputed ties, unchanged thresholds with missing results, traceable evidence/dissent and useful explicitly incomplete delivery. Unsupported decisive claims cannot justify a recommendation; no automatic retry or self-review is substituted.
- AC7: both eligible skills in both installed clients demonstrate the same policy, non-default settings and supplied-result/report behavior through the existing installer/reference checks. Run the required repository quick checks and affected implementation checks; the full suite runs in PR CI.

### Measured later

None. No benchmark, observation period or delayed measurement is part of the settled requirements.

## Live check

These are portable per-user profile settings, not fleet settings or scheduled jobs. Use the installed-client verification environments already required by AC7; no production profile change or live model vote is required as a probe.

- Adds: research-vote policy.
  Nodes: the Claude Code and Codex environments selected for normal package delivery verification.
  Set in: the user-selected knowledge profile through setup; package behavior and documentation live in coreyfloyd/hippocampus.
  Read: validate the selected controlled profile with the installed profile validator and read the effective policy through the same policy-resolution boundary used by research.
  On when: on-request unless explicitly disabled; no vote runs without the user's explicit request for that run.
  Measure: the AC1 installed-client controlled checks show zero dispatch for a recommendation or ordinary run and policy-correct handling of a request.
- Adds: research-vote claim limit.
  Nodes: the same two installed-client verification environments.
  Set in: the user-selected knowledge profile through setup; the accepted package default is documented in Further Notes and published with the implementation on coreyfloyd/hippocampus main.
  Read: validate a controlled profile and inspect its effective claim limit at the research configuration boundary.
  On when: follows the positive configured value, resolving an omitted value to the documented package default.
  Measure: the AC3 non-default-setting check selects no more than the supplied limit, with fewer claims when fewer qualify.
- Adds: research-vote verifier count.
  Nodes: the same two installed-client verification environments.
  Set in: the user-selected knowledge profile through setup; the accepted package default is documented in Further Notes and published with the implementation on coreyfloyd/hippocampus main.
  Read: validate a controlled profile and inspect its effective verifier count at the research configuration boundary.
  On when: follows the positive configured value, resolving an omitted value to the documented package default.
  Measure: the AC3–AC4 non-default-setting checks produce the supplied number of distinct judgments per claim and compute the majority threshold from that count, even with missing results.

## Migration strategy and cutover criteria

There is no research-data migration: retained sources and existing reports stay where they are. No backup copy, new baseline, shadow workflow, observation period or parallel service is needed for an optional stage that never runs without explicit user intent. Existing valid user profiles continue to load; unset policy follows on-request behavior and performs no vote unless explicitly requested. Explicitly disabled policy continues to refuse requests.

The maintainer approved construction on 2026-12-21. The parent reconciles issue readiness and uses the pipeline. Approval does not authorize live configuration changes or bypass delivery. Real vote execution still needs an explicit user request for that run and existing execution-policy permission. Candidate verification may exercise deterministic logic with supplied data without authorizing live vote calls.

After merge/delivery: verify both eligible skills in both installed clients launch no vote without explicit request, including when they recommend one, and preserve that recommendation with a rationale in agent output and report. With on-request policy and user authorization, the configured checks may run; disabled policy refuses them. Returning policy to disabled prevents future vote dispatch and leaves completed evidence records intact. No live policy change is part of this planning delivery.

## Out of Scope

Rebuilding PR 523, automatic claim voting, replacing the separate reviewer, voting in quick, dev, feature or feedback research, parallelizing source discovery, adopting a vendor workflow, switching providers/models, enabling votes, changing production state, and proving voting accuracy against a new research benchmark.

## Evaluator Rubric

Runtime rubric: explicit-request authority, client parity, deterministic mechanics around evidence judgment, explicit failure outcomes, durable traceable evidence, no standing-session dependency and meaningful behavior checks. The acceptance criteria above define the feature-specific pass/fail contract.

## Further Notes

- Q1 settled on 2026-12-17 by the chief, relayed through the repository coordinator: distinguish supported/refuted/unverified, preserve evidence and dissent, and qualify or exclude unsupported claims. Fewer refutations than the configured strict-majority threshold does not establish support.
- Q2 settled on 2026-12-17 by the chief, relayed through the repository coordinator: deliver useful research marked vote-incomplete, name missing checks and affected claims, exclude unsupported decisive claims, and do not auto-retry or substitute self-review.
- Q3–Q5 settled on 2026-12-20 by the maintainer accepting the delivered recommendations and configuration summary: evidence-backed strict majority, ties disputed, missing results never lowering the threshold; positive whole-number counts without ceiling; knowledge-profile settings via setup; configurable defaults 10 claims and 3 verifiers. This acceptance confirms configuration details only.
- Knowledge-profile placement follows this explicit choice. AC2 requires glossary, setup and profile/research documentation to reflect this accepted placement in the same implementation change; the settings must not silently move to shared session configuration.
- Q6 settled on 2026-12-20 by the maintainer selecting request-only voting, with the amendment that both the agent and report flag a recommended voting round and explain why. A recommendation does not authorize voting. No further product question is needed to express that requirement; shared-understanding confirmation is recorded in decision 0002.
- On 2026-12-20 the maintainer amended the earlier Topic-only scope to include Research Sources and exclude quick, dev, feature and feedback research. This changes eligibility only. The same per-run request, counts, evidence and failure rules apply to both eligible skills in both clients.
- Construction, live configuration changes and per-run vote execution remain distinct from this product choice. A vote still requires an explicit user request.
- Fits one ticket: hippocampus#370. No breakdown or new implementation tickets are proposed. The explicitly requested repository file accompanies the parent-owned issue publication.
- Shared understanding and one independent review were requested in [decision 0002](https://github.com/coreyfloyd/hippocampus/blob/main/docs/decisions/0002-reply-confirm-if-this-captures-the-research-vote-design-or-c.md). The review of the earlier Topic-only candidate returned ITERATE with two Significant document findings: missing delivery/later checks and repeated defaults. Both are applied in this revision. No Fatal finding, decision disagreement or new user choice was reported. The reviewer could not read GitHub live and used the supplied decision plus repository sources; the author independently read the live decision and ticket. The maintainer declined a second review on 2026-12-20.
