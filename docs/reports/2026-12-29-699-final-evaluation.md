# Complete owed-work recovery — final acceptance evaluation

Evaluation date: December 29, 2026 (Mountain time).

**Typed verdict: PASS — package source acceptance. No material findings or new nonblocking follow-ups.** (validated: complete acceptance/rubric evaluation and fresh independent checks below.)

**Final real cross-package acceptance remains unverified.** Receiver-first rollout and existing release/activation gates remain unchanged. (validated: approved contract and explicit integration boundary.)

This is a separate acceptance and runtime-quality evaluation of the complete frozen package after the accepted complete review. It covers all four integrated slices, their shared recovery paths, the final repair, and reconciliation with the current-main activity-loader change. It is not a relabeling of the review. (validated: assignment, approved specification, full range inspection and independent commands below.)

## Frozen identity and evidence integrity

| Input | Exact identity |
|---|---|
| Comparison base | `97d728ac48679d7cbc83c34308ef5bbf3f56f80a` |
| Evaluated candidate | `ff37edca0dbc99beab4b8323edcb5cab99b5e967` |
| Four-slice integration predecessor | `8454e3e47ff3d911417c23b293fbfd2076d7541a` |
| Current-main integration merge | `c0c6314bd83490a7ea7148b966613e7635a48af8` |
| Prior rejected combined candidate | `8c857938b1948bceeb0756651d52c46bb2c1af13` |
| Repair source commit | `33df6f5ad39c3187b3619a58c6e673587a80dfb1` |
| Accepted complete-review report commit | `bafb3cec05c4cd8e669903ec7693f11c12ef426b` |

The candidate branch is `epic-699/final-repair-r1`; HEAD equals the frozen candidate and the candidate working tree was clean at entry. The report-only tip does not replace the repaired source identity. (validated: `git rev-parse`, `git status`, commit/range inspection.)

The following complete reports were read, and their actual bytes were hashed independently. The accepted review's committed blob at the report commit above also equals its supplied file byte for byte. (validated: full report reads, `hashlib.sha256` and `git show`.)

| Report | Bytes | SHA-256 |
|---|---:|---|
| [Prior complete review](2026-12-29-699-final-review.md) | 29,802 | `e0fa16ea6d582d9d0778d3cab2f9933c71c04ed875348d87070ee8c3102b9e6e` |
| [Complete repair report](2026-12-29-699-final-repair-r1.md) | 19,967 | `d3146f905582a2235e1654242bb2e2a06a4099a9d8ca640742cb98512612c0d2` |
| [Accepted complete review](2026-12-29-699-final-review-r2.md) | 29,503 | `a0bb4a9ce6fd225a309610a27ace6a31a8f5ae9739aec6f5618d7bcaa6aaebc9` |

The accepted review's 3,570 passed / 14 skipped and the repair owner's results remain their evidence. They are not included in this evaluator's fresh counts. Historical intermediate failures and fixture corrections remain visible in the repair report; this evaluation did not rewrite them or rerun baseline-attribution experiments. (validated: full reports and evaluator command inventory.)

