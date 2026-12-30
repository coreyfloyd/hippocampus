# Checkpoint settlement recovery — implementation evidence

Date: 2026-12-29. Ticket: [hippocampus#754](https://github.com/coreyfloyd/hippocampus/issues/754).
Branch: `epic-699/754-checkpoint-settlements`.
Verified integrated base: `69e447ad368a2851747100953c7e08ffe1d8920e`.
Implementation head: `552b6e2c3be7002efbc36039b2060a0f4442c760`.
The following report-only commit records this evidence; the delivery message
identifies the final frozen candidate SHA. Source candidate for independent
review/evaluation; integration and ticket lifecycle remain parent-owned.
(validated: branch/base checks, implementation commit and verification below)

The accepted predecessor is [hippocampus#753](https://github.com/coreyfloyd/hippocampus/issues/753),
frozen at `86bc26f687cb08cf99e3b14d14c130055d430c62` and integrated into the base.
Its [review](2026-12-29-753-review.md) SHA256 is
`9bf9dffc8e7f4e85c28be0485beda0c0796ea335af61fa346cc19cdb95953c77`;
its [evaluation](2026-12-29-753-evaluation.md) SHA256 is
`6f519611bba6dcfbfebfbcae4480b4142958b1f7dbb6ec491bb7ff40234c65e9`.
(validated: supplied accepted lineage, integrated source and report hashes)

## Criteria and evidence

| Check | Evidence |
| --- | --- |
| C1 — Unconfirmed asks survive recorded marks and equivalent tickets | Both provider CLIs test recorded marks against identity-bearing and legacy text-only owed records. Short references, issue URLs, comment URLs, trailing-slash/query URLs and HTTP equivalents retain work while enabled; the same valid ticket-only settlements work while disabled. An explicit durable user profile controls the recorded guard. (validated: settlement regressions) |
| C2 — Publication has its own versioned per-item contract | The sender reads the executing package's own `VERSION` at invocation and optionally sends root `package_version`; unrelated installed versions are ignored. Controlled versions cover supported numeric versions from 0.23.0, unsupported 0.22.0, absent, empty, malformed and unknown values. Wrong operation and commitments kind supply no support. Exact settlement rows reuse the existing response validator. (validated: version/context fixtures and validator tests) |
| C3 — Publication recovery reconciles all four surfaces without pickup | The test-owned report adapter retries the preserved original request during publication. Before pickup, reopened handoff, settlement/retention ledger and local report agree; the next pickup agrees too. Resolved row failures clear, filing metadata survives, and retry leaves one saved ask. Original proof agrees on both carried item and filing row, including an explicit-null optional value. (validated: both-provider publication recovery fixtures and original-request regressions) |
| C4 — Insufficient evidence retains work | Legacy destination/count-only publication receipts, missing evidence, stale identity, mismatched text, ticket destination, alternate ask destination, malformed rows and receiver refusal retain outstanding work without settlement receipts. Unsupported/unknown context is also checked against real failed work. Missing, changed or locally untrusted original proof is refused before even lookup through a carried command. Permitted artifact drops use the existing carry identity. (validated: negative fixtures and artifact red/green test) |
| C5 — Shared delivery parity and documented flows | Shared implementations run through Claude Code and Codex adapters. Interface, glossary, session guide and record/checkpoint/checklist/pickup skills describe the repaired behavior. The runtime map source and rendered page include publication reconciliation, and the lifecycle SVG description names the proof boundary. (validated: provider fixtures, source review and map/reference checks) |

## Authority and reconciliation

The outgoing operation/kind remain `report` / `durable_checkpoint`. Original
requests remain inside full carried items and filing rows, with no new root
envelope, store, setting or service. Publication evidence names the original
carried identity; it never substitutes the owed ask's prefixed identity.
The package checks the exact preserved request against the existing local
original-writer ledger before invoking only that writer's lookup. The saved
receipt must confirm the expected owed identity, original owner and exact required
destination. Recommendations do not become executable request fields.
(validated: source review, authority-negative fixtures and original-request tests)

Accepted evidence writes durable settlement receipts before filtering carry,
settles retained session items, updates row/ask status and links, and rewrites
the handoff and local report. Explicit keeps and protected drops remain carried.
Unrelated errors remain failures. The report publication receipt itself never
settles an ask, and receiver refusal triggers no alternate publication.
(validated: reconciliation implementation and behavioral fixtures)

## Verification

`TEST_PYTHON` denotes the existing test environment's Python with pytest installed.
All writers, adapters, profiles and state in these tests are test-owned temporary
fixtures. No installed or production state was used for write probes.
(validated: test isolation and executed commands)

```sh
"$TEST_PYTHON" -m pytest -q -p no:cacheprovider tests/test_checkpoint_settlements.py tests/test_durable_checkpoint.py tests/test_owed_asks.py tests/test_original_ask_retry.py tests/test_record_writes.py tests/test_record_request_content.py tests/test_pickup_filing.py tests/test_durable_keeps.py tests/test_filing_catchup.py
"$TEST_PYTHON" -m pytest -q -p no:cacheprovider tests/test_checkpoint_settlements.py
"$TEST_PYTHON" -m pytest -q -p no:cacheprovider tests/test_record_read.py
git diff --check
python3 scripts/generate-release-metadata.py --check
python3 tests/test-fold-names.py
python3 tests/test-public-docs.py
python3 scripts/check-skill-surface.py skills
```

The broad affected run passed **956 tests** in 448.96 seconds. It began before
the final carry-identity and URL-edge corrections; the final-source settlement
rerun passed **70 tests** in 49.48 seconds. The shared response-validator run
passed **71 tests** in 8.38 seconds. All five quick checks exited zero; fold
names ran five tests and public docs ran fourteen with one skip.
(validated: completed command output)

The initial settlement regression run failed **28 cases**, with six passing,
before implementation. A strengthened reopened-handoff assertion then failed
once before filing metadata was preserved. Both explicit-profile cases failed
before the selected profile reached the recorded guard. The artifact fixture
failed once before publication used the existing carry identity. URL-edge red
results: four failed, sixteen passed before normalization handled those equivalents. These same behaviors pass in the final settlement run.
(validated: recorded red/green outputs)

Map validation parsed the architecture JSON, checked the new sentence in both its
source and rendered HTML, and parsed the lifecycle SVG as XML. Diagram coordinates
and styles were unchanged; no screenshot-based visual check was performed.
The linked interface anchor exists. The tracked scripts inventory
contains no change classifier (`git ls-files scripts | rg -i '(classif|change.?class)'`
returned 1 without an error), so no repository classifier record was produced.
(validated: map checks and tracked inventory)

## Limits and integration ownership

- L1 — The separate runtime receiver implementation remains owner-held pending
  an accepted delivered writer base and is not yet ready. Final real cross-package
  acceptance remains parent-owned; local fixtures do not prove it. The receiver
  must accept optional root `package_version` before eventual sender rollout,
  because the old receiver rejects extra root fields. (validated: launch update,
  agreed transport and old-receiver refusal fixture)
- L2 — This source candidate performs no installation, deployment, release,
  activation or production write probe. Owed asks were not enabled. The local
  full suite was not run, following repository/native directions; independent
  review/evaluation, integration and full CI remain ahead. (validated: command
  and change scope)
- L3 — Protected-drop, further pickup/continuation and sweep behavior remain with
  the subsequent approved slices except for the settlement guards needed here.
  A carried writer without matching local original-request proof remains refused;
  this work adds no cross-node trust reconstruction. (validated: scoped diff,
  authority fixtures and execution plan)
