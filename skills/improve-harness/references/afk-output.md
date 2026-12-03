# AFK output

Read from `../SKILL.md` (improve-harness).

**AFK output — one proposal per placement decision.** By default, emit each as
a `lesson` item for the checklist to carry in the handoff, not one per surface.
Without an override, do not file tickets. Never self-approve or apply proposals.
Include the full proposed text or diff, target file and section, and grounding
evidence, plus the user's complete choices in `choices`. Keep the full proposal
and choices at any length through checkpoint, compaction, pickup, and wrap.
A memory move includes the memory file, target, proposed text,
grounding, and deletion of the original as one proposal. A new-skill lesson carries
its six parts and `new_skill: true`.

A lesson routing's configured durable sink overrides this default: file the full
proposal there, including tickets when explicitly configured, and report its
receipt. This preserves user-owned proposal routing for headless runs too.
Without a configured sink, an unattended interactive session carries `lesson`
items in its handoff. Factory sessions and subagents never write handoffs or run
the checklist: return the full `lesson` items to the parent or caller for durable
retention. With no parent or sink, report the persistence blocker alongside the
full proposals; do not claim they were saved or will reach interactive review.

For carried items, the checklist's native `lessons` step presents them at the next interactive
`/hippocampus:improve-harness` run; retain pending items until approved and applied. This
reaches only sessions that resume the handoff, not unrelated future sessions.
