# Owed-work recovery — approved ticket breakdown

Breakdown check: no gaps. All four stories and all 14 acceptance criteria in the [approved spec](2026-12-29-owed-work-recovery.md) are assigned below. Every slice copies its criteria, check methods and Source lines unchanged, plus the common guardrails, migration decisions and delivery checks. Publication approved by the approval coordinator on 2026-12-29; exact decision retained in the session decision record.

## Outcome and placement

Users can checkpoint, resume and retry owed work without losing the original request, erasing an unconfirmed ask or duplicating a successful write. All four package slices belong under [hippocampus#699](https://github.com/coreyfloyd/hippocampus/issues/699), retaining that issue’s parent [hippocampus#734](https://github.com/coreyfloyd/hippocampus/issues/734), and inherit repository-local milestone 7, **Resume work without lost records or idle loops**. This recovery behavior is necessary for that milestone’s exit. The other open milestones concern launch, installation, absorb, Windows, lessons, trusted knowledge, verification and generic mechanisms; none replaces this recovery outcome. No new milestone or parent is proposed.

The external report adapter has its own integration owner and ticket outside this public repository. It is required for final recovery acceptance; package fixtures can establish the contract before that integration is delivered. Private tracker names and addresses are not published here.

Common publication labels: `type/enhancement`, `platform/runtime`, `priority/p1`, `spec/thorough`, `model/default`, `llm/default`, `dispatch/tbd`, `status/backlog`. The approved parent supplies readiness and P1 authority; the supported interactive route is recorded before activation. This repository has no area-label family. No label or implementation assignment is inferred from draft list positions.

## Published slices

### [hippocampus#753](https://github.com/coreyfloyd/hippocampus/issues/753) — Preserve original asks through retry

- Delivers the full first story: capture the original request at source, retain optional-field presence and separate recommendations through writer asks, record, checkpoint and pickup; retry uses original writer identity/lock and yields one ask after a lost reply; insufficient proof stays unresolved.
- Spec coverage: first story, both of its canonical criteria; common both-provider/documentation criterion applies to this slice’s changed flow.
- Closure blockers: none — can start after the native route is recorded.
- Integration order: first. Later slices consume its preserved-request behavior.
- Evaluation seam: `original-request-retry`, this slice alone. It is independently observable with a writer that saves then loses its reply, without depending on checkpoint-publication recovery.
- Placement and labels: common parent, milestone and labels above.

### [hippocampus#754](https://github.com/coreyfloyd/hippocampus/issues/754) — Reconcile owed-work settlement evidence

- Delivers the full second story: guard recorded/ticket-reference bypasses, match legacy copies, honor setting-off settlement, accept the agreed checkpoint per-item contract and reconcile recovered asks across ledger, reopened handoff, local report and later pickup; reject insufficient evidence without duplicate writes.
- Spec coverage: second story, all four canonical criteria; common both-provider/documentation criterion applies to this slice’s changed flow.
- Closure blockers: no package ticket closure dependency. The external adapter must be delivered for final real integration acceptance.
- Integration order: after [hippocampus#753](https://github.com/coreyfloyd/hippocampus/issues/753) is integrated and verified. Both change request preservation, handoff/checkpoint and ask bookkeeping; the recovery test consumes [hippocampus#753](https://github.com/coreyfloyd/hippocampus/issues/753)’s original-request guarantee.
- Evaluation seam: `checkpoint-settlement-recovery`, this slice alone, on the integrated [hippocampus#753](https://github.com/coreyfloyd/hippocampus/issues/753) base. A test-owned report adapter makes its complete publication-to-pickup behavior independently verifiable; real adapter acceptance is retained for the parent.
- Placement and labels: common parent, milestone and labels above.

### [hippocampus#755](https://github.com/coreyfloyd/hippocampus/issues/755) — Keep pickup continuation and filing accurate

- Delivers the full third story: protected drop types, evidenced untyped settlements, deliberate kept-open copies, exact remaining-item text and candidates, answered-link pruning, prerequisites before ticket comments, and separate successful-ticket/failed-ask reporting.
- Spec coverage: third story, all five canonical criteria; common both-provider/documentation criterion applies to this slice’s changed flow.
- Closure blockers: none between package tickets; no closure-based native edge is invented.
- Integration order: after [hippocampus#754](https://github.com/coreyfloyd/hippocampus/issues/754) is integrated and verified. Both change pickup settlement filtering and its handoff/checklist representations; this slice must evaluate the already-repaired settlement behavior.
- Evaluation seam: `pickup-continuation`, this slice alone, using complete pickup/output/persistence fixtures on the integrated base.
- Placement and labels: common parent, milestone and labels above.

### [hippocampus#756](https://github.com/coreyfloyd/hippocampus/issues/756) — Respect sweep quotas and setup probe consent

- Delivers the full fourth story: owed R5 retries spend no new-ticket quota, genuinely new tickets follow the configured limit including a non-default limit, and setup discloses and obtains permission for a write-capable commitments probe. Complete both-provider, interface, skill and published-map parity for all affected flows, reviewing each earlier slice’s documentation as well.
- Spec coverage: fourth story, all three canonical criteria. The common parity criterion is also copied into [hippocampus#753](https://github.com/coreyfloyd/hippocampus/issues/753)–[hippocampus#755](https://github.com/coreyfloyd/hippocampus/issues/755) so their affected guidance ships with their behavior.
- Closure blockers: none between package tickets.
- Integration order: after [hippocampus#755](https://github.com/coreyfloyd/hippocampus/issues/755) is integrated and verified. Sweep consumes the shared original-request/ask filing paths changed earlier; all slices touch shared interface and filing guidance. Sequential integration prevents overlapping writers and lets the final parity check cover the actual combined result.
- Evaluation seam: `sweep-setup`, this slice alone. Quota behavior and permission-before-probe are observable in isolated sweep/setup fixtures; configuration wording is reviewed rather than pinned by tests.
- Placement and labels: common parent, milestone and labels above.

## Execution plan

Approved: 2026-12-29. The approval coordinator approved this breakdown and execution plan; spec and native build approval were already recorded.

- **Order:** [hippocampus#753](https://github.com/coreyfloyd/hippocampus/issues/753), [hippocampus#754](https://github.com/coreyfloyd/hippocampus/issues/754), [hippocampus#755](https://github.com/coreyfloyd/hippocampus/issues/755), [hippocampus#756](https://github.com/coreyfloyd/hippocampus/issues/756), each integrated and verified before the next begins, for the shared paths named above. These are integration-order lines in each ticket, not closure blockers: epic tickets remain open until the complete change reaches main. No false native closure dependency prevents the next slice from starting.
- **How many at once:** Run every independent frontier within current capacity. These four generators share paths and therefore run in the stated order; the separately owned external adapter may progress independently. One ticket per child, as directed.
- **Approvals needed:** The written spec and native build are already approved through the approval coordinator. This concrete breakdown/publication decision is approved. The slices inherit the parent spec without further spec/build asks. Activation and release approvals remain separate.
- **Change type:** Carrying out the approved specification, with unchanged acceptance criteria; readiness is inherited from the approved parent. Native execution retains repository safety, public-content rules and both-provider parity.
- **Merge rules and waits:** Integrate slice branches into `epic/699-owed-work-recovery` only after independent review and acceptance/quality evaluation. Reconcile the epic tip before each evaluation. Open one epic pull request to main; apply repository checks, CI and existing bounded administrator-merge authority. No release, deployment or setting enablement is part of this plan.
- **Expected pauses:** External adapter delivery may hold final integration acceptance; duration belongs to its owner. CI/merge waits follow existing repository gates. No new soak or observation delay.
- **Run directions:** Prioritize functional work over pipeline repair; use native visible children with live role settings; preserve concurrent edits; one ticket per child; independent review and evaluation before merge; retain existing administrator-merge grants. Route unresolved decisions and completion through the approval coordinator. Keep owed asks off and existing activation/release gates unchanged. Preserve exact criteria and use the existing audit/reproduction evidence rather than repeat planning tests. One independent spec review has passed; another is not requested.
- **Expected finish:** Unknown. There is no validated duration for the four slices, external adapter integration or current review/CI capacity; this plan invents none.

## Coverage and connection check

- The original-request story maps to [hippocampus#753](https://github.com/coreyfloyd/hippocampus/issues/753); the checkpoint/settlement story to [hippocampus#754](https://github.com/coreyfloyd/hippocampus/issues/754); the pickup/continuation story to [hippocampus#755](https://github.com/coreyfloyd/hippocampus/issues/755); sweep/setup to [hippocampus#756](https://github.com/coreyfloyd/hippocampus/issues/756). All 14 criteria and their checks/sources are retained. Shared both-provider/documentation coverage appears in each affected slice and receives a final combined check in [hippocampus#756](https://github.com/coreyfloyd/hippocampus/issues/756).
- Original writer identity/request preservation connects [hippocampus#753](https://github.com/coreyfloyd/hippocampus/issues/753) to [hippocampus#754](https://github.com/coreyfloyd/hippocampus/issues/754); exact settlement receipts connect [hippocampus#754](https://github.com/coreyfloyd/hippocampus/issues/754) to [hippocampus#755](https://github.com/coreyfloyd/hippocampus/issues/755); the same ask-filing paths connect the earlier slices to [hippocampus#756](https://github.com/coreyfloyd/hippocampus/issues/756). These are explicit integration orders because closure waits for the epic, not native closed-ticket dependencies.
- Each seam is independently observable on the integrated base: request retry, publication recovery, continuation accuracy, and sweep/probe behavior. Combining all into one evaluation would obscure separately verifiable slice acceptance; the final epic still receives its required integrated evaluation.
- No migration, new store/service/setting, release, activation, or unrelated parent work is added. All before-merge checks remain runnable at delivery; `Measured later: None` and `Live check: None` carry into every slice.
