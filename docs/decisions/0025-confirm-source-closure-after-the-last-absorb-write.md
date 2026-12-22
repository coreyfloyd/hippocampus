# 0025. Confirm source closure after the last absorb write

- Date: 2026-12-22
- Status: active
- Scope: repository coreyfloyd/hippocampus
- Decided by: Corey
- Approval: slack:C0CNABWT6TC:1797904858.470099

## Decision

Investigate first. Run a generic user-configured binding for each source after the last write and wait for confirmation before reporting done.

## Options considered

- None recorded

## Why

A separate manual pass was required to close outstanding source records after absorb.

<!-- [record-identity:v1:317c74aa8def5870f85c3c34e09ecea9f665fe382005a87bb86a4b15d0f968a2] -->
