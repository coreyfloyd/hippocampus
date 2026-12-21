# Release candidate: 0.20.0

## Scope

Prepare the next minor package for Claude Code and Codex from the complete range since v0.19.2. It includes optional carry spilling, optional research voting, decision validation and evidence-backed settlement, regression repairs, and the accompanying documentation and decision records. This is release preparation, not publication or an announcement of the Public launch milestone.

## Included

- Optional carry spilling bounds written open loops while preserving ledger copies and original identities. Copies of one identity stay together; unretained items and items explicitly kept by filing remain written. Pickup, prune, checklist reports, durable filing and sweep account for spilled items; spilling does not settle them ([PR572](https://github.com/coreyfloyd/hippocampus/pull/572)). See the [shared interface](INTERFACE.md) for selection and filing details.
- Research Topic and Research Sources offer an optional per-claim vote after an explicit request for that run. Knowledge setup configures policy, claim limit and verifier count. Evidence-backed majority refutations remove claims, while uncertainty and incomplete checks remain visible. Topic retains its separate reviewer; Sources adds no reviewer ([PR573](https://github.com/coreyfloyd/hippocampus/pull/573), [claim-vote procedure](skills/research-sources/references/claim-vote.md)).
- Agent-supplied checkpoints validate carried decisions against their record-write route without checking approval. Invalid decisions remain retained and the handoff is written, but the command exits 1. Incomplete inherited decisions produce a count; automatic pre-compaction and stop skeleton writes skip those checks. Evidence-backed R1 settlement records applied lessons, captured knowledge and recorded decisions; missing evidence retains the item. Catch-up preserves unresolved R1 judgments, and sweep receipts preserve source-derived identities ([PR578](https://github.com/coreyfloyd/hippocampus/pull/578), [filing catch-up](docs/filing-catchup.md)).
- Decision fixtures and R1 evidence-settlement tests were repaired ([PR582](https://github.com/coreyfloyd/hippocampus/pull/582)). Supporting decision records, glossary entries, session documentation and checkpoint and sweep process maps are included. The interface documents the existing idle-pass timing and its cache rationale.

## Migration

Existing valid knowledge profiles need no edit. Research voting defaults to on-request and requires explicit execution permission for each run. Carry handling defaults to report mode; spilling requires `carry_limit_mode: "spill"`. No live setting is enabled by this package preparation.

Callers supplying decisions must provide the fields required by their record-write route. An inherited incomplete decision can be supplied again with its fields filled in or settled with evidence under R1. R1 settlement requires a nonempty `destination` and `read_status: "ok"`; catch-up does not drop lessons, knowledge or decisions under R1 or R6.

## Compatibility and operational boundaries

Claude Code and Codex share the carry, decision and settlement boundaries and research-vote procedure. This minor release introduces a nonzero exit for invalid decisions at agent-supplied checkpoint writes while preserving the written handoff. Automatic preservation writes remain exempt. Existing report-mode carry behavior and valid profiles continue to work. Explicit retention introduced in 0.19.2 remains available.

This preparation changes version metadata and documentation only. Signing, tagging, publication, installation, approval messages and production filing replay are outside its scope. Session features remain unreleased under the Public launch milestone.

## Publication verification

[Hippocampus 0.20.0](https://github.com/coreyfloyd/hippocampus/releases/tag/v0.20.0) was published on 2026-12-21 after [main CI](https://github.com/coreyfloyd/hippocampus/actions/runs/50857552999) passed. The remote annotated tag `v0.20.0` resolves to `fa8d15df84c56a4267dae9db4d38ba3a8fb14c98`.

All six assets were downloaded from the public release.

- `hippocampus-0.20.0.tar.gz`
- `hippocampus-0.20.0.tar.gz.sha256`
- `hippocampus-0.20.0.tar.gz.asc`
- `hippocampus-release.asc`
- `install-release.sh`
- `verify-release.sh`

The downloaded key and both scripts matched the tagged files byte for byte. The verifier accepted the checksum signature against the pinned fingerprint and verified the archive SHA-256 `cc13b55e31261a9c29654cd97fedff4b3c53c076e1cd567f706115b44bb3112f`. Installed-client checks are tracked separately.

## Release notes

Hippocampus 0.20.0 adds optional carry spilling and per-claim research voting for Claude Code and Codex. Spill mode bounds written open loops while preserving ledger copies, identities and visibility in pickup, prune, filing reports and sweep; the default remains report mode. Research Topic and Research Sources offer evidence-backed voting only on an explicit request for that run; existing valid knowledge profiles need no edit.

Agent-supplied checkpoints validate carried decisions against their filing route, retaining invalid items and writing the handoff while returning a nonzero exit. Automatic pre-compaction and stop skeleton writes remain exempt. Evidence-backed R1 settlement records already applied lessons, captured knowledge and recorded decisions; missing evidence keeps items carried. Catch-up preserves unresolved judgments, sweep receipts retain source identities, and regression fixtures and documentation cover the shared behavior. This release does not announce the Public launch.
