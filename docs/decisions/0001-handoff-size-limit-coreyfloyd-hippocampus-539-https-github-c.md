# 0001. *Handoff size limit ([coreyfloyd/hippocampus#539](https://github.com/coreyfloyd/hippocampus/issues/539)): the pipeline build used all 3 review rounds and one real bug is left. Reply RETRY, ABANDON or HANDOFF.*

- Date: 2026-12-17
- Status: active
- Scope: repository coreyfloyd/hippocampus
- Decided by: U0BLBF1TXEG
- Approval: slack:C0CRV70N5UN:1797496799.302759

## Decision

HANDOFF

## Options considered

- RETRY
- ABANDON
- HANDOFF

## Why

*Handoff size limit ([coreyfloyd/hippocampus#539](https://github.com/coreyfloyd/hippocampus/issues/539)): the pipeline build used all 3 review rounds and one real bug is left. Reply RETRY, ABANDON or HANDOFF.*
Decisions: dec-827ec526096162a9845c194b said bring this to you, because the bug can lose data. dec-67f1f70dd75829faf071e51c compared the options and was unsure; its top score went to merging the code switched off, with the bug as a follow-up ticket.
What this is: code that keeps the chief's handoff file under its item limit by leaving extra items out of the file while keeping them in the session record. You asked for this on 2026-12-17 as code enforcement, not rules. It ships switched off, so nothing changes until you turn it on.
The bug: when two different copies of one item exist and only one makes it into the file, an ordinary checkpoint can drop the other copy for good, with no record. The checkpoint that runs before compaction keeps every copy; the ordinary one doesn't.
• HANDOFF (the chief and I recommend this): the pipeline stops and pushes its branch. An interactive session fixes this one bug test-first and opens the PR, to merge switched off. Why: the 3-round limit means another pipeline round isn't allowed, so the pipeline can't finish this job.
• RETRY: one more pipeline round with this exact finding. It goes past the 3-round limit.
• ABANDON: stop. The handoff keeps growing past its limit, and the ticket goes back to planning.
Searched before asking: the chief's AGENTS.md and charter, the Slack inbox and reply drafts, 2026-12-16 to 2026-12-17 06:07Z. No earlier answer from you on this run.

<!-- [record-identity:v1:de4983fca9105a3227545d42283dea304d54edef0ba2616668bc2840da1aa90d] -->
