# 0002. Reply CONFIRM if this captures the research-vote design, or CHANGES with what to change.

- Date: 2026-12-20
- Status: active
- Scope: repository coreyfloyd/hippocampus
- Decided by: U0BLBF1TXEG
- Approval: slack:C0CRV70N5UN:1797746663.636989

## Decision

confirm, run a review

## Options considered

- CONFIRM
- CHANGES

## Why

Reply CONFIRM if this captures the research-vote design, or CHANGES with what to change.

D1 — Deep research in Claude Code and Codex runs the vote only when you explicitly request one for that run. When recommending voting, both the agent response and research report flag it and explain why. A recommendation never starts a vote. Ordinary runs do no voting; an explicitly disabled profile policy also blocks requested voting.

D2 — Setup keeps configurable claim and verifier counts in your knowledge profile, defaulting to 10 claims and 3 verifiers. Each is a whole number at least 1, without a ceiling. An evidence-backed strict majority removes a claim; ties stay disputed and missing results never lower the threshold. Work scales with the two counts multiplied together.

D3 — The separate adversarial reviewer and catalog checks stay. Voting keeps evidence and dissent, distinguishes supported/refuted/unverified claims, and returns useful partial research with missing checks identified when voting cannot finish. Unsupported decisive claims cannot justify a recommendation; no automatic retry or self-review replaces missing checks.

D4 — Implementation must match in both clients and reconcile glossary, setup, profile and research documentation. Verification covers requests and policy, recommendations in both agent response and report without automatic dispatch, non-default counts, ties, missing results and installer checks. No new testing service is needed.

This preserves [your December 13 integration choice](https://slack.com/archives/C0CGA9P041E/p1797174480630979) and your “your recs” / “Option A but also…” answers in this thread. (validated: original integration answer, your replies and revised planner candidate)

CONFIRM confirms shared understanding only. CHANGES requests a revision. Neither approves the final spec, starts a build or activates voting. After confirmation, the planner will offer the optional independent spec review and bring the final spec for approval.

<!-- [record-identity:v1:7ccc8ccf3c0bb2a6c59588cc8798edcdef49e6ce031d600bd63e7dc065ae2421] -->