Also read in full: the [approved specification](../specs/2026-12-29-owed-work-recovery.md), [execution plan](../specs/2026-12-29-owed-work-execution-plan.md), current issue bodies/recent comments for [hippocampus#699](https://github.com/coreyfloyd/hippocampus/issues/699), [hippocampus#753](https://github.com/coreyfloyd/hippocampus/issues/753), [hippocampus#754](https://github.com/coreyfloyd/hippocampus/issues/754), [hippocampus#755](https://github.com/coreyfloyd/hippocampus/issues/755) and [hippocampus#756](https://github.com/coreyfloyd/hippocampus/issues/756), and the accepted slice evidence listed below. (validated: direct source/report/issue reads.)

- Original-request slice: [review](2026-12-29-753-review.md), [evaluation](2026-12-29-753-evaluation.md).
- Publication slice: [review r6](2026-12-29-754-review-r6.md), [evaluation](2026-12-29-754-evaluation.md), [repair r5](2026-12-29-754-repair-r5.md).
- Continuation slice: [review r3](2026-12-29-755-review-r3.md), [evaluation](2026-12-29-755-evaluation.md).
- Sweep/setup slice: [review r2](2026-12-29-756-review-r2.md), [evaluation](2026-12-29-756-evaluation.md).

The installed generic evaluator role says to run no tests inside an epic. The explicit evaluation instruction and repository rule instead require independently selected affected checks and prohibit the full local suite. This evaluation follows the explicit instruction and repository rule. It creates no new merge or activation gate. (validated: role, assignment and repository instructions.)

## Acceptance coverage

C1–C14 below number the specification's fourteen criteria in their published order; each row defines its content. The source assessment covers the complete change, not just the last repair. Execution evidence uses controlled adapters and temporary stores; real receiver acceptance is separated below. (validated: specification-to-source/test mapping.)

| Criterion | Connected source and behavioral evidence | Assessment |
|---|---|---|
| **C1 — Complete original request survives every route** | `record_write.lookup_request`, `prepare_ask_request`, checklist ask constructors, handoff carry, pickup, catch-up and sweep journals preserve full request/binding proof separately from record content. `test_original_ask_retry.py`, `test_record_request_content.py` and `test_sweep_original_ask.py` exercise writer questions, record, durable checkpoint, pickup and sweep; explicit-null/omitted default/deadline, nested extras, original directory and separate recommendation metadata are checked. (validated: caller tracing and test assertions.) | PASS — PACKAGE |
| **C2 — Lost reply retries original writer once; unproved legacy work remains** | Original expanded command/cwd and original request identity are saved in the existing local owed ledger before delivery; equality validation precedes execution. `record_write.execute` uses the existing shared ask lock around lookup/write. Lost-reply, concurrent retry, removed/replaced binding, altered/unverified proof and legacy-no-proof cases check original lookup, exactly one saved write and retention. The original full-review driver was independently replayed through executable recovery for both providers. (validated: shared implementation, matrix and driver output below.) | PASS — PACKAGE |
| **C3 — Recorded/ticket representations cannot erase an owed ask** | `owed_ask_required`, debt matching and `owed_ticket_destination` distinguish text-based debt from identity-based ask confirmation, normalize equivalent short/URL/comment ticket references and consult the effective profile. `test_checkpoint_settlements.py`, `test_owed_asks.py` and pickup/catch-up tests cover recorded marks, text-only/identity copies and enabled/disabled policy. Explicit durable profiles control the guard. (validated: shared guards, callers and controlled cases.) | PASS — PACKAGE |
| **C4 — Exact root settlements require this operation/version** | `durable_checkpoint.publication_request` reads this executing package's own `VERSION`; `publication_settlements` requires `report` / `durable_checkpoint` and known numeric support from 0.23.0. `record_read` validates exact row/identity keys, disposition and nonempty destination. Controlled versions and unrelated operation/kind tests prove commitments support or another installation's version is insufficient. (validated: source, `test_checkpoint_settlements.py`, `test_durable_checkpoint.py`, `test_record_read.py`.) | PASS — PACKAGE; REAL RECEIVER UNVERIFIED |
| **C5 — Publication recovery agrees across four persistence surfaces** | Publication validates original local proof, looks up the original writer, checks saved receipt identity/original owner and exact required destination, writes settlement receipts before filtering, updates every covered filing row, ledger, handoff and local report, and rebuilds continuation before return. Four-surface recovery and subsequent pickup/retry cases check one ask write and no resurrection. (validated: `publication_settlements`, durable orchestration and four-surface regression assertions.) | PASS — PACKAGE |
| **C6 — Insufficient publication evidence retains work** | Missing/count-only/legacy receipts, unsupported or unknown versions, wrong operation, stale/mismatched identity, mismatched destination, unavailable proof and forged commands do not establish settlement. Publication-only receipts remain distinct. Negative tests check unchanged outstanding work/receipt store and no carried command invocation; publication refusal retains local failure evidence without alternate publication. (validated: contract validation and publication negative matrices.) | PASS — PACKAGE |
| **C7 — Protected drops refused; evidenced untyped loops settle** | `pickup_record.settle_from_record` protects decision, lesson, knowledge and commitment types; exact progress/open-loop/artifact and legacy/untyped handling follows existing identity receipts. Catch-up's matching policy remains connected. Tests cover protected/permitted types and evidenced untyped filed/done/dropped dispositions. (validated: pickup/catch-up source and `test_pickup_continuation.py` / `test_filing_catchup.py`.) | PASS — PACKAGE |
| **C8 — Deliberately kept copies survive settlement of another copy** | Explicit pending no-rule retention is checked before generic settled-identity filtering, including publication's all-copy keep veto. Handoff carry retains original artifact and untyped identities across A pickup B checkpoint C pickup and repeat pickup. Both owed-setting states and filed/done/dropped receipt alternatives are exercised. (validated: handoff, pickup and publication source; kept-copy/identity-chain and durable-keeps tests.) | PASS — PACKAGE |
| **C9 — Exact remaining continuation, including nested/repeated text** | Continuation is rebuilt from whole remaining identity contexts; it no longer subtracts substrings from another context. Refreshed candidates use receipt-aware read-only helper output without copying a successor chain. Helper failure preserves readable original continuation and names its error. Nested/repeated text, stored next action, candidate output and spill paths receive affected coverage. (validated: `handoff`, `pickup_record`, pickup candidate helper and continuation/spill assertions.) | PASS — PACKAGE |
| **C10 — Answered links stay pruned in successors** | Read-only waiting-status responses require exact requested-reference coverage. Only verified answered/resolved links produce settlement events consumed by successor ask-link carry; pending, unavailable and mismatched responses retain links. The tests check the immediate response and a subsequent checkpoint. (validated: `pickup_record`, `handoff.ask_links`, waiting-status cases in `test_pickup_continuation.py`.) | PASS — PACKAGE |
| **C11 — Ask prerequisites precede comments; distinct outcomes survive** | `filing_prerequisite` validates actual required ask bindings/ownership or proven local original requests before offering inherited filing. Approved user decisions and captures needing no ask do not acquire an unrelated owner requirement. Missing prerequisites yield zero comments. A successful ticket receipt remains separate from failed/uncertain ask status, and retry performs only missing work. (validated: prerequisite source; missing-owner/binding, mixed-batch, native/user-decision and failure/retry tests.) | PASS — PACKAGE |
| **C12 — Only a confirmed existing-ticket retry waives quota** | `confirmed_owed_ticket_destination` requires a saved, exact-identity receipt and a valid matching ticket destination. Sweep retains global configured new-ticket capacity/reservations for new work, including zero and non-default limits. Speculative, malformed, omitted, failed or uncertain targets receive no exemption. Debt/ticket-receipt/asked crash bookkeeping is checked exactly. (validated: shared receipt helper, sweep callers, quota matrix, reservations and four crash-position assertions.) | PASS — PACKAGE |
| **C13 — Setup discloses ask writes and requires request-specific consent** | Setup instructions explicitly distinguish binding/setup permission from permission to create asks for the actual request. Executable `probe.py` refuses commitments before subprocess launch without `--allow-ask-writes`; accepted calls forward unchanged input/output and exit code. Tests check absence/presence of a writer marker and invalid/read-only requests. Tool-native calls follow the same documented gate; no live tool-native enforcement claim is made. (validated: actual helper, both-provider fixture cases and manual skill-contract review.) | PASS — PACKAGE |
| **C14 — Both providers and documentation describe the same repairs** | Shared Python helpers serve Claude Code and Codex; both adapter profiles execute the acceptance matrices and original driver. Shared skill links/install composition include the new setup helper without a provider fork. Interface, glossary, session/sweep/catch-up guides, six affected skill documents, both architecture JSON/HTML views, checkpoint/wrap/sweep maps and lifecycle SVG were compared to the implementation. (validated: shared call paths, provider fixtures, installer inspection, quick checks and map/text parsing.) | PASS — PACKAGE |

Publication additionally preserves policy refusals, unrelated diagnostics and explicit keeps. It clears only the actual emitted covered failure once per row: original R1 judgments and final producer status distinguish real failures from silent evidence, unbound rows and delivered writer/native asks. Tests cover all operational error producers and duplicate covered rows. Raw retained error text alone cannot authorize cleanup. (validated: `publication_settlements` branch trace, `test_checkpoint_settlements.py`, `test_checkpoint_nonemitting.py`.)

## Repair and execution-authority assessment

The prior F1 was an executable sweep recovery defect: `_as_judged` removed carried proof, then a follow-up could be rebuilt under a replacement owner. The repair retains `original_request` outside sanitized record content in journal items and asks. `add_intent` validates carried proof locally before exposing executable ask work; `raise_owed_ask` recovers locally saved proof when appropriate rather than reconstructing absent fields. Reopened `load_results` validates proof and exact receipt identity, original owner and destination before marking an ask complete. (validated: prior/repair reports, reducer/constructor/result-reader source and caller search.)

The shared executable path is `record_write.execute`, including the original writer lookup/write lock. A carried command alone grants no authority: `prepare_ask_request` requires the exact proof already recorded locally. Missing, changed, forged or unverified proof retains the source and does not invoke its command. Current binding or owner cannot replace the proven original writer/owner. Sibling initial, deferred, fallback, protected-lesson, native and direct-ask constructors remain covered. This establishes a local cooperative recovery contract, not a stronger remote trust mechanism. (validated: shared helper source, constructor tracing, original-request negative matrices and sweep driver.)

The prior F2 was a stale test-controlled expectation, not demonstrated duplicate ask delivery. All four `tickets`/`asked` × before/after crash positions now require the exact ledger sequence, not only a row count:

```text
{identity: original_identity, tickets: [original_ticket, saved_destination], request_pending: true}
{identity: original_identity, ticket_receipt: {identity: original_identity, destination: saved_destination}}
{identity: original_identity, asked: true}
```

The test also requires the exact saved ticket receipt, one comment and one ask work item, no unfinished outcomes, deduplicated undo records, completed ask status, and source archival. Existing effect-count/source/archive assertions remain. Producer identity is still necessary for the quota waiver; speculative debt remains distinct from confirmed receipt evidence. (validated: full `test_interrupted_owed_ask_is_recorded_and_raised_once`, `drive`, `assert_recorded`, and quota helper inspection.)

## Runtime rubric

E1–E13 define all thirteen installed runtime-rubric rows. Scores assess this package change against the agreed specification; generic examples naming another runtime's modules do not require introducing that runtime into this repository. Scores do not authorize release or deployment. (validated: installed rubric and evaluator role.)

| Row | Score / target | Evidence and scope |
|---|---|---|
| **E1 — Production-state isolation** | **9 / 8**, high | Fixture entry removes credentials, protects caller state paths without reading contents, creates guarded fake-home defaults, overrides all package/provider state/config/timer paths and tears down temporary roots. Selected tests contain no literal production database/job path. Driver adapters and stores are disposable. Only the explicitly authorized evaluator progress/report are durable evaluation filesystem outputs. (validated: `tests/conftest.py`, protected-state harness, selected-file grep and command environment.) |
| **E2 — Fail-mode correctness** | **9 / 8**, high | Incomplete or conflicting proof fails before execution; wrong owner/identity/destination cannot settle; unknown publication support retains debt; missing ask prerequisite blocks comments. Informational candidate refresh failure retains readable continuation with a diagnostic. Exit codes and unchanged stores are tested, not merely nonzero status. (validated: authority, publication, pickup and setup failure matrices.) |
| **E3 — Shell-boundary discipline** | **8 / 8**, high | New mechanical state/validation logic is in existing Python modules and the small Python probe. No shell script changes or new shell business-state branches occur in the comparison range. Executable commands use the established argv/subprocess boundary. (validated: full changed-file inventory, diffs and shared invocation source.) |
| **E4 — Determinism over LLM** | **8 / 8**, high | Request proof, locks, receipt matching, operation/version checks, filtering, quota reservations and continuation assembly are deterministic code. Sweep retains the existing agent judgment boundary but routes executable asks through deterministic shared lookup/write. Setup's consent instruction is explicitly human permission, not inferred permission. No new model call implements mechanical logic. (validated: runtime/skill diff and caller trace.) |
| **E5 — Repository/live deployment parity** | **7 / 7** | Both provider installation paths ship shared skills/scripts. The approved contract explicitly requires receiver support before sender rollout and leaves installed copies, release and owed-ask activation outside source acceptance. No live parity is claimed; the deploy boundary is named rather than silently assumed. (validated: installer/composer read and approved transport/rollout contract.) |
| **E6 — Portability** | **7 / 7** | Changed logic is Python and uses existing platform/file-lock/subprocess conventions. Both provider adapters execute locally on macOS; no new shell/GNU dependency or dependency installation appears. This does not establish Windows or multi-host portability. (validated: diff/import review and actual affected execution environment.) |
| **E7 — Cross-seam contract fidelity** | **8 / 7** | Original request equality, optional-field presence, owner and exact destination survive local writer/journal/publication/pickup seams. Setup forwards exact request and subprocess exit code. Provider fixtures and executable driver exercise both sides locally; real external receiver/cross-node fidelity remains explicitly unverified. (validated: helper source, controlled seam tests and driver.) |
| **E8 — On-demand execution** | **8 / 6** | Commands terminate and state survives in existing journals/ledgers/handoffs. Interrupted/reopened completion and concurrent retry do not depend on a persistent evaluator/operator process. No service or timer is added. (validated: execution paths and crash/reopen tests.) |
| **E9 — Extractability** | **8 / 6** | Runtime uses supplied profiles, configured writer bindings and state paths; no private identity, host or personal path is introduced in logic. Non-default paths, owners, commands and quotas are exercised with neutral fixtures. (validated: whole-range public scan, source review and fixture variation.) |
| **E10 — Observability** | **8 / 6** | Journal outcomes, saved proof, debt/receipt/asked records, per-row settlement evidence and separate ticket/ask failures expose transitions. Refusals and candidate-helper failures identify their cause while keeping work readable. (validated: journal/ledger/report source and persisted-output assertions.) |
| **E11 — System of record** | **8 / 6** | The existing ledger records original request before delivery; saved writer receipts and settlement receipts govern completion, with receipts before carry filtering. Retry recovers a lost reply by identity instead of reconstructing intent from prose or channel messages. No channel-only side effect is introduced. (validated: fsync/lock/receipt ordering and lost-reply/crash cases.) |
| **E12 — Architecture adherence** | **8 / 6** | Extends existing record-write, checklist, handoff, pickup, catch-up and sweep modules. No parallel store, new service, compatibility reconstruction, setting or ownership system is added. Central receipt/proof helpers are reused across constructors and consumers. (validated: complete diff, helper/caller search and approved design.) |
| **E13 — Test quality** | **8 / 6** | Behavioral CLI/subprocess tests inspect exact original requests, ledger rows, effects, source/archive state, handoff, report and next pickup. Negative authority/version/policy and crash cases accompany happy paths. Fixtures control configuration; setup/skill wording is reviewed rather than pinned. This evaluator does not claim its own red-first implementation cycle or full-suite execution. (validated: changed-test audit, config-pinning definitions, independent commands and historical repair evidence.) |

No rubric row is below its target on the scoped package evidence. Live receiver behavior, tool-native compliance and rollout are limits, not invented package requirements or a claim of successful integration. (inferred: evidence and scope recorded for E1–E13.)

## Independent verification

### Selection and isolation

The fresh selection derives from the accepted slice evidence plus connected callers: original request/content and owed guards; publication/diagnostic/keep behavior; continuation and inherited filing; catch-up; sweep original authority, completion/results/global batching; setup/read contracts; and merged-main keep-warm/durable-due behavior. It intentionally differs from the reviewer's 35-file union. No full local suite or dependency installation ran. At most two ordinary pytest workers ran at once; the two-worker selections and final serial provider supplement were sequential. Bytecode and pytest cache writes to the candidate are disabled. (validated: interpreter/fixture inspection and actual invocation.)

Existing interpreter: Python **3.15.2**, pytest **9.1.1**, pytest-xdist **3.8.0**. `TEST_PYTHON` below denotes that already available environment; `REPORTS` denotes the supplied report directory. No personal installation path is needed to reproduce the logical commands. (validated: interpreter/package probes.)

Fresh main affected result: **2,357 passed, 12 skipped in 877.38 seconds (14 minutes 37 seconds), exit 0**. Continuation supplement: **17 passed in 3.38 seconds, exit 0**. Explicit provider crash supplement: **8 passed in 4.39 seconds, exit 0**. Total fresh pytest executions: **2,382 passed, 12 skipped**, across 19 complete affected files plus selected cases in two connected files and the explicit eight-case crash supplement. The original driver and quick checks are separate and not added to that count. (validated: evaluator-run pytest summaries and process exit receipts.)

```sh
PYTHONDONTWRITEBYTECODE=1 "$TEST_PYTHON" -B -m pytest -q -rs -n 2 \
  -p no:cacheprovider --basetemp=/tmp/hipp699-final-eval-independent \
  tests/test_original_ask_retry.py tests/test_record_request_content.py \
  tests/test_owed_asks.py tests/test_checkpoint_settlements.py \
  tests/test_checkpoint_nonemitting.py tests/test_durable_checkpoint.py \
  tests/test_durable_keeps.py tests/test_pickup_continuation.py \
  tests/test_pickup_filing.py tests/test_filing_catchup.py \
  tests/test_sweep_original_ask.py tests/test_sweep_commits.py \
  tests/test_sweep_results.py tests/test_sweep.py tests/test_sweep_batch.py \
  tests/test_setup.py tests/test_record_read.py tests/test_keep_warm.py \
  tests/test_durable_due.py --tb=short
```

Exact main-run skip summary (the supplements had no skips): (validated: fresh `-rs` output.)

```text
SKIPPED [2] tests/test_keep_warm.py:485: Codex rearm failure seam
SKIPPED [4] tests/test_durable_due.py:209: Claude-specific notices
SKIPPED [2] tests/test_durable_due.py:238: Claude-specific notices
SKIPPED [3] tests/test_durable_due.py:319: Codex writes these as user rows
SKIPPED [1] tests/test_durable_due.py:388: Codex preserves its existing prefix handling
2357 passed, 12 skipped in 877.38s (0:14:37)
```

The continuation supplement closes the changed candidate-helper failure path and existing spill callers without rerunning their entire broader files. It executes nine helper error forms and eight selected spill cases: (validated: selected node IDs, fixture parameterization and fresh 17-pass result.)

```sh
PYTHONDONTWRITEBYTECODE=1 "$TEST_PYTHON" -B -m pytest -q -rs -n 2 \
  -p no:cacheprovider --basetemp=/tmp/hipp699-final-eval-continuation \
  tests/test_pickup.py::test_candidate_refresh_failure_preserves_continuation \
  tests/test_spill.py::test_checkpoint_spills_and_lists_all_identities \
  tests/test_spill.py::test_pickup_copies_all_seven_identities_from_a_handoff_with_three_spilled \
  tests/test_spill.py::test_durable_files_spilled_rows_and_limits_final_handoff \
  tests/test_spill.py::test_durable_final_write_keeps_every_copy_of_a_spilled_identity \
  tests/test_spill.py::test_pickup_requests_ticket_status_for_spilled_and_written_loops \
  tests/test_spill.py::test_carried_items_numbers_match_the_listing_after_filtering --tb=short
```

The permanent four-case crash regression does not itself parameterize its environment by provider. To establish that boundary independently, the evaluator ran the exact unchanged regression with a disposable in-memory pytest plugin that adds both provider environments after the repository's isolation fixtures. All original test assertions and crash positions remain intact. The plugin explicitly checks both the CLI sandbox environment and the in-process environment. This yielded eight passed executions, with no source/test edits. (validated: fixture/source inspection, plugin below and fresh collection/result.)

The temporary runner contained the following complete program and was invoked as `PYTHONDONTWRITEBYTECODE=1 "$TEST_PYTHON" -B <temporary-runner.py>`:

```python
import os
import pytest

class IndependentProvider:
    @pytest.fixture(autouse=True, params=['claude', 'codex'])
    def original_crash_provider(self, request, monkeypatch, sandbox,
                                isolate_all_state, isolate_session_identity):
        provider = request.param
        sandbox[3].update(HIPPOCAMPUS_HARNESS=provider,
                          CLAUDE_CONFIG_DIR=str(sandbox[0] / 'claude'),
                          CODEX_THREAD_ID='fixture-driver' if provider == 'codex' else '')
        for key in ('HIPPOCAMPUS_HARNESS', 'CLAUDE_CONFIG_DIR', 'CODEX_THREAD_ID'):
            monkeypatch.setenv(key, sandbox[3][key])
        assert sandbox[3]['HIPPOCAMPUS_HARNESS'] == provider
        assert os.environ['HIPPOCAMPUS_HARNESS'] == provider
        yield

raise SystemExit(pytest.main([
    '-q', '-rs', '-v', '-p', 'no:cacheprovider',
    '--basetemp=/tmp/hipp699-final-eval-provider-crashes',
    'tests/test_sweep_commits.py::test_interrupted_owed_ask_is_recorded_and_raised_once',
    '--tb=short'], plugins=[IndependentProvider()]))
```

```text
collected 8 items
tests/test_sweep_commits.py ........ [100%]
8 passed in 4.39s
```

### Original full-review driver, independently executed

From the frozen candidate, the evaluator read the hash-verified accepted review, extracted its documented original-driver reproduction, and executed it with the hash-verified prior review as the input. That reproduction retains the original setup, adapters, direct-helper proof and one-write control. It changes only the previously defect-observing expected outcomes, then actually invokes the original executable lookup/completion route. (validated: executed extraction, inspected driver and subprocess exit.)

```sh
PYTHONDONTWRITEBYTECODE=1 "$TEST_PYTHON" -B - <<'PYDRIVER'
import os, re, subprocess, sys
from pathlib import Path
reports = Path(os.environ['REPORTS'])
text = (reports / '2026-12-29-699-final-review-r2.md').read_text()
section = text.split('## Reviewer driver reproduction', 1)[1]
script = re.search(r"<<'PY'\n(.*?)\nPY", section, re.S).group(1)
r = subprocess.run(
    [sys.executable, '-B', '-', str(reports / '2026-12-29-699-final-review.md')],
    input=script, text=True, capture_output=True,
    env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1'))
print(r.stdout, end='')
print(r.stderr, end='')
raise SystemExit(r.returncode)
PYDRIVER
```

Fresh output, exit **0**:

```text
claude PASS original setup + executable recovery: replacement rejected; original lookup/request/owner/archive confirmed; one saved write
codex PASS original setup + executable recovery: replacement rejected; original lookup/request/owner/archive confirmed; one saved write
```

The opaque replacement receipt is rejected before settlement; the source remains until an original identity/owner/destination-matching saved receipt is obtained. The original writer log remains exactly `lookup, write, lookup`, and the ask store has one saved write. The full-shaped wrong-owner/identity/destination, missing/changed/unverified proof, null/omitted fields, removed/replaced binding, marker interruption, duplicate completion and sibling-constructor negatives are independently executed in all 23 permanent sweep-original-request cases. (validated: driver controls and selected regression assertions; execution result above.)

### Quick checks and structural review

All required quick checks completed successfully:

```sh
git diff --check
git diff --check 97d728ac48679d7cbc83c34308ef5bbf3f56f80a ff37edca0dbc99beab4b8323edcb5cab99b5e967
python3 -B scripts/generate-release-metadata.py --check
python3 -B tests/test-fold-names.py
python3 -B tests/test-public-docs.py
python3 -B scripts/check-skill-surface.py skills
```

Fold names ran 5 tests, all passing. Public docs ran 14 tests with 1 expected skip and no failure. The remaining commands exited 0. The base-range check covers the complete combined change, not merely uncommitted edits. (validated: fresh command outputs/exit codes.)

An additional Python AST/JSON/XML check parsed all 24 changed Python files, both architecture JSON files, the lifecycle SVG and each changed map's embedded SVG. Normalized rendered-text comparisons confirmed that published maps describe the repaired semantics; no changed layout screenshot is required or claimed. The complete `git log -p BASE..HEAD` scan found no personal home paths, private repository names, private hostnames or private node labels in the checked patterns. (validated: independent parsers, normalized text diff, patch scan and review.)

An exploratory raw-checkout HTML-link check exited 1 because three unchanged map home links target `../../index.html`, which is absent from this checkout. The same href is present in the comparison base; this does not demonstrate a new candidate link defect or establish live hosted-site behavior. No newly changed map href was identified. An initial glob-based search aborted in the shell and was repeated with explicit directories and `--glob`. Neither command is counted as a passing check. (validated: checker output, base href comparison and subsequent explicit search.)

The merged-main loader change was inspected against the four-slice predecessor. `incoming_events(..., activity_only=True)` and the shared `skill_continuation` filter apply scheduled-pass loader suppression only to activity detection; ordinary incoming-message collection is preserved. `activity_key` and `last_activity` share the recognition rule. The affected keep-warm/durable-due tests cover Claude metadata and both Codex incoming shapes, three timer/pass prompts, loader-only second wakes and subsequent real work. (validated: predecessor diff, connected callers and affected tests.)

## Findings, limits and disposition

No demonstrated material in-scope acceptance, integrity, authorization or configuration-pinning defect was found in source review. No new nonblocking follow-up is proposed. Historical repaired findings remain identified above rather than being relabeled as open. (validated: complete scoped source/contract/test audit and successful independent executions.)

Actual receiver acceptance of the root version field, receiving optional-field/null fidelity, and trusted cross-node original-owner resolution remain **unverified**. The separately owned receiver is blocked on its prerequisite/shared review according to the assignment; it was not probed by this evaluation. Controlled package adapters prove only the local contract. Receiver support must ship before sender rollout. Package source acceptance is separate from final real cross-package acceptance and does not authorize installation, deployment, release or enabling owed asks. (validated: approved transport agreement, assignment and explicit test boundary.)

Not checked: full local suite or final PR CI; live production writers/state; live tool-native consent compliance; real receiver/cross-node acceptance; installed-copy parity; activation/release; unchanged map-layout screenshots; other operating systems or hosts. These are disclosed limits, not successful checks. (validated: command inventory and scope.)

This evaluator made no candidate edits, commits, pushes, PRs, merges, lifecycle/claim changes, live package record writes, configuration changes, dependency installs or nested-agent launches. Its durable filesystem outputs are only this public report and authorized private progress; the requested panel/parent messages deliver the result. The parent retains integration and ticket ownership and receives the complete report/hash. (validated: assignment, commands and final Git readback.)

**Final disposition: PASS — package source is accepted with no material blocker or new follow-up. Final real receiver/cross-package acceptance remains unverified; this verdict grants no installation, deployment, release or activation authority.** (validated: full acceptance/rubric evaluation, independent checks and approved scope.)
