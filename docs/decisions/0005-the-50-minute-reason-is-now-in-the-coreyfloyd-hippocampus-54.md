# 0005. *The 50-minute reason is now in the [coreyfloyd/hippocampus#540](https://github.com/coreyfloyd/hippocampus/issues/540) spec, and nothing else changed. Reply `APPROVE` or `CHANGES` here.*

- Date: 2026-12-21
- Status: active
- Scope: repository coreyfloyd/hippocampus
- Decided by: U0BLBF1TXEG
- Approval: slack:C0CRV70N5UN:1797864496.196299

## Decision

Approve

## Options considered

- APPROVE
- CHANGES

## Why

*The 50-minute reason is now in the [coreyfloyd/hippocampus#540](https://github.com/coreyfloyd/hippocampus/issues/540) spec, and nothing else changed. Reply `APPROVE` or `CHANGES` here.*
Added criterion: the glossary entry for the scheduled durable pass and the session guide record why the pass is due after 50 quiet minutes (20 for Codex). The pass runs before the prompt cache expires (about an hour after the last activity) and before the idle session is compacted, so it works from cached context that hasn't been compacted yet. The "when a pass is due" section of the interface doc states the same reason or links to the glossary.
Everything else is as summarized in my approval message above: decisions are checked when they're saved, carried decisions are counted, the sweep keeps its record lookup, and the pre-compaction save stays lightweight.
• APPROVE: I mark the spec approved, and it's built through the pipeline after [coreyfloyd/hippocampus#539](https://github.com/coreyfloyd/hippocampus/issues/539) merges.
• CHANGES: tell me what to change.

<!-- [record-identity:v1:d9fe04084846fbd6417d9f9223c73caa659455cdc0fe22a36c102af1de4826ba] -->
