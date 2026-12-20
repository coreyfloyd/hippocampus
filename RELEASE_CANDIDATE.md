# Release candidate: 0.19.2

## Scope

Package the shared explicit retention handling merged since 0.19.1 in [PR566](https://github.com/coreyfloyd/hippocampus/pull/566), with its documentation and tests. This release does not announce the Public launch milestone.

## Included

- Record, checklist file and durable checkpoint accept the same explicit retention row: `{"index": N, "status": "pending", "reason": "..."}` with no `rule`. Indexes must be unique in-range integers and reasons nonempty strings; validation precedes binding calls ([issue564](https://github.com/coreyfloyd/hippocampus/issues/564), [PR566](https://github.com/coreyfloyd/hippocampus/pull/566)).
- Explicit retention preserves the complete item, producing identity and decision provenance without a binding call, new identity, receipt or settlement. Filing reports retain the reason; wrap reports retained items as kept rather than externally saved.
- R2 pending rows remain eligible for lookup and writing. A reason on an R2 row does not suppress filing; use a no-rule pending row to retain an item explicitly.
- The [interface](INTERFACE.md), record, checklist and checkpoint skills, and [checkpoint process map](docs/architecture/mechanisms/checkpoint.html) describe the shared behavior. Regression coverage includes retained work, mixed filing, malformed rows and provenance preservation.

## Migration

Existing profiles need no migration. Callers that intend to keep an item without filing should supply the explicit no-rule pending row above. Existing R2 pending filing behavior is unchanged.

## Compatibility and operational boundaries

Claude Code and Codex use the same shared filing boundary. This patch changes no profile, scheduler job or live installation. Ordinary checkpoint behavior outside explicit retention remains unchanged. Preparation includes no package installation or production filing replay.

## Verification and publication state

Metadata preparation is in progress. Required local checks, the documentation sweep, public-content scanning and full pull-request CI must be retained in release-session evidence. No passing candidate CI, signature, publication or deployment is claimed here.

After the metadata pull request merges through its normal gate, the release owner must build and freeze the unsigned archive and selected checksum from the clean merged commit, record immutable input hashes and the exact six-file upload inventory from [the release runbook](RELEASING.md), and use the installed deterministic signer to produce the approval summary. Agents do not compose a SIGN request. Publication, tagging and installation await the exact human SIGN for those bytes; preparation is not approval and earlier approvals do not authorize 0.19.2.

The release owner must coordinate the persistent installation pin outside public package content before installs. Keep [issue564](https://github.com/coreyfloyd/hippocampus/issues/564) open until the released version is installed and an explicit retention row is accepted on a node. Public receipts must omit private paths and host details.

## Release-note draft

Hippocampus 0.19.2 fixes explicit retention across record, checklist file and durable checkpoint for Claude Code and Codex. A pending row with a reason and no rule keeps the complete item and its provenance without calling a filing binding or creating a receipt or settlement. Retention rows are validated before binding calls, filing reports preserve their reasons, and wrap reports them as kept rather than externally saved. R2 pending rows continue lookup and writing; use a no-rule pending row when filing should be skipped. The shared interface, skills and checkpoint process map document the behavior. Existing profiles need no migration. This release does not announce the Public launch.
