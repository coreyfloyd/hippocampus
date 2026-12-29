# Owed-work recovery

Spec — 2026-12-29; spec review: PASS (one independent round); approval: recorded 2026-12-29.

Tracking: [hippocampus#699](https://github.com/coreyfloyd/hippocampus/issues/699), within [Keep session records accurate and recoverable](https://github.com/coreyfloyd/hippocampus/issues/734). This spec repairs owed-work filing and recovery; the parent’s other session-record work remains outside this spec.

## Problem Statement

An owed item can disappear after its ask fails, while another representation of the same ticket or a recorded mark incorrectly counts as settlement. A successful ask whose reply was lost can also be retried without its complete original request. Checkpoint publication can recover an ask without updating the carried work. Pickup, sweep and reports then disagree about what remains owed.

The original issue’s full scope and both follow-ups are included: [checkpoint recovery](https://github.com/coreyfloyd/hippocampus/issues/699#issuecomment-8119701735) and [original-request preservation](https://github.com/coreyfloyd/hippocampus/issues/699#issuecomment-8119803062). Existing activation-blocker reproductions are retained in [the evidence comment](https://github.com/coreyfloyd/hippocampus/issues/699#issuecomment-8190719384); planning does not repeat them.

## Solution

Preserve the original request and accept only evidence that settles the actual owed item. Reconcile the same result across the ledger, handoff, report and pickup, and make failure reports identify what failed. Repair the existing filing and recovery flows without adding a service, store or setting.

## User Stories

### <a id="s1"></a>S1 — Retry an ask without changing or duplicating it
As a user resuming work after a lost reply, I want the original request retried safely so my pending decision is neither changed nor filed twice.

### <a id="s2"></a>S2 — Recover owed work without losing it
As a user checkpointing or resuming work, I want an item carried until its required ask is proved saved, and removed consistently once recovery is proved.

### <a id="s3"></a>S3 — See an accurate continuation
As a user picking up work, I want the remaining items, next action and failure report to agree with the record while preserving work deliberately kept open.

### <a id="s4"></a>S4 — Retry within existing filing limits and consent
As a user running sweep or setup, I want retries to respect the existing new-ticket limit and probes to disclose their ability to create asks.

## Acceptance criteria

### [S1 — Retry an ask without changing or duplicating it](#s1)

- [ ] Capture the complete original ask request at its source and preserve it through writer asks, record updates, durable checkpoint, pickup and retry. Preserve explicit nulls distinctly from omitted optional fields; keep recommendation metadata separate; never reconstruct absent fields from prose.
  - Check: Controlled requests with explicit-null and omitted fields survive each route unchanged; metadata does not become request content.
  - Source: planner
- [ ] After a successful write loses its reply, retry uses the original writer’s identity and lock and yields exactly one ask. Older items lacking proof remain unresolved rather than risk a second write.
  - Check: A test-owned writer saves then loses its reply; checkpoint/reopen/pickup/retry finds the original ask with a write count of one. Missing original-request proof produces no second write and retains the item.
  - Source: planner

### [S2 — Recover owed work without losing it](#s2)

- [ ] With owed asks enabled, a recorded mark or any equivalent representation of the ticket cannot settle an item whose required ask remains unconfirmed. Match legacy text-only and identity-bearing copies consistently. With the setting disabled, valid ticket-only settlements work.
  - Check: Existing failed-ask fixtures cover recorded marks, short and URL ticket references, and legacy copies; unresolved work stays visible while enabled, and the corresponding valid ticket-only case settles while disabled.
  - Source: planner
- [ ] The durable-checkpoint report response may carry a root `settlements` array. Each row has exactly `identity` with `session_id`, `produced_at`, `type`, `text`; `disposition` of `filed`, `dropped` or `done`; and a non-empty `destination`, naming the ask or ticket, or a dropped reason. The array is per-item evidence, never aggregate counts. This is support for the durable-checkpoint report operation itself; commitments-read support alone proves nothing. Emit only for explicitly known supported package capability/version, from 0.23.0; omit for 0.22.0 or unknown support.
  - Check: Contract fixtures accept supported exact rows and omit the field for unsupported/unknown consumers; checkpoint rejects evidence that lacks its own supported operation/version context.
  - Source: planner
- [ ] A failed ask recovered during durable-checkpoint publication, without pickup, settles only on supported evidence matching the original identity and actual required destination. Reopened handoff, ledger, local report and next pickup agree; retry creates no duplicate ask.
  - Check: An end-to-end test-owned report adapter recovers the ask during publication, then all four surfaces show the same settlement and the ask store contains one write after retry.
  - Source: planner
- [ ] Legacy destination/count-only receipts and missing, stale, unsupported or mismatched per-item evidence leave the item carried. A report-publication receipt alone does not prove the ask was saved.
  - Check: Negative contract fixtures assert unchanged outstanding work and no settlement receipt for each invalid evidence class.
  - Source: planner

### [S3 — See an accurate continuation](#s3)

- [ ] Commitments reads cannot drop decisions, lessons, knowledge or commitments, matching catch-up policy. Valid progress/open-loop drops remain available, including explicit dropped legacy loops. Untyped loops can settle as filed or done when matching evidence proves their disposition.
  - Check: Test-owned responses exercise protected and permitted types and untyped loops; only permitted, evidenced settlements remove carried work.
  - Source: planner
- [ ] Pickup preserves a copy deliberately kept open, with owed asks both enabled and disabled. Settling another copy does not hide that deliberate continuation.
  - Check: A handoff containing a kept-open copy survives pickup in both setting states while an ordinary settled copy is removed.
  - Source: planner
- [ ] The wrap’s unfiled-items line, stored next action and pickup candidate list retain exactly the remaining items; repeated or nested item text cannot cut another item’s text.
  - Check: Output fixtures use repeated/nested text with one settlement and compare the displayed and stored continuation against the intended remaining work.
  - Source: planner
- [ ] Answered ask links are removed from successor handoffs; unanswered or unverified links remain available.
  - Check: Test-owned answered, unanswered and unavailable record responses produce the expected successor links across another pickup.
  - Source: planner
- [ ] Pickup verifies owed-ask filing prerequisites before writing ticket comments. When the ticket write succeeds but the owed ask fails, the report identifies the ask failure and retains the successful ticket receipt and outstanding ask.
  - Check: A missing ask prerequisite causes zero ticket comments; an ask failure after a ticket success reports those separate outcomes and retries only missing work.
  - Source: planner

### [S4 — Retry within existing filing limits and consent](#s4)

- [ ] Retrying an owed R5 item does not spend the sweep’s new-ticket quota. A genuinely new ticket still follows the configured quota, including a non-default quota.
  - Check: A fixture combines an existing-ticket ask retry with new candidates under a non-default limit; the retry consumes no new-ticket allowance and new writes stop at that limit.
  - Source: planner
- [ ] Setup explicitly discloses that the commitments-read probe can create real asks and respects the user’s permission before invoking that write-capable probe.
  - Check: Review the setup flow against the contract; with permission absent, the write-capable probe is not invoked; the approved path states the possible writes before invocation.
  - Source: planner
- [ ] Claude Code and Codex expose the same repaired behavior and contracts. Affected skill guidance, interface documentation and published process maps describe the repaired flows in the same change.
  - Check: Run applicable shared CLI fixtures through both provider adapters, check generated views/references, and review each affected documented flow against its behavior.
  - Source: planner

## Simplest design

Reuse the existing original-item identities, writer lookup/write, owed-ask bookkeeping, settlement receipts, ledger and handoff. Original-request preservation is required by S1; exact per-item publication evidence and synchronized carry are required by S2; existing continuation and filing paths cover S3; existing sweep quotas and setup permission cover S4. No new independent persistence, background process or user option is needed.

A smaller pickup-only patch fails S2 because recovery must work during checkpoint publication before pickup. Rebuilding an ask from its visible text fails S1 because optional fields, explicit nulls and original writer identity cannot be inferred safely. Aggregate publication counts cannot meet S2’s per-item evidence requirement.

## What stops working

Recorded-only and ticket-only bypasses can no longer erase an unconfirmed owed ask while the feature is enabled. Protected item types can no longer be dropped by a commitments response. Unproved legacy requests cannot be resent speculatively. Destination/count-only publication receipts cannot settle work. Setup cannot run a write-capable probe without the required disclosure and permission.

## Guardrails

Keep owed asks off. Do not change activation or release gates. Do not reconstruct an original request or infer checkpoint support from commitments support. Preserve concurrent work. No production writes are evaluation probes. Session features remain unreleased: do not add aliases, migration code or compatibility paths; the explicitly required handling of older evidence is refusal and retention, not reconstruction.

## Data Model

One preserved original request is one ask as supplied at its source, including its writer identity and optional-field presence. Recommendation metadata is separate from that request. One settlement row is evidence for one original session item and one disposition/destination. The existing ledger and handoff retain unresolved items and their receipts.

## Architecture Decisions

Repair existing paths. The adapter owner and approval coordinator agreed that the durable-checkpoint report uses the existing optional settlements row shape with explicit operation/version support, supported from 0.23.0 and omitted for unknown support or 0.22.0. The existing publication receipt continues to prove publication only. This agreement does not authorize activation.

## Documentation consulted

None for new third-party dependencies. The package’s current interface, glossary, filing and session guides, existing settlement contract and linked issue requirements supply the domain contract; this work adds no external API or dependency.

## Testing Decisions

Use existing CLI/subprocess fixtures with temporary state, configuration and record stores. Observe report output, persisted ledger, reopened handoff, next pickup and writer call counts. Exercise both provider adapters. Do not reproduce already-recorded blockers again during planning; implementation turns those scenarios into regression checks. Review setup guidance as configuration, rather than pinning its wording in tests.

## Checks

### Checked at delivery

- S1–S4: focused behavioral tests described beside the criteria, with test-owned writers and adapters; failed replies, retries and invalid evidence included.
- Repository quick checks: diff whitespace, generated release metadata, fold names, public documentation and skill surface. Full suite runs in pull-request CI, not locally.
- Independent implementation review and acceptance/quality evaluation pass before merge. Keep linked evidence on the owning tickets.
- Scan the entire pushed range for private repository names, personal paths and private hostnames before every push.

### Measured later

None.

## Live check

None. No setting or scheduled job is added. The existing owed-asks setting remains off by decision; enabling it is outside this spec.

## Migration strategy and cutover criteria

No service migration, new deployment or data-store cutover. Unproved older requests/evidence remain carried. Delivery requires passing focused regression and contract checks, independent review/evaluation and existing merge gates. The separate existing release and activation approvals remain unchanged; source merge is not permission to enable the feature. No new observation window, soak or production probe is introduced.

## Outcome placement

Keep repository-local milestone 7, **Resume work without lost records or idle loops**: its exit requires checkpoint, pickup and filing to preserve outstanding work and decision answers and report incomplete filing accurately. This work is necessary to that outcome. Other open milestones cover public launch, absorb source closure, installation/upgrades, Windows, lesson delivery, trusted knowledge, release verification and generic mechanism adoption; they do not replace this recovery outcome. Preserve the existing parent relationship with the session-record epic. Same-repository slices inherit milestone 7; external adapter delivery remains with its existing owner and tracker.

## Run directions

- Prioritize function: “Prioritize the work over the pipeline working properly. Make sure all the rules to improve function and the agent system are moving first” (maintainer, 2026-12-29).
- Native execution: “Start using native workflows. Spin up more orchestrators as needed” (maintainer, 2026-12-29). One ticket per native child, live configured roles, independent review and evaluation before merge; existing admin-merge grants unchanged.
- Priority: “The Hippocampus fixes for your own function are P1. They need to be going right now. Get that all moving.” (maintainer, 2026-12-29).
- Planning direction confirmed through the approval coordinator, 2026-12-29: four slices, protected drop types, owed asks off, unchanged activation/release gates, one independent spec review. Route remaining spec and breakdown approval through that coordinator; no generator before approved spec.

## Out of Scope

Enabling owed asks, publishing a release, changing release/merge authority, adding a new record store/service, redesigning the execution pipeline, and unrelated session-record work. Adapter implementation remains with its integration owner; this spec defines the shared behavior and requires contract agreement.

## Evaluator Rubric

Runtime rubric: correctness, failure retention, trust-boundary validation, duplicate-free retry, both-provider parity, observability and durable evidence. No numeric spec-review rating.

## Further Notes

The approved implementation slices are [hippocampus#753](https://github.com/coreyfloyd/hippocampus/issues/753), [hippocampus#754](https://github.com/coreyfloyd/hippocampus/issues/754), [hippocampus#755](https://github.com/coreyfloyd/hippocampus/issues/755), and [hippocampus#756](https://github.com/coreyfloyd/hippocampus/issues/756). Their approved integration order and gates are in the [execution plan](2026-12-29-owed-work-execution-plan.md).

Decision provenance: the approval coordinator confirmed the four-slice direction and protected types at 8:36 AM MST on 2026-12-29; settled checkpoint contract at 8:46 AM MST; the complete exact approval evidence is retained in the session’s private decision record. That initial direction authorized drafting and review; the later approval below authorizes native implementation.

Independent review: [full report](../reports/2026-12-29-699-spec-review.md), PASS with no material defects or open product questions. External report-adapter integration is separately tracked by its owner and required before final end-to-end recovery acceptance; no private tracker reference is published here.

Approval: the approval coordinator approved spec commit `b9c92b7` on 2026-12-29 under the maintainer’s P1 direction and explicitly authorized native implementation. Activation and release stay separate. Exact provenance is retained in the private approval record; this line records the decision without exposing its private tracker.


## Engineering transport agreement

The report sender includes optional root `package_version`, read from the executing package installation's own `VERSION` for this invocation. The request remains `{operation: "report", kind: "durable_checkpoint", package_version: "0.23.0", report: {...}}`; the version shown is illustrative, not a sender constant. Unknown/unreadable/invalid version supplies no support proof. The consumer omits root response `settlements` for absent, unknown, invalid or unsupported versions and for 0.22.0. Known numeric versions from 0.23.0 support the agreed response on this operation; no additional flag is added.

The existing report consumer rejects additional root fields. Its receiver update must be available before the eventual package sender rollout. Source work may integrate separately, while existing deployment, release and activation gates remain unchanged. An old receiver's refusal retains owed work and reports publication failure; it must not trigger an alternate publication that risks duplicates. No production write probe is introduced.

The preserved original-request proof travels inside the existing carried item/filing data in `report.unfiled` and `report.items`; no new root envelope is introduced. Exact preserved-request semantics are owned by the original-request slice and must be consumed without reconstructing missing fields or translating an original request into an older schema. The adapter and package owners retain final cross-package verification. This agreement clarifies engineering transport; acceptance criteria are unchanged.

The four-slice breakdown and execution plan were separately approved and published on 2026-12-29.
