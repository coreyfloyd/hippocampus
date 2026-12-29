# Pickup continuation implementation — 2026-12-29

Implementation candidate for [hippocampus#755](https://github.com/coreyfloyd/hippocampus/issues/755), on branch `epic-699/755-pickup-continuation`, from accepted predecessor `89fcc01e8157fb1b3529840f50ec08d978bb30db`. The candidate is the commit containing this report; its exact SHA and this report's SHA-256 are supplied in the completion receipt. Independent review and acceptance/quality evaluation remain pending. (validated: branch/base inspection; implementation delivery scope)

## Criteria and evidence

| Ref | Approved outcome | Implementation and verification |
| --- | --- | --- |
| C1 | Protected drop policy; evidenced untyped completion | Commitments reads refuse drops of decisions, lessons, knowledge and commitments. Progress, open loops, artifacts and explicit legacy drops remain available. Untyped filed/done receipts require a destination; empty slots still require drops. Both-provider continuation regressions and catch-up receipt matrices exercise the policy. |
| C2 | Deliberately kept copies survive settlement | Explicit pending no-rule filing rows exempt their identities from ordinary receipt filtering and survive successor pickup/checkpoint. A subsequent explicit completion clears that continuation. Both owed-ask states and both providers are covered. |
| C3 | Exact remaining-item text and candidates | Rebuild the unfiled line from whole remaining identity/context pairs, including retained ledger items. Candidate discovery uses the same local receipt refresh without creating a successor ledger or calling a record binding. Tests cover nested and repeated contexts and candidate output. |
| C4 | Answered links leave successor carry | Prepare read-only waiting-status requests for exact ask references; validate exact response coverage. Answered/resolved links gain settlement facts in the existing session ledger. Pending, unavailable and mismatched responses retain links. Successor checkpoint persistence is tested for both providers. |
| C5 | Prerequisites precede ticket writes; partial outcomes remain separate | Pickup checks the ask binding/owner before offering inherited owed filing. Preserved original requests use their existing local proof instead of reconstructing from changed routing. Successful ticket receipts survive an ask failure; `ask_status` and `ask write` diagnostics identify the failed step. Retry tests assert one ticket write, with only the missing ask retried. |
| C6 | Both-provider documentation and mapped flow parity | Shared runtime paths serve both providers. Pickup skill, interface, glossary, filing/session guides, architecture source/rendered page and lifecycle map describe the changed flow. Provider-parametrized fixtures exercise the same behavior. |

Each row is supported by source inspection and the affected automated tests listed below. (validated: implementation diff and test-owned fixtures)

## Changed flow

`pickup_record.py` filters settled carry, reconstructs continuation, prepares required reads, validates returned evidence and records answered-link settlement. `handoff.py` preserves deliberate keep rows across pickup/checkpoint and filters settled links. Candidate discovery invokes the existing helper's local refresh mode. `checklist.py` distinguishes ask failures from already-successful ticket writes; publication recovery in `durable_checkpoint.py` removes only the corresponding emitted diagnostic. `filing_catchup.py` and the interface guidance describe the updated evidenced legacy-loop receipt policy. No new setting, dependency, compatibility layer or independent store was added. (validated: changed-file review)

The predecessor original-request and publication-recovery regressions are included in the affected run. Original request proof, writer identity, ticket receipt reuse and unrelated publication diagnostics remain covered. (validated: selected regression files)

## Verification

Focused failures were reproduced before implementation; fixture mistakes were corrected separately. The new continuation tests exercise actual CLI/subprocess output and persisted handoffs/ledgers using temporary profiles, writers and stores. No live record writer was invoked. (validated: focused red-first runs and fixture setup)

Final affected run: **2,413 passed** in 354.57 seconds, including all 42 new continuation cases. Executable source remained unchanged throughout this final run. (validated: pytest exit 0)

Additional pickup contract run: **82 passed** in 15.38 seconds. (validated: pytest exit 0)

```sh
# TEST_PYTHON is an existing interpreter with pytest and xdist installed.
PYTHONDONTWRITEBYTECODE=1 "$TEST_PYTHON" -B -m pytest -q -n 2 -p no:cacheprovider \
  tests/test_pickup_continuation.py tests/test_checkpoint_nonemitting.py \
  tests/test_checkpoint_settlements.py tests/test_durable_checkpoint.py \
  tests/test_owed_asks.py tests/test_original_ask_retry.py tests/test_record_writes.py \
  tests/test_record_request_content.py tests/test_pickup_filing.py tests/test_durable_keeps.py \
  tests/test_filing_catchup.py tests/test_record_read.py tests/test_handoff.py \
  tests/test_retained_session_items.py tests/test_sweep_commits.py tests/test_sweep_results.py \
  tests/test_pickup.py tests/test_pickup_record_binding.py tests/test_pickup_cross_tool.py \
  tests/test_pickup_stdlib_only.py tests/test_spill.py
PYTHONDONTWRITEBYTECODE=1 "$TEST_PYTHON" -B -m pytest -q -n 2 -p no:cacheprovider \
  tests/test_pickup_record_independence.py tests/test_pickup_record_binding.py tests/test_contracts_guard.py
```

Repository quick checks:

```sh
git diff --check
python3 scripts/generate-release-metadata.py --check
python3 tests/test-fold-names.py
python3 tests/test-public-docs.py
python3 scripts/check-skill-surface.py skills
```

All five quick checks pass; public-doc checks retain their existing one skip. Changed Python files, architecture JSON and lifecycle SVG parse successfully. Architecture finalize validation, delivery and structural checks pass, and the rendered HTML contains the new continuation text. (validated: command exits and parsed output)

## Delivery limits

The full local suite was intentionally not run; full CI remains a later gate. Browser validation was skipped because Chrome/Chromium is unavailable, so no visual signoff is claimed. Independent review/evaluation, real receiver integration and cross-node acceptance remain with their owners. This branch is not integrated into the epic or main, and no release, deployment, installation or activation was performed. (validated: command history and delegated scope)
