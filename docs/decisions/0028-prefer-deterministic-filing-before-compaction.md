# 0028. Prefer deterministic filing before compaction

- Date: 2026-12-18
- Status: active
- Scope: repository coreyfloyd/hippocampus
- Decided by: Corey
- Approval: https://slack.com/archives/C0CRV70N5UN/p1797610144448069?thread_ts=1797606029.371149&cid=C0CRV70N5UN

## Decision

Corey 2026-12-18 16:09Z: goal for hippocampus is to do as much work deterministically as possible. Also: the durable pass runs after 50 quiet minutes to beat prompt-cache expiry and idle compaction; that why must be recorded.

## Options considered

- None recorded

## Why

His words: "We should know that is a goal: to do as much work deterministically as possible." On the 50 minutes: "it's trying to beat the caching falling out and the idle compaction".

<!-- [record-identity:v1:6c8520d56d397b217b8de2aef4c05aa51eb3ecdc8b171c63c07dcdc9a1af2ac6] -->
