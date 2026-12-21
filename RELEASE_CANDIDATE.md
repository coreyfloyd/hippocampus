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

## Verification and publication state

This document describes a prepared candidate, not a signed or published release. Local affected checks, the documentation sweep, public-content scan and an isolated unsigned packaging exercise are retained in release-session evidence. The runtime owns the declared repository quick-check receipt against the merged candidate. Full pull-request CI remains the integration gate; no passing candidate CI, signature, publication or deployment is claimed here.

After the metadata pull request merges through its normal gate, the release owner must verify full CI, then build and freeze a fresh unsigned archive and checksum from the clean merged commit. The isolated preparation exercise is not that frozen release candidate. Record immutable input hashes and the exact six-file upload inventory from [the release runbook](RELEASING.md), and obtain the deterministic signing operation's approval summary. Agents do not compose a SIGN request. Publication, tagging and installation await the exact human SIGN for those bytes; earlier approvals do not authorize 0.20.0.

Installed verification of [issue540](https://github.com/coreyfloyd/hippocampus/issues/540) depends on the subsequent release and remains separate from metadata preparation. Public receipts must omit private paths and host details.

## Release-note draft

Hippocampus 0.20.0 adds optional carry spilling and per-claim research voting for Claude Code and Codex. Spill mode bounds written open loops while preserving ledger copies, identities and visibility in pickup, prune, filing reports and sweep; the default remains report mode. Research Topic and Research Sources offer evidence-backed voting only on an explicit request for that run; existing valid knowledge profiles need no edit.

Agent-supplied checkpoints validate carried decisions against their filing route, retaining invalid items and writing the handoff while returning a nonzero exit. Automatic pre-compaction and stop skeleton writes remain exempt. Evidence-backed R1 settlement records already applied lessons, captured knowledge and recorded decisions; missing evidence keeps items carried. Catch-up preserves unresolved judgments, sweep receipts retain source identities, and regression fixtures and documentation cover the shared behavior. This release does not announce the Public launch.
