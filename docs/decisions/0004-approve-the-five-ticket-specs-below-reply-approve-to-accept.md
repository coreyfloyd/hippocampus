# 0004. *Approve the five ticket specs below?* Reply *APPROVE* to accept all five as described, or *CHANGES* with the item and what to revise. I recommend APPROVE. This accepts the four shipped fixes as scoped and authorizes resuming the handoff repair after its checks. It leaves spill mode off.

- Date: 2026-12-20
- Status: active
- Scope: repository coreyfloyd/hippocampus
- Decided by: U0BLBF1TXEG
- Approval: slack:C0CRV70N5UN:1797752222.667859

## Decision

Approve

## Options considered

- APPROVE
- CHANGES

## Why

*Approve the five ticket specs below?* Reply *APPROVE* to accept all five as described, or *CHANGES* with the item and what to revise. I recommend APPROVE. This accepts the four shipped fixes as scoped and authorizes resuming the handoff repair after its checks. It leaves spill mode off.

[On December 18 you chose to keep the fixes and merge the installer](https://slack.com/archives/C0CRV70N5UN/p1797607000403269). [On December 20 you clarified that each build needs an approved spec](https://slack.com/archives/C0CRV70N5UN/p1797749766553039). Those merge decisions stand. These are the acceptance rules from the investigations and branch review.

• *A — [coreyfloyd/hippocampus#529](https://github.com/coreyfloyd/hippocampus/issues/529).* A durable checkpoint carrying items rejects an empty filing set. Keeping an item requires a valid index, a reason and no filing rule. Invalid rows reject the whole set before writes. A partial set leaves omitted items carried and reported.
• *B — [coreyfloyd/hippocampus#165](https://github.com/coreyfloyd/hippocampus/issues/165).* Within one call, copies of a lesson share one outcome. The lowest numeric assessment index controls whether to apply once, skip or ask. Different identities stay independent. Existing validation and failure handling stay.
• *C — [coreyfloyd/hippocampus#522](https://github.com/coreyfloyd/hippocampus/issues/522).* Count duplicate copies only once toward the sweep batch. Track a maximum wait for decisions separately. The released fix frees slots but cannot guarantee when a decision surfaces. Choose CHANGES if this ticket must guarantee a wait limit.
• *D — [coreyfloyd/hippocampus#536](https://github.com/coreyfloyd/hippocampus/issues/536).* Record trust for the installed release in the selected account, preserve unrelated settings and retry detected concurrent edits. A competing edit between the final check and replacement can still be lost. No loss was observed. Choose CHANGES to require closing that gap. Natural overnight verification stays open.
• *E — [coreyfloyd/hippocampus#539](https://github.com/coreyfloyd/hippocampus/issues/539).* You chose handoff on December 17. Keep report-only as the default. If separately enabled, spill keeps copies together, prioritizes this session and then newest items, and stops at the first group that won’t fit. Empty slots are allowed. Items that cannot spill stay even above the limit. Every copy must remain recoverable until valid settlement. Integration, preservation checks and the eight-second timing check still gate delivery.

(validated: ticket histories, release source, repair branch and planner’s 26 passing regression tests)

<!-- [record-identity:v1:cd2e09603e3ef8b8143b5f747b42485c389fa262ce8b867ed8907a46a89e93ff] -->
