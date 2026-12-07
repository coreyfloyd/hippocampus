# Release candidate: 0.16.11

## Scope

Package the change merged since 0.16.10: the rule that decides when a scheduled durable pass is due ([hippocampus#395](https://github.com/coreyfloyd/hippocampus/issues/395) through [PR402](https://github.com/coreyfloyd/hippocampus/pull/402)). This preparation changes package version metadata and this release record.

This is a patch release. It does not announce the Public launch milestone.

## Included

- New command `handoff.py durable-due --session-id ID --harness claude|codex --enrolled TIME [--last-pass TIME]` prints whether a scheduled durable pass is due for a running session: `idle` when the session has been quiet for 50 minutes with activity since its last pass, `active` when 4 hours have passed since the last pass and the session was active in the last 50 minutes, otherwise nothing. Unattended sessions are reported as excluded. Thresholds are flags. When the transcript cannot be read it reports an error and exits non-zero, so a scheduler never sends on unknown activity.
- A pass's own turns are never counted as activity, including the rows a tool writes just before the pass prompt, so a quiet session gets at most one pass per quiet period.
- The Codex transcript reader also reads the prompt rows current Codex versions write. Keep-warm shares that reader, so on current Codex it now sees real prompts; more text Codex injects as user messages is ignored.
- The pre-compaction save is unchanged: it still writes the handoff, also during a pass, and files nothing.

## Migration

No data migration. The command is a seam for a scheduler adapter; nothing in the package calls it on a timer.

## Compatibility and operational boundaries

Claude Code and Codex use the same command; only the transcript shape differs. Handoff and ledger formats are unchanged. The command reads the session transcript and writes nothing.

## Verification and publication state

Each change passed CI on its pull request before merge. The runbook checks were run against the preparation commit in an isolated home; results are in the release-session evidence.

Signed after the maintainer's SIGN on 2026-12-07 and published at 00:09:55Z as [v0.16.11](https://github.com/coreyfloyd/hippocampus/releases/tag/v0.16.11): annotated tag at commit `e4281ca51bb74457e53e3c56374a82a3781f8b6d`, six assets (the archive, its checksum and detached signature, the public key, `install-release.sh` and `verify-release.sh`). Archive SHA256 `8960e133459ab2010927d2b71db95297708d1e43b96cbbea882342899e56d880`; checksum-file SHA256 `badc7335815ea6145a98a6ac160f9145d687631ebe0bad5e3983f87154eeab25`. A fresh download of the public assets matched the frozen candidate and passed `verify-release.sh` against the pinned fingerprint.

## Release-note draft

Hippocampus 0.16.11 adds `handoff.py durable-due`, the rule a scheduler uses to time durable checkpoints: a pass runs after 50 quiet minutes, while the prompt cache is still warm, or after 4 hours of continuous activity, and never because of a pass's own turns. Keep-warm on current Codex versions now sees your prompts. This patch changes no handoff or ledger format and does not announce the Public launch.
