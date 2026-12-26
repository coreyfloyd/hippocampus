# 0032. Fix idle-session checkpoints during the pause and release to all machines

- Date: 2026-12-26
- Status: active
- Scope: repository coreyfloyd/hippocampus
- Decided by: Corey
- Approval: https://slack.com/archives/C0CGA9P041E/p1798260514420909?thread_ts=1798214994.443419&cid=C0CGA9P041E

## Decision

Build the idle-session durable checkpoint fix now, during the usage pause, and release it to all machines when ready.

## Options considered

- CKPTSTOP: stop durable checkpoints for idle paused sessions
- CKPTFIX: allow this one Hippocampus fix during the pause

## Why

His words: "Fix. And you can release this to all machines when ready."

<!-- [record-identity:v1:9858392fbda82c7fb9be224ba716864e6c8b505cfbbe58703886196b61354c1d] -->
