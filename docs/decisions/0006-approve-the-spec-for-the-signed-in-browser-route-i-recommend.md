# 0006. *Approve the spec for the signed-in browser route?* I recommend *BUILD*.

- Date: 2026-12-22
- Status: active
- Scope: repository coreyfloyd/hippocampus
- Decided by: U0BLBF1TXEG
- Approval: slack:C0CRV70N5UN:1797953440.402999

## Decision

Build. One thing that may impact this. I am implementing logged in browsing on the new isolated node - that will be the route eventually so making sure that is possible in this spec

## Options considered

- BUILD
- CHANGE
- HOLD

## Why

*Approve the spec for the signed-in browser route?* I recommend *BUILD*.
Scope: [coreyfloyd/hippocampus#2](https://github.com/coreyfloyd/hippocampus/issues/2), the profile browser route that lets a skill read a signed-in page (Reddit, a paywalled article) through your own browser instead of a bare fetch. This is a decision (answer_kind: decision); it is the step after the two reviews you authorized in [this thread](https://flying-jalapeno.slack.com/archives/C0CRV70N5UN/p1797862747396439): REVIEW (first review, found three gaps, spec revised) and RECHECK (second review of the revision).
Result of the second review: CONDITIONAL PASS. The only finding was a documentation gap, which is filed as [coreyfloyd/hippocampus#588](https://github.com/coreyfloyd/hippocampus/issues/588) (identify which evaluation rubric applies). The spec itself has not changed since that review. Nothing has been built and no browser has been opened.
Reply *BUILD* to approve the spec; the pipeline starts implementation and you get one notice when the pull request merges.
Reply *CHANGE* with what you want changed; the spec goes back to the planner and nothing is built.
Reply *HOLD* to leave it paused with nothing started.
Searched before asking: this thread, panel inbox and asks, decision records, tickets 2 and 588 (Dec 21 to Dec 22, 8:10 AM MST). Your earlier answers authorized the reviews only; no approval of the spec exists.

<!-- [record-identity:v1:af8880dfdf65170f836181ac832e764eb3ba55e4a83588cde00de40c352c7327] -->
