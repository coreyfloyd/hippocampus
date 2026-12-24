# 0029. Avoid unnecessary agent wakes

- Date: 2026-12-18
- Status: active
- Scope: repository coreyfloyd/hippocampus
- Decided by: Corey
- Approval: https://slack.com/archives/C0CRV70N5UN/p1797610816453029?thread_ts=1797606029.371149&cid=C0CRV70N5UN

## Decision

Corey 2026-12-18 16:21Z: making code deterministic is a general standing order for everything built, not a reason to redesign approved specs; no other #540 changes; keep the sweep as explained; avoid wakes that waste tokens unless the checks are deterministic.

## Options considered

- None recorded

## Why

His words: "that's a general standing order that should be looked for in everything that we build. That is for sure but I don't know that that means redesign when you're doing things".

<!-- [record-identity:v1:616c8eff3841570517c483c7a6af623b0e7c2051b5f27a212a59ed65ca1c766a] -->
